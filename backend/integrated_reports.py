"""Durable report metadata and routes, rebuilding authorized evidence on every read."""
import asyncio
from hashlib import sha256
import json
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Response
from starlette.concurrency import run_in_threadpool

from .brief_budget import compact_json
from .brief_service import contains_credentials
from .document_contracts import ObjectId, ReviewedInput
from .document_storage import DocumentError
from .document_store import missing, timestamp
from .integrated_contracts import (
    FiscalReconciliation, IntegratedConsent, IntegratedEvidence, IntegratedPreview, IntegratedReportSummary, IntegratedReportVersion,
    IntegratedReview, IntegratedScope, IntegratedStatus, SaveIntegrated, SynthesisResponse,
)
from .integrated_synthesis import VERSION, project, validate
from .report_service import digest
from .store import IntegratedStore


REPORT_VERSION = "integrated-report-1"


class IntegratedReports:
    def __init__(self, repository, synthesis):
        self.store = IntegratedStore(repository)
        self.synthesis = synthesis

    def require(self):
        if not self.store.available():
            raise DocumentError(409, "integrated_migration_required", "Saving and PDF export require the separately authorized SQLite v8 migration.")

    @staticmethod
    def summary(row, state=None):
        return {key: row[key] for key in ("id", "version", "predecessor", "created_at")} | {
            "state": state or ("source_checked_on_open" if row["payload"] is not None else "erased")}

    def history(self, case, before, limit):
        self.require()
        cursor = self.store.get(case, before) if before else None
        if before and cursor is None:
            raise missing()
        return [self.summary(row) for row in self.store.history(case, cursor, limit)]

    def get(self, case, id_):
        self.require()
        row = self.store.get(case, id_)
        if row is None:
            raise missing()
        if row["payload"] is None:
            return dict(report=self.summary(row))
        try:
            raw = row["payload"]
            if sha256(raw.encode()).hexdigest() != row["payload_hash"]:
                raise ValueError("corrupted report")
            data = json.loads(raw)
            if data["contract"] != REPORT_VERSION or data["synthesis_contract"] != VERSION:
                raise ValueError("incompatible report")
            evidence = self.synthesis.current(case, IntegratedScope.model_validate(data["scope"]))
            if evidence.fingerprint != row["fingerprint"]:
                raise ValueError("stale evidence")
            claims = validate(compact_json(dict(claims=data["claims"])), project(evidence))
            if data["mode"] == "source_only" and claims:
                raise ValueError("incompatible source-only payload")
            reviews = [json.loads(item["payload"]) | {"review_id": item["id"], "reviewed_at": item["reviewed_at"]}
                       for item in self.store.reviews(id_)]
            final = {r["claim_index"]: r["decision"] for r in reviews}
            public_claims = [None if final.get(i) in {"insufficient", "rejected"} else c for i, c in enumerate(claims)]
        except (ValueError, KeyError, TypeError, DocumentError, HTTPException):
            return dict(report=self.summary(row, "stale_or_withheld"))
        latest = self.store.get(case, id_)
        if latest is None or latest["payload"] is None:
            return dict(report=self.summary(row, "erased"))
        return dict(report=self.summary(row, "current"), evidence=evidence, mode=data["mode"], claims=public_claims,
                    reviews=reviews, usage=data["usage"], provider=data["provider"], model=data["model"],
                    reasoning_effort=data.get("reasoning_effort"))

    def keys(self, case, scope, fingerprint, request):
        mode = ("injected" if self.synthesis.injected else "hosted") if request else "source_only"
        stream = digest(REPORT_VERSION, case, scope.model_dump(mode="json"), mode)
        return stream, digest(stream, fingerprint, request)

    def reusable(self, case, scope, fingerprint, request):
        if not self.store.available():
            return None
        row = self.store.reusable(case, *self.keys(case, scope, fingerprint, request))
        if row:
            report = self.get(case, row["id"])
            if report["report"]["state"] == "current":
                return report | {"delivery": "reused"}
        return None

    def save(self, case, scope, fingerprint, regenerate, synthesis=None):
        self.require()
        current = self.synthesis.current(case, scope)
        if current.fingerprint != fingerprint:
            raise DocumentError(409, "integrated_source_changed", "Prepare the current source packet before saving.")
        request = synthesis["request_id"] if synthesis else None
        stream, key = self.keys(case, scope, fingerprint, request)
        payload = dict(contract=REPORT_VERSION, synthesis_contract=VERSION, scope=scope.model_dump(mode="json"),
                    mode=synthesis["mode"] if synthesis else "source_only", request_id=request,
                    body_sha256=synthesis["body_sha256"] if synthesis else None,
                    provider="groq" if synthesis else None, model=self.synthesis.settings.model if synthesis else None,
                    claims=[c.model_dump(mode="json") for c in synthesis["claims"]] if synthesis else [],
                    usage=synthesis["usage"].model_dump(mode="json") if synthesis and synthesis["usage"] else None)
        if synthesis:
            payload["reasoning_effort"] = synthesis["reasoning_effort"]
        payload = compact_json(payload)
        if contains_credentials(payload, self.synthesis.settings.api_key):
            raise DocumentError(422, "integrated_restricted_payload", "Restricted material prevents saving this report.")
        id_, delivery = self.store.publish(case, stream, uuid4().hex, timestamp(), fingerprint, key,
                                            payload, sha256(payload.encode()).hexdigest(), regenerate)
        return self.get(case, id_) | {"delivery": delivery}

    def review(self, case, report_id, decision):
        version = self.get(case, report_id)
        evidence = version.get("evidence")
        if not evidence or decision.claim_index >= len(version["claims"]):
            raise DocumentError(409, "integrated_review_unavailable", "This claim is unavailable for review.")
        if version["claims"][decision.claim_index] is None:
            raise DocumentError(409, "integrated_claim_withheld", "This claim is already withheld. Regenerate for a new review.")
        financial = {f.id for f in evidence.financial.facts if f.value is not None}
        documentary = {o.observation_id for d in evidence.documents for o in d.observations}
        refs = decision.supporting_ids + decision.contrary_ids
        if (len(refs) != len(set(refs)) or not set(refs) <= financial | documentary
                or decision.decision == "source_checked" and not decision.supporting_ids
                or not decision.rationale.strip() or not decision.reviewer.strip()):
            raise DocumentError(422, "integrated_invalid_review", "Provide distinct evidence references from this report and an attributable rationale.")
        payload = compact_json(decision.model_dump(exclude={"confirmed"}))
        if contains_credentials(payload, self.synthesis.settings.api_key):
            raise DocumentError(422, "integrated_restricted_review", "Restricted material prevents saving this review.")
        if not self.store.review(case, report_id, timestamp(), payload, decision.claim_index):
            raise DocumentError(409, "integrated_review_unavailable", "The claim changed or the review limit was reached.")
        return self.get(case, report_id)


