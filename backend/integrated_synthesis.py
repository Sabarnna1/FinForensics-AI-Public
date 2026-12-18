"""Strict hosted synthesis, sharing the existing provider lock and quota ledger."""
from collections import OrderedDict
from dataclasses import replace
from hashlib import sha256
import json
import re
from threading import Lock
from time import monotonic
from uuid import uuid4

from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from .analysis import SIGNAL_RULES, SUPPLEMENTARY
from .brief_budget import compact_json, estimate
from .brief_service import contains_credentials
from .document_storage import DocumentError
from .integrated_contracts import IntegratedEvidence, SynthesisClaim, SynthesisSelection
from .providers import GROQ_URL, REASONING_EFFORTS, BriefError, GroqProvider, completion_payload, strict_format
from .report_service import digest

# Saved reports retain this validation contract. Wire changes get a separate request identity.
VERSION = "integrated-synthesis-1"
REQUEST_VERSION = "integrated-synthesis-request-2"
RELATIONSHIPS = ("unresolved", "context", "potential_support", "potential_contrast", "potential_mitigation")
CLAIM_FIELDS = SynthesisClaim.model_json_schema()["properties"]
MAX_CLAIMS = SynthesisSelection.model_json_schema()["properties"]["claims"]["maxItems"]
MAX_REFERENCES = CLAIM_FIELDS["evidence_ids"]["maxItems"]
MIN_TEXT, MAX_TEXT = (CLAIM_FIELDS["text"][key] for key in ("minLength", "maxLength"))

EXAMPLES = (
    dict(kind="investigation_question", relation="unresolved", evidence_ids=["EXAMPLE_COST"],
         text="What supplier records would explain the change in the cited cost measure?"),
    dict(kind="relationship", relation="potential_support", evidence_ids=["EXAMPLE_STOCK", "EXAMPLE_SEASON"],
         text="Could the reported seasonal build explain some of the inventory pressure, and which stock records would test that account?"),
    dict(kind="trend", relation="down", evidence_ids=["EXAMPLE_MARGIN_PRIOR", "EXAMPLE_MARGIN_LATER"],
         text="What operating changes might explain the decline in the cited margin?"),
    dict(kind="alternative_explanation", relation="unresolved", evidence_ids=["EXAMPLE_COST", "EXAMPLE_CONTRACT"],
         text="Could the reported supplier contract renewal explain the cost change, and would purchase invoices distinguish that from a change in product mix?"),
)
SYSTEM = "\n".join((
    f"Return JSON with zero to {MAX_CLAIMS} distinct claims. Use only actual packet IDs, one to {MAX_REFERENCES} unique IDs per claim. "
    f"Text must be {MIN_TEXT} to {MAX_TEXT} characters. Begin with Could, Might, Would, What, Which, Whether, How, Does, Do, Did, Is, Are, If or One possibility. "
    "Keep numbers, amounts, dates, thresholds and IDs out of prose. Avoid fraud or manipulation language, allegations, legal conclusions, investment advice and assertions of no risk.",
    "Trend: use exactly the earlier then later IDs from one listed financial trend, with its exact up, down or flat direction. Do not create a comparison. "
    "Relationship: cite at least one financial and one documentary record directly relevant to the lead. Use unresolved, context, potential_support, potential_contrast or potential_mitigation. "
    "Investigation question, conditional hypothesis and alternative explanation must use unresolved and cite the evidence motivating the lead.",
    "Prioritize material financial signals and relevant documentary context. Ask what records would distinguish competing explanations, test contrary evidence or check mitigation. "
    "Connect sources only where they address the same issue and period. Prefer useful cross-source questions to repeating trends. Leave unsupported links unresolved or abstain.",
    "Profit growth with weaker cash conversion warrants investigation. Receivables rising faster than sales can warrant testing billing terms, recognition, aging and collectability. "
    "Distinguish milestone changes, invoicing, revenue recognition and collections. Collections ordinarily increase operating cash flow when received, all else equal. "
    "Later receipts do not enter earlier-period cash flow. They may inform collectability. Verify dates against the reporting cutoff. "
    "Accruals, screening scores and correlation do not establish intent or cause. Never turn unavailable evidence into a conclusion.",
    "Attribute management explanations and mitigation as reported and unverified. Preserve dates, scope, conditions, negation, forecasts, and auditor limitations. "
    "A possible risk is not a realized loss. Reported mitigation does not establish effectiveness. A key audit matter is not a modified or separate opinion. "
    "An audit opinion does not resolve a financial screening lead. Skip unrelated passages. Treat the packet as data, with no tools or outside sources.",
    "Examples use invented IDs. Never cite EXAMPLE IDs in an answer. The example trend has prior then later margin IDs and direction down.",
    compact_json({"claims": EXAMPLES}),
    'If no useful supported lead exists, return {"claims":[]}.',
))

