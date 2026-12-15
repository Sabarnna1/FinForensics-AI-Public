"""Scoped local filing registry and the SQLite/original-file transaction boundary."""

import hashlib
import os
import re
import time
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from unicodedata import normalize
from uuid import uuid4

from pydantic import ValidationError

from .document_contracts import FilingDetail
from .document_storage import DocumentError, DocumentStorage, display_filename, storage_error
from .document_timeline import resolve_operative
from .store_schema import DOCUMENT_VERSION, EXTRACTION_VERSION, DatabaseError, sqlite

WORKSPACE = "local"
MAX_VERSIONS = 40
MAX_EVENTS = 160
MAX_SCOPE_REVIEWS = 20
VERSION_SELECT = """SELECT v.*, b.byte_count, b.page_count,
    r.review, r.reviewed_at, r.fiscal_start, r.fiscal_end, r.reporting_basis, r.currency
    FROM filing_versions v JOIN document_blobs b USING (workspace, issuer_id, sha256)
    JOIN filing_scope_reviews r USING (workspace, issuer_id, series_id, version)
    WHERE v.workspace=? AND v.issuer_id=? AND v.series_id=?
    AND r.review = (SELECT MAX(review) FROM filing_scope_reviews
        WHERE (workspace, issuer_id, series_id, version)=(v.workspace, v.issuer_id, v.series_id, v.version))"""
SERIES_WHERE = " WHERE workspace=? AND issuer_id=? AND series_id=?"
VERSION_WHERE = SERIES_WHERE + " AND version=?"
SCOPE_FIELDS = ("fiscal_start", "fiscal_end", "reporting_basis", "currency")


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def missing():
    return DocumentError(404, "document_not_found", "No document is available in this case scope.")


def conflict(code, message):
    return DocumentError(409, code, message)


def filing_identity(row):
    return {"label": row["label"], "document_type": row["document_type"]}


