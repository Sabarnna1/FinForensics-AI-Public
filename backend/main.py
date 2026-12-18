import csv
import io
import os
import zipfile
import logging
import asyncio
from contextlib import asynccontextmanager, suppress
from pathlib import Path, PureWindowsPath
from typing import Annotated

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic_core import from_json
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from openpyxl import Workbook
from openpyxl.utils.exceptions import InvalidFileException
from defusedxml.common import DefusedXmlException
from xlrd.biffh import XLRDError
from xml.etree.ElementTree import ParseError

from . import contracts as api
from .brief_contracts import (
    BriefApiError, BriefBudget, BriefReportHistory, BriefReportQuery, BriefReportReuse, BriefReportSummary,
    BriefRequest, BriefResponse, BriefScope, BriefStatus, DeterministicBrief, SavedBrief,
)
from .brief_evidence import MAX_BRIEF_YEARS, prepare_evidence
from .brief_service import BriefService
from .providers import BriefError, Settings, create_provider
from .report_service import ReportService, report_source
from .audit import revision_report
from .analysis import Issue, MESSAGES, analyze, history_series, statement_digits
from .caching import AnalysisCache, statement_content
from .demo import demo_cases
from .imports import csv_cases, csv_digit_values, excel_cases, excel_digit_values, preview_excel
from .local_access import BrowserWriteOrigin, LocalOperatorAccess, SecurityResponseHeaders, is_document_path, loopback_origins
from .models import COLUMNS, DOCUMENTED_FIELDS, FIELDS, METADATA, OPTIONAL_METADATA, CompanyCase, DigitSample, non_finite_amount
from .store import PeriodConflict, Repository, case_id, read_sample
from .store_schema import DatabaseError, VERSION, sqlite
from .document_routes import document_error_response, document_router
from .document_storage import DocumentError, DocumentLimits
from .document_store import DocumentStore
from .document_extraction import DocumentExtraction
from .embedding_runtime import EmbeddingRuntime
from .knowledge import Knowledge
from .staging import StagingError, StagingLimits, WorkbookStaging
from .workbooks import direct_case, mapped_case, preview_direct, scan_workbooks
from .exports import CSV_MEDIA, XLSX_MEDIA, export_case, export_revisions

from .hosted_config import MODE, release_mode

if release_mode() == "local":
    load_dotenv()
FILE_LIMIT = 5_000_000
WORKBOOK_BATCH_LIMIT = 25_000_000
REQUEST_LIMIT = 26_000_000
MAPPING_LIMIT = 500_000
DEFAULT_ORIGINS = "http://localhost:3000,http://127.0.0.1:3000"


def downloadable(content, name, media):
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


async def file_bytes(file):
    data = await file.read(FILE_LIMIT + 1)
    if len(data) > FILE_LIMIT:
        raise HTTPException(413, "Choose a file no larger than 5 MB")
    if not data:
        raise HTTPException(422, "The file was empty")
    return data


def source_filename(file):
    return PureWindowsPath(file.filename or "").name


def import_error(exc):
    if isinstance(exc, PeriodConflict):
        return HTTPException(409, str(exc))
    if isinstance(exc, ValidationError):
        errors = exc.errors(include_input=False, include_url=False, include_context=False)
        return HTTPException(422, " · ".join(".".join(map(str, row["loc"])) + ": " + row["msg"] for row in errors[:6]))
    if isinstance(exc, (zipfile.BadZipFile, InvalidFileException, ParseError, DefusedXmlException, XLRDError, UnicodeError)):
        return HTTPException(422, "The file could not be read as a supported workbook or UTF-8 CSV")
    return HTTPException(422, str(exc))


IMPORT_ERRORS = (ValueError, zipfile.BadZipFile, InvalidFileException, ParseError, DefusedXmlException,
                 XLRDError, KeyError, IndexError, csv.Error)


def case_summary(case, is_demo, *, analyzer=analyze):
    rows = history_series(case)[0]
    analysis = analyzer(case, include_digits=False, start=rows[-1].fiscal_year)
    latest = analysis["periods"][-1]
    sources = {row.fiscal_year: row.source for row in rows}
    return {"id": case_id(case), "company": case.company, "symbol": case.symbol, "universe": case.universe,
            "sector": case.sector, "synthetic": is_demo, "year": latest["year"],
            "m_score": latest["beneish"]["score"], "m_flagged": latest["beneish"]["flagged"],
            "m_reason_code": latest["beneish"]["reason_code"], "m_reason": latest["beneish"]["reason"],
            "source": sources[latest["year"]], "prior_source": sources.get(latest["prior_year"]),
            "signals": {item["id"]: {key: item[key] for key in ("value", "flagged", "reason_code", "unavailable_reason")}
                        for item in latest["signals"]},
            **{key: latest[key] for key in ("priority", "review_score", "coverage", "flag_count")}}


