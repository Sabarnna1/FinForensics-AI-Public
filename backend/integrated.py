"""Rebuild integrated evidence from canonical financial and verified documentary inputs."""
from datetime import datetime, timezone
from time import monotonic

from .brief_candidates import assemble_report, build_registry
from .brief_evidence import provider_input
from .document_investigation import TIME_LIMIT
from .document_storage import DocumentError
from .investigation_contracts import InvestigationRequest
from .lexical_contracts import LexicalSelection
from .providers import BriefError
from .report_service import contract_fingerprint, digest, report_source


def fiscal_compatibility(period, reviewed):
    if reviewed.reporting_basis and reviewed.reporting_basis not in (period.basis, "Both"):
        return "basis_mismatch", "The reviewed filing basis differs from the selected financial series. Choose the matching basis or another filing."
    if reviewed.currency and reviewed.currency != period.currency:
        return "currency_mismatch", "The reviewed filing currency differs from the selected financial series. Choose compatible sources."
    if (reviewed.fiscal_end and (reviewed.fiscal_end.year != period.fiscal_year or
            period.end_month and reviewed.fiscal_end.month != period.end_month) or
            any(left and right and left != right for left, right in ((period.fiscal_start, reviewed.fiscal_start),
                                                                     (period.fiscal_end, reviewed.fiscal_end)))):
        return "period_mismatch", "The fiscal periods conflict. Check the exact intervals, source revisions and annual versus interim status."
    if not all((reviewed.fiscal_start, reviewed.fiscal_end, reviewed.reporting_basis, reviewed.currency)):
        return "filing_scope_incomplete", "Review the filing's exact dates, reporting basis and currency in Documents. Publication dates are optional for filing inspection."
    if not period.fiscal_start or not period.fiscal_end:
        return "financial_dates_missing", "The saved financial period needs exact dates. Review the original workbook and the matching filing, including annual status, comparatives and source vintage, before editing financial metadata."
    return "compatible", "The linked issuer, exact fiscal interval, reporting basis and currency agree. Documentary coverage is checked during preparation."


