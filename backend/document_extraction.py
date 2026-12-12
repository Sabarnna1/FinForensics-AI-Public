"""Durable local extraction queue and scoped generation access."""

import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Event, Thread
import time
from uuid import uuid4

from .document_storage import DocumentError
from .document_store import VERSION_WHERE, conflict, missing, timestamp
from .extraction_contracts import WorkerPage
from .pdf_text_worker import CONFIG, CONFIG_HASH
from .store_schema import EXTRACTION_VERSION


QUEUE_LIMIT = 4
GENERATION_LIMIT = 8
WORKSPACE_GENERATIONS = 1024
PAGE_QUOTA = 100_000
TEXT_QUOTA = 256 * 1024**2
WIRE_LINE_LIMIT = 1_000_000
WORKER_RESULTS = {"worker_unavailable", "engine_changed", "original_mismatch", "invalid_original", "resource_limit"}


class ExtractionStopped(Exception):
    def __init__(self, code):
        self.code = code


def revoke_extractions(con, key):
    # Keep a running reservation until the process is stopped by its supervisor.
    con.execute("DELETE FROM document_extractions" + VERSION_WHERE + " AND state <> 'running'", key)
    con.execute("DELETE FROM document_extraction_pages WHERE generation_id IN "
                "(SELECT id FROM document_extractions" + VERSION_WHERE + ")", key)
    con.execute("UPDATE document_extractions SET error_code='cancel_requested', text_bytes=0" + VERSION_WHERE, key)