def case_detail(case, is_demo, series=None, start=None, end=None, *, analyzer=analyze):
    return {"id": case_id(case), "synthetic": is_demo,
            "case": case.model_dump(exclude={"sample": True, "samples": True, "statements": {"__all__": {"observations"}}}),
            "analysis": analyzer(case, series=series, start=start, end=end),
            "series": [{"id": rows[0].series, "basis": rows[0].basis, "currency": rows[0].currency,
                        "years": [row.fiscal_year for row in rows]} for rows in history_series(case)]}


async def workbook_batch(files):
    if not 1 <= len(files) <= 12:
        raise HTTPException(422, "Select up to 12 original Excel files.")
    batch, total = [], 0
    for file in files:
        content = await file_bytes(file)
        total += len(content)
        if total > WORKBOOK_BATCH_LIMIT:
            raise HTTPException(413, "Combined workbooks must be no larger than 25 MB.")
        batch.append((content, source_filename(file)))
    return batch


def errors(*statuses):
    return {status: {"model": api.ApiError} for status in statuses}


def attachment_response(*media, cursor=False):
    headers = {"Content-Disposition": {"schema": {"type": "string"}}}
    if cursor:
        headers["X-Next-Before-Id"] = {"schema": {"type": "integer"}}
    return {"content": {kind: {"schema": {"type": "string", "format": "binary"}} for kind in media},
            "headers": headers}


def staged_request_body():
    # Inline the schema for this manually streamed, size-limited JSON request.
    schema = api.StagedConfirmation.model_json_schema()
    definitions = schema.pop("$defs")

    def expand(value):
        if isinstance(value, list):
            return [expand(item) for item in value]
        if isinstance(value, dict):
            if "$ref" in value:
                return expand(definitions[value["$ref"].rsplit("/", 1)[-1]])
            return {key: expand(item) for key, item in value.items()}
        return value

    return {"requestBody": {"required": True, "content": {"application/json": {"schema": expand(schema)}}}}


