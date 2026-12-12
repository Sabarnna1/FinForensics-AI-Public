"""Exact dense ranking over the same source-verified D3 corpus as lexical."""

from datetime import datetime, timezone
from hashlib import sha256
from threading import BoundedSemaphore
from time import monotonic
import unicodedata

import numpy as np

from .document_chunks import digest, encode
from .document_lexical import READINESS
from .document_storage import DocumentError
from .document_store import conflict
from .document_timeline import resolve_operative
from .embedding_runtime import worker_error
from .embedding_worker import CONFIG, DIMENSION, MODEL, REVISION
from .store_schema import VERSION


METHOD = "bge-small-en-v1.5-exact-cosine-1"
CONFIGURATION = digest(encode(CONFIG))
MAX_CHUNKS = 1200
PREPARE_SECONDS = 180
SEARCH_SECONDS = 15
NORM_TOLERANCE = 2e-5
_slot = BoundedSemaphore(1)


def invalid_vectors():
    return conflict("semantic_vector_invalid", "Stored vectors failed integrity checks. Prepare embeddings again.")


def vector_matrix(data, count):
    if not isinstance(data, bytes) or len(data) != count * DIMENSION * 4:
        raise invalid_vectors()
    matrix = np.frombuffer(data, dtype="<f4").reshape(count, DIMENSION).astype(np.float64)
    norms = np.linalg.norm(matrix, axis=1)
    if not np.all(np.isfinite(norms) & (np.abs(norms - 1) <= NORM_TOLERANCE)):
        raise invalid_vectors()
    return matrix


def rank(items, matrix, query, top_k):
    # Compute each independent dot product in float64. Stable ordinal breaks exact ties.
    scores = np.clip(np.einsum("ij,j->i", matrix, query, optimize=False), -1, 1)
    order = sorted(range(len(items)), key=lambda i: (-scores[i], items[i]["ordinal"]))
    return [dict(items[i], score=float(scores[i])) for i in order[:top_k]]


def vector_digest(source_id, payload):
    return sha256(source_id.encode() + CONFIGURATION.encode() + payload).hexdigest()


def eligible(item, section):
    return not section or item["headings"][-1]["classification"] == section


