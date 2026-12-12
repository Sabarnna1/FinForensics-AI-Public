"""Offline runtime, eligibility, storage and lifecycle tests for local dense ranking."""

from contextlib import closing
from importlib.metadata import PackageNotFoundError
from threading import Event
from time import monotonic

import numpy as np
import pytest

from backend import document_semantic, embedding_runtime
from backend.document_semantic import rank, vector_matrix
from backend.document_storage import DocumentError
from backend.embedding_runtime import EmbeddingRuntime, worker_error
from backend.embedding_worker import DIMENSION
from backend.store import Repository
from backend.store_schema import DatabaseError, backup_database, sqlite
from test_document_extraction import create_filing, finished
from test_document_lexical import BODY, HISTORICAL, INSPECTION, SEARCH, ready_filing, signatures
from test_document_registry import assert_response, client_for, publication, register, setup, upload
from test_document_structure import activated, synthetic_source


class MockVectors:
    def __init__(self):
        self.calls = []
        self.before_embed = None

    def availability(self):
        return "available"

    def embed(self, texts, *, query, deadline):
        assert monotonic() < deadline
        self.calls.append((query, texts))
        if self.before_embed:
            self.before_embed(query)
        vectors = np.zeros((len(texts), DIMENSION), dtype="<f4")
        # A constant query and two distinct document directions give exact, reproducible ties.
        for row, text in zip(vectors, texts):
            row[0 if query or "committee" in text.casefold() else 1] = 1
        return vectors.tobytes()

    def close(self):
        pass


def prepare(client, route, body=BODY):
    filing, extraction, lexical = ready_filing(client, route, body)
    assert_response(client.post(lexical + "/prepare", json=INSPECTION), 200)
    return filing, extraction, lexical, lexical.replace("/lexical", "/semantic")


def request(client, route, operation, expected=200, selection=INSPECTION, **body):
    return assert_response(client.post(f"{route}/{operation}", json={**selection, **body}), expected)


def test_normalized_float32_validation_and_exact_ties():
    src = np.zeros((2, DIMENSION), dtype="<f4")
    src[:, 3] = 1
    docs = [{"ordinal": 10}, {"ordinal": 2}]
    matrix = vector_matrix(src.tobytes(), 2)
    assert rank(docs, matrix, matrix[0], 2) == [{"ordinal": 2, "score": 1.0}, {"ordinal": 10, "score": 1.0}]
    assert rank(docs, matrix, -matrix[0], 2)[0]["score"] == -1.0
    for invalid in (src.tobytes()[:-4], bytes(2*DIMENSION*4)):
        with pytest.raises(DocumentError, match="integrity"):
            vector_matrix(invalid, 2)
    for bad in (np.nan, np.inf, 1.1):
        broken = src.copy()
        broken[0, 3] = bad
        with pytest.raises(DocumentError, match="integrity"):
            vector_matrix(broken.tobytes(), 2)


def test_local_runtime_missing_dependency_and_pipe_deadline(tmp_path, monkeypatch):
    runtime = EmbeddingRuntime(True, tmp_path)

    def no_package(_):
        raise PackageNotFoundError("onnxruntime")

    monkeypatch.setattr(embedding_runtime, "version", no_package)
    assert runtime.availability() == "unavailable"
    release = Event()
    try:
        with pytest.raises(DocumentError) as error:
            runtime._run(monotonic() + .03, release.wait, 1)
        assert error.value.code == "semantic_deadline"
    finally:
        release.set()
        runtime.close()