class DocumentExtraction:
    def __init__(self, store):
        self.store = store
        self.stop = Event()
        self.wake = Event()

    def start(self):
        self.stop.clear()
        thread = Thread(target=self._serve, name="local-pdf-extraction", daemon=True)
        thread.start()
        return thread

    def _serve(self):
        if self.store.repository.schema_version < EXTRACTION_VERSION:
            return
        while not self.stop.is_set():
            self.wake.clear()
            try:
                if job := self._claim():
                    self._run(job)
                    continue
            except DocumentError:
                pass  # A transient database outage leaves the durable job/lease intact.
            self.wake.wait(1)

    def _scope(self, con, case_id, series_id, filing_version):
        if self.store.repository.schema_version < EXTRACTION_VERSION:
            raise conflict("extraction_migration_required", "Native extraction requires the explicit local SQLite v4 migration.")
        scope, _, _ = self.store.scope_for(con, case_id, series_id)
        key = (*scope, filing_version)
        source = self.store.version(con, key)
        if source["deleted_at"]:
            raise missing()
        return key, source

    @staticmethod
    def _generation(con, key, generation):
        row = con.execute("SELECT * FROM document_extractions" + VERSION_WHERE + " AND id=?", (*key, generation)).fetchone()
        if row is None:
            raise missing()
        return row

    @staticmethod
    def _summary(row):
        return {**dict(row), "attempted": row["processed"], "successfully_processed": row["processed"] - row["failed_pages"],
                "coverage": row["text_pages"] / row["page_count"], "config": json.loads(row["config_json"]),
                "unprocessed_pages": row["page_count"] - row["processed"], "warnings": json.loads(row["warnings_json"])}

    def list(self, case_id, series_id, filing_version):
        with self.store.connect() as con:
            key, _ = self._scope(con, case_id, series_id, filing_version)
            rows = con.execute("SELECT * FROM document_extractions" + VERSION_WHERE + " ORDER BY created_at DESC,id DESC", key).fetchall()
            return [self._summary(row) for row in rows]

    def detail(self, case_id, series_id, filing_version, generation):
        with self.store.connect() as con:
            key, _ = self._scope(con, case_id, series_id, filing_version)
            return self._summary(self._generation(con, key, generation))

    def enqueue(self, case_id, series_id, filing_version, reextract=False):
        with self.store.connect(write=True) as con:
            key, source = self._scope(con, case_id, series_id, filing_version)
            existing = con.execute("SELECT * FROM document_extractions" + VERSION_WHERE
                                   + " AND state IN ('queued','running')", key).fetchone()
            if existing:
                return self._summary(existing)
            engine_version = version("pypdf")
            if not reextract:
                existing = con.execute("SELECT * FROM document_extractions" + VERSION_WHERE
                                       + " AND engine_version=? AND config_hash=? ORDER BY created_at DESC,id DESC LIMIT 1",
                                       (*key, engine_version, CONFIG_HASH)).fetchone()
                if existing:
                    return self._summary(existing)
            if con.execute("SELECT count(*) FROM document_extractions" + VERSION_WHERE, key).fetchone()[0] >= GENERATION_LIMIT:
                raise conflict("extraction_generation_limit", "This filing has reached the local extraction history limit.")
            if con.execute("SELECT count(*) FROM document_extractions").fetchone()[0] >= WORKSPACE_GENERATIONS:
                raise conflict("extraction_generation_limit", "The local workspace has reached its extraction history limit.")
            if con.execute("SELECT count(*) FROM document_extractions WHERE state='queued'").fetchone()[0] >= QUEUE_LIMIT:
                raise DocumentError(429, "extraction_queue_full", "The local extraction queue is full.")
            if source["page_count"] > CONFIG["max_pages"]:
                raise conflict("extraction_page_limit", "The registered PDF exceeds the native extraction page limit.")
            id_ = uuid4().hex
            con.execute("""INSERT INTO document_extractions
                (id, workspace, issuer_id, series_id, version, sha256, engine_version, config_hash, config_json, state, page_count, created_at)
                VALUES (?,?,?,?,?,?,?,?,?,'queued',?,?)""",
                (id_, *key, source["sha256"], engine_version, CONFIG_HASH, json.dumps(CONFIG, sort_keys=True),
                 source["page_count"], timestamp()))
            result = self._summary(self._generation(con, key, id_))
        self.wake.set()
        return result

    def cancel(self, case_id, series_id, filing_version, generation):
        with self.store.connect(write=True) as con:
            key, _ = self._scope(con, case_id, series_id, filing_version)
            row = self._generation(con, key, generation)
            if row["state"] == "queued":
                con.execute("UPDATE document_extractions SET state='cancelled',finished_at=? WHERE id=?", (timestamp(), generation))
            elif row["state"] == "running":
                con.execute("UPDATE document_extractions SET error_code='cancel_requested' WHERE id=?", (generation,))
            else:
                raise conflict("extraction_not_pending", "Only queued and running extractions can be cancelled.")
            return self._summary(self._generation(con, key, generation))

    def activate(self, case_id, series_id, filing_version, generation):
        with self.store.connect() as con:
            key, source = self._scope(con, case_id, series_id, filing_version)
            row = self._generation(con, key, generation)
            if row["state"] != "completed" or row["failed_pages"] or not row["text_pages"]:
                raise conflict("extraction_not_activatable", "Activation needs a completed pass with native text and no failed pages.")
            for page in con.execute("SELECT text,content_sha256 FROM document_extraction_pages WHERE generation_id=?", (generation,)):
                if hashlib.sha256(page["text"].encode()).hexdigest() != page["content_sha256"]:
                    raise conflict("extraction_page_mismatch", "A saved page did not match its content fingerprint.")
        self._verify_original(source)
        with self.store.connect(write=True) as con:
            key, _ = self._scope(con, case_id, series_id, filing_version)
            row = self._generation(con, key, generation)
            manifest = self._manifest(con, row)
            if not manifest or manifest != row["manifest_sha256"]:
                raise conflict("extraction_manifest_mismatch", "The extraction manifest could not be verified.")
            if row["active"]:
                return self._summary(row)
            con.execute("UPDATE document_extractions SET active=0" + VERSION_WHERE + " AND active=1", key)
            con.execute("UPDATE document_extractions SET active=1,last_activated_at=? WHERE id=?", (timestamp(), generation))
            return self._summary(self._generation(con, key, generation))

    def _verify_original(self, source):
        try:
            with self.store.storage.open_verified(self.store.storage.original_path(source["sha256"]),
                                                  source["sha256"], source["byte_count"]):
                pass
        except (DocumentError, OSError) as error:
            raise conflict("extraction_original_mismatch", "The registered original could not be verified.") from error

    def page(self, case_id, series_id, filing_version, generation, number):
        with self.store.connect() as con:
            key, original = self._scope(con, case_id, series_id, filing_version)
            source = self._generation(con, key, generation)
            row = con.execute("SELECT * FROM document_extraction_pages WHERE generation_id=? AND page_index=?",
                              (generation, number - 1)).fetchone()
            if row is None:
                raise DocumentError(404, "extraction_page_unavailable", "This physical page has no recorded result in that generation.")
            native = row["text"]
            if hashlib.sha256(native.encode()).hexdigest() != row["content_sha256"]:
                raise conflict("extraction_page_mismatch", "The saved page did not match its content fingerprint.")
        # Hash outside SQLite and recheck custody in case the filing was revoked during verification.
        self._verify_original(original)
        with self.store.connect() as con:
            self._scope(con, case_id, series_id, filing_version)
        return {**dict(source), **dict(row), "page_number": number, "warnings": json.loads(row["warnings"]),
                "normalized_text": native.replace("\r\n", "\n").replace("\r", "\n"), "word_count": len(native.split())}

    def pages(self, case_id, series_id, filing_version, generation, after, limit):
        with self.store.connect() as con:
            key, _ = self._scope(con, case_id, series_id, filing_version)
            self._generation(con, key, generation)
            rows = con.execute("""SELECT page_index+1 AS page_number,pdf_label,status,char_count,warnings
                FROM document_extraction_pages WHERE generation_id=? AND page_index>=?
                ORDER BY page_index LIMIT ?""", (generation, after, limit + 1)).fetchall()
            return {"pages": [{**dict(row), "warnings": json.loads(row["warnings"])} for row in rows[:limit]],
                    "next_after": rows[limit - 1]["page_number"] if len(rows) > limit else None}

    def _claim(self):
        with self.store.connect() as con:
            pending = con.execute("SELECT 1 FROM document_extractions WHERE state IN ('queued','running') LIMIT 1").fetchone()
        if not pending:
            return None
        with self.store.connect(write=True) as con:
            now = int(time.time())
            con.execute("""DELETE FROM document_extractions AS e WHERE state='running' AND lease_until<=?
                AND EXISTS (SELECT 1 FROM filing_versions v WHERE (v.workspace,v.issuer_id,v.series_id,v.version)
                =(e.workspace,e.issuer_id,e.series_id,e.version) AND v.deleted_at IS NOT NULL)""", (now,))
            con.execute("""UPDATE document_extractions SET state='failed',finished_at=?,lease_until=NULL,error_code='interrupted'
                WHERE state='running' AND lease_until<=?""", (timestamp(), now))
            if con.execute("SELECT 1 FROM document_extractions WHERE state='running'").fetchone():
                return None
            row = con.execute("""SELECT e.*,b.byte_count FROM document_extractions e
                JOIN document_blobs b USING(workspace,issuer_id,sha256)
                WHERE e.state='queued' ORDER BY e.created_at,e.id LIMIT 1""").fetchone()
            if row is not None:
                con.execute("UPDATE document_extractions SET state='running', started_at=?,lease_until=? WHERE id=?",
                            (timestamp(), now + CONFIG["wall_seconds"] + 30, row["id"]))
            return row

    def _check_running(self, generation):
        with self.store.connect() as con:
            row = con.execute("SELECT state,error_code FROM document_extractions WHERE id=?", (generation,)).fetchone()
            return row is not None and row["state"] == "running" and row["error_code"] is None

    def _save_pages(self, generation, rows):
        size = sum(len(row.text.encode()) for row in rows)
        with self.store.connect(write=True) as con:
            job = con.execute("SELECT state,error_code,processed,text_bytes,warnings_json FROM document_extractions WHERE id=?", (generation,)).fetchone()
            if job is None or job["state"] != "running" or job["error_code"]:
                raise ExtractionStopped("cancelled")
            total_bytes, total_pages = con.execute("SELECT total(text_bytes),total(processed) FROM document_extractions").fetchone()
            if (job["text_bytes"] + size > CONFIG["max_output_bytes"]
                    or total_bytes + size > TEXT_QUOTA or total_pages + len(rows) > PAGE_QUOTA):
                raise ExtractionStopped("output_quota")
            if rows[0].page_index != job["processed"]:
                raise ExtractionStopped("invalid_worker_output")
            con.executemany("""INSERT INTO document_extraction_pages VALUES (?,?,?,?,?,?,?,?,?,?)""",
                [(generation, row.page_index, row.pdf_label, row.status, row.text, hashlib.sha256(row.text.encode()).hexdigest(),
                  len(row.text), json.dumps(row.warnings), row.processed_at.isoformat(), row.elapsed_ms) for row in rows])
            counts = [sum(row.status == status for row in rows) for status in ("native", "needs_review", "suspected_scan", "empty", "failed")]
            warnings = sorted(set(json.loads(job["warnings_json"])) | {flag for row in rows for flag in row.warnings})
            con.execute("""UPDATE document_extractions SET processed=processed+?,text_pages=text_pages+?,review_pages=review_pages+?,
                scan_pages=scan_pages+?,empty_pages=empty_pages+?,failed_pages=failed_pages+?,text_bytes=text_bytes+?,warnings_json=? WHERE id=?""",
                (len(rows), *counts, size, json.dumps(warnings), generation))

    def _run(self, job):
        generation = job["id"]
        try:
            result = self._process(job)
        except ExtractionStopped as error:
            result = error.code
        except (DocumentError, OSError, ValueError):
            result = "worker_failed"
        with self.store.connect(write=True) as con:
            row = con.execute("""SELECT e.*,v.deleted_at FROM document_extractions e
                JOIN filing_versions v USING(workspace,issuer_id,series_id,version)
                WHERE e.id=? AND e.state='running'""", (generation,)).fetchone()
            if row is None:
                return
            if row["deleted_at"]:
                con.execute("DELETE FROM document_extractions WHERE id=?", (generation,))
                return
            if row["error_code"] == "cancel_requested":
                result = "cancelled"
            manifest = self._manifest(con, row) if result == "completed" else None
            if result == "completed" and not manifest:
                result = "invalid_worker_output"
            state = result if result in {"completed", "cancelled"} else "failed"
            con.execute("""UPDATE document_extractions SET state=?,finished_at=?,lease_until=NULL,
                error_code=?,manifest_sha256=? WHERE id=?""",
                (state, timestamp(), None if state == "completed" else result, manifest, generation))

    @staticmethod
    def _manifest(con, row):
        identity = [row[key] for key in ("workspace", "issuer_id", "series_id", "version", "sha256",
                                        "engine_version", "config_hash", "config_json", "page_count")]
        pages = [tuple(page) for page in con.execute("""SELECT page_index,pdf_label,status,content_sha256,char_count,warnings,
            processed_at,elapsed_ms
            FROM document_extraction_pages WHERE generation_id=? ORDER BY page_index""", (row["id"],))]
        if (len(pages) != row["page_count"] or len(pages) != row["processed"]
                or any(index != page[0] for index, page in enumerate(pages))
                or hashlib.sha256(row["config_json"].encode()).hexdigest() != row["config_hash"]):
            return None
        for status, counter in (("native", "text_pages"), ("needs_review", "review_pages"), ("suspected_scan", "scan_pages"),
                                ("empty", "empty_pages"), ("failed", "failed_pages")):
            if sum(page[2] == status for page in pages) != row[counter]:
                return None
        return hashlib.sha256(json.dumps([identity, pages], ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()

    def _process(self, job):
        if job["config_hash"] != CONFIG_HASH:
            return "config_changed"
        path = self.store.storage.original_path(job["sha256"])
        worker = Path(__file__).with_name("pdf_text_worker.py").resolve()
        env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG") if key in os.environ}
        command = [sys.executable, "-I", "-B", str(worker), str(path), job["sha256"], str(job["byte_count"]),
                   str(job["page_count"]), job["engine_version"]]
        done = Event()
        stopped = []
        with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as process:
            def supervise():
                deadline = time.monotonic() + CONFIG["wall_seconds"]
                while not done.wait(0.5):
                    try:
                        reason = ("interrupted" if self.stop.is_set() else "wall_limit" if time.monotonic() >= deadline
                                  else None if self._check_running(job["id"]) else "cancelled")
                    except DocumentError:
                        reason = "storage_unavailable"
                    if reason:
                        stopped.append(reason)
                        if process.poll() is None:
                            process.kill()
                        return

            watcher = Thread(target=supervise, name="pdf-worker-watchdog", daemon=True)
            watcher.start()
            try:
                result, batch, index = None, [], 0
                while line := process.stdout.readline(WIRE_LINE_LIMIT + 1):
                    if result or len(line) > WIRE_LINE_LIMIT or not line.endswith(b"\n"):
                        raise ExtractionStopped("invalid_worker_output")
                    record = json.loads(line)
                    if isinstance(record, dict) and set(record) == {"result"}:
                        result = record["result"]
                        if result not in WORKER_RESULTS | {"completed"}:
                            raise ExtractionStopped("invalid_worker_output")
                        continue
                    page = WorkerPage.model_validate(record)
                    if page.page_index != index or index >= job["page_count"]:
                        raise ExtractionStopped("invalid_worker_output")
                    index += 1
                    batch.append(page)
                    if index == 1 or len(batch) >= 4:
                        self._save_pages(job["id"], batch)
                        batch.clear()
                code = process.wait()
                if stopped:
                    return stopped[0]
                if batch:
                    self._save_pages(job["id"], batch)
                return result if code == 0 and result else "wall_limit" if code == 124 else "worker_terminated"
            finally:
                done.set()
                if process.poll() is None:
                    process.kill()
                watcher.join()
