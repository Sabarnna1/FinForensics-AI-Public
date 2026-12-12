"""Rank only a revalidated D3 filing snapshot in a private, ephemeral FTS5 database."""

from contextlib import closing
from datetime import datetime, timezone
from threading import BoundedSemaphore
from time import monotonic
import unicodedata

from .document_chunks import digest, encode
from .document_storage import DocumentError
from .document_store import VERSION_SELECT, VERSION_WHERE, conflict, missing
from .document_timeline import resolve_operative
from .store_schema import CHUNK_VERSION, sqlite

METHOD = "fts5-unicode61-bm25-1"
TOKENIZER = "unicode61 remove_diacritics 2 categories 'L* N* Co Mn Mc'"
MAX_SECONDS = 15
MAX_TERMS = 12
MAX_TERM_LENGTH = 64
_slots = BoundedSemaphore(2)
READINESS = {"chunk_unavailable": "not_prepared", "lexical_source_not_ready": "source_not_ready",
             "lexical_chronology_unverified": "unverified_chronology", "filing_not_operative": "not_operative",
             "chunk_migration_required": "migration_required"}


def query_expression(query):
    """Construct literal AND terms. User syntax never enters the FTS grammar."""
    def invalid():
        return DocumentError(422, "lexical_query_unsupported", "Use 1–12 words, up to 240 characters.")

    if len(query) > 240 or any(unicodedata.category(c).startswith("C") for c in query):
        raise invalid()
    terms, token = [], []
    for char in unicodedata.normalize("NFC", query):
        category = unicodedata.category(char)
        if category[0] in "LN" or token and category in ("Mn", "Mc"):
            token.append(char)
        elif token:
            terms.append("".join(token))
            token.clear()
    if token:
        terms.append("".join(token))
    if not 1 <= len(terms) <= MAX_TERMS or any(len(term) > MAX_TERM_LENGTH for term in terms):
        raise invalid()
    return " AND ".join(f'"{term}"' for term in terms)


def limit_error():
    return DocumentError(413, "lexical_capacity", "The complete eligible corpus exceeded the local search budget.")


def build_index(con, items):
    con.execute(f'CREATE VIRTUAL TABLE passages USING fts5(body, tokenize="{TOKENIZER}")')
    con.executemany("INSERT INTO passages(rowid,body) VALUES (?,?)",
                    ((item["ordinal"], item["text"]) for item in items))


def rank(items, expression, top_k, deadline):
    """BM25 over exactly this corpus. Smaller scores rank higher, then source ordinal."""
    with closing(sqlite.connect(":memory:")) as con:
        con.set_progress_handler(lambda: int(monotonic() >= deadline), 500)
        try:
            build_index(con, items)
            return con.execute("SELECT rowid,bm25(passages) AS score FROM passages WHERE passages MATCH ? "
                               "ORDER BY score ASC,rowid ASC LIMIT ?", (expression, top_k)).fetchall()
        except sqlite.Error as error:
            if monotonic() >= deadline:
                raise limit_error() from error
            raise DocumentError(503, "lexical_index_unavailable", "The local FTS5 index could not be built or searched.") from error