def test_scope_chronology_scores_and_citation_survive_ineligible_vector_sets(setup):
    repo, (route, foreign, _), _ = setup
    runtime = MockVectors()
    with client_for(repo, embedding_runtime=runtime) as client:
        _, extraction, _, dense = prepare(client, route)
        assert request(client, dense, "status")["state"] == "not_prepared"
        prepared = request(client, dense, "prepare")
        assert prepared == request(client, dense, "prepare")
        assert prepared["embedded_chunks"] == 2
        assert len(runtime.calls) == 1
        historical = request(client, dense, "search", selection=HISTORICAL, **SEARCH)
        expected = signatures(historical)
        assert len(expected) == 2 and expected[0][1] == expected[1][1] == 1.0
        assert [row["ordinal"] for row in historical["items"]] == [1, 2]
        assert request(client, dense, "search", section="notes", **SEARCH)["state"] == "empty_corpus"
        filtered = request(client, dense, "search", section="risk_factors", **SEARCH)
        assert signatures(filtered) == expected[:1]
        proof = dict(corpus_id=historical["corpus_id"], chunk_id=expected[0][0])
        citation = request(client, dense, "citation", selection=HISTORICAL, **proof)
        page = assert_response(client.get(extraction + "/pages/1"), 200)
        span = citation["passage"]["spans"][0]
        assert page["text"][span["start"]:span["end"]] == expected[0][2]
        assert page["sha256"] == citation["source"]["original_sha256"]
        assert request(client, dense, "citation", 409, selection=HISTORICAL, section="notes", **proof)["code"] == "semantic_stale"

        _, _, _, foreign_dense = prepare(client, foreign, "The D3 foreign issuer-only financial text.")
        request(client, foreign_dense, "prepare")
        assert request(client, dense.replace(route, foreign), "search", 404, selection=HISTORICAL, **SEARCH)
        generation = extraction.split("/")[-1]
        with closing(repo.connect()) as con, con:
            con.execute("PRAGMA ignore_check_constraints=ON")
            con.execute("PRAGMA foreign_keys=OFF")
            con.execute("INSERT INTO document_workspaces VALUES ('foreign-workspace')")
            con.execute("""INSERT INTO document_chunk_sets
                SELECT 'foreign-gen','foreign-workspace',issuer_id,series_id,version,sha256,binding,structure_digest,config,summary
                FROM document_chunk_sets WHERE generation_id=?""", (generation,))
            con.execute("""INSERT INTO document_embedding_sets
                SELECT 'foreign-gen',source_id,configuration_id,vector_sha256,count,dimensions,vectors
                FROM document_embedding_sets WHERE generation_id=?""", (generation,))
            con.execute("CREATE TABLE forbidden_evaluation_outcomes(text)")
            con.execute("INSERT INTO forbidden_evaluation_outcomes VALUES ('D4 irrelevant forbidden answer')")
        assert signatures(request(client, dense, "search", selection=HISTORICAL, **SEARCH)) == expected
        with closing(repo.connect()) as con, con:
            con.execute("DELETE FROM document_chunk_sets WHERE generation_id='foreign-gen'")
            con.execute("DELETE FROM document_workspaces WHERE workspace='foreign-workspace'")

        preview = assert_response(upload(client, route, synthetic_source("Risk Factors\n" + BODY + " Future filing.")), 201)
        assert_response(register(client, route, preview, series_id=dense.split("/")[-2], supersedes=1,
                                 version_kind="revised", publication=publication("future-dense", "2024-08-01")), 201)
        v2 = dense.removesuffix("/semantic")+"/versions/2"
        scope = {"mode": "as_of", "as_of": "2024-08-01"}
        assert request(client, dense, "search", 409, selection=scope, **SEARCH)["code"] == "lexical_source_not_ready"
        gen2 = activated(client, v2)
        assert_response(client.post(gen2 + "/structure"), 200)
        request(client, dense.replace("/semantic", "/lexical"), "prepare", selection=scope)
        assert request(client, dense, "search", 409, selection=scope, **SEARCH)["code"] == "semantic_not_ready"
        request(client, dense, "prepare", selection=scope)
        assert request(client, dense, "search", selection=scope, **SEARCH)["source"]["version"] == 2
        assert signatures(request(client, dense, "search", selection=HISTORICAL, **SEARCH)) == expected
        withdrawn = assert_response(client.post(v2 + "/events", json={"confirmed": True, "action": "withdraw",
            "publication": publication("withdraw-dense", "2024-08-02")}), 200)
        assert request(client, dense, "search", 409, selection={**scope, "as_of": "2024-08-02"}, **SEARCH)["code"] == "filing_not_operative"
        assert request(client, dense, "search", 409, selection={**INSPECTION, "version": 2}, **SEARCH)["code"] == "filing_not_operative"
        lexical = dense.replace("/semantic", "/lexical")
        assert request(client, lexical, "search", 409, selection={**INSPECTION, "version": 2}, **SEARCH)["code"] == "filing_not_operative"
        assert request(client, lexical, "search", selection=scope, **SEARCH)["source"]["version"] == 2
        assert client.get(v2 + "/original").status_code == 200
        assert signatures(request(client, dense, "search", selection=HISTORICAL, **SEARCH)) == expected
        assert_response(client.post(v2 + "/events", json={"confirmed": True, "action": "reinstate",
            "withdrawal_event": withdrawn["events"][-1]["event_id"], "publication": publication("reinstate-dense", "2024-08-03")}), 200)
        assert request(client, dense, "search", selection={**scope, "as_of": "2024-08-03"}, **SEARCH)["source"]["version"] == 2
        assert request(client, lexical, "search", selection={**INSPECTION, "version": 2}, **SEARCH)["source"]["version"] == 2
        assert_response(client.delete(v2), 200)
        assert signatures(request(client, dense, "search", selection=HISTORICAL, **SEARCH)) == expected
        assert request(client, dense, "search", 409, selection={**scope, "as_of": "2024-08-03"}, **SEARCH)["code"] == "filing_not_operative"
    with client_for(repo, embedding_runtime=MockVectors()) as reopened:
        assert signatures(request(reopened, dense, "search", selection=HISTORICAL, **SEARCH)) == expected
        assert request(reopened, dense, "citation", selection=HISTORICAL, **proof) == citation