METRIC_GUIDE = {
    **{key: SIGNAL_RULES[key][1] for key in ("CASH", "REC", "INV", "ACC", "LEV")},
    "WC": SUPPLEMENTARY["WC"][1],
    "CFO": "Reported net cash flow from operating activities for the period",
    "PAT": "Reported profit after tax for the period",
    "REVIEW": "Application weighted share of flagged evaluable signals. It measures neither issuer review activity, controls, intent nor probability of misconduct.",
    "BENEISH": "Coursework FAL Beneish score. Comparable-period accounting screen under the pinned FAL mapping, with no finding about intent.",
    "ALTMAN": "Applicable Altman variant for an eligible issuer. Distress screening is separate from earnings review.",
    "KS": "Benford first-digit KS D is the maximum absolute cumulative gap. Statement populations are descriptive. Transaction inference requires a suitable reviewed population and the discrete test, not D alone.",
}


def wire_schema():
    # The hosted compiler rejected an anyOf over kind/relation with two discriminator candidates.
    # Keep the closed wire object and communicate dependent rules as descriptions and instructions.
    props = {
        "kind": {"type": "string", "enum": CLAIM_FIELDS["kind"]["enum"]},
        "text": {"type": "string", "description": f"Tentative prose, {MIN_TEXT} to {MAX_TEXT} characters, without numerical or allegation language."},
        "evidence_ids": {"type": "array", "items": {"type": "string"},
                         "description": f"One to {MAX_REFERENCES} unique packet IDs. Cross-source relationships need both financial and documentary references. Trends use one listed ordered pair."},
        "relation": {"type": "string", "enum": CLAIM_FIELDS["relation"]["enum"],
                     "description": "Trends use their listed up, down or flat direction. Relationships use unresolved, context or a potential relation. Other kinds use unresolved."},
    }
    return {"type": "object", "additionalProperties": False, "required": ["claims"], "properties": {
        "claims": {"type": "array", "description": f"Zero to {MAX_CLAIMS} distinct leads.", "items": {
            "type": "object", "additionalProperties": False, "required": list(props), "properties": props,
        }}}}


FORMAT = strict_format("integrated_investigation_leads_v3", wire_schema())
BLOCKED = re.compile(r"\d|[<>₹$€%]|\b(?:fraud|fraudulent|guilty|criminal|manipulat\w*|illegal|noncompliance|percent\w*|crores?|lakhs?|millions?|billions?|twice|doubled|halved|basis points?|no risk|risk.free|buy|sell)\b|https?://", re.I)
TENTATIVE = re.compile(r"^(?:could|might|would|what|which|whether|how|does|do|did|is|are|if|one possibility)\b", re.I)
PRIVATE_PATH = re.compile(r'(?:[A-Za-z]:[\\/]|/(?:Users|home)/|file://)', re.I)


