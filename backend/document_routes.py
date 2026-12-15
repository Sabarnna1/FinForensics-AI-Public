"""Local-only typed routes for original issuer filings."""

import asyncio
import ipaddress
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Path, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from python_multipart.multipart import parse_options_header
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders, UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import ClientDisconnect

from .contracts import ApiError
from .document_contracts import (
    CalendarDate, DiscardedUpload, DocumentCleanup, DocumentDeletion, DocumentPage, FilingDetail, FilingHistory, IssuerInput, IssuerLink, ObjectId,
    OperativeFiling, Positive, PublicationChange, RegisterDocument, ScopeCorrection, UploadPreview,
)
from .document_chunks import DocumentChunks
from .document_lexical import DocumentLexical
from .document_metadata import DocumentMetadata, DocumentMetadataPreview
from .document_investigation import DocumentInvestigation
from .investigation_contracts import (
    DocumentaryConsent, DocumentaryHostedPreview, InvestigationReport, InvestigationRequest, InvestigationReview,
)
from .integrated import IntegratedInvestigation
from .integrated_synthesis import IntegratedSynthesis
from .integrated_reports import integrated_report_router
from .document_semantic import DocumentSemantic
from .document_structure import DocumentStructure
from .structure_contracts import LocationReview, StructureView
from .document_storage import BLOCK_SIZE, DocumentError, storage_error, too_large
from .extraction_contracts import ExtractionGeneration, ExtractionPage, ExtractionPageList
from .lexical_contracts import LexicalCitation, LexicalCitationRequest, LexicalQuery, LexicalReadiness, LexicalResult, LexicalSelection
from .semantic_contracts import SemanticReadiness, SemanticResult
from .knowledge_contracts import KnowledgeCitationRequest, KnowledgeOverview, KnowledgePassage, KnowledgeQuery, KnowledgeResult

METADATA_BYTES = 16 * 1024
UPLOAD_OVERHEAD = 16 * 1024
UPLOAD_SECONDS = 60


def is_document_path(path):
    if "/documents" not in path:
        return False
    segments = path.split("/")
    return len(segments) >= 5 and segments[1:3] == ["api", "cases"] and segments[4] == "documents"


def document_error_response(error):
    return JSONResponse({"detail": str(error), "code": error.code}, status_code=error.status,
                        headers={"Cache-Control": "no-store"})


class LocalDocumentAccess:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not is_document_path(scope["path"]):
            await self.app(scope, receive, send)
            return
        try:
            local = scope.get("client") and ipaddress.ip_address(scope["client"][0]).is_loopback
        except ValueError:
            local = False
        if not local:
            await document_error_response(DocumentError(403, "document_local_only", "Documents are available only on the local API."))(scope, receive, send)
            return

        async def no_cache(message):
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        await self.app(scope, receive, no_cache)


async def bounded_body(request, limit, file_limit):
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise too_large(file_limit)
        yield chunk


class CompleteMultipart(MultiPartParser):
    completed = False

    def on_end(self):
        self.completed = True

    async def parse(self):
        form = await super().parse()
        if not self.completed:
            # An unfinished file may never have been added to FormData.
            for file in self._files_to_close_on_error:
                file.close()
            raise MultiPartException("Missing closing multipart boundary")
        return form


async def stage_document(store, case_id, request):
    file_limit = store.limits.file_bytes
    limit = file_limit + UPLOAD_OVERHEAD
    headers = request.headers
    declared = headers.get("content-length")
    if declared is not None and (not declared.isascii() or not declared.isdecimal() or len(declared) > 10):
        raise DocumentError(400, "invalid_upload_length", "The upload length header is invalid.")
    if declared is not None and int(declared) > limit:
        raise too_large(file_limit)
    content_type = headers.get("content-type", "")
    kind, options = parse_options_header(content_type[:256])
    if len(content_type) > 256 or kind != b"multipart/form-data" or not 1 <= len(options.get(b"boundary", b"")) <= 70:
        raise DocumentError(415, "unsupported_upload", "Send one PDF as a multipart file upload.")
    if not store.storage.slots.acquire(blocking=False):
        raise DocumentError(429, "document_upload_busy", "Wait for an active PDF upload to finish.")
    try:
        try:
            async with asyncio.timeout(UPLOAD_SECONDS):
                # This parser spills files to temporary storage after 1 MiB and closes them on failure.
                form = await CompleteMultipart(Headers(scope=request.scope), bounded_body(request, limit, file_limit),
                                               max_files=1, max_fields=0).parse()
        except TimeoutError as error:
            raise DocumentError(408, "document_upload_timeout", "The PDF upload did not finish in time.") from error
        except (MultiPartException, ClientDisconnect) as error:
            raise DocumentError(400, "invalid_multipart_upload", "The PDF upload was incomplete or malformed.") from error
        try:
            upload = form.get("file")
            if not isinstance(upload, UploadFile):
                raise DocumentError(422, "pdf_file_required", "Choose a PDF before uploading.")
            if upload.size is not None and upload.size > file_limit:
                raise too_large(file_limit)
            return await run_in_threadpool(store.stage, case_id, upload.filename or "", upload.file)
        finally:
            await form.close()
    except OSError as error:
        raise storage_error() from error
    finally:
        store.storage.slots.release()