def test_corruption_source_tampering_and_replacement_fail_closed(setup):
    repo, (route, _, _), storage = setup
    with client_for(repo, embedding_runtime=MockVectors()) as client:
        filing, extraction, lexical, dense = prepare(client, route)
        request(client, dense, "prepare")
        original = request(client, dense, "search", **SEARCH)
        proof = dict(corpus_id=original["corpus_id"], chunk_id=original["items"][0]["chunk_id"])
        pdf = storage / "originals" / (original["source"]["original_sha256"] + ".pdf")
        raw = pdf.read_bytes()
        pdf.write_bytes(raw[:-1]+b"!")
        assert request(client, dense, "citation", 409, **proof)["code"] == "extraction_original_mismatch"
        pdf.write_bytes(raw)
        generation = extraction.split("/")[-1]
        with closing(repo.connect()) as con, con:
            con.execute("UPDATE document_embedding_sets SET vectors=zeroblob(length(vectors)) WHERE generation_id=?", (generation,))
        assert request(client, dense, "citation", 409, **proof)["code"] == "semantic_vector_invalid"
        assert request(client, dense, "status")["state"] == "failed"
        request(client, dense, "prepare")
        with closing(repo.connect()) as con, con:
            con.execute("UPDATE document_embedding_sets SET configuration_id=? WHERE generation_id=?", ("a"*64, generation))
        assert request(client, dense, "status")["state"] == "stale"
        assert request(client, dense, "search", 409, **SEARCH)["code"] == "semantic_not_ready"
        request(client, dense, "prepare")
        with closing(repo.connect()) as con, con:
            con.execute("UPDATE document_extraction_pages SET text=text||'!' WHERE generation_id=?", (generation,))
        assert request(client, dense, "search", 409, **SEARCH)["code"] == "extraction_page_mismatch"
        with closing(repo.connect()) as con, con:
            con.execute("UPDATE document_extraction_pages SET text=substr(text,1,length(text)-1) WHERE generation_id=?", (generation,))
            con.execute("UPDATE document_structure_items SET payload=json_set(payload,'$.classification','notes') WHERE generation_id=?", (generation,))
        assert request(client, dense, "status")["state"] == "not_prepared"
        assert_response(client.post(filing + "/scope", json={"confirmed": True, "scope": {"currency": "INR"}}), 200)
        assert request(client, dense, "status")["state"] == "source_not_ready"
        created = assert_response(client.post(filing + "/extractions?reextract=true"), 202)
        new = filing + "/extractions/" + created["id"]
        finished(client, filing + "/extractions", created["id"])
        assert_response(client.post(new + "/activate?reviewed=true"), 200)
        assert_response(client.post(new + "/structure"), 200)
        request(client, lexical, "prepare")
        request(client, dense, "prepare")
        assert request(client, dense, "citation", 409, **proof)["code"] == "semantic_stale"
        with closing(repo.connect()) as con:
            assert [row[0] for row in con.execute("SELECT generation_id FROM document_embedding_sets")] == [created["id"]]


@pytest.mark.parametrize("when", ["preparation", "query"])
def test_revocation_during_operation_blocks_late_publication(setup, when):
    repo, (route, _, _), _ = setup
    runtime = MockVectors()
    with client_for(repo, embedding_runtime=runtime) as client:
        filing, _, _, dense = prepare(client, route)
        if when == "query":
            request(client, dense, "prepare")

        def revoke(query):
            if not query:
                assert request(client, dense, "status")["state"] == "preparing"
            assert_response(client.delete(filing), 200)

        runtime.before_embed = revoke
        if when == "query":
            request(client, dense, "search", 404, **SEARCH)
        else:
            request(client, dense, "prepare", 404)
        with closing(repo.connect()) as con:
            assert not con.execute("SELECT 1 FROM document_embedding_sets").fetchone()