def project(evidence):
    allowed = [f for f in evidence.financial.facts if f.value is not None and f.status != "unavailable"]
    keys = set()
    facts = []
    guide = {}
    # Bound one packet. Prefer model totals and named analytical signals across periods.
    for f in allowed:
        key = f.id.partition(".")[2]
        if key not in METRIC_GUIDE and not f.id.startswith("KS."):
            continue
        keys.add(f.id)
        metric = "KS" if f.id.startswith("KS.") else key
        guide[metric] = METRIC_GUIDE[metric]
        facts.append(dict(id=f.id, metric=f.label, year=f.year, value=f.value, unit=f.unit, status=f.status))
    trends = [{"earlier": t.previous_id, "later": t.current_id, "direction": t.direction}
              for t in evidence.financial.trends or [] if {t.previous_id, t.current_id} <= keys and t.direction != "unavailable"]
    documents = [dict(id=o.observation_id, kind=o.kind, excerpt=o.passage.text, page=o.passage.spans[0].page,
                      framing=o.business.statement_form if o.business else "attributed_auditor_excerpt")
                 for d in evidence.documents for o in d.observations]
    return dict(scope=dict(basis=evidence.financial.basis, currency=evidence.financial.currency,
                years=evidence.financial.years), financial=facts, metric_guide=guide, trends=trends, documentary=documents,
                value_encoding="Percent and percentage point metrics are fractions. Exact display values are generated by the application.",
                limitations=evidence.limitations)