class DocumentLexical:
    def __init__(self, chunks):
        self.chunks = chunks
        self.store = chunks.store

    def inspection_version(self, con, scope, version):
        row = self.store.version(con, (*scope, version))
        if row["deleted_at"]:
            raise missing()
        events = self.store.events(con, scope, version)
        if any(event["action"] == "withdraw" for event in events):
            state, _ = resolve_operative([row], events, datetime.now(timezone.utc).date())
            if state != "operative":
                raise conflict("filing_not_operative", "This filing is withdrawn or its reinstatement is unverified. Use archival source inspection.")

    def _resolve(self, case, series, selection):
        with self.store.connect() as con:
            if self.store.repository.schema_version < CHUNK_VERSION:
                raise conflict("chunk_migration_required", "Document search requires the explicit SQLite v6 migration.")
            scope, _, _ = self.store.scope_for(con, case, series)
            if selection.as_of is not None:
                state, row = resolve_operative(list(con.execute(VERSION_SELECT, scope)),
                                               self.store.events(con, scope), selection.as_of)
                if state in {"publication_unknown", "ambiguous_chronology"}:
                    raise conflict("lexical_chronology_unverified", "Verified public availability is missing or ambiguous for this series.")
                if state != "operative":
                    raise conflict("filing_not_operative", "No available operative filing can be searched at this cutoff.")
                version = row["version"]
            else:
                version = selection.version
                self.inspection_version(con, scope, version)
            generation = con.execute("SELECT id FROM document_extractions" + VERSION_WHERE + " AND active=1",
                                     (*scope, version)).fetchone()
            if not generation:
                raise conflict("lexical_source_not_ready", "Review and activate native extraction for this exact filing.")
        return case, series, version, generation[0], selection.as_of

    def _snapshot(self, case, series, selection, deadline):
        def check():
            if monotonic() >= deadline:
                raise limit_error()

        check()
        key = self._resolve(case, series, selection)
        try:
            source = self.chunks.scan(key, check)
        except DocumentError as error:
            if error.code in {"chunk_requires_structure", "structure_requires_active"}:
                raise conflict("lexical_source_not_ready", "Review extraction and generate current structure for this exact filing.") from error
            raise
        check()
        items = source.pop("items")
        source.pop("next_after")
        stats = source.pop("stats")
        coverage = {key: stats[key] for key in ("pages_considered", "source_spans", "chunks", "excluded_pages",
                                               "excluded_spans", "excluded_codepoints")}
        coverage["withheld_table_page_count"] = len(stats["withheld_table_pages"])
        sections = sorted({row["headings"][-1]["classification"] for row in items})
        eligible = [item for item in items if not selection.section or item["headings"][-1]["classification"] == selection.section]
        corpus = digest(encode([METHOD, TOKENIZER, source, selection.section, [item["chunk_id"] for item in eligible]]))
        state = dict(state="ready" if eligible else "empty_corpus", source=source, coverage=coverage, corpus_id=corpus,
                     eligible_chunks=len(eligible), eligible_bytes=sum(len(item["text"].encode()) for item in eligible),
                     method=METHOD, sections=sections)
        return state, eligible

    def status(self, case, series, selection):
        return self._execute(case, series, selection, "status")

    def prepare(self, case, series, selection):
        key = self._resolve(case, series, selection)
        try:
            self.chunks.prepare(key)
        except DocumentError as error:
            if error.code == "chunk_requires_structure":
                raise conflict("lexical_source_not_ready", "Generate current document structure before preparing search.") from error
            raise
        return self.status(case, series, selection)

    def search(self, case, series, query):
        return self._execute(case, series, query, "search")

    def citation(self, case, series, citation):
        return self._execute(case, series, citation, "citation")

    def _execute(self, case, series, selection, action):
        if not _slots.acquire(blocking=False):
            raise DocumentError(429, "lexical_busy", "The local documentary search is busy. Try again shortly.")
        try:
            deadline = monotonic() + MAX_SECONDS
            try:
                state, items = self._snapshot(case, series, selection, deadline)
            except DocumentError as error:
                if action == "status" and error.code in READINESS:
                    return dict(state=READINESS[error.code], reason=str(error), method=METHOD)
                if action == "citation" and error.code == "chunk_unavailable":
                    raise conflict("lexical_stale", "The citation no longer belongs to the current searchable source.") from error
                raise
            if action == "status":
                return state
            if action == "citation":
                passage = next((item for item in items if item["chunk_id"] == selection.chunk_id), None)
                if state["corpus_id"] != selection.corpus_id or passage is None:
                    raise conflict("lexical_stale", "The citation no longer belongs to the current searchable source.")
                result = dict(source=state["source"], corpus_id=state["corpus_id"], passage=passage)
            else:
                expression = query_expression(selection.query)
                hits = rank(items, expression, selection.top_k, deadline) if items else []
                by_ordinal = {item["ordinal"]: item for item in items}
                result = dict(state, items=[dict(by_ordinal[ordinal], score=score) for ordinal, score in hits])
                result["state"] = "matches" if hits else "no_match" if items else "empty_corpus"
            current, _ = self._snapshot(case, series, selection, deadline)
            if current["corpus_id"] != state["corpus_id"]:
                raise conflict("lexical_stale", "The searchable source changed. Open its current version and search again.")
            return result
        finally:
            _slots.release()