class DocumentSemantic:
    def __init__(self, lexical, runtime):
        self.lexical = lexical
        self.chunks = lexical.chunks
        self.store = lexical.store
        self.runtime = runtime
        self.preparing = None
        self.failure = None

    def _availability(self):
        availability = self.runtime.availability()
        if availability == "disabled":
            raise DocumentError(503, "semantic_disabled", "Local semantic search is disabled. Lexical search remains available.")
        if availability != "available":
            raise worker_error("unavailable")
        if self.store.repository.schema_version < VERSION:
            raise conflict("semantic_migration_required", "Semantic search requires the explicit SQLite v7 migration. Lexical search remains available.")

    @staticmethod
    def _check(deadline):
        if monotonic() >= deadline:
            raise worker_error("deadline")

    def _source(self, case, series, selection, deadline):
        state, items = self.lexical._snapshot(case, series, selection.model_copy(update={"section": None}), deadline)
        if selection.as_of is None:
            with self.store.connect() as con:
                self._inspection_guard(con, case, series, state["source"]["version"])
        if len(items) > MAX_CHUNKS:
            raise DocumentError(413, "semantic_capacity", "This filing exceeds the embedding limit of 1,200 passages. Use lexical search.")
        source = {k: v for k, v in state["source"].items() if k not in {"temporal_mode", "as_of"}}
        source_id = digest(encode([source, [[item["chunk_id"], item["content_sha256"]] for item in items]]))
        return state, items, source_id

    def _inspection_guard(self, con, case, series, version):
        scope, _, _ = self.store.scope_for(con, case, series)
        events = self.store.events(con, scope, version)
        if not any(event["action"] == "withdraw" for event in events):
            return
        filing = self.store.version(con, (*scope, version))
        state, _ = resolve_operative([filing], events, datetime.now(timezone.utc).date())
        if state != "operative":
            raise conflict("filing_not_operative", "The filing is withdrawn or its reviewed reinstatement is unavailable.")

    @staticmethod
    def _base():
        return dict(method=METHOD, model=MODEL, revision=REVISION, dimensions=DIMENSION, configuration_id=CONFIGURATION)

    def _load(self, generation, source_id, count):
        with self.store.connect() as con:
            saved = con.execute("SELECT * FROM document_embedding_sets WHERE generation_id=?", (generation,)).fetchone()
        if not saved:
            return None, "not_prepared"
        if (saved["source_id"], saved["configuration_id"]) != (source_id, CONFIGURATION):
            return None, "stale"
        if (saved["count"] != count or saved["dimensions"] != DIMENSION
                or saved["vector_sha256"] != vector_digest(source_id, saved["vectors"])):
            raise invalid_vectors()
        return (saved["vector_sha256"], vector_matrix(saved["vectors"], count)), "ready"

    def _state(self, case, series, selection, deadline):
        self._availability()
        lexical, items, source_id = self._source(case, series, selection, deadline)
        state = {**lexical, **self._base(), "corpus_id": None, "embedded_chunks": 0}
        indices = [i for i, item in enumerate(items) if eligible(item, selection.section)]
        state["eligible_chunks"] = len(indices)
        state["eligible_bytes"] = sum(len(items[i]["text"].encode()) for i in indices)
        if not indices:
            state["state"] = "empty_corpus"
            return state, [], None
        if self.preparing == source_id:
            state["state"] = "preparing"
            return state, [], None
        saved, status = self._load(state["source"]["generation_id"], source_id, len(items))
        state["state"] = status
        if saved is None:
            failure = self.failure
            if failure is not None and failure[0] == source_id:
                state.update(state="failed", reason=failure[1], can_prepare=True)
            return state, [], None
        vector_id, matrix = saved
        state.update(corpus_id=digest(encode([lexical["corpus_id"], selection.section, METHOD, CONFIGURATION, vector_id])),
                     embedded_chunks=len(items))
        return state, [items[i] for i in indices], matrix[indices]

    def status(self, case, series, selection):
        try:
            state, _, _ = self._state(case, series, selection, monotonic() + SEARCH_SECONDS)
            return state
        except DocumentError as error:
            states = {**READINESS, "semantic_disabled": "disabled", "semantic_unavailable": "unavailable",
                      "semantic_migration_required": "migration_required", "semantic_vector_invalid": "failed",
                      "semantic_capacity": "failed"}
            if error.code not in states:
                raise
            return dict(self._base(), state=states[error.code], reason=str(error),
                        can_prepare=error.code == "semantic_vector_invalid")

    def _publish(self, key, state, items, source_id, payload, deadline):
        source = state["source"]
        config = encode(source["config"])
        generation = source["generation_id"]
        with self.store.connect(write=True) as con:
            if key[-1] is None:
                self._inspection_guard(con, *key[:3])
            _, _, binding, layout, _, _ = self.chunks._context(con, key)
            current_set = self.chunks._existing(con, generation, binding, layout, config)
            current_rows = con.execute("SELECT ordinal,chunk_id,content_sha256,text FROM document_chunks "
                                       "WHERE generation_id=? ORDER BY ordinal LIMIT ?", (generation, MAX_CHUNKS+1)).fetchall()
            expected = [tuple(item[k] for k in ("ordinal", "chunk_id", "content_sha256", "text")) for item in items]
            if ((binding, layout) != (source["structure_binding"], source["structure_digest"])
                    or not current_set or [tuple(row) for row in current_rows] != expected):
                raise conflict("semantic_stale", "The reviewed filing changed during embedding preparation.")
            self._check(deadline)
            con.execute("INSERT OR REPLACE INTO document_embedding_sets VALUES(?,?,?,?,?,?,?)",
                        (generation, source_id, CONFIGURATION, vector_digest(source_id, payload), len(items), DIMENSION, payload))

    def prepare(self, case, series, selection):
        if not _slot.acquire(blocking=False):
            raise DocumentError(429, "semantic_busy", "Local embedding or ranking is already in progress.")
        try:
            self._availability()
            deadline = monotonic() + PREPARE_SECONDS
            state, items, ident = self._source(case, series, selection, deadline)
            if not items:
                return self.status(case, series, selection)
            try:
                existing, _ = self._load(state["source"]["generation_id"], ident, len(items))
            except DocumentError as error:
                if error.code != "semantic_vector_invalid":
                    raise
                existing = None
            if existing is None:
                self.preparing = ident
                try:
                    payload = self.runtime.embed([item["text"] for item in items], query=False, deadline=deadline)
                    vector_matrix(payload, len(items))
                    current, _, current_id = self._source(case, series, selection, deadline)
                    if (current_id, current["corpus_id"]) != (ident, state["corpus_id"]):
                        raise conflict("semantic_stale", "The reviewed filing changed during embedding preparation.")
                    self._publish(self.lexical._resolve(case, series, selection), state, items, ident, payload, deadline)
                    self.failure = None
                except DocumentError as error:
                    self.failure = (ident, str(error))
                    raise
                finally:
                    self.preparing = None
            return self.status(case, series, selection)
        finally:
            _slot.release()

    def search(self, case, series, selection):
        query = selection.query.strip()
        if not any(char.isalnum() for char in query) or any(unicodedata.category(char).startswith("C") for char in selection.query):
            raise DocumentError(422, "semantic_query_unsupported", "Enter up to 240 characters of natural-language search text.")
        if not _slot.acquire(blocking=False):
            raise DocumentError(429, "semantic_busy", "Local embedding or ranking is already in progress.")
        try:
            deadline = monotonic() + SEARCH_SECONDS
            state, items, matrix = self._state(case, series, selection, deadline)
            if state["state"] == "empty_corpus":
                return dict(state, items=[])
            if matrix is None:
                raise conflict("semantic_not_ready", "Prepare local embeddings for the current reviewed filing, or use lexical search.")
            query_vector = vector_matrix(self.runtime.embed([query], query=True, deadline=deadline), 1)[0]
            results = rank(items, matrix, query_vector, selection.top_k)
            self._recheck(case, series, selection, state["corpus_id"], deadline)
            return dict(state, state="candidates", items=results)
        finally:
            _slot.release()

    def _recheck(self, case, series, selection, corpus_id, deadline):
        current, _, _ = self._state(case, series, selection, deadline)
        self._check(deadline)
        if current["corpus_id"] != corpus_id:
            raise conflict("semantic_stale", "The current searchable source changed. Search again.")

    def citation(self, case, series, selection):
        deadline = monotonic() + SEARCH_SECONDS
        state, items, _ = self._state(case, series, selection, deadline)
        passage = next((item for item in items if item["chunk_id"] == selection.chunk_id), None)
        if state["corpus_id"] != selection.corpus_id or passage is None:
            raise conflict("semantic_stale", "The citation no longer belongs to the verified semantic source.")
        self._recheck(case, series, selection, selection.corpus_id, deadline)
        return dict(source=state["source"], corpus_id=state["corpus_id"], passage=passage)