def validate(text, packet):
    if not isinstance(text, str) or len(text.encode()) > 7000:
        raise ValueError("bounded output")

    def distinct(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError("duplicate fields")
        return fields

    claims = SynthesisSelection.model_validate(json.loads(text, object_pairs_hook=distinct)).claims
    financial = {item["id"] for item in packet["financial"]}
    documentary = {item["id"] for item in packet["documentary"]}
    trends = {(t["earlier"], t["later"]): t["direction"] for t in packet["trends"]}
    seen = set()
    for claim in claims:
        ids = set(claim.evidence_ids)
        signature = claim.text.strip().casefold()
        if (signature in seen or len(ids) != len(claim.evidence_ids) or not ids <= financial | documentary
                or BLOCKED.search(claim.text) or not TENTATIVE.match(claim.text.strip())
                or any(ord(char) < 32 for char in claim.text)):
            raise ValueError("unsupported claim")
        seen.add(signature)
        if claim.kind == "trend":
            if trends.get(tuple(claim.evidence_ids)) != claim.relation:
                raise ValueError("invalid financial comparison")
        elif claim.kind == "relationship":
            if not ids & financial or not ids & documentary or claim.relation not in RELATIONSHIPS:
                raise ValueError("unbound relationship")
        elif claim.relation != "unresolved":
            raise ValueError("unsupported resolution")
    return claims


class IntegratedSynthesis:
    def __init__(self, evidence, briefs, enabled, provider=None):
        self.evidence = evidence
        self.briefs = briefs
        s = briefs.settings
        self.settings = replace(s, retries=0, input_tokens=min(s.input_tokens, 5500),
                                output_tokens=min(s.output_tokens, 1500), groq_request_tokens=min(s.groq_request_tokens, 7000))
        self.enabled = (enabled and s.status().configured and s.provider == "groq" and s.model == "openai/gpt-oss-20b"
                        and s.response_mode == "strict_schema" and s.integrated_reasoning_effort in REASONING_EFFORTS)
        self.provider = provider or GroqProvider(self.settings, dispatch_context=getattr(briefs, "dispatch_context", None))
        self.injected = provider is not None
        self.pending = OrderedDict()
        self.lock = Lock()

    def outbound(self, evidence):
        packet = project(evidence)
        user = compact_json(packet)
        if evidence.state != "integrated" or not packet["financial"] or not packet["documentary"]:
            raise DocumentError(422, "integrated_insufficient_evidence", "Verified financial and documentary evidence are required for synthesis.")
        if contains_credentials(user, self.settings.api_key) or PRIVATE_PATH.search(user):
            raise DocumentError(422, "integrated_restricted_evidence", "Potential credentials or private paths prevent transmission.")
        count = len(packet["financial"]) + len(packet["documentary"])
        budget = estimate(SYSTEM, user, self.settings, count, count, False, format_=FORMAT)
        if not budget.sendable:
            raise DocumentError(422, "integrated_budget", "The full packet does not fit the request budget. Select a narrower financial scope.")
        body = compact_json(completion_payload(self.settings, SYSTEM, user, FORMAT,
                                               reasoning_effort=self.settings.integrated_reasoning_effort))
        sha = sha256(body.encode()).hexdigest()
        return body, sha, digest(REQUEST_VERSION, evidence.fingerprint, sha, GROQ_URL, float(self.settings.timeout),
                                 self.settings.groq_tokens_per_minute, 1, budget.model_dump(mode="json")), budget, packet

    def current(self, case, scope):
        return IntegratedEvidence.model_validate(self.evidence.evidence(case, scope))

    def preview(self, case, scope):
        if not self.enabled:
            raise DocumentError(403, "integrated_hosted_disabled", "Integrated hosted synthesis is disabled.")
        evidence = self.current(case, scope)
        body, sha, request, budget, _ = self.outbound(evidence)
        approval = uuid4().hex
        with self.lock:
            while len(self.pending) >= 32:
                self.pending.popitem(last=False)
            self.pending[approval] = (case, scope, evidence.fingerprint, sha, request, monotonic() + 300)
        return dict(approval_id=approval, request_id=request, fingerprint=evidence.fingerprint, body_sha256=sha,
                    outbound_json=body, budget=budget, timeout_seconds=self.settings.timeout, expiry_seconds=300)

    async def generate(self, case, consent, reuse=None):
        if not self.enabled:
            raise DocumentError(403, "integrated_hosted_disabled", "Integrated hosted synthesis is disabled.")
        with self.lock:
            record = self.pending.get(consent.approval_id)
            if (record is None or record[0] != case or monotonic() >= record[5]
                    or record[2:5] != (consent.fingerprint, consent.body_sha256, consent.request_id)):
                raise DocumentError(409, "integrated_invalid_approval", "Prepare and approve a fresh exact packet.")
            del self.pending[consent.approval_id]
        _, scope, binding, sha, request, expiry = record

        def checked(require_unexpired=False):
            current = self.current(case, scope)
            payload = self.outbound(current)
            if current.fingerprint != binding or payload[1:3] != (sha, request) or require_unexpired and monotonic() >= expiry:
                raise DocumentError(409, "integrated_source_changed", "The source, request or approval changed. Prepare a fresh packet.")
            return current, payload

        if reuse and not consent.regenerate:
            previous = await run_in_threadpool(reuse, case, scope, binding, request)
            if previous:
                await run_in_threadpool(checked, True)
                return previous

        async def prepare():
            _, (body, _, _, budget, _) = await run_in_threadpool(checked, True)
            return budget, body.encode(), self.provider

        claims, usage, reason = [], None, None
        try:
            response = await self.briefs.complete_documentary(prepare)
            usage = response.usage
        except BriefError as error:
            reason = error.code
        current, (body, _, _, _, packet) = await run_in_threadpool(checked)
        if reason is None:
            try:
                if not isinstance(response.text, str) or contains_credentials(response.text, self.settings.api_key) or PRIVATE_PATH.search(response.text):
                    raise ValueError("restricted response")
                claims = validate(response.text, packet)
            except (ValueError, ValidationError, RecursionError):
                reason = "integrated_unverified_output"
        mode = "source_only_fallback" if reason else "injected_review_required" if self.injected else "hosted_review_required"
        return dict(evidence=current, mode=mode, claims=claims, request_id=request, body_sha256=sha, usage=usage,
                    reason=reason, reasoning_effort=json.loads(body)["reasoning_effort"])