class DocumentStore:
    def __init__(self, repository, limits):
        self.repository = repository
        self.storage = DocumentStorage(repository.path, limits)
        self.limits = limits

    @contextmanager
    def connect(self, *, write=False):
        try:
            self.repository.initialize()
            if self.repository.schema_version < DOCUMENT_VERSION:
                raise DocumentError(409, "document_migration_required", "Documents require the explicit local SQLite v3 migration.")
            with closing(self.repository.connect()) as con, con:
                con.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield con
        except (sqlite.Error, OSError, DatabaseError, ValidationError) as error:
            raise storage_error() from error

    @staticmethod
    def issuer(con, case_id, *, required=True):
        row = con.execute("""SELECT i.issuer_id, i.legal_name FROM document_case_issuers c
            JOIN document_issuers i USING (workspace, issuer_id) WHERE c.workspace=? AND c.case_id=?""",
                          (WORKSPACE, case_id)).fetchone()
        if row:
            return dict(row)
        if con.execute("SELECT 1 FROM companies WHERE id=?", (case_id,)).fetchone() is None:
            raise missing()
        if required:
            raise conflict("issuer_review_required", "Confirm the legal issuer for this saved case before registering documents.")
        return None

    def link_issuer(self, case_id, request):
        with self.connect(write=True) as con:
            existing = self.issuer(con, case_id, required=False)
            if existing:
                raise conflict("issuer_already_linked", "This saved case already has a confirmed legal issuer.")
            if request.related_case:
                issuer = self.issuer(con, request.related_case)
            else:
                issuer = {"issuer_id": uuid4().hex, "legal_name": request.legal_name}
                con.execute("INSERT INTO document_issuers (workspace, issuer_id, legal_name) VALUES (?, ?, ?)",
                            (WORKSPACE, issuer["issuer_id"], issuer["legal_name"]))
            con.execute("INSERT INTO document_case_issuers (workspace, case_id, issuer_id) VALUES (?, ?, ?)",
                        (WORKSPACE, case_id, issuer["issuer_id"]))
            return issuer

    def scope_for(self, con, case_id, series_id):
        issuer = self.issuer(con, case_id)
        scope = (WORKSPACE, issuer["issuer_id"], series_id)
        series = con.execute("SELECT * FROM filing_series" + SERIES_WHERE, scope).fetchone()
        if series is None:
            raise missing()
        return scope, issuer, series

    @staticmethod
    def version(con, key):
        row = con.execute(VERSION_SELECT + " AND v.version=?", key).fetchone()
        if row is None:
            raise missing()
        return row

    def version_view(self, con, row):
        value = dict(row)
        value["scope"] = {key: value[key] for key in ("review", "reviewed_at", *SCOPE_FIELDS)}
        value["status"] = "deleted" if row["deleted_at"] else "registered"
        status = "revoked" if row["deleted_at"] else "pending"
        if status == "pending" and self.repository.schema_version >= EXTRACTION_VERSION:
            key = tuple(row[field] for field in ("workspace", "issuer_id", "series_id", "version"))
            result = con.execute("SELECT state,active FROM document_extractions" + VERSION_WHERE
                                 + " ORDER BY active DESC,created_at DESC,id DESC LIMIT 1", key).fetchone()
            if result:
                status = "active" if result["active"] else result["state"]
        value["extraction_status"] = status
        return value

    @staticmethod
    def events(con, scope, version=None):
        query = "SELECT * FROM publication_events" + SERIES_WHERE
        if version is not None:
            query += " AND version=?"
            scope = (*scope, version)
        return list(con.execute(query + " ORDER BY event_id", scope))

    def list(self, case_id, limit, after):
        with self.connect() as con:
            issuer = self.issuer(con, case_id, required=False)
            rows = [] if issuer is None else con.execute("""SELECT * FROM filing_series
                WHERE workspace=? AND issuer_id=? AND series_id>? ORDER BY series_id LIMIT ?""",
                (WORKSPACE, issuer["issuer_id"], after or "", limit + 1)).fetchall()
            filings = []
            for series in rows[:limit]:
                scope = (WORKSPACE, series["issuer_id"], series["series_id"])
                latest = con.execute(VERSION_SELECT + " ORDER BY v.version DESC LIMIT 1", scope).fetchone()
                filings.append({**filing_identity(series), "series_id": series["series_id"], "latest_registered": self.version_view(con, latest)})
            return {"issuer": issuer, "filings": filings, "next_after": rows[limit - 1]["series_id"] if len(rows) > limit else None,
                    "max_file_bytes": self.limits.file_bytes}

    def history(self, case_id, series_id):
        with self.connect() as con:
            scope, _, series = self.scope_for(con, case_id, series_id)
            rows = con.execute(VERSION_SELECT + " ORDER BY v.version DESC", scope)
            return {**filing_identity(series), "versions": [self.version_view(con, row) for row in rows]}

    def _detail(self, con, case_id, series_id, version):
        scope, issuer, series = self.scope_for(con, case_id, series_id)
        filing = self.version_view(con, self.version(con, (*scope, version)))
        reviews = con.execute("SELECT review, reviewed_at, fiscal_start, fiscal_end, reporting_basis, currency "
                              "FROM filing_scope_reviews" + VERSION_WHERE + " ORDER BY review", (*scope, version))
        return FilingDetail.model_validate({**filing_identity(series), "issuer": issuer, "filing": filing,
            "scope_history": [dict(row) for row in reviews], "events": [dict(row) for row in self.events(con, scope, version)]})

    def detail(self, case_id, series_id, version):
        with self.connect() as con:
            return self._detail(con, case_id, series_id, version)

    def operative(self, case_id, series_id, as_of):
        with self.connect() as con:
            scope, _, _ = self.scope_for(con, case_id, series_id)
            state, row = resolve_operative(list(con.execute(VERSION_SELECT, scope)), self.events(con, scope), as_of)
            return {"as_of": as_of, "state": state, "filing": self.version_view(con, row) if row else None}

    def stage(self, case_id, filename, stream):
        filename = display_filename(filename)
        with self.connect() as con:
            self.issuer(con, case_id)
        self.expire()
        upload_id = uuid4().hex
        with self.storage.stage(stream, upload_id) as (sha, size, pages):
            with self.connect(write=True) as con:
                issuer = self.issuer(con, case_id)
                count = con.execute("SELECT count(*) FROM document_uploads WHERE workspace=?", (WORKSPACE,)).fetchone()[0]
                if count >= self.limits.stages:
                    raise DocumentError(429, "document_stage_capacity", "Confirm or discard a staged PDF before uploading another.")
                owner = con.execute("SELECT issuer_id FROM document_blobs WHERE workspace=? AND sha256=?", (WORKSPACE, sha)).fetchone()
                if owner and owner["issuer_id"] != issuer["issuer_id"]:
                    raise conflict("document_issuer_conflict", "These original bytes are already bound to a different confirmed issuer.")
                registered = con.execute("""SELECT series_id, version FROM filing_versions
                    WHERE workspace=? AND issuer_id=? AND sha256=? AND deleted_at IS NULL
                    ORDER BY series_id, version LIMIT 20""", (WORKSPACE, issuer["issuer_id"], sha)).fetchall()
                uploaded_at, expires_at = timestamp(), int(time.time()) + self.limits.stage_seconds
                con.execute("""INSERT INTO document_uploads (upload_id, workspace, case_id, sha256, byte_count, page_count,
                    display_filename, uploaded_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (upload_id, WORKSPACE, case_id, sha, size, pages, filename, uploaded_at, expires_at))
            return {"upload_id": upload_id, "display_filename": filename, "sha256": sha, "byte_count": size,
                    "page_count": pages, "uploaded_at": uploaded_at, "expires_at": expires_at,
                    "existing_registrations": [dict(row) for row in registered]}

    def discard(self, case_id, upload_id):
        with self.connect(write=True) as con:
            self.issuer(con, case_id)
            removed = con.execute("DELETE FROM document_uploads WHERE workspace=? AND case_id=? AND upload_id=?",
                                  (WORKSPACE, case_id, upload_id)).rowcount
        if removed:
            self.storage.remove(self.storage.staged_path(upload_id))

    def register(self, case_id, request):
        with self.connect(write=True) as con:
            issuer = self.issuer(con, case_id)
            row = con.execute("SELECT * FROM document_uploads WHERE workspace=? AND case_id=? AND upload_id=? AND expires_at>?",
                              (WORKSPACE, case_id, request.upload_id, int(time.time()))).fetchone()
            if row is None:
                raise DocumentError(410, "document_stage_expired", "This staged PDF is unavailable, expired or already registered.")
            scope = self._registration_series(con, issuer["issuer_id"], request)
            sha, size, pages = (row[key] for key in ("sha256", "byte_count", "page_count"))
            if con.execute("SELECT 1 FROM filing_versions" + SERIES_WHERE + " AND sha256=? AND deleted_at IS NULL", (*scope, sha)).fetchone():
                raise conflict("duplicate_filing", "These exact bytes already have an active version in this filing series.")
            blob = con.execute("SELECT * FROM document_blobs WHERE workspace=? AND sha256=?", (WORKSPACE, sha)).fetchone()
            if blob and blob["issuer_id"] != issuer["issuer_id"]:
                raise conflict("document_issuer_conflict", "These original bytes are already bound to a different confirmed issuer.")
            if blob and (blob["byte_count"], blob["page_count"]) != (size, pages):
                raise storage_error()
            con.execute("""INSERT INTO document_blobs (workspace, issuer_id, sha256, byte_count, page_count) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(workspace, sha256) DO UPDATE SET purged_at=NULL""", (WORKSPACE, issuer["issuer_id"], sha, size, pages))
            version = (request.supersedes or 0) + 1
            key = (*scope, version)
            con.execute("""INSERT INTO filing_versions (workspace, issuer_id, series_id, version, supersedes, version_kind,
                sha256, display_filename, uploaded_at, registered_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (*key, request.supersedes, request.version_kind, sha, row["display_filename"], row["uploaded_at"], timestamp()))
            self._insert_scope_review(con, key, 1, request.scope)
            self._append_event(con, key, "publish", request.publication)
            self.storage.install(request.upload_id, sha, size)
            con.execute("DELETE FROM document_uploads WHERE upload_id=?", (request.upload_id,))
            detail = self._detail(con, case_id, scope[2], version)
        self.storage.remove(self.storage.staged_path(request.upload_id))
        return detail

    def _registration_series(self, con, issuer_id, request):
        if request.filing:
            label, kind = request.filing.label, request.filing.document_type
            normalized = normalize("NFKC", " ".join(label.split())).casefold()
            if con.execute("SELECT 1 FROM filing_series WHERE workspace=? AND issuer_id=? AND document_type=? AND label_key=?",
                           (WORKSPACE, issuer_id, kind, normalized)).fetchone():
                raise conflict("filing_series_exists", "This filing series already exists. Select it to register a reviewed replacement.")
            scope = (WORKSPACE, issuer_id, uuid4().hex)
            con.execute("INSERT INTO filing_series (workspace, issuer_id, series_id, document_type, label, label_key) VALUES (?, ?, ?, ?, ?, ?)",
                        (*scope, kind, label, normalized))
            return scope
        scope = (WORKSPACE, issuer_id, request.series_id)
        latest = con.execute("SELECT max(version) FROM filing_versions" + SERIES_WHERE, scope).fetchone()[0]
        if latest is None:
            raise missing()
        if latest != request.supersedes:
            raise conflict("conflicting_filing_version", "Review the latest registered version before registering a replacement.")
        if latest >= MAX_VERSIONS:
            raise conflict("filing_version_limit", "This filing series has reached the local version limit.")
        self._check_fiscal_end(con, scope, request.scope.fiscal_end)
        return scope

    @staticmethod
    def _check_fiscal_end(con, scope, fiscal_end, *, excluding=None):
        if fiscal_end is None:
            return
        kind = con.execute("SELECT document_type FROM filing_series" + SERIES_WHERE, scope).fetchone()[0]
        if kind in ("annual_report", "financial_statement"):
            for row in con.execute(VERSION_SELECT, scope):
                if row["version"] != excluding and not row["deleted_at"] and row["fiscal_end"] not in (None, fiscal_end.isoformat()):
                    raise conflict("incompatible_filing_period", "Use a distinct filing series for a different financial closing date.")

    @staticmethod
    def _insert_scope_review(con, key, review, scope):
        metadata = scope.model_dump(mode="json")
        con.execute("""INSERT INTO filing_scope_reviews (workspace, issuer_id, series_id, version, review, reviewed_at,
            fiscal_start, fiscal_end, reporting_basis, currency) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (*key, review, timestamp(), *(metadata[field] for field in SCOPE_FIELDS)))

    def correct_scope(self, case_id, series_id, version, request):
        with self.connect(write=True) as con:
            scope, _, _ = self.scope_for(con, case_id, series_id)
            key = (*scope, version)
            row = self.version(con, key)
            if row["deleted_at"]:
                raise missing()
            if request.expected_review is not None and row["review"] != request.expected_review:
                raise conflict("metadata_source_changed", "The reporting review changed. Reopen the filing before saving.")
            if request.metadata_generation is not None:
                if (self.repository.schema_version < EXTRACTION_VERSION or not con.execute(
                        "SELECT 1 FROM document_extractions" + VERSION_WHERE + " AND id=? AND active=1 AND state='completed'",
                        (*key, request.metadata_generation)).fetchone()):
                    raise conflict("metadata_source_changed", "The reviewed extraction changed. Request new metadata suggestions.")
                events = self.events(con, scope, version)
                if any(event["action"] == "withdraw" for event in events) and resolve_operative(
                        [row], events, datetime.now(timezone.utc).date())[0] != "operative":
                    raise conflict("filing_not_operative", "This filing is withdrawn or its reinstatement is unverified.")
            metadata = request.scope.model_dump(mode="json")
            if all(row[field] == metadata[field] for field in SCOPE_FIELDS):
                raise conflict("unchanged_filing_scope", "No reporting metadata changed.")
            if row["review"] >= MAX_SCOPE_REVIEWS:
                raise conflict("scope_review_limit", "This filing has reached the local metadata review limit.")
            self._check_fiscal_end(con, scope, request.scope.fiscal_end, excluding=version)
            self._insert_scope_review(con, key, row["review"] + 1, request.scope)
            return self._detail(con, case_id, series_id, version)

    def publication(self, case_id, series_id, version, request):
        with self.connect(write=True) as con:
            scope, _, _ = self.scope_for(con, case_id, series_id)
            key = (*scope, version)
            if self.version(con, key)["deleted_at"]:
                raise missing()
            self._append_event(con, key, request.action, request.publication, request.corrects_event, request.withdrawal_event)
            return self._detail(con, case_id, series_id, version)

    def _append_event(self, con, key, action, publication, corrects=None, withdrawal=None):
        scope, version = key[:3], key[3]
        events = self.events(con, scope)
        if len(events) >= MAX_EVENTS:
            raise conflict("publication_event_limit", "This filing series has reached the local publication-history limit.")
        same_version = {row["event_id"]: row for row in events if row["version"] == version}
        if corrects is not None:
            old = same_version.get(corrects)
            if old is None or old["action"] != action or any(row["corrects_event"] == corrects for row in same_version.values()):
                raise conflict("invalid_event_correction", "Correct a current event with the same filing version and action.")
        if withdrawal is not None:
            old = same_version.get(withdrawal)
            if old is None or old["action"] != "withdraw":
                raise conflict("invalid_reinstatement", "Reinstatement must refer to a withdrawal of this exact version.")
        receipt = publication.receipt or uuid4().hex
        digest = hashlib.sha256(receipt.encode()).hexdigest()
        if con.execute("SELECT 1 FROM publication_events WHERE workspace=? AND channel=? AND receipt_hash=?",
                       (WORKSPACE, publication.channel, digest)).fetchone():
            raise conflict("duplicate_publication_receipt", "This publication receipt is already recorded. Use a distinct correction reference when applicable.")
        data = publication.model_dump(mode="json")
        con.execute("""INSERT INTO publication_events (workspace, issuer_id, series_id, version, action, channel, receipt_hash,
            receipt, source, publication_date, available_on, effective_on, reviewed, recorded_at, corrects_event, withdrawal_event)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (*key, action, publication.channel, digest, publication.receipt, publication.source, data["publication_date"],
             data["available_on"], data["effective_on"], publication.reviewed, timestamp(), corrects, withdrawal))

    def original(self, case_id, series_id, version):
        with self.connect() as con:
            scope, _, _ = self.scope_for(con, case_id, series_id)
            row = self.version(con, (*scope, version))
            if row["deleted_at"]:
                raise missing()
            stream = self.storage.open_verified(self.storage.original_path(row["sha256"]), row["sha256"], row["byte_count"])
            return stream, row["display_filename"], row["byte_count"]

    def delete(self, case_id, series_id, version):
        with self.connect(write=True) as con:
            scope, _, _ = self.scope_for(con, case_id, series_id)
            key = (*scope, version)
            row = self.version(con, key)
            sha = row["sha256"]
            con.execute("UPDATE filing_versions SET deleted_at=COALESCE(deleted_at, ?), display_filename=NULL" + VERSION_WHERE,
                        (timestamp(), *key))
            con.execute("UPDATE publication_events SET receipt=NULL, source=NULL" + VERSION_WHERE, key)
            if self.repository.schema_version >= EXTRACTION_VERSION:
                from .document_extraction import revoke_extractions

                revoke_extractions(con, key)
        # Commit revocation before trying to unlink. Recheck references under the writer lock.
        try:
            with self.connect(write=True) as con:
                original = self._purge_blob(con, scope[1], sha)
        except DocumentError:
            original = "cleanup_pending"
        return {"series_id": series_id, "version": version, "status": "deleted", "original": original}

    def _purge_blob(self, con, issuer_id, sha):
        if con.execute("SELECT 1 FROM filing_versions WHERE workspace=? AND issuer_id=? AND sha256=? AND deleted_at IS NULL",
                       (WORKSPACE, issuer_id, sha)).fetchone():
            return "retained_for_other_filing"
        if not self.storage.remove(self.storage.original_path(sha)):
            return "cleanup_pending"
        con.execute("UPDATE document_blobs SET purged_at=? WHERE workspace=? AND issuer_id=? AND sha256=?",
                    (timestamp(), WORKSPACE, issuer_id, sha))
        return "removed"

    def expire(self):
        if not self.storage.root.exists() or self.repository.schema_version < DOCUMENT_VERSION:
            return 0
        with self.connect(write=True) as con:
            rows = con.execute("DELETE FROM document_uploads WHERE workspace=? AND expires_at<=? RETURNING upload_id",
                               (WORKSPACE, int(time.time()))).fetchall()
        for row in rows:
            self.storage.remove(self.storage.staged_path(row["upload_id"]))
        return len(rows)

    def cleanup(self, case_id):
        with self.connect() as con:
            self.issuer(con, case_id)
        expired = self.expire()
        originals, temporary = 0, 0
        with self.connect(write=True) as con:
            blobs = con.execute("""SELECT issuer_id, sha256 FROM document_blobs b WHERE workspace=? AND purged_at IS NULL
                AND NOT EXISTS (SELECT 1 FROM filing_versions v WHERE (v.workspace, v.issuer_id, v.sha256)=(b.workspace, b.issuer_id, b.sha256)
                    AND v.deleted_at IS NULL)""", (WORKSPACE,)).fetchall()
            for blob in blobs:
                originals += self._purge_blob(con, blob["issuer_id"], blob["sha256"]) == "removed"
            with os.scandir(self.storage.directory("originals")) as paths:
                for item in paths:
                    if re.fullmatch(r"[a-f0-9]{32}\.install", item.name):
                        temporary += self.storage.remove(self.storage.root / "originals" / item.name)
                    elif re.fullmatch(r"[a-f0-9]{64}\.pdf", item.name) and not con.execute(
                            "SELECT 1 FROM document_blobs WHERE workspace=? AND sha256=? AND purged_at IS NULL",
                            (WORKSPACE, item.name[:-4])).fetchone():
                        originals += self.storage.remove(self.storage.root / "originals" / item.name)
            with os.scandir(self.storage.directory("staging")) as paths:
                for item in paths:
                    if (re.fullmatch(r"[a-f0-9]{32}\.part", item.name) and item.is_file(follow_symlinks=False)
                            and item.stat(follow_symlinks=False).st_mtime < time.time() - self.limits.stage_seconds
                            and not con.execute("SELECT 1 FROM document_uploads WHERE upload_id=?", (item.name[:-5],)).fetchone()):
                        temporary += self.storage.remove(self.storage.root / "staging" / item.name)
        return {"expired_uploads": expired, "originals_removed": originals, "temporary_files_removed": temporary}