def integrated_report_router(repository, synthesis, options):
    reports = IntegratedReports(repository, synthesis)
    router = APIRouter(prefix="/integrated")
    publication = asyncio.Lock()

    @router.get("/status", response_model=IntegratedStatus)
    def status():
        return dict(hosted_enabled=synthesis.enabled, storage_available=reports.store.available())

    @router.post("/prepare", response_model=IntegratedEvidence, **options)
    def prepare(case_id: str, selection: IntegratedScope):
        return synthesis.current(case_id, selection)

    @router.post("/reconcile", response_model=FiscalReconciliation, **options)
    def reconcile(case_id: str, selection: IntegratedScope):
        return synthesis.evidence.reconcile(case_id, selection)

    @router.post("/synthesis/preview", response_model=IntegratedPreview, **options)
    def preview(case_id: str, selection: IntegratedScope):
        return synthesis.preview(case_id, selection)

    @router.post("/synthesis", response_model=SynthesisResponse, **options)
    async def generate(case_id: str, consent: IntegratedConsent):
        async with publication:
            result = await synthesis.generate(case_id, consent, reports.reusable)
            if "report" in result:
                return dict(saved=result)
            if result["mode"] != "source_only_fallback" and consent.store_draft and reports.store.available():
                evidence = result["evidence"]
                saved = await run_in_threadpool(reports.save, case_id, evidence.scope, evidence.fingerprint,
                                               consent.regenerate, result)
                return dict(saved=saved)
            return dict(synthesis=result)

    @router.post("/reports", response_model=IntegratedReportVersion, **options)
    def save(case_id: str, selection: SaveIntegrated):
        return reports.save(case_id, selection.scope, selection.fingerprint, selection.regenerate)

    @router.get("/reports", response_model=list[IntegratedReportSummary])
    def history(case_id: str, before: ObjectId | None = None, limit: Annotated[int, Query(ge=1, le=50)] = 20):
        return reports.history(case_id, before, limit)

    @router.get("/reports/{report_id}", response_model=IntegratedReportVersion)
    def open_report(case_id: str, report_id: ObjectId):
        return reports.get(case_id, report_id)

    @router.post("/reports/{report_id}/reviews", response_model=IntegratedReportVersion, **options)
    def review(case_id: str, report_id: ObjectId, decision: IntegratedReview):
        return reports.review(case_id, report_id, decision)

    @router.post("/reports/{report_id}/erase", response_model=IntegratedReportVersion, **options)
    def erase(case_id: str, report_id: ObjectId, confirmation: ReviewedInput):
        reports.require()
        if not reports.store.erase(case_id, report_id):
            raise missing()
        return reports.get(case_id, report_id)

    @router.post("/reports/{report_id}/pdf", response_class=Response,
                 responses={200: {"content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}}}})
    def pdf(case_id: str, report_id: ObjectId, confirmation: ReviewedInput):
        from .integrated_pdf import render

        report = reports.get(case_id, report_id)
        if "evidence" not in report:
            raise DocumentError(409, "integrated_export_withheld", "The saved evidence is unavailable for export.")
        blob = render(report)
        if reports.get(case_id, report_id) != report:
            raise DocumentError(409, "integrated_export_changed", "The report or its evidence changed during export.")
        return Response(blob, media_type="application/pdf", headers={
            "Content-Disposition": f'attachment; filename="finforensics-{report_id}.pdf"', "Cache-Control": "no-store",
        })

    return router
