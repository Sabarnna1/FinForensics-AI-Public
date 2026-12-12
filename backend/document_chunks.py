"""D3 narrative preparation. Every read and write re-enters the exact filing scope."""

from hashlib import sha256
import json
from threading import BoundedSemaphore
from time import monotonic

from .chunk_splitter import JOIN, TABLE_SECTIONS, SplitterConfig, build_chunks, is_contents, resembles_grid, section_path
from .document_storage import DocumentError
from .document_store import SCOPE_FIELDS, conflict
from .store_schema import CHUNK_VERSION
from .structure_contracts import StructureItem
from .structure_parser import METHOD as STRUCTURE_METHOD, classify, lines

MAX_SECONDS = 30
MAX_STORED_BYTES = 16 * 1024**2
_slot = BoundedSemaphore(1)


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(text):
    return sha256(text.encode()).hexdigest()


def mismatch():
    return conflict("chunk_source_mismatch", "Stored documentary locations do not reconcile with their source.")


def capacity():
    return DocumentError(413, "chunk_capacity", "Narrative preparation exceeded the local processing or storage limits.")


class DocumentChunks:
    def __init__(self, structure):
        self.structure = structure
        self.store = structure.store

    def _context(self, con, args):
        original, job, binding = self.structure._context(con, *args)
        if self.store.repository.schema_version < CHUNK_VERSION:
            raise conflict("chunk_migration_required", "Apply the explicit SQLite v6 migration on the authorized database.")
        saved = con.execute("SELECT * FROM document_structures WHERE generation_id=?", (job["id"],)).fetchone()
        if not saved or saved["binding"] != binding or saved["method"] != STRUCTURE_METHOD:
            raise conflict("chunk_requires_structure", "Generate current structure for the reviewed active extraction.")
        items = con.execute("SELECT ordinal,page_index,payload FROM document_structure_items WHERE generation_id=? "
                            "ORDER BY ordinal LIMIT 6001", (job["id"],)).fetchall()
        if (len(items) != saved["item_count"] or len(items) > 6000
                or sum(len(row["payload"].encode()) for row in items) > 4 * 1024**2):
            raise mismatch()
        layout = digest(encode([binding, saved["method"], saved["warnings"], [tuple(row) for row in items]]))
        return original, job, binding, layout, saved, items

    @staticmethod
    def _existing(con, generation, binding, layout, config_json):
        return con.execute("SELECT summary FROM document_chunk_sets "
                           "WHERE generation_id=? AND binding=? AND structure_digest=? AND config=?",
                           (generation, binding, layout, config_json)).fetchone()

    @staticmethod
    def _info(original, job, binding, layout, config, stats, cutoff):
        return dict(workspace=job["workspace"], issuer_id=job["issuer_id"], series_id=job["series_id"],
                    version=job["version"], original_sha256=job["sha256"], generation_id=job["id"],
                    extraction_config_hash=job["config_hash"], manifest_sha256=job["manifest_sha256"],
                    structure_binding=binding, structure_digest=layout, scope_review=original["review"],
                    filing_scope={name: original[name] for name in SCOPE_FIELDS}, config=config,
                    stats=stats, temporal_mode="operative_at_cutoff" if cutoff else "filing_inspection",
                    as_of=cutoff.isoformat() if cutoff else None)

    def prepare(self, args, config=SplitterConfig()):
        if not _slot.acquire(blocking=False):
            raise DocumentError(429, "chunk_busy", "A local chunk generation is already running.")
        try:
            return self._prepare(args, config)
        finally:
            _slot.release()

    def _prepare(self, args, config):
        deadline = monotonic() + MAX_SECONDS

        def check():
            if monotonic() >= deadline:
                raise capacity()

        config_json = encode(config.identity())
        verified = self.structure._verify(args)
        with self.store.connect() as con:
            original, job, binding, layout, saved, existing_items = self._context(con, args)
            self.structure._same(verified, binding)
            generation = job["id"]
            if existing := self._existing(con, generation, binding, layout, config_json):
                return self._info(original, job, binding, layout, config.identity(), json.loads(existing[0]), args[-1])

            def pages():
                for page in con.execute("SELECT * FROM document_extraction_pages WHERE generation_id=? "
                                        "ORDER BY page_index", (generation,)):
                    check()
                    yield self.structure._page_matches(page)

            try:
                items, warnings = classify(pages, original)
                reproduced = [(i.ordinal, i.page_number-1, i.model_dump_json(exclude_none=True)) for i in items]
                if reproduced != [tuple(row) for row in existing_items] or warnings != json.loads(saved["warnings"]):
                    raise mismatch()
                chunks, stats = build_chunks(pages, items, config, check)
            except ValueError as error:
                if str(error) not in {"structure_capacity", "chunk_capacity"}:
                    raise
                raise capacity() from error
        records = []
        stored_bytes = 0
        for ordinal, chunk in enumerate(chunks, 1):
            check()
            text = chunk["text"]
            locator = encode({"spans": chunk["spans"], "headings": chunk["headings"]})
            content = digest(text)
            chunk_id = self._chunk_id(binding, layout, config_json, ordinal, content, locator)
            stored_bytes += len(text.encode()) + len(locator.encode())
            if stored_bytes > MAX_STORED_BYTES or len(locator.encode()) > 8192:
                raise capacity()
            records.append((generation, ordinal, chunk_id, content, text, locator))
        stats["stored_payload_bytes"] = stored_bytes

        self.structure._same(binding, self.structure._verify(args))
        with self.store.connect(write=True) as con:
            current_original, current_job, current_binding, current_layout, _, _ = self._context(con, args)
            check()
            if (current_binding, current_layout) != (binding, layout):
                raise conflict("chunk_stale", "The reviewed chunk source changed. Run preparation again.")
            # The exact reviewed input may already have been committed by another process.
            if existing := self._existing(con, generation, binding, layout, config_json):
                stats = json.loads(existing[0])
            else:
                scope = tuple(job[k] for k in ("workspace", "issuer_id", "series_id", "version"))
                con.execute("DELETE FROM document_chunk_sets WHERE (workspace,issuer_id,series_id,version)=(?,?,?,?)", scope)
                con.execute("INSERT INTO document_chunk_sets VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (generation, *scope, job["sha256"], binding, layout, config_json, encode(stats)))
                con.executemany("INSERT INTO document_chunks VALUES (?,?,?,?,?,?)", records)
        return self._info(current_original, current_job, binding, layout, config.identity(), stats, args[-1])

    @staticmethod
    def _chunk_id(binding, layout, config_json, ordinal, content, locator):
        return digest(encode([binding, layout, config_json, ordinal, content, locator]))

    def read(self, args, *, after=0, limit=20, config=SplitterConfig()):
        """Read bounded source-checked chunks. A missing cutoff is inspection only."""
        if not 0 <= after <= 6000 or not 1 <= limit <= 40:
            raise ValueError("Invalid chunk pagination.")
        return self._read(args, after, limit, config, lambda: None)

    def scan(self, args, check, config=SplitterConfig()):
        """Read the complete verified filing snapshot without pagination or truncation."""
        return self._read(args, 0, 6000, config, check, complete=True)

    def _read(self, args, after, limit, config, check, *, complete=False):
        check()
        verified = self.structure._verify(args)
        config_json = encode(config.identity())
        with self.store.connect() as con:
            original, job, binding, layout, _, locations = self._context(con, args)
            self.structure._same(verified, binding)
            generation = job["id"]
            existing = self._existing(con, generation, binding, layout, config_json)
            if not existing:
                raise conflict("chunk_unavailable", "Prepare chunks for the current evidence binding and configuration.")
            stats = json.loads(existing[0])
            if complete:
                count, size = con.execute("SELECT COUNT(*),COALESCE(SUM(length(CAST(text AS BLOB))),0) FROM document_chunks "
                                          "WHERE generation_id=?", (generation,)).fetchone()
                if count > limit or size > 8 * 1024**2:
                    raise capacity()
                if count != stats["chunks"] or size != stats["text_bytes"]:
                    raise mismatch()
            rows = con.execute("SELECT * FROM document_chunks WHERE generation_id=? AND ordinal>? "
                               "ORDER BY ordinal LIMIT ?", (generation, after, limit+1)).fetchall()
            pages = {}
            checked_narrative = set()
            items = [StructureItem.model_validate_json(row["payload"]) for row in locations]
            sections = {item.ordinal: item for item in items if item.kind == "section"}
            table_pages = {i.page_number for i in items if i.kind in {"table", "cell"} or i.classification in TABLE_SECTIONS}

            def verify_span(span, narrative=False):
                index = span["page"]-1
                if index not in pages:
                    row = con.execute("SELECT * FROM document_extraction_pages WHERE generation_id=? AND page_index=?",
                                      (generation, index)).fetchone()
                    if not row:
                        raise mismatch()
                    pages[index] = self.structure._page_matches(row)
                page = pages[index]
                if (span["page_sha256"] != page["content_sha256"] or page["status"] != "native"
                        or not 0 <= span["start"] < span["end"] <= len(page["text"])
                        or (narrative and (span["status"] != page["status"] or span["flags"] != json.loads(page["warnings"])))):
                    raise mismatch()
                if narrative and index not in checked_narrative:
                    native = list(lines(page["text"]))
                    if is_contents(native) or resembles_grid(native):
                        raise mismatch()
                    checked_narrative.add(index)
                return page["text"][span["start"]:span["end"]]

            def reconcile(row):
                check()
                try:
                    locator = json.loads(row["locator"])
                    spans, headings = locator["spans"], locator["headings"]
                    section = sections[headings[-1]["ordinal"]]
                    text = JOIN.join(verify_span(span, narrative=True) for span in spans)
                    if (not 1 <= len(spans) <= 2 or not 1 <= len(headings) <= 3 or len(text) > config.max_chars
                            or headings != section_path(section, sections)
                            or any(not section.page_number <= span["page"] <= section.end_page
                                   or span["page"] in table_pages for span in spans)
                            or any(b["page"] != a["page"]+1 for a, b in zip(spans, spans[1:]))
                            or any(verify_span(heading) != heading["text"] for heading in headings)
                            or text != row["text"] or digest(text) != row["content_sha256"]
                            or self._chunk_id(binding, layout, config_json, row["ordinal"], row["content_sha256"],
                                              row["locator"]) != row["chunk_id"]):
                        raise mismatch()
                except (KeyError, ValueError, TypeError, IndexError) as error:
                    raise mismatch() from error
                return dict(chunk_id=row["chunk_id"], ordinal=row["ordinal"], content_sha256=row["content_sha256"],
                            text=text, spans=spans, headings=headings)
            chunks = [reconcile(row) for row in rows[:limit]]
            info = self._info(original, job, binding, layout, config.identity(), stats, args[-1])
            return dict(info, items=chunks, next_after=chunks[-1]["ordinal"] if len(rows) > limit else None)