def create_app(database_path=None, *, cache_enabled=True, staging_limits=None, allowed_hosts=None,
               llm_settings=None, brief_provider=None, document_limits=None, embedding_runtime=None,
               knowledge_factory=Knowledge.from_env, documentary_hosted=None, documentary_provider=None,
               integrated_hosted=None, integrated_provider=None, _workspace_boundary=None,
               _workspace_provider=None, _workspace_dispatch=None, _workspace_extraction=True):
    hosted = _workspace_boundary is not None
    if hosted:
        if database_path is None or allowed_hosts is None:
            raise ValueError("An isolated workspace requires explicit storage and Host policy.")
        origins = []
        llm_settings = _workspace_provider or Settings()
        if llm_settings.enabled != (_workspace_dispatch is not None) or llm_settings.retries and llm_settings.enabled:
            raise ValueError("Hosted provider requires explicit zero-retry dispatch accounting.")
        brief_provider = documentary_provider = integrated_provider = None
        documentary_hosted = integrated_hosted = llm_settings.enabled
        staging_limits = StagingLimits(ttl=300, count=1, bytes=2 * 1024**2)
        document_limits = DocumentLimits(file_bytes=8 * 1024**2, max_pages=400, stage_seconds=300, stages=1)
        embedding_runtime = EmbeddingRuntime(False, None)
        knowledge_factory = lambda store: Knowledge(store, None, None, ())
    else:
        if release_mode() != "local":
            raise ValueError("This entrypoint requires local operator release mode.")
        origins = loopback_origins(os.getenv("FINFORENSICS_CORS_ORIGINS", DEFAULT_ORIGINS))
    repository = Repository(database_path or os.getenv("FINFORENSICS_DB", "data/finforensics.sqlite3"))
    project = Path(__file__).resolve().parents[1]
    if any(repository.path.is_relative_to(project / directory) for directory in ("public", "out", ".next")):
        raise ValueError("The workspace database must be outside web-served directories.")
    cache = AnalysisCache(cache_enabled)
    staging = WorkbookStaging(staging_limits or StagingLimits.from_env())
    llm_settings = llm_settings or Settings.from_env()
    if documentary_hosted is None:
        documentary_hosted = os.getenv("DOCUMENTARY_HOSTED_ENABLED", "false").strip().lower() in {"true", "1"}
    if integrated_hosted is None:
        integrated_hosted = os.getenv("INTEGRATED_HOSTED_ENABLED", "false").strip().lower() in {"true", "1"}
    # Phase 3.5B keeps financial Groq dispatch disabled. Its local consent is a
    # boolean rather than a fingerprinted, single-use outbound packet approval.
    briefs = BriefService(llm_settings, None if hosted else brief_provider or create_provider(llm_settings))
    if hosted:
        briefs.dispatch_context = _workspace_dispatch
    reports = ReportService(repository, briefs)
    documents = DocumentStore(repository, document_limits or DocumentLimits.from_env())
    extractions = DocumentExtraction(documents)
    embedding_runtime = embedding_runtime or EmbeddingRuntime.from_env()

    async def reap_uploads():
        while True:
            await asyncio.sleep(min(30, staging.limits.ttl))
            staging.cleanup()

    async def expire_document_uploads():
        while True:
            await asyncio.sleep(60)
            try:
                await run_in_threadpool(documents.expire)
            except DocumentError:
                logging.getLogger(__name__).warning("Local PDF staging cleanup is pending.")

    @asynccontextmanager
    async def lifespan(_application):
        if hosted and repository.path.exists():
            raise DatabaseError("Expected a new competition workspace database.")
        await run_in_threadpool(repository.initialize)
        if hosted:
            await run_in_threadpool(repository.migrate_integrated)
            await run_in_threadpool(repository.initialize)
            if repository.schema_version != VERSION:
                raise DatabaseError("Hosted workspaces require the current storage schema.")
        cleanup_task = asyncio.create_task(reap_uploads())
        use_extraction = not hosted or _workspace_extraction
        document_cleanup_task = asyncio.create_task(expire_document_uploads()) if use_extraction else None
        extraction_thread = extractions.start() if use_extraction else None
        try:
            yield
        finally:
            cleanup_task.cancel()
            if extraction_thread is not None:
                extractions.stop.set()
                extractions.wake.set()
                document_cleanup_task.cancel()
            with suppress(asyncio.CancelledError):
                await cleanup_task
            if extraction_thread is not None:
                with suppress(asyncio.CancelledError):
                    await document_cleanup_task
                await run_in_threadpool(extraction_thread.join)
            await run_in_threadpool(embedding_runtime.close)

    application = FastAPI(title="FinForensics AI", version="0.3.0", lifespan=lifespan, max_body_size=REQUEST_LIMIT)
    application.state.analysis_cache = cache
    if allowed_hosts is None:
        allowed_hosts = ["localhost", "127.0.0.1"] + (["testserver"] if database_path is not None else [])
    application.add_middleware(BrowserWriteOrigin, origins=origins)
    application.add_middleware(CORSMiddleware, allow_origins=origins,
                               allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Content-Type"], expose_headers=["Retry-After"])
    application.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts, www_redirect=False)
    application.add_middleware(LocalOperatorAccess, test_transport=database_path is not None and not hosted)
    if hosted:
        from .local_access import WorkspaceGatewayOnly
        application.add_middleware(WorkspaceGatewayOnly, boundary=_workspace_boundary)
        application.router.lifespan_context = lifespan
    application.add_middleware(SecurityResponseHeaders)
    demo = {case_id(case): case for case in demo_cases()}

    @application.exception_handler(DocumentError)
    async def document_failure(_request, exc):
        return document_error_response(exc)

    @application.exception_handler(DatabaseError)
    @application.exception_handler(sqlite.OperationalError)
    async def storage_unavailable(_request, exc):
        logging.getLogger(__name__).error("Saved-case database unavailable (%s).", type(exc).__name__)
        return JSONResponse(status_code=503, content={"detail": "Saved-case database unavailable. Check local storage before recovery."})

    @application.exception_handler(RequestValidationError)
    async def safe_validation_error(request, exc):
        path = request.scope["path"]
        if is_document_path(path):
            return document_error_response(DocumentError(422, "invalid_document_metadata",
                "Check the document identifiers, dates, required metadata and review confirmation."))
        known = {"body", "path", "query", "header", "case_id", "series", "start", "end", "synthetic", "file", "files",
                 "before_id", "limit", "amounts", "provenance", "documented_inputs", "confirmed", "upload_id", "blocks",
                 *CompanyCase.model_fields, *DigitSample.model_fields, *BriefReportQuery.model_fields, *COLUMNS,
                 "consent", "report_id", "deterministic", "regenerate"}

        def contains_non_finite(value):
            if isinstance(value, dict):
                return any(contains_non_finite(item) for item in value.values())
            if isinstance(value, (list, tuple)):
                return any(contains_non_finite(item) for item in value)
            return isinstance(value, float) and non_finite_amount(value)

        details = []
        for error in exc.errors():
            row = {"loc": [part for part in error["loc"] if isinstance(part, int) or part in known], "type": error["type"]}
            if contains_non_finite(error.get("input")):
                row.update(msg=MESSAGES[Issue.NON_FINITE], reason_code=Issue.NON_FINITE, input=None)
            else:
                row["msg"] = "Check the value against the field requirements." if error["type"] in {"value_error", "assertion_error"} else error["msg"]
            details.append(row)
        return JSONResponse(status_code=422, content={"detail": details})

    @application.get("/api/health", response_model=api.Health)
    def health():
        return {"status": "ok", "version": application.version}

    @application.get("/api/fields", response_model=api.FieldCatalog)
    def fields():
        return {"metadata": METADATA, "optional_metadata": OPTIONAL_METADATA, "financial": FIELDS, "documented": DOCUMENTED_FIELDS}

    def analyzer(synthetic):
        return lambda case, **options: cache.analyze(case, **options, synthetic=synthetic)

    def summary(case, synthetic):
        scope = (synthetic, case_id(case))
        content = (case.model_dump(mode="json", exclude={"statements", "sample", "samples"}),
                   [statement_content(row) for row in case.statements])
        return from_json(cache.response("summary", scope, content,
                                        lambda: case_summary(case, synthetic, analyzer=analyzer(synthetic))))

    def cached_case_read(kind, key, synthetic, scope, compute, *, observations=False, samples=True):
        if synthetic:
            case = resolve_case(key, True)
            content = case.model_dump(mode="json")
            build = lambda: compute(case)
        else:
            content = repository.case_snapshot(key, include_observations=observations, include_samples=samples)
            if content is None:
                raise HTTPException(404, "Company case was not found")
            build = lambda: compute(repository.hydrate_snapshot(content))
        return Response(cache.response(kind, (synthetic, key, scope), content, build), media_type="application/json")

    @application.get("/api/cases", response_model=list[api.CaseSummary], responses=errors(422, 503))
    def list_cases(synthetic: bool = True):
        return [summary(case, synthetic) for case in (demo.values() if synthetic else repository.list_latest())]

    def resolve_case(key, synthetic):
        case = demo.get(key) if synthetic else repository.get(key, include_observations=False)
        if case is None:
            raise HTTPException(404, "Company case was not found")
        return case

    @application.get("/api/ai/status", response_model=BriefStatus)
    def ai_status(response: Response):
        response.headers["Cache-Control"] = "no-store"
        status = Settings().status() if hosted else briefs.status()
        return status.model_copy(update={"report_history": reports.store.available})

    def check_brief_range(selection):
        if not 0 <= selection.end - selection.start < MAX_BRIEF_YEARS:
            raise BriefError(422, "invalid_brief_range", "Choose an ordered range spanning at most five fiscal years.")

    def collect_brief_inputs(key, selection):
        check_brief_range(selection)
        case = resolve_case(key, True) if selection.synthetic else repository.get(key, include_observations=True)
        if case is None:
            raise HTTPException(404, "Company case was not found")
        try:
            result = analyzer(selection.synthetic)(case, series=selection.series, start=selection.start, end=selection.end)
        except ValueError:
            raise BriefError(422, "invalid_brief_scope", "Choose an available reporting series and fiscal year range.") from None
        if result["periods"][-1]["year"] != selection.end:
            raise BriefError(422, "invalid_brief_scope", "The selected ending fiscal year is unavailable.")
        return case, result

    def collect_brief_evidence(key, selection):
        case, result = collect_brief_inputs(key, selection)
        return prepare_evidence(case, result, selection.synthetic)

    def collect_report_source(key, selection):
        case, result = collect_brief_inputs(key, selection)
        return report_source(case, result, selection.synthetic)

    def brief_failure(exc):
        headers = {"Cache-Control": "no-store"}
        if exc.retry_after is not None:
            headers["Retry-After"] = str(exc.retry_after)
        error = BriefApiError(detail=str(exc), code=exc.code, diagnostic=exc.diagnostic)
        return JSONResponse(error.model_dump(mode="json", exclude_none=True), status_code=exc.status, headers=headers)

    def brief_errors(*codes):
        return {code: {"model": BriefApiError} for code in codes}

    @application.post("/api/cases/{key}/ai-brief/budget", response_model=BriefBudget,
                      responses=brief_errors(403, 404, 413, 422, 503))
    async def ai_brief_budget(key: str, selection: BriefRequest, response: Response):
        try:
            response.headers["Cache-Control"] = "no-store"
            return await briefs.preview(lambda: run_in_threadpool(collect_brief_evidence, key, selection))
        except BriefError as exc:
            return brief_failure(exc)

    @application.post("/api/cases/{key}/ai-brief", response_model=BriefResponse,
                      responses={**brief_errors(403, 404, 409, 413, 422, 502, 503, 504),
                                 429: {"model": BriefApiError, "headers": {"Retry-After": {"schema": {"type": "integer"}}}}})
    async def ai_brief(key: str, selection: BriefRequest, response: Response):
        try:
            response.headers["Cache-Control"] = "no-store"
            return await reports.generate(key, selection, lambda: run_in_threadpool(collect_report_source, key, selection))
        except BriefError as exc:
            return brief_failure(exc)

    @application.post("/api/cases/{key}/ai-brief/regenerate", response_model=BriefResponse,
                      responses={**brief_errors(403, 404, 409, 413, 422, 502, 503, 504),
                                 429: {"model": BriefApiError, "headers": {"Retry-After": {"schema": {"type": "integer"}}}}})
    async def regenerate_brief(key: str, selection: BriefRequest, response: Response):
        try:
            response.headers["Cache-Control"] = "no-store"
            return await reports.generate(key, selection, lambda: run_in_threadpool(collect_report_source, key, selection), force=True)
        except BriefError as exc:
            return brief_failure(exc)

    @application.post("/api/cases/{key}/ai-brief/fallback", response_model=DeterministicBrief,
                      responses=brief_errors(403, 404, 409, 413, 422, 502, 503))
    async def deterministic_brief(key: str, selection: BriefRequest, response: Response, regenerate: bool = False):
        try:
            response.headers["Cache-Control"] = "no-store"
            return await reports.generate(key, selection, lambda: run_in_threadpool(collect_report_source, key, selection),
                                          deterministic=True, force=regenerate)
        except BriefError as exc:
            return brief_failure(exc)

    @application.post("/api/cases/{key}/ai-brief/reuse", response_model=BriefReportReuse,
                      responses=brief_errors(403, 404, 409, 413, 422, 502, 503))
    async def brief_reuse(key: str, selection: BriefScope, response: Response, deterministic: bool = False):
        try:
            response.headers["Cache-Control"] = "no-store"
            return await reports.reuse(key, selection, lambda: run_in_threadpool(collect_report_source, key, selection),
                                       deterministic=deterministic)
        except BriefError as exc:
            return brief_failure(exc)

    @application.get("/api/cases/{key}/ai-reports", response_model=BriefReportHistory,
                     responses=brief_errors(404, 409, 422, 503))
    async def brief_history(key: str, selection: Annotated[BriefReportQuery, Query()], response: Response):
        try:
            response.headers["Cache-Control"] = "no-store"
            check_brief_range(selection)
            return await reports.history(key, selection, lambda: run_in_threadpool(collect_report_source, key, selection),
                                         selection.before_id, selection.limit)
        except BriefError as exc:
            return brief_failure(exc)

    @application.get("/api/cases/{key}/ai-reports/{report_id}", response_model=SavedBrief,
                     responses=brief_errors(404, 409, 422, 503))
    async def saved_brief(key: str, report_id: int, synthetic: bool, response: Response):
        try:
            response.headers["Cache-Control"] = "no-store"
            return await reports.get(key, synthetic, report_id,
                                     lambda selection: run_in_threadpool(collect_report_source, key, selection))
        except BriefError as exc:
            return brief_failure(exc)

    @application.delete("/api/cases/{key}/ai-reports/{report_id}", response_model=BriefReportSummary,
                        responses=brief_errors(403, 404, 409, 422, 503))
    async def delete_brief(key: str, report_id: int, synthetic: bool, response: Response):
        try:
            response.headers["Cache-Control"] = "no-store"
            return await reports.delete(key, synthetic, report_id)
        except BriefError as exc:
            return brief_failure(exc)

    @application.get("/api/cases/{key}", response_model=api.CaseDetail, responses=errors(404, 422, 503))
    def get_case(key: str, synthetic: bool = True, series: str | None = None, start: int | None = None, end: int | None = None):
        try:
            return cached_case_read("detail", key, synthetic, (series, start, end),
                lambda case: case_detail(case, synthetic, series, start, end, analyzer=analyzer(synthetic)))
        except ValueError as exc:
            raise import_error(exc) from exc

    @application.get("/api/cases/{key}/export/{format_}", response_class=Response,
                     responses={200: attachment_response(CSV_MEDIA, XLSX_MEDIA), **errors(404, 422, 503)})
    def export_history(key: str, format_: str, synthetic: bool = True, series: str | None = None,
                       start: int | None = None, end: int | None = None):
        case = resolve_case(key, synthetic)
        try:
            content, media = export_case(case, format_, series, start, end, synthetic, analyzer=analyzer(synthetic))
        except ValueError as exc:
            raise import_error(exc) from exc
        return downloadable(content, f"{case.symbol}-forensic-analysis.{format_}", media)

    def read_audit(key, series, year, before_id, limit):
        try:
            page = repository.revision_page(key, series, year, before_id, limit)
        except ValueError as exc:
            raise import_error(exc) from exc
        if page is None:
            raise HTTPException(404, "Saved company case was not found")
        return revision_report(key, series, year, page)

    @application.get("/api/cases/{key}/revisions", response_model=api.RevisionPage, responses=errors(404, 422, 503))
    def get_revisions(key: str, response: Response, series: str | None = None,
                      year: Annotated[int | None, Query(ge=1900, le=2199)] = None,
                      before_id: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
                      limit: Annotated[int, Query(ge=1, le=50)] = 20):
        response.headers["Cache-Control"] = "no-store"
        return read_audit(key, series, year, before_id, limit)

    @application.get("/api/cases/{key}/revisions/export", response_class=Response,
                     responses={200: attachment_response(CSV_MEDIA, cursor=True), **errors(404, 422, 503)})
    def revision_csv(key: str, series: str | None = None, year: Annotated[int | None, Query(ge=1900, le=2199)] = None,
                     before_id: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
                     limit: Annotated[int, Query(ge=1, le=50)] = 20):
        report = read_audit(key, series, year, before_id, limit)
        response = downloadable(export_revisions(report), "financial-revisions.csv", "text/csv; charset=utf-8")
        response.headers["Cache-Control"] = "no-store"
        if report["next_before_id"] is not None:
            response.headers["X-Next-Before-Id"] = str(report["next_before_id"])
        return response

    @application.get("/api/cases/{key}/digits/history", response_model=api.DigitHistory,
                     responses=errors(404, 422, 503))
    def get_digit_history(key: str, synthetic: bool = True, series: str | None = None,
                          start: int | None = None, end: int | None = None):
        try:
            if synthetic:
                return cached_case_read("digit_history", key, True, (series, start, end),
                    lambda case: cache.analyze(case, series=series, start=start, end=end, synthetic=True)["digit_history"])
            scope = repository.digit_scope(key, series, start, end, raw=True)
            if scope is None:
                raise HTTPException(404, "Company case was not found")
            basis, currency, rows = scope
            payload = cache.response("digit_history", (False, key, basis, currency, start, end), rows,
                lambda: cache.history((False, key), [read_sample(row) for row in rows], basis, currency))
            return Response(payload, media_type="application/json")
        except ValueError as exc:
            raise import_error(exc) from exc

    @application.get("/api/cases/{key}/statement-digits", response_model=api.StatementDigits,
                     responses=errors(404, 422, 503))
    def statement_digit_report(key: str, statement: str, synthetic: bool = True, series: str | None = None,
                               start: int | None = None, end: int | None = None):
        try:
            return cached_case_read("statement_digits", key, synthetic, (statement, series, start, end),
                lambda case: statement_digits(case, series, statement, start, end), observations=True, samples=False)
        except ValueError as exc:
            raise import_error(exc) from exc

    @application.post("/api/cases", status_code=201, response_model=api.CaseDetail,
                      response_model_exclude_unset=True, responses=errors(403, 409, 413, 422, 503))
    def save_case(case: CompanyCase, replace: bool = False):
        try:
            saved = repository.store([case], merge=True, replace=replace, clear_missing=replace, projection="detail")[0]
        except ValueError as exc:
            raise import_error(exc) from exc
        cache.changed()
        return case_detail(saved, False, analyzer=analyzer(False))

    @application.put("/api/cases/{key}/digits", response_model=api.CaseDetail, response_model_exclude_unset=True,
                     responses=errors(403, 404, 413, 422, 503))
    def save_digits(key: str, sample: DigitSample):
        try:
            updated = repository.set_sample(key, sample, include_observations=False)
        except ValueError as exc:
            raise import_error(exc) from exc
        if updated is None:
            raise HTTPException(404, "Save the company case before adding a digit sample")
        cache.changed()
        return case_detail(updated, False, f"{sample.basis}:{sample.currency}" if sample.fiscal_year else None,
                           analyzer=analyzer(False))

    @application.post("/api/import/csv", status_code=201, response_model=list[api.CaseSummary],
                      responses=errors(403, 409, 413, 422, 503))
    async def import_csv(file: Annotated[UploadFile, File()], replace: bool = False):
        try:
            data = await file_bytes(file)
            entries = await run_in_threadpool(csv_cases, data, source_filename(file))
            saved = await run_in_threadpool(repository.store, entries, True, replace, projection="latest")
        except IMPORT_ERRORS as exc:
            raise import_error(exc) from exc
        cache.changed()
        return [summary(case, False) for case in saved]

    @application.post("/api/import/excel/preview", response_model=api.ExcelPreview, responses=errors(403, 413, 422))
    async def excel_preview(file: Annotated[UploadFile, File()], sheet: Annotated[str | None, Form()] = None,
                            header_row: Annotated[int, Form(ge=1, le=5000)] = 1):
        try:
            return await run_in_threadpool(preview_excel, await file_bytes(file), source_filename(file), sheet, header_row)
        except IMPORT_ERRORS as exc:
            raise import_error(exc) from exc

    @application.post("/api/import/excel", status_code=201, response_model=list[api.CaseSummary],
                      responses=errors(403, 409, 413, 422, 503))
    async def import_excel(file: Annotated[UploadFile, File()], mapping: Annotated[str, Form(max_length=500000)], replace: bool = False):
        try:
            entries = await run_in_threadpool(excel_cases, await file_bytes(file), source_filename(file), mapping)
            saved = await run_in_threadpool(repository.store, entries, True, replace, projection="latest")
        except IMPORT_ERRORS as exc:
            raise import_error(exc) from exc
        cache.changed()
        return [summary(case, False) for case in saved]

    @application.exception_handler(StagingError)
    async def staging_error(_request, exc):
        return JSONResponse(status_code=exc.status, content={"detail": str(exc), "code": exc.code},
                            headers={"Cache-Control": "no-store"})

    @application.post("/api/import/workbooks/preview", response_model=list[api.WorkbookBlock] | api.StagedPreview,
                      response_model_exclude_unset=True, responses=errors(403, 413, 422, 503))
    async def preview_workbooks(files: Annotated[list[UploadFile], File()], stage: bool = False,
                                previous_upload_id: Annotated[str | None, Form()] = None):
        try:
            if not stage:
                return await run_in_threadpool(preview_direct, await workbook_batch(files))
            if not staging.preview_lock.acquire(blocking=False):
                raise StagingError(503, "preview_busy", "Another workbook batch is being previewed. Try again shortly.")
            try:
                if previous_upload_id:
                    staging.discard(previous_upload_id)
                staging.check_capacity()
                batch = await workbook_batch(files)
                blocks = await run_in_threadpool(scan_workbooks, batch)
                del batch
                if not blocks:
                    raise StagingError(422, "no_workbook_blocks", "No annual financial tables were recognized. Use Excel manual mapping for a custom layout.")
                upload_id = await run_in_threadpool(staging.put, blocks)
                return JSONResponse(jsonable_encoder({"upload_id": upload_id, "expires_in_seconds": staging.limits.ttl,
                                    "blocks": [block.report for block in blocks]}), headers={"Cache-Control": "no-store"})
            finally:
                staging.preview_lock.release()
        except IMPORT_ERRORS as exc:
            raise import_error(exc) from exc

    def save_staged(confirmation, replace):
        with staging.checkout(confirmation.upload_id) as blocks:
            entry = mapped_case(blocks, confirmation.mapping)
            try:
                saved = repository.store([entry], True, replace, projection="latest")
            except (DatabaseError, sqlite.Error) as exc:
                logging.getLogger(__name__).warning("Staged workbook database write failed (%s)", type(exc).__name__)
                raise StagingError(503, "upload_database_unavailable",
                                   "Could not save the workbook to the database. Retry the same review when the database is available.") from exc
        cache.changed()
        return summary(saved[0], False)

    @application.post("/api/import/workbooks/confirm", status_code=201, response_model=api.CaseSummary,
                      openapi_extra=staged_request_body(), responses=errors(400, 403, 404, 409, 410, 413, 415, 422, 503))
    async def confirm_workbooks(request: Request, replace: bool = False):
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
            raise HTTPException(415, "Send the workbook upload ID and reviewed mapping as JSON.")
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAPPING_LIMIT:
                raise HTTPException(413, "Reviewed workbook mapping exceeds 500 KB.")
            body.extend(chunk)
        try:
            confirmation = api.StagedConfirmation.model_validate_json(body)
            if not confirmation.upload_id:
                raise StagingError(422, "upload_id_missing", "A workbook upload ID is required. Preview the selected files first.")
            saved = await run_in_threadpool(save_staged, confirmation, replace)
            return JSONResponse(jsonable_encoder(saved), status_code=201, headers={"Cache-Control": "no-store"})
        except ValidationError as exc:
            for item in exc.errors(include_input=False, include_url=False, include_context=False):
                if item["loc"] == ("upload_id",):
                    if item["type"] == "missing":
                        raise StagingError(422, "upload_id_missing", "A workbook upload ID is required. Preview the selected files first.") from exc
                    raise StagingError(400, "upload_id_invalid", "The workbook upload ID is invalid. Preview the selected files again.") from exc
            raise import_error(exc) from exc
        except IMPORT_ERRORS as exc:
            raise import_error(exc) from exc

    @application.post("/api/import/workbooks", status_code=201, response_model=api.CaseSummary,
                      responses=errors(403, 409, 413, 422, 503))
    async def import_workbooks(files: Annotated[list[UploadFile], File()], mapping: Annotated[str, Form(max_length=500000)],
                               replace: bool = False):
        try:
            entry = await run_in_threadpool(direct_case, await workbook_batch(files), mapping)
            saved = await run_in_threadpool(repository.store, [entry], True, replace, projection="latest")
            cache.changed()
            return summary(saved[0], False)
        except IMPORT_ERRORS as exc:
            raise import_error(exc) from exc

    @application.post("/api/cases/{key}/digits/import", response_model=api.CaseDetail,
                      response_model_exclude_unset=True, responses=errors(403, 404, 413, 422, 503))
    async def import_digits(key: str, file: Annotated[UploadFile, File()], name: Annotated[str, Form()],
                            source: Annotated[str, Form()], eligible: Annotated[bool, Form()] = False,
                            sheet: Annotated[str | None, Form()] = None, column: Annotated[int, Form(ge=1, le=320)] = 1,
                            fiscal_year: Annotated[int | None, Form()] = None, basis: Annotated[str | None, Form()] = None,
                            currency: Annotated[str | None, Form()] = None, unit: Annotated[str | None, Form()] = None,
                            population: Annotated[str | None, Form()] = None, independent_across_years: Annotated[bool, Form()] = False,
                            first_row: Annotated[int, Form(ge=1, le=5000)] = 2):
        try:
            data = await file_bytes(file)
            if sheet:
                values = await run_in_threadpool(excel_digit_values, data, source_filename(file), sheet, column, first_row)
            else:
                values = await run_in_threadpool(csv_digit_values, data)
            sample = DigitSample(name=name, source=source, eligible=eligible, values=values, fiscal_year=fiscal_year,
                                 basis=basis, currency=currency, unit=unit, population=population,
                                 independent_across_years=independent_across_years)
            case = await run_in_threadpool(repository.set_sample, key, sample, include_observations=False)
        except IMPORT_ERRORS as exc:
            raise import_error(exc) from exc
        if case is None:
            raise HTTPException(404, "Save the company case before adding a digit sample")
        cache.changed()
        return await run_in_threadpool(case_detail, case, False, f"{basis}:{currency}" if fiscal_year else None,
                                       analyzer=analyzer(False))

    @application.get("/api/templates/{kind}", response_class=Response,
                     responses={200: attachment_response(CSV_MEDIA, XLSX_MEDIA), **errors(404, 422)})
    def template(kind: str, blank: bool = False):
        if kind == "digits.csv":
            return downloadable("amount\r\n", "finforensics-digit-sample.csv", "text/csv; charset=utf-8")
        example = next(iter(demo.values()))
        rows = [COLUMNS]
        if not blank:
            issuer = example.model_dump(include={"symbol", "company", "universe", "sector"})
            for statement in sorted(example.statements, key=lambda value: value.fiscal_year, reverse=True):
                values = {**issuer, **statement.model_dump(include=set(COLUMNS)), "unit": "crores", **statement.amounts}
                rows.append([values.get(column) for column in COLUMNS])
        if kind == "financials.csv":
            csv_file = io.StringIO()
            csv.writer(csv_file).writerows(rows)
            return downloadable(csv_file.getvalue().encode("utf-8-sig"), "finforensics-financials.csv", "text/csv; charset=utf-8")
        if kind == "financials.xlsx":
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Financials"
            sheet.freeze_panes = "H2"
            for row in rows:
                sheet.append(row)
            stream = io.BytesIO()
            workbook.save(stream)
            return downloadable(stream.getvalue(), "finforensics-financials.xlsx",
                                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        raise HTTPException(404, "Unknown template")

    # Match existing financial routes before FastAPI initializes the included document router.
    application.include_router(document_router(documents, extractions, embedding_runtime, knowledge_factory(documents), briefs,
                                               hosted_enabled=documentary_hosted, hosted_provider=documentary_provider,
                                               integrated_enabled=integrated_hosted, integrated_provider=integrated_provider,
                                               financial_inputs=collect_brief_inputs))
    return application


# The workspace factory can be imported by the hosted gateway without constructing
# a local repository. The local uvicorn entrypoint is unavailable in hosted mode.
app = None if release_mode() == MODE else create_app()
