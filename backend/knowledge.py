"""Signed local D2 releases. No issuer passages, financial writes or hosted calls."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
from threading import BoundedSemaphore
from time import monotonic

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .document_chunks import digest, encode
from .document_lexical import query_expression, rank
from .document_storage import DocumentError
from .document_store import WORKSPACE
from .knowledge_contracts import KnowledgeContext, Release


ICAI = "Institute of Chartered Accountants of India"
CATALOG = {
    "M-SA700": (ICAI, "SA 700 — Forming an Opinion and Reporting", "https://resource.cdn.icai.org/44094aasb33841-sa700.pdf"),
    "M-SA705": (ICAI, "SA 705 — Modifications to the Opinion", "https://resource.cdn.icai.org/44096aasb33841-sa705.pdf"),
    "M-SA701": (ICAI, "SA 701 — Communicating Key Audit Matters", "https://resource.cdn.icai.org/44095aasb33841-sa701.pdf"),
    "M-SA706": (ICAI, "SA 706 — Emphasis of Matter and Other Matter", "https://resource.cdn.icai.org/44097aasb33841-sa706.pdf"),
    "M-SA570": (ICAI, "SA 570 — Going Concern", "https://resource.cdn.icai.org/44099aasb33841-sa570.pdf"),
}
MAX_SOURCE = 2 * 1024**2
MAX_RELEASE = 512 * 1024
SLOTS = BoundedSemaphore(2)


def sha(data):
    return sha256(data).hexdigest()


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate release field")
    return fields


def bounded_read(root, name, limit):
    path = root / name
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024
            or info.st_size > limit):
        raise ValueError("Unsafe or oversized knowledge file")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Oversized knowledge file")
    return data


def rights_permit(edition):
    rights = edition.rights
    return rights.source_storage and rights.text_storage and rights.indexing and rights.display_excerpt


def current_edition(editions, context):
    """Resolve explicit effective windows first. Incomplete history never selects a guessed version."""
    visible = [e for e in editions if e.available_on and e.available_on <= context.cutoff]
    if any((e.available_on is None or e.effective_from is None)
           and (e.effective_before is None or context.period_start < e.effective_before)
           and (e.effective_from is None or e.effective_from <= context.period_start)
           for e in editions if e.available_on is None or e.available_on <= context.cutoff):
        return "historical_edition_unavailable", None
    candidates = [e for e in visible if e.effective_from and e.effective_from <= context.period_start
                  and (e.effective_before is None or context.period_start < e.effective_before)]
    if len(candidates) > 1:
        return "ambiguous_applicability", None
    if not candidates:
        return "historical_edition_unavailable", None
    edition = candidates[0]
    if edition.state in {"withdrawn", "revoked"}:
        return "stale_or_revoked", None
    if edition.state != "admitted" or not edition.published_on:
        return "source_unavailable", None
    if not rights_permit(edition):
        return "rights_restricted", None
    if (context.jurisdiction != edition.jurisdiction or context.framework not in edition.frameworks
            or context.entity_type not in edition.entity_types or context.reporting_basis not in edition.bases
            or context.audit_context not in edition.audit_contexts
            or edition.listed is not None and edition.listed != context.listed):
        return "not_applicable", None
    finding = context.findings.get(edition.edition_id, "applicability_unknown")
    return finding, edition if finding == "applicable" else None


REASONS = {
    "applicable": "The signed case review and applicable edition cover this scope and period.",
    "not_applicable": "The reviewed scope, framework, or exemption excludes this edition.",
    "applicability_unknown": "Applicability or exemption has no verified finding for this exact edition.",
    "ambiguous_applicability": "The applicable edition or reviewed facts conflict.",
    "source_unavailable": "The edition or its reviewed passages are unavailable.",
    "historical_edition_unavailable": "No verified edition covers the period at the selected cutoff.",
    "rights_restricted": "The review does not permit local indexing and excerpt display.",
    "stale_or_revoked": "The source has been withdrawn, revoked, or failed integrity checks.",
}


class Knowledge:
    def __init__(self, store, root, expected_hash, public_keys, catalog=CATALOG):
        self.store = store
        self.root = Path(root).resolve() if root else None
        self.expected_hash = expected_hash
        self.public_keys = public_keys
        self.catalog = catalog

    @classmethod
    def from_env(cls, store):
        return cls(store, os.getenv("FINFORENSICS_D2_ROOT"), os.getenv("FINFORENSICS_D2_RELEASE_SHA256"),
                   (os.getenv("FINFORENSICS_D2_CURATOR_PUBLIC"), os.getenv("FINFORENSICS_D2_LEGAL_PUBLIC")))

    def _release(self):
        if not self.root or not self.expected_hash or not all(self.public_keys):
            return "no_eligible_authority", None
        try:
            payload = bounded_read(self.root, "release.json", MAX_RELEASE)
            if sha(payload) != self.expected_hash:
                raise ValueError("Unpinned release")
            signatures = json.loads(bounded_read(self.root, "signatures.json", 1024), object_pairs_hook=unique_fields)
            keys = [bytes.fromhex(key) for key in self.public_keys]
            if set(signatures) != {"curator", "legal"} or keys[0] == keys[1]:
                raise ValueError("Independent signatures required")
            for key, role in zip(keys, ("curator", "legal"), strict=True):
                Ed25519PublicKey.from_public_bytes(key).verify(bytes.fromhex(signatures[role]), payload)
            release = Release.model_validate(json.loads(payload, object_pairs_hook=unique_fields))
            editions = {e.edition_id: e for e in release.editions}
            if len(editions) != len(release.editions) or len({c.id for c in release.contexts}) != len(release.contexts):
                raise ValueError("Duplicate release identities")
            today = datetime.now(timezone.utc).date()
            for edition in release.editions:
                authority, _, url = self.catalog[edition.instrument]
                if (edition.authority, edition.url) != (authority, url) or edition.acquired_on > today:
                    raise ValueError("Unapproved source")
                if edition.supersedes is not None:
                    previous = editions[edition.supersedes]
                    if (previous.instrument != edition.instrument or not previous.effective_from
                            or not edition.effective_from or previous.effective_from >= edition.effective_from):
                        raise ValueError("Invalid edition lineage")
            return "reviewed_release", release
        except (OSError, ValueError, InvalidSignature, KeyError, TypeError, RecursionError):
            return "stale_or_revoked", None

    def _contexts(self, case, release):
        with self.store.connect() as con:
            issuer = self.store.issuer(con, case, required=False)
        if not issuer or not release:
            return []
        today = datetime.now(timezone.utc).date()
        return [c for c in release.contexts if (c.workspace, c.case_id, c.issuer_id)
                == (WORKSPACE, case, issuer["issuer_id"]) and c.cutoff <= today]

    def overview(self, case):
        state, release = self._release()
        contexts = self._contexts(case, release)
        sources = []
        for instrument, (authority, title, url) in self.catalog.items():
            row = dict(instrument=instrument, authority=authority, title=title, official_url=url, state="pending_review")
            editions = [edition for edition in release.editions if edition.instrument == instrument] if release else []
            if editions:
                for edition in editions:
                    review = "rights_restricted" if edition.state == "admitted" and not rights_permit(edition) else edition.state
                    sources.append(dict(row, state=review, edition=edition.edition, available_on=edition.available_on,
                                        effective_from=edition.effective_from, effective_before=edition.effective_before))
            else:
                sources.append(row)
        return dict(state=state, sources=sources,
                    contexts=[KnowledgeContext.model_validate(c, from_attributes=True) for c in contexts])

    def _quotations(self, edition):
        original = bounded_read(self.root, edition.source_sha256 + ".pdf", MAX_SOURCE)
        if not original.startswith(b"%PDF-") or sha(original) != edition.source_sha256:
            raise ValueError("Source integrity check failed")
        pages, quotes = {}, {}
        for locator in edition.passages:
            key = locator.page, locator.page_sha256
            if key not in pages:
                filename = f"{edition.source_sha256}.{locator.page}.{locator.page_sha256}.txt"
                body = bounded_read(self.root, filename, 256 * 1024)
                if sha(body) != locator.page_sha256:
                    raise ValueError("Page integrity check failed")
                pages[key] = body.decode("utf-8")
            page = pages[key]
            excerpt = page[locator.start:locator.end]
            if len(page) < locator.end or not excerpt.strip() or digest(excerpt) != locator.excerpt_sha256:
                raise ValueError("Provision locator does not reconcile")
            quotes[locator.clause] = dict(locator.model_dump(), excerpt=excerpt)
        return quotes

    def _corpus(self, case, context_id):
        state, release = self._release()
        contexts = self._contexts(case, release)
        if release is None:
            return dict(state=state), []
        context = next((c for c in contexts if c.id == context_id), None)
        if context is None:
            return dict(state="applicability_unknown"), []
        passages, decisions = [], []
        for instrument in sorted(self.catalog):
            editions = [e for e in release.editions if e.instrument == instrument]
            decision, edition = current_edition(editions, context)
            if edition:
                try:
                    quotes = self._quotations(edition)
                    if not quotes:
                        decision = "source_unavailable"
                    base = dict(instrument=instrument, edition_id=edition.edition_id, edition=edition.edition,
                                authority=edition.authority, official_url=edition.url, source_sha256=edition.source_sha256,
                                effective_from=edition.effective_from, effective_before=edition.effective_before)
                    for clause, quote in sorted(quotes.items()):
                        related = sorted(set(quote["related"]))
                        passages.append(dict(base, passage_id=digest(encode([edition.edition_id, edition.source_sha256,
                                                                            clause, quote["excerpt_sha256"], quote["page"]])),
                                             citation=quote, related_passages=[quotes[k] for k in related]))
                except (OSError, ValueError):
                    decision = "stale_or_revoked"
            decisions.append(dict(instrument=instrument, state=decision, reason=REASONS[decision]))
        corpus = digest(encode([self.expected_hash, context.id, [p["passage_id"] for p in passages]]))
        withheld = {d["state"] for d in decisions}
        empty = ("stale_or_revoked" if "stale_or_revoked" in withheld else "applicability_unknown"
                 if withheld & {"applicability_unknown", "ambiguous_applicability"} else "no_eligible_authority")
        return dict(state="no_match" if passages else empty, decisions=decisions, corpus_id=corpus), passages

    def retrieve(self, case, selection, *, citation=False):
        if not SLOTS.acquire(blocking=False):
            raise DocumentError(429, "knowledge_busy", "Local knowledge retrieval is busy.")
        try:
            deadline = monotonic() + 10
            expression = None if citation else query_expression(selection.query)
            state, passages = self._corpus(case, selection.context_id)
            if citation:
                if state.get("corpus_id") != selection.corpus_id:
                    raise stale()
                result = next((p for p in passages if p["passage_id"] == selection.passage_id), None)
                if result is None:
                    raise stale()
            elif passages:
                indexed = [dict(ordinal=i, text=p["citation"]["excerpt"]) for i, p in enumerate(passages, 1)]
                hits = rank(indexed, expression, selection.top_k, deadline)
                result = dict(state, state="matches" if hits else "no_match",
                              passages=[dict(passages[i-1], rank=j, score=score) for j, (i, score) in enumerate(hits, 1)])
            else:
                return state
            current, _ = self._corpus(case, selection.context_id)
            if current.get("corpus_id") != state.get("corpus_id") or monotonic() >= deadline:
                raise stale()
            return result
        finally:
            SLOTS.release()


def stale():
    return DocumentError(409, "knowledge_stale", "The reviewed knowledge citation is stale, withdrawn or unavailable.")