def document_router(store, extractions, embedding_runtime, knowledge, briefs, *, hosted_enabled, hosted_provider,
                    integrated_enabled, integrated_provider, financial_inputs):
    router = APIRouter(prefix="/api/cases/{case_id}/documents", tags=["documents"], responses={
        code: {"model": ApiError} for code in (403, 404, 409, 422, 503)
    })
    size_response = {413: {"model": ApiError}}

    @router.get("", response_model=DocumentPage)
    def list_documents(case_id: str, limit: Annotated[int, Query(ge=1, le=50)] = 20, after: ObjectId | None = None):
        return store.list(case_id, limit, after)

    @router.post("/issuer", response_model=IssuerLink, status_code=201, max_body_size=METADATA_BYTES, responses=size_response)
    def confirm_issuer(case_id: str, metadata: IssuerInput):
        return store.link_issuer(case_id, metadata)

    @router.post("/stage", response_model=UploadPreview, status_code=201, responses={
        code: {"model": ApiError} for code in (400, 408, 413, 415, 429)
    }, openapi_extra={"requestBody": {
        "required": True, "content": {"multipart/form-data": {"schema": {
            "type": "object", "required": ["file"], "additionalProperties": False,
            "properties": {"file": {"type": "string", "format": "binary"}},
        }}}
    }})
    async def stage(case_id: str, request: Request):
        return await stage_document(store, case_id, request)

    @router.delete("/stage/{upload_id}", response_model=DiscardedUpload)
    def discard(case_id: str, upload_id: ObjectId):
        store.discard(case_id, upload_id)
        return {"status": "discarded"}

    @router.post("/register", response_model=FilingDetail, status_code=201, max_body_size=METADATA_BYTES,
                 responses={**size_response, 410: {"model": ApiError}})
    def register(case_id: str, metadata: RegisterDocument):
        return store.register(case_id, metadata)

    @router.post("/cleanup", response_model=DocumentCleanup)
    def cleanup(case_id: str):
        return store.cleanup(case_id)

    @router.get("/{series_id}/versions", response_model=FilingHistory)
    def history(case_id: str, series_id: ObjectId):
        return store.history(case_id, series_id)

    @router.get("/{series_id}/operative", response_model=OperativeFiling)
    def operative(case_id: str, series_id: ObjectId, as_of: CalendarDate):
        return store.operative(case_id, series_id, as_of)

    @router.get("/{series_id}/versions/{version}", response_model=FilingDetail)
    def detail(case_id: str, series_id: ObjectId, version: Positive):
        return store.detail(case_id, series_id, version)

    @router.post("/{series_id}/versions/{version}/scope", response_model=FilingDetail, max_body_size=METADATA_BYTES, responses=size_response)
    def correct_scope(case_id: str, series_id: ObjectId, version: Positive, metadata: ScopeCorrection):
        return store.correct_scope(case_id, series_id, version, metadata)

    @router.post("/{series_id}/versions/{version}/events", response_model=FilingDetail, max_body_size=METADATA_BYTES, responses=size_response)
    def publication(case_id: str, series_id: ObjectId, version: Positive, metadata: PublicationChange):
        return store.publication(case_id, series_id, version, metadata)

    @router.delete("/{series_id}/versions/{version}", response_model=DocumentDeletion)
    def delete(case_id: str, series_id: ObjectId, version: Positive):
        return store.delete(case_id, series_id, version)

    generations = "/{series_id}/versions/{version}/extractions"

    @router.get(generations, response_model=list[ExtractionGeneration])
    def extraction_history(case_id: str, series_id: ObjectId, version: Positive):
        return extractions.list(case_id, series_id, version)

    @router.post(generations, response_model=ExtractionGeneration, status_code=202, responses={429: {"model": ApiError}})
    def queue_extraction(case_id: str, series_id: ObjectId, version: Positive, reextract: bool = False):
        return extractions.enqueue(case_id, series_id, version, reextract)

    @router.get(generations + "/{generation}", response_model=ExtractionGeneration)
    def extraction_detail(case_id: str, series_id: ObjectId, version: Positive, generation: ObjectId):
        return extractions.detail(case_id, series_id, version, generation)

    @router.post(generations + "/{generation}/cancel", response_model=ExtractionGeneration)
    def cancel_extraction(case_id: str, series_id: ObjectId, version: Positive, generation: ObjectId):
        return extractions.cancel(case_id, series_id, version, generation)

    @router.post(generations + "/{generation}/activate", response_model=ExtractionGeneration)
    def activate_extraction(case_id: str, series_id: ObjectId, version: Positive, generation: ObjectId, reviewed: bool):
        if not reviewed:
            raise DocumentError(422, "extraction_review_required", "Confirm review of the extraction and its coverage before activation.")
        return extractions.activate(case_id, series_id, version, generation)

    @router.get(generations + "/{generation}/pages", response_model=ExtractionPageList)
    def extraction_pages(case_id: str, series_id: ObjectId, version: Positive, generation: ObjectId,
                         after: Annotated[int, Query(ge=0, le=2000)] = 0,
                         limit: Annotated[int, Query(ge=1, le=100)] = 30):
        return extractions.pages(case_id, series_id, version, generation, after, limit)

    @router.get(generations + "/{generation}/pages/{number}", response_model=ExtractionPage)
    def extraction_page(case_id: str, series_id: ObjectId, version: Positive, generation: ObjectId, number: Positive):
        return extractions.page(case_id, series_id, version, generation, number)

    structure = DocumentStructure(extractions)
    structure_path = generations + "/{generation}/structure"

    @router.get(structure_path, response_model=StructureView)
    def structure_page(case_id: str, series_id: ObjectId, version: Positive, generation: ObjectId,
                       after: Annotated[int, Query(ge=0, le=6000)] = 0,
                       limit: Annotated[int, Query(ge=1, le=40)] = 20,
                       page: Annotated[int, Query(ge=1, le=2000)] | None = None, as_of: CalendarDate | None = None):
        return structure.get((case_id, series_id, version, generation, as_of), after, limit, page)

    @router.post(structure_path, response_model=StructureView, responses={429: {"model": ApiError}})
    def generate_structure(case_id: str, series_id: ObjectId, version: Positive, generation: ObjectId, as_of: CalendarDate | None = None):
        return structure.generate((case_id, series_id, version, generation, as_of))

    @router.post(structure_path + "/{ordinal}/review", response_model=StructureView, max_body_size=METADATA_BYTES)
    def review_location(case_id: str, series_id: ObjectId, version: Positive, generation: ObjectId,
                        ordinal: Annotated[int, Path(ge=1, le=6000)], review: LocationReview, as_of: CalendarDate | None = None):
        return structure.review((case_id, series_id, version, generation, as_of), ordinal, review)

    lexical = DocumentLexical(DocumentChunks(structure))
    lexical_path = "/{series_id}/lexical"
    lexical_options = {"max_body_size": METADATA_BYTES, "responses": {**size_response, 429: {"model": ApiError}}}

    @router.post(lexical_path + "/status", response_model=LexicalReadiness, **lexical_options)
    def lexical_status(case_id: str, series_id: ObjectId, selection: LexicalSelection):
        return lexical.status(case_id, series_id, selection)

    @router.post(lexical_path + "/prepare", response_model=LexicalReadiness, **lexical_options)
    def lexical_prepare(case_id: str, series_id: ObjectId, selection: LexicalSelection):
        return lexical.prepare(case_id, series_id, selection)

    @router.post(lexical_path + "/search", response_model=LexicalResult, **lexical_options)
    def lexical_search(case_id: str, series_id: ObjectId, selection: LexicalQuery):
        return lexical.search(case_id, series_id, selection)

    @router.post(lexical_path + "/citation", response_model=LexicalCitation, **lexical_options)
    def lexical_citation(case_id: str, series_id: ObjectId, selection: LexicalCitationRequest):
        return lexical.citation(case_id, series_id, selection)

    investigation = DocumentInvestigation(lexical, briefs, hosted_enabled=hosted_enabled, hosted_provider=hosted_provider)
    metadata_suggestions = DocumentMetadata(extractions, lexical, structure)

    @router.get("/{series_id}/versions/{version}/metadata-suggestions", response_model=DocumentMetadataPreview,
                responses={429: {"model": ApiError}})
    def suggest_metadata(case_id: str, series_id: ObjectId, version: Positive):
        return metadata_suggestions.preview(case_id, series_id, version)

    integrated = IntegratedInvestigation(investigation, financial_inputs)
    synthesis = IntegratedSynthesis(integrated, briefs, integrated_enabled, integrated_provider)
    router.include_router(integrated_report_router(store.repository, synthesis, lexical_options))
    investigation_path = "/{series_id}/investigations"

    @router.post(investigation_path, response_model=InvestigationReport, **lexical_options)
    async def generate_investigation(case_id: str, series_id: ObjectId, selection: InvestigationRequest):
        return await investigation.generate(case_id, series_id, selection)

    @router.get(investigation_path + "/{report_id}", response_model=InvestigationReport)
    def read_investigation(case_id: str, series_id: ObjectId, report_id: ObjectId):
        return investigation.read(case_id, series_id, report_id)

    hosted_options = {**lexical_options, "responses": {**lexical_options["responses"],
                      **{status: {"model": ApiError} for status in (403, 404, 409, 422)}}}

    @router.post(investigation_path + "/{report_id}/hosted/preview",
                 response_model=DocumentaryHostedPreview, **hosted_options)
    def prepare_documentary_hosted(case_id: str, series_id: ObjectId, report_id: ObjectId):
        return investigation.prepare_hosted(case_id, series_id, report_id)

    @router.post(investigation_path + "/{report_id}/hosted", response_model=InvestigationReport, **hosted_options)
    async def generate_documentary_hosted(case_id: str, series_id: ObjectId, report_id: ObjectId,
                                          consent: DocumentaryConsent):
        return await investigation.generate_hosted(case_id, series_id, report_id, consent)

    @router.post(investigation_path + "/{report_id}/observations/{observation_id}/review",
                 response_model=InvestigationReport, **lexical_options)
    def review_investigation(case_id: str, series_id: ObjectId, report_id: ObjectId,
                             observation_id: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
                             review: InvestigationReview):
        return investigation.read(case_id, series_id, report_id, observation_id, review)

    semantic = DocumentSemantic(lexical, embedding_runtime)
    semantic_path = "/{series_id}/semantic"
    semantic_options = {**lexical_options, "responses": {
        **lexical_options["responses"], 503: {"model": ApiError},
    }}

    @router.post(semantic_path + "/status", response_model=SemanticReadiness, **semantic_options)
    def semantic_status(case_id: str, series_id: ObjectId, selection: LexicalSelection):
        return semantic.status(case_id, series_id, selection)

    @router.post(semantic_path + "/prepare", response_model=SemanticReadiness, **semantic_options)
    def semantic_prepare(case_id: str, series_id: ObjectId, selection: LexicalSelection):
        return semantic.prepare(case_id, series_id, selection)

    @router.post(semantic_path + "/search", response_model=SemanticResult, **semantic_options)
    def semantic_search(case_id: str, series_id: ObjectId, selection: LexicalQuery):
        return semantic.search(case_id, series_id, selection)

    @router.post(semantic_path + "/citation", response_model=LexicalCitation, **semantic_options)
    def semantic_citation(case_id: str, series_id: ObjectId, selection: LexicalCitationRequest):
        return semantic.citation(case_id, series_id, selection)

    @router.get("/knowledge", response_model=KnowledgeOverview)
    def knowledge_sources(case_id: str):
        return knowledge.overview(case_id)

    @router.post("/knowledge/search", response_model=KnowledgeResult, **lexical_options)
    def knowledge_search(case_id: str, selection: KnowledgeQuery):
        return knowledge.retrieve(case_id, selection)

    @router.post("/knowledge/citation", response_model=KnowledgePassage, **lexical_options)
    def knowledge_citation(case_id: str, selection: KnowledgeCitationRequest):
        return knowledge.retrieve(case_id, selection, citation=True)

    @router.get("/{series_id}/versions/{version}/original", response_class=StreamingResponse, responses={200: {
        "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
        "headers": {"Content-Disposition": {"schema": {"type": "string"}}},
    }})
    def original(case_id: str, series_id: ObjectId, version: Positive):
        file, name, size = store.original(case_id, series_id, version)

        async def blocks():
            try:
                while block := await run_in_threadpool(file.read, BLOCK_SIZE):
                    yield block
            finally:
                file.close()

        return StreamingResponse(blocks(), media_type="application/octet-stream", headers={
            "Content-Disposition": "attachment; filename=original.pdf; filename*=UTF-8''" + quote(name, safe=""),
            "Content-Length": str(size), "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox",
            "Cache-Control": "no-store",
        })

    return router