class IntegratedInvestigation:
    def __init__(self, investigation, financial_inputs):
        self.investigation = investigation
        self.financial_inputs = financial_inputs

    def _financial(self, case_id, selection):
        try:
            return self.financial_inputs(case_id, selection)
        except BriefError as error:
            raise DocumentError(error.status, error.code, str(error)) from None

    @staticmethod
    def _filing_query(selection):
        filing = selection.filing
        if selection.synthetic:
            raise DocumentError(422, "integrated_synthetic_filing", "Use financial-only mode for built-in synthetic cases.")
        if filing.as_of and filing.as_of > datetime.now(timezone.utc).date():
            raise DocumentError(422, "integrated_future_cutoff", "Choose a cutoff on or before today.")
        return LexicalSelection(mode="as_of" if filing.as_of else "filing_inspection", version=filing.version, as_of=filing.as_of)

    def _reviewed_filing(self, case_id, filing, version):
        store = self.investigation.lexical.store
        if not filing.as_of and store.history(case_id, filing.series_id)["versions"][0]["version"] != version:
            raise DocumentError(409, "integrated_filing_superseded", "Choose the most recently registered filing in this series.")
        return store.detail(case_id, filing.series_id, version)

    @staticmethod
    def _period(case, selection):
        return next(row for row in case.statements if row.series == selection.series and row.fiscal_year == selection.end)

    def reconcile(self, case_id, selection):
        filing = selection.filing
        if not filing:
            raise DocumentError(422, "reconciliation_filing_required", "Select a reviewed filing to compare with the financial period.")
        query = self._filing_query(selection)
        case, result = self._financial(case_id, selection)
        lexical = self.investigation.lexical
        _, _, version, generation, _ = lexical._resolve(case_id, filing.series_id, query)
        if filing.as_of:
            raise DocumentError(409, "integrated_financial_asof_unverified",
                                "The financial ledger has no verified public-availability clock. Use filing inspection for current financial figures.")
        lexical.chunks.structure._verify((case_id, filing.series_id, version, generation, None))
        detail = self._reviewed_filing(case_id, filing, version)
        source = report_source(case, result, selection.synthetic)
        period = self._period(case, selection)
        state, message = fiscal_compatibility(period, detail.filing.scope)
        if lexical._resolve(case_id, filing.series_id, query)[2:4] != (version, generation):
            raise DocumentError(409, "integrated_source_changed", "The reviewed source changed during reconciliation.")
        if self._reviewed_filing(case_id, filing, version).filing.scope.review != detail.filing.scope.review:
            raise DocumentError(409, "integrated_source_changed", "The filing metadata review changed during reconciliation.")
        return dict(state=state, message=message, issuer=detail.issuer, filing_version=version,
                    original_sha256=detail.filing.sha256, filing_scope=detail.filing.scope, financial_series=period.series,
                    financial_source_fingerprint=source.financial_fingerprint, fiscal_year=period.fiscal_year,
                    fiscal_start=period.fiscal_start, fiscal_end=period.fiscal_end, end_month=period.end_month,
                    restated=period.restated, financial_source=period.source)

    def evidence(self, case_id, selection):
        case, result = self._financial(case_id, selection)
        source = report_source(case, result, selection.synthetic)
        financial = source.evidence
        _, registry = build_registry(financial, provider_input(financial))
        findings, _ = assemble_report(registry, ())
        documents = []
        limits = ["Financial results are deterministic screening evidence with their existing model limitations.",
                  "Relationships are unresolved until reviewed. Topic overlap does not establish support or contradiction.",
                  "Regulatory interpretation is withheld. Missing coverage does not establish absence of risk."]
        state = "financial_only"
        filing = selection.filing
        if filing:
            lexical = self.investigation.lexical
            query = self._filing_query(selection)
            deadline = monotonic() + TIME_LIMIT
            snapshot = lexical._snapshot(case_id, filing.series_id, query, deadline)
            source_binding = snapshot[0]["source"]
            version = source_binding["version"]
            reviewed = self._reviewed_filing(case_id, filing, version).filing.scope
            compatibility, message = fiscal_compatibility(self._period(case, selection), reviewed)
            if compatibility != "compatible":
                raise DocumentError(409, "integrated_scope_unverified", message + " Financial-only analysis remains available.")
            for objective in ("audit_report_readback", "disclosed_business_risks", "management_highlights"):
                request = InvestigationRequest(mode="historical" if filing.as_of else "filing_inspection",
                    version=filing.version, cutoff=filing.as_of, objective=objective,
                    reporting_basis=financial.basis if objective == "audit_report_readback" else "Issuer")
                packet = self.investigation._packet(case_id, filing.series_id, request, deadline, snapshot=snapshot)
                _, preview = self.investigation._preview(packet)
                documents.append(self.investigation._render(packet, None, "offline_source_only", [], {}, preview))
            if lexical._resolve(case_id, filing.series_id, query)[2:4] != (version, source_binding["generation_id"]):
                raise DocumentError(409, "integrated_source_changed", "The reviewed source changed during preparation.")
            if not filing.as_of and lexical.store.history(case_id, filing.series_id)["versions"][0]["version"] != version:
                raise DocumentError(409, "integrated_filing_superseded", "The selected filing was superseded during preparation.")
            # The financial ledger has no independently established availability dates.
            if filing.as_of:
                limits.append("The filing is resolved at the cutoff. Financial inputs are current ledger snapshots with no verified availability clock.")
                raise DocumentError(409, "integrated_financial_asof_unverified", limits[-1])
            state = "integrated" if any(d["observations"] for d in documents) else "insufficient_documentary_evidence"
            limits.append("Documentary excerpts are for filing inspection. An issuer disclosure is contextual and has no implied audit basis.")
            withheld = snapshot[0]["coverage"]["withheld_table_page_count"]
            if withheld:
                limits.append(f"{withheld} table or grid pages were withheld from documentary evidence.")
        else:
            limits.append("No documentary source was supplied. This report contains financial evidence only.")
        scope = selection.model_dump(mode="json")
        binding = digest("integrated-evidence-1", contract_fingerprint("deterministic"), case_id, scope,
                         source.financial_fingerprint, source.evidence_fingerprint,
                         [[d["packet_id"], d["source"], [o["observation_id"] for o in d["observations"]]] for d in documents])
        return dict(case_id=case_id, scope=scope, fingerprint=binding, financial_fingerprint=source.financial_fingerprint,
                    financial_evidence_fingerprint=source.evidence_fingerprint, financial=financial,
                    findings=findings, documents=documents, state=state, limitations=limits,
                    relationship_status="not_evaluated" if state == "integrated" else "evidence_unavailable")
