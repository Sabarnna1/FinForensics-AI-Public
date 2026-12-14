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


class IntegratedInvestigation:
    def __init__(self, investigation, financial_inputs):
        self.investigation = investigation
        self.financial_inputs = financial_inputs

    def evidence(self, case_id, selection):
        try:
            case, result = self.financial_inputs(case_id, selection)
        except BriefError as error:
            raise DocumentError(error.status, error.code, str(error)) from None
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
            if selection.synthetic:
                raise DocumentError(422, "integrated_synthetic_filing", "Use financial-only mode for built-in synthetic cases.")
            if filing.as_of and filing.as_of > datetime.now(timezone.utc).date():
                raise DocumentError(422, "integrated_future_cutoff", "Choose a cutoff on or before today.")
            lexical = self.investigation.lexical
            query = LexicalSelection(mode="as_of" if filing.as_of else "filing_inspection", version=filing.version, as_of=filing.as_of)
            deadline = monotonic() + TIME_LIMIT
            snapshot = lexical._snapshot(case_id, filing.series_id, query, deadline)
            source_binding = snapshot[0]["source"]
            version = source_binding["version"]
            if not filing.as_of:
                versions = lexical.store.history(case_id, filing.series_id)["versions"]
                if versions[0]["version"] != version:
                    raise DocumentError(409, "integrated_filing_superseded", "Choose the most recently registered filing in this series.")
            reviewed = lexical.store.detail(case_id, filing.series_id, version).filing.scope
            period = next(row for row in case.statements if row.series == selection.series and row.fiscal_year == selection.end)
            if (not period.fiscal_start or not period.fiscal_end or
                    (reviewed.fiscal_start, reviewed.fiscal_end) != (period.fiscal_start, period.fiscal_end) or
                    reviewed.currency != financial.currency or reviewed.reporting_basis not in (financial.basis, "Both")):
                raise DocumentError(409, "integrated_scope_unverified",
                                    "The filing and selected ending financial interval, reporting basis or currency could not be matched exactly. Use financial-only mode.")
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
