"""Scoped documentary structure and analyst review. Financial data paths do not use this module."""
from hashlib import sha256
import json
from threading import BoundedSemaphore

from .document_storage import DocumentError
from .document_store import VERSION_SELECT, conflict, missing, timestamp
from .document_timeline import resolve_operative
from .store_schema import STRUCTURE_VERSION
from .structure_contracts import StructureItem
from .structure_parser import METHOD, classify


class DocumentStructure:
    def __init__(self, extractions):
        self.extractions = extractions
        self.store = extractions.store
        self.slot = BoundedSemaphore(1)

    def _context(self, con, case, series, filing, generation, cutoff):
        if self.store.repository.schema_version < STRUCTURE_VERSION:
            raise conflict("structure_migration_required", "Document structure requires the explicit SQLite v5 migration.")
        scope, _, _ = self.store.scope_for(con, case, series)
        key = (*scope, filing)
        if cutoff is not None:
            status, operative = resolve_operative(list(con.execute(VERSION_SELECT, scope)), self.store.events(con, scope), cutoff)
            if status != "operative" or operative["version"] != filing:
                raise conflict("filing_not_operative", "This exact filing is unavailable at the selected cutoff.")
        original = self.store.version(con, key)
        if original["deleted_at"]:
            raise missing()
        job = self.extractions._generation(con, key, generation)
        if not job["active"] or job["state"] != "completed":
            raise conflict("structure_requires_active", "Select the reviewed active extraction for this exact filing.")
        if not job["manifest_sha256"] or self.extractions._manifest(con, job) != job["manifest_sha256"]:
            raise conflict("extraction_manifest_mismatch", "The reviewed extraction manifest could not be verified.")
        identity = [METHOD, *key, job["sha256"], job["id"], job["config_hash"], job["manifest_sha256"],
                    original["review"], original["reviewed_at"], job["last_activated_at"]]
        binding = sha256(json.dumps(identity, separators=(",", ":")).encode()).hexdigest()
        return original, job, binding

    def _verify(self, args):
        with self.store.connect() as con:
            original, _, binding = self._context(con, *args)
        self.extractions._verify_original(original)
        return binding

    @staticmethod
    def _same(expected, actual):
        if expected != actual:
            raise conflict("structure_stale", "The filing scope or extraction changed. Reopen the active generation.")

    @staticmethod
    def _page_matches(page):
        if sha256(page["text"].encode()).hexdigest() != page["content_sha256"]:
            raise conflict("extraction_page_mismatch", "The native page no longer matches its reviewed fingerprint.")
        return page

    def generate(self, args):
        if not self.slot.acquire(blocking=False):
            raise DocumentError(429, "structure_busy", "A local structure pass is in progress.")
        try:
            binding = self._verify(args)
            generation = args[3]
            with self.store.connect() as con:
                original, _, current = self._context(con, *args)
                self._same(binding, current)
                existing = con.execute("SELECT binding FROM document_structures WHERE generation_id=?", (generation,)).fetchone()
                if existing and existing[0] == binding:
                    return self._view(con, args, 0, 20, None)

                def pages():
                    cursor = con.execute("SELECT page_index,pdf_label,text,status,content_sha256 FROM document_extraction_pages "
                                         "WHERE generation_id=? ORDER BY page_index", (generation,))
                    return (self._page_matches(page) for page in cursor)

                try:
                    items, warnings = classify(pages, original)
                except ValueError as error:
                    if str(error) != "structure_capacity":
                        raise
                    raise conflict("structure_capacity", "The filing exceeds the supported structure index limit.") from error
            records = [(generation, item.ordinal, item.page_number-1, item.model_dump_json(exclude_none=True)) for item in items]
            if sum(len(row[3].encode()) for row in records) > 4 * 1024**2:
                raise conflict("structure_capacity", "The structure results exceed the local size limit.")
            self._same(binding, self._verify(args))
            with self.store.connect(write=True) as con:
                _, _, current = self._context(con, *args)
                self._same(binding, current)
                # Another service process can publish this exact binding during the read pass.
                existing = con.execute("SELECT binding FROM document_structures WHERE generation_id=?", (generation,)).fetchone()
                if not existing or existing[0] != binding:
                    con.execute("DELETE FROM document_structures WHERE generation_id=?", (generation,))
                    con.execute("INSERT INTO document_structures VALUES (?,?,?,?,?,?)",
                                (generation, binding, METHOD, timestamp(), len(items), json.dumps(warnings)))
                    con.executemany("INSERT INTO document_structure_items(generation_id,ordinal,page_index,payload) VALUES (?,?,?,?)", records)
            return self.get(args)
        finally:
            self.slot.release()

    def _view(self, con, args, after, limit, page):
        original, job, binding = self._context(con, *args)
        saved = con.execute("SELECT * FROM document_structures WHERE generation_id=?", (job["id"],)).fetchone()
        state = "not_generated" if saved is None else "ready" if saved["binding"] == binding else "stale"
        items = []
        if state == "ready":
            where = "generation_id=? AND ordinal>?"
            params = [job["id"], after]
            if page is not None:
                where += " AND page_index=?"
                params.append(page-1)
            rows = con.execute("SELECT * FROM document_structure_items WHERE " + where + " ORDER BY ordinal LIMIT ?",
                               (*params, limit+1)).fetchall()
            checked = {}
            supported_cells = {}
            for row in rows[:limit]:
                item = StructureItem.model_validate_json(row["payload"])
                index = row["page_index"]
                if index not in checked:
                    checked[index] = self._page_matches(con.execute("SELECT page_index,pdf_label,status,text,content_sha256 FROM document_extraction_pages "
                        "WHERE generation_id=? AND page_index=?", (job["id"], index)).fetchone())
                page_row = checked[index]
                spans = [item.source, *(preview.token for preview in item.raw_previews)]
                if item.amount:
                    spans.extend((item.amount.row, item.amount.column, item.amount.basis, item.amount.units))
                if (item.page_digest != page_row["content_sha256"] or item.page_number != index+1
                        or item.ordinal != row["ordinal"] or any(span.start < 0 or span.end <= span.start or span.end > len(page_row["text"])
                            or page_row["text"][span.start:span.end] != span.text for span in spans)
                        or (item.kind == "cell") != (item.amount is not None)):
                    raise conflict("structure_location_mismatch", "The evidence location does not reconcile with its source page.")
                if item.amount is not None:
                    if index not in supported_cells:
                        page_items, _ = classify(lambda: iter((page_row,)), original)
                        supported_cells[index] = {candidate.source.start: candidate
                                                  for candidate in page_items if candidate.amount}
                    expected = supported_cells[index].get(item.source.start)
                    if (expected is None or item.parent != item.amount.table_id or item.source != expected.source
                            or item.assessment != expected.assessment or item.classification != expected.classification
                            or item.amount != expected.amount.model_copy(update={"table_id": item.parent})):
                        raise conflict("structure_location_mismatch", "The value no longer matches its source row and period.")
                item.reviewed_at, item.rationale = row["reviewed_at"], row["rationale"]
                items.append(item)
        return dict(workspace=job["workspace"], issuer_id=job["issuer_id"], series_id=job["series_id"],
            version=job["version"], sha256=job["sha256"], generation_id=job["id"], config_hash=job["config_hash"],
            manifest_sha256=job["manifest_sha256"], scope_review=original["review"], engine_version=job["engine_version"],
            method=METHOD, binding=binding,
            temporal_mode="operative_at_cutoff" if args[-1] else "filing_inspection",
            as_of=args[-1].isoformat() if args[-1] else None, state=state, page_count=job["page_count"],
            native_pages=job["text_pages"], review_pages=job["review_pages"], scan_pages=job["scan_pages"],
            empty_pages=job["empty_pages"], failed_pages=job["failed_pages"], item_count=saved["item_count"] if state=="ready" else 0,
            warnings=json.loads(saved["warnings"]) if state=="ready" else [], items=items,
            next_after=items[-1].ordinal if state=="ready" and len(rows)>limit else None)

    def get(self, args, after=0, limit=20, page=None):
        binding = self._verify(args)
        with self.store.connect() as con:
            view = self._view(con, args, after, limit, page)
            self._same(binding, view["binding"])
            return view

    def review(self, args, ordinal, request):
        binding = self._verify(args)
        self._same(binding, request.binding)
        with self.store.connect(write=True) as con:
            view = self._view(con, args, ordinal-1, 1, None)
            self._same(binding, view["binding"])
            if not view["items"] or view["items"][0].ordinal != ordinal:
                raise missing()
            item = view["items"][0]
            if item.assessment == "ambiguous":
                raise conflict("structure_withheld", "This location has insufficient support for evidence admission.")
            if item.reviewed_at:
                raise conflict("structure_already_reviewed", "This source location already has a recorded review.")
            con.execute("UPDATE document_structure_items SET reviewed_at=?,rationale=? WHERE generation_id=? AND ordinal=?",
                        (timestamp(), request.rationale, args[3], ordinal))
            return self._view(con, args, ordinal-1, 1, None)