def test_interruption_and_retry_never_publish_a_partial_set(setup, monkeypatch):
    repo, (route, _, _), _ = setup
    runtime = MockVectors()
    with client_for(repo, embedding_runtime=runtime) as client:
        _, _, _, dense = prepare(client, route)

        def expire(_):
            raise worker_error("deadline")

        runtime.before_embed = expire
        assert request(client, dense, "prepare", 503)["code"] == "semantic_deadline"
        assert request(client, dense, "status")["state"] == "failed"
        with closing(repo.connect()) as con:
            assert not con.execute("SELECT 1 FROM document_embedding_sets").fetchone()
        runtime.before_embed = None
        assert request(client, dense, "prepare")["state"] == "ready"
        monkeypatch.setattr(document_semantic, "MAX_CHUNKS", 1)
        assert request(client, dense, "search", 413, **SEARCH)["code"] == "semantic_capacity"


def test_withholding_unknown_chronology_and_unavailable_model_leave_lexical_intact(setup, tmp_path):
    repo, (route, _, _), _ = setup
    runtime = MockVectors()
    with client_for(repo, embedding_runtime=runtime) as client:
        filing, series, _ = create_filing(client, route, synthetic_source(
            "Standalone Balance Sheet\nINR in crores\nParticulars | As at 2024-03-31\nReceivables | 827491.44"))
        generation = activated(client, filing)
        assert_response(client.post(generation + "/structure"), 200)
        base = f"{route}/{series}"
        request(client, base+"/lexical", "prepare")
        assert request(client, base+"/semantic", "status", selection=HISTORICAL)["state"] == "unverified_chronology"
        empty = request(client, base+"/semantic", "prepare")
        assert empty["state"] == "empty_corpus" and empty["coverage"]["withheld_table_page_count"] == 1
        assert request(client, base+"/semantic", "search", query="827491.44")["items"] == []
        assert not runtime.calls
    for enabled, state in [(False, "disabled"), (True, "unavailable")]:
        with client_for(repo, embedding_runtime=EmbeddingRuntime(enabled, tmp_path)) as client:
            assert request(client, base+"/semantic", "status")["state"] == state
            assert request(client, base+"/lexical", "search", **SEARCH)["state"] == "empty_corpus"


def test_v6_compatibility_explicit_migration_and_injected_rollback(setup, tmp_path, monkeypatch):
    repo, (route, _, _), _ = setup
    with client_for(repo, embedding_runtime=MockVectors()) as fresh:
        _, _, lexical, dense = prepare(fresh, route)
    with closing(repo.connect()) as con, con:
        assert con.execute("PRAGMA user_version").fetchone()[0] == 7
        con.execute("DROP TABLE document_embedding_sets")
        con.execute("DELETE FROM schema_migrations WHERE version=7")
        con.execute("PRAGMA user_version=6")
    v6 = Repository(repo.path)
    with client_for(v6, embedding_runtime=MockVectors()) as old:
        assert request(old, dense, "status")["state"] == "migration_required"
        assert request(old, lexical, "search", **SEARCH)["state"] == "matches"
    migrate = v6._add_embedding_schema
    with monkeypatch.context() as patch:
        def broken(con, backup):
            migrate(con, backup)
            raise sqlite.OperationalError("injected after DDL")
        patch.setattr(v6, "_add_embedding_schema", broken)
        with pytest.raises(DatabaseError, match="rolled back"):
            v6.migrate_embeddings()
    with closing(v6.connect()) as con:
        assert con.execute("pragma user_version").fetchone()[0] == 6
        assert not con.execute("SELECT 1 FROM sqlite_schema WHERE name='document_embedding_sets'").fetchone()
    backup = v6.migrate_embeddings()
    assert backup and not v6.migrate_embeddings()
    restored = backup_database(backup, tmp_path/"restored-v6.sqlite3")
    with closing(sqlite.connect(restored)) as con:
        assert con.execute("pragma user_version").fetchone()[0] == 6
        assert con.execute("pragma integrity_check").fetchone()[0] == "ok"
        assert not con.execute("pragma foreign_key_check").fetchone()
        before = con.execute("SELECT * FROM document_chunks ORDER BY ordinal").fetchall()
    with closing(v6.connect()) as con:
        assert before == [tuple(row) for row in con.execute("SELECT * FROM document_chunks ORDER BY ordinal")]
