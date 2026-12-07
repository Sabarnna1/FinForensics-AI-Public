"""Immutable, scoped financial brief history and durable reuse."""

import asyncio
from contextlib import suppress
from dataclasses import dataclass
from hashlib import sha256
import json
from uuid import uuid4

from pydantic import ValidationError

from . import analysis, brief_service
from .brief_budget import BriefPlan, plan_brief
from .brief_candidates import CandidateRegistry, build_registry
from .brief_contracts import (
    BriefEvidence, BriefReportHistory, BriefReportReuse, BriefReportSummary, BriefResponse, BriefScope,
    DeterministicBrief, ReportMode, SavedBrief,
)
from .brief_evidence import prepare_evidence, provider_input
from .caching import calculation_content, financial_version, identity, inference_version
from .providers import BriefError, completion_payload, response_format
from .store import ReportStore
from .store_schema import sqlite


CANDIDATE_CONTRACT_VERSION = "candidate-selection-1"
VALIDATION_CONTRACT_VERSION = "financial-claims-1"
REPORT_PAYLOAD_VERSION = 1


def digest(*parts):
    content = json.dumps(parts, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return sha256(content.encode("utf-8")).hexdigest()


def scope_values(key, selection):
    return key, selection.synthetic, selection.series, selection.start, selection.end


def contract_fingerprint(mode):
    prompt = None if mode == "deterministic" else (brief_service.PROMPT_VERSION, brief_service.SYSTEM_PROMPT)
    return identity(financial_version(), inference_version(), prompt, CANDIDATE_CONTRACT_VERSION,
                    VALIDATION_CONTRACT_VERSION, REPORT_PAYLOAD_VERSION).hex()


@dataclass(frozen=True)
class ReportSource:
    evidence: BriefEvidence
    financial_fingerprint: str
    evidence_fingerprint: str


def report_source(case, result, synthetic):
    evidence = prepare_evidence(case, result, synthetic)
    series = result["series"]
    years = set(evidence.years)
    previous_years = {period["prior_year"] for period in result["periods"]} - years - {None}
    rows = sorted((row for row in case.statements if row.series == series), key=lambda row: row.fiscal_year)
    inputs = [calculation_content(row, include_observations=row.fiscal_year not in previous_years)
              for row in rows if row.fiscal_year in years | previous_years]
    samples = sorted((sample for sample in case.samples if sample.fiscal_year in years
                      and (sample.basis, sample.currency) == (evidence.basis, evidence.currency)),
                     key=lambda sample: sample.fiscal_year)
    case_metadata = case.model_dump(mode="json", exclude={"statements", "sample", "samples"})
    financial = digest(case_metadata, inputs, [sample.model_dump(mode="json") for sample in samples])
    return ReportSource(evidence, financial, digest(evidence.model_dump(mode="json")))


@dataclass(frozen=True)
class PreparedReport:
    scope: tuple[str, bool, str, int, int]
    mode: ReportMode
    stream: str
    reuse_key: str
    metadata: dict
    plan: BriefPlan | None = None
    registry: CandidateRegistry | None = None


def report_summary(row, source):
    scope = {key: row[key] for key in ("id", "case_id", "synthetic", "series", "version", "previous_report_id",
                                      "created_at", "deleted_at", "review_status")}
    scope.update(start=row["start_year"], end=row["end_year"], report_mode=row["mode"])
    try:
        raw = row["metadata"]
        if not isinstance(raw, str) or brief_service.contains_credentials(raw):
            raise ValueError("Invalid saved report metadata")
        data = json.loads(raw)
        financial, evidence, contract = (data[key] for key in ("financial_fingerprint", "evidence_fingerprint", "contract_fingerprint"))
        compatible = (data["payload_version"] == REPORT_PAYLOAD_VERSION
                      and data["validation_contract_version"] == VALIDATION_CONTRACT_VERSION)
        withheld = row["validation_status"] != "validated" or not compatible
        fresh = (source is not None and financial == source.financial_fingerprint
                 and evidence == source.evidence_fingerprint and contract == contract_fingerprint(row["mode"]))
        summary = BriefReportSummary(
            **scope,
            **{key: data[key] for key in ("basis", "currency", "years", "provider", "model", "response_mode",
                                           "financial_method_version", "benford_method_version", "prompt_version",
                                           "candidate_contract_version", "validation_contract_version")},
            freshness="withheld" if withheld else "fresh" if fresh else "stale",
            validation_status="withheld" if withheld else "validated",
            usage=data.get("usage"), duration_ms=data.get("duration_ms"),
        )
        if (f"{summary.basis}:{summary.currency}" != summary.series or not summary.years
                or summary.years != sorted(set(summary.years)) or summary.years[0] < summary.start
                or summary.years[-1] != summary.end):
            raise ValueError("Invalid saved report scope")
        return summary
    except (KeyError, TypeError, ValueError):
        # Keep the row addressable for history and deletion even when its metadata is damaged.
        try:
            basis, _, currency = row["series"].partition(":")
            return BriefReportSummary(
                **scope, basis=basis, currency=currency, years=[], provider=None, model=None, response_mode=None,
                financial_method_version=None, benford_method_version=None, prompt_version=None,
                candidate_contract_version=None, validation_contract_version=None,
                freshness="withheld", validation_status="withheld",
            )
        except (AttributeError, TypeError, ValueError):
            raise BriefError(503, "report_metadata_unavailable", "The saved report metadata could not be verified.") from None


def read_payload(row, summary):
    raw = row["payload"]
    if summary.validation_status == "withheld" or not isinstance(raw, str):
        return None
    if sha256(raw.encode("utf-8")).hexdigest() != row["payload_hash"] or brief_service.contains_credentials(raw):
        return None
    report_type = DeterministicBrief if summary.report_mode == "deterministic" else BriefResponse
    try:
        payload = report_type.model_validate_json(raw)
    except ValidationError:
        return None
    metadata = json.loads(row["metadata"])
    evidence = payload.evidence
    if (evidence.synthetic != summary.synthetic or evidence.years != summary.years
            or (evidence.basis, evidence.currency) != (summary.basis, summary.currency)
            or digest(evidence.model_dump(mode="json")) != metadata["evidence_fingerprint"]):
        return None
    if isinstance(payload, BriefResponse):
        expected_provider = "groq" if summary.report_mode == "hosted" else "mock"
        if (not 1 <= payload.coverage.selected_candidates <= payload.coverage.available_candidates
                or payload.provider != expected_provider or payload.quota is not None
                or (summary.report_mode == "hosted" and metadata.get("hosted_consent") is not True)
                or (payload.provider, payload.model, payload.response_mode, payload.prompt_version, payload.usage, payload.duration_ms)
                != (summary.provider, summary.model, summary.response_mode, summary.prompt_version, summary.usage, summary.duration_ms)):
            return None
    elif payload.coverage.selected_candidates != 0:
        return None
    if payload.report is not None or payload.delivery is not None:
        return None
    facts = {fact.id for fact in evidence.facts}
    if len(facts) != len(evidence.facts):
        return None
    for _, value in payload.brief:
        for finding in value if isinstance(value, list) else [value]:
            if (not finding.text.strip() or len(set(finding.evidence_ids)) != len(finding.evidence_ids)
                    or not facts.issuperset(finding.evidence_ids)):
                return None
    return payload


def checked_report(row, source):
    summary = report_summary(row, source)
    payload = read_payload(row, summary)
    if payload is None:
        summary = summary.model_copy(update={"freshness": "withheld", "validation_status": "withheld"})
    return SavedBrief(report=summary, payload=payload)


class ReportService:
    def __init__(self, repository, briefs):
        self.store = ReportStore(repository)
        self.briefs = briefs

    async def available(self):
        return await asyncio.to_thread(lambda: self.store.available)

    async def require_storage(self):
        if not await self.available():
            raise BriefError(409, "report_migration_required", "Saved report history requires the approved SQLite v2 migration.")

    def prepare(self, scope, source, deterministic):
        settings = self.briefs.settings
        status = settings.status()
        plan = None
        if deterministic:
            user, registry = build_registry(source.evidence, provider_input(source.evidence))
            mode, provider, model, response_mode = "deterministic", None, None, None
            generation = {}
        else:
            if status.provider not in {"groq", "mock"} or status.model is None or status.hosted and status.response_mode is None:
                raise BriefError(503, "llm_unavailable", status.message)
            plan = plan_brief(brief_service.SYSTEM_PROMPT, source.evidence, settings)
            user, registry = plan.user, plan.registry
            mode = "hosted" if status.hosted else "mock"
            provider, model, response_mode = status.provider, status.model, status.response_mode
            generation = {"input_limit": settings.input_tokens, "configured_output": settings.output_tokens,
                          "request_target": settings.request_target, "completion_limit": settings.completion_limit}
            if status.hosted:
                format_ = response_format(response_mode)
                request = completion_payload(settings, brief_service.SYSTEM_PROMPT, user, format_)
                generation.update(request_fingerprint=digest(request), reasoning_effort=request.get("reasoning_effort"))
        candidate_fingerprint = digest(
            user, [(item.id, item.section, item.intent, item.finding.model_dump(mode="json")) for item in registry.candidates],
            registry.executive_summary.model_dump(mode="json") if registry.executive_summary else None,
            [item.model_dump(mode="json") for item in registry.data_limitations],
        )
        contract = contract_fingerprint(mode)
        stream = digest(scope, mode)
        reuse_key = digest(stream, source.financial_fingerprint, source.evidence_fingerprint, candidate_fingerprint,
                           contract, provider, model, response_mode, generation)
        metadata = {
            "basis": source.evidence.basis, "currency": source.evidence.currency, "years": source.evidence.years,
            "provider": provider, "model": model, "response_mode": response_mode, "generation_settings": generation,
            "financial_fingerprint": source.financial_fingerprint, "evidence_fingerprint": source.evidence_fingerprint,
            "candidate_fingerprint": candidate_fingerprint, "contract_fingerprint": contract,
            "financial_method_version": analysis.FINANCIAL_METHOD_VERSION, "benford_method_version": analysis.BENFORD_METHOD_VERSION,
            "prompt_version": brief_service.PROMPT_VERSION if not deterministic else None,
            "candidate_contract_version": CANDIDATE_CONTRACT_VERSION, "validation_contract_version": VALIDATION_CONTRACT_VERSION,
            "payload_version": REPORT_PAYLOAD_VERSION,
        }
        return PreparedReport(scope, mode, stream, reuse_key, metadata, plan, registry)

    async def _cached(self, prepared, source):
        row = await asyncio.to_thread(self.store.reusable, prepared.scope, prepared.mode, prepared.stream, prepared.reuse_key)
        if row is None:
            return None
        summary = report_summary(row, source)
        if summary.freshness != "fresh":
            return None
        metadata = json.loads(row["metadata"])
        if any(metadata.get(key) != value for key, value in prepared.metadata.items()):
            return None
        payload = read_payload(row, summary)
        return payload.model_copy(update={"report": summary, "delivery": "reopened"}) if payload else None

    async def reuse(self, key, selection, load_source, *, deterministic=False):
        await self.require_storage()
        source = await load_source()
        scope = scope_values(key, selection)
        prepared = await brief_service.prepare_registry(self.prepare, scope, source, deterministic)
        payload = await self._cached(prepared, source)
        return BriefReportReuse(report=payload.report if payload else None)

    async def generate(self, key, selection, load_source, *, deterministic=False, force=False):
        async def evidence_only():
            return (await load_source()).evidence

        if not await self.available():
            if force:
                await self.require_storage()
            if deterministic:
                return await self.briefs.deterministic(evidence_only)
            return await self.briefs.generate(selection.consent, evidence_only)

        source = await load_source()
        scope = scope_values(key, selection)
        prepared = await brief_service.prepare_registry(self.prepare, scope, source, deterministic)
        if not force:
            cached = await self._cached(prepared, source)
            if cached is not None:
                return cached

        if not deterministic:
            status = self.briefs.status()
            if not status.configured:
                raise BriefError(503, "llm_unavailable", status.message)
            if status.hosted and not selection.consent:
                raise BriefError(403, "hosted_consent_required", "Explicit consent is required before sending evidence to Groq.")
        lease = "hosted" if prepared.mode == "hosted" else prepared.stream
        token = uuid4().hex
        claim = asyncio.create_task(asyncio.to_thread(self.store.claim, lease, token))
        saved = False
        try:
            if not await asyncio.shield(claim):
                raise BriefError(409, "generation_in_progress", "An AI brief or report is already being generated.")
            if not force:
                cached = await self._cached(prepared, source)
                if cached is not None:
                    return cached

            async def frozen_evidence():
                return source.evidence

            if deterministic:
                result = await self.briefs.deterministic(frozen_evidence, registry=prepared.registry)
            else:
                result = await self.briefs.generate(selection.consent, frozen_evidence, plan=prepared.plan)
            payload = result.model_dump_json(exclude={"report", "delivery", "quota"})
            if brief_service.contains_credentials(payload, self.briefs.settings.api_key):
                raise BriefError(422, "credential_in_report", "Remove credential material from the case evidence before saving a report.")
            usage = result.usage if isinstance(result, BriefResponse) else None
            metadata = {**prepared.metadata, "hosted_consent": prepared.mode == "hosted" and selection.consent,
                        "usage": usage.model_dump(mode="json") if usage else None,
                        "duration_ms": result.duration_ms if isinstance(result, BriefResponse) else None}
            # Finish fallible source reads before committing. A failed response must not obscure a saved version.
            current = await self._current(load_source)
            try:
                row = await asyncio.to_thread(self.store.save, scope, prepared.mode, prepared.stream, prepared.reuse_key,
                                              metadata, payload, sha256(payload.encode("utf-8")).hexdigest(),
                                              lease=lease, token=token)
            except sqlite.Error:
                raise BriefError(503, "report_save_failed", "The report could not be saved. Previous versions are unchanged.") from None
            if row is None:
                raise BriefError(409, "report_generation_expired", "This generation expired before its report could be saved.")
            saved = True
            return result.model_copy(update={"report": report_summary(row, current), "delivery": "generated"})
        finally:
            if not saved:
                # A database outage can also prevent cleanup. The lease expires without a worker.
                with suppress(sqlite.Error):
                    # The SQLite claim keeps running if this request is cancelled while awaiting it.
                    if await asyncio.shield(claim):
                        await asyncio.to_thread(self.store.release, lease, token)

    @staticmethod
    async def _current(load_source):
        try:
            return await load_source()
        except BriefError as exc:
            if exc.code != "invalid_brief_scope":
                raise
            return None

    async def history(self, key, selection, load_source, before_id, limit):
        await self.require_storage()
        rows = await asyncio.to_thread(self.store.page, scope_values(key, selection), before_id, limit + 1)
        current = await self._current(load_source) if rows else None
        summaries = await asyncio.to_thread(lambda: [checked_report(row, current).report for row in rows[:limit]])
        return BriefReportHistory(reports=summaries,
                                  next_before_id=rows[limit - 1]["id"] if len(rows) > limit else None)

    async def get(self, key, synthetic, id_, load_source):
        await self.require_storage()
        row = await asyncio.to_thread(self.store.get, key, synthetic, id_)
        if row is None:
            raise BriefError(404, "report_not_found", "The report was not found for this case.")
        scope = BriefScope(synthetic=synthetic, series=row["series"], start=row["start_year"], end=row["end_year"])
        current = await self._current(lambda: load_source(scope)) if row["validation_status"] == "validated" else None
        return await asyncio.to_thread(checked_report, row, current)

    async def delete(self, key, synthetic, id_):
        await self.require_storage()
        row = await asyncio.to_thread(self.store.delete, key, synthetic, id_)
        if row is None:
            raise BriefError(404, "report_not_found", "The report was not found for this case.")
        return report_summary(row, None)
