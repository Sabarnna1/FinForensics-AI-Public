"""Review, temporal scope and provenance fixtures without regulatory content."""

from contextlib import closing
from copy import deepcopy
import json

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from backend import knowledge
from backend import store as store_module
from backend.knowledge import Knowledge, sha
from backend.store import Repository
from scripts.prepare_knowledge_source import stage
from test_document_registry import assert_response, client_for, link, setup
from test_document_structure import synthetic_source


INSTRUMENT = "TEST-A"
OFFICIAL = "https://example.org/synthetic-authority"
CATALOG = {INSTRUMENT: ("Synthetic testing authority", "Synthetic guidance", OFFICIAL)}
BODY = b"Synthetic opinion scope. <script>inert example</script>\nSynthetic exception applies."


def seed(root, case_id, issuer):
    root.mkdir(exist_ok=True)
    source = b"%PDF-1.4\nTest original used only to probe immutable custody."
    source_hash = sha(source)
    page_hash = sha(BODY)
    filename = f"{source_hash}.1.{page_hash}.txt"
    (root / filename).write_bytes(BODY)
    (root / (source_hash+".pdf")).write_bytes(source)
    quotes = []
    start = 0
    for number, line in enumerate(BODY.splitlines(), 1):
        stop = start + len(line)
        quotes.append(dict(clause=f"test-{number}", page=1, page_sha256=page_hash, start=start, end=stop,
                           excerpt_sha256=sha(line), related=["test-2"] if number == 1 else []))
        start = stop + 1
    edition = dict(instrument=INSTRUMENT, edition_id="one", edition="Synthetic 2020 edition", authority=CATALOG[INSTRUMENT][0],
                   url=OFFICIAL, source_sha256=source_hash, acquired_on="2025-09-01", published_on="2020-01-01",
                   available_on="2020-01-01", effective_from="2020-04-01", transition_reference="Synthetic start-date rule",
                   review_reference="Independent test only", state="admitted", jurisdiction="IN", frameworks=["Ind-AS"],
                   entity_types=["listed_company"], audit_contexts=["annual_audit"], bases=["Standalone"], listed=True,
                   rights=dict(source_storage=True, text_storage=True, indexing=True, display_excerpt=True,
                               redistribute=True, hosted=False, review_reference="Synthetic rights fixture"), passages=quotes)
    applicability = dict(id="reviewed", workspace="local", case_id=case_id, issuer_id=issuer, jurisdiction="IN",
                         framework="Ind-AS", entity_type="listed_company", audit_context="annual_audit",
                         reporting_basis="Standalone", listed=True, period_start="2023-04-01", period_end="2024-03-31",
                         cutoff="2024-06-01", facts_available_on="2024-05-01", evidence_reference="Test evidence only",
                         findings={"one": "applicable"})
    return dict(format="d2-release-v1", representation="pypdf-7.2.0-native-line-endings-v1",
                editions=[edition], contexts=[applicability]), root / filename, root / (source_hash+".pdf")


def signed(root, document):
    raw = json.dumps(document, sort_keys=True).encode()
    keys = [Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()]
    (root / "release.json").write_bytes(raw)
    (root / "signatures.json").write_text(json.dumps({role: key.sign(raw).hex() for key, role in
                                                      zip(keys, ("curator", "legal"), strict=True)}))
    return sha(raw), tuple(key.public_key().public_bytes_raw().hex() for key in keys)


@pytest.fixture
def d2(setup, tmp_path):
    repo, (route, foreign, _), _ = setup
    with client_for(repo) as client:
        issuer = assert_response(link(client, route), 201)["issuer_id"]
        assert_response(link(client, foreign), 201)
    root = tmp_path / "signed"
    manifest, page, original = seed(root, route.split("/")[-2], issuer)
    return repo, route, foreign, root, manifest, page, original


def factory(root, data, catalog=CATALOG):
    pin, keys = signed(root, data)
    return lambda store: Knowledge(store, root, pin, keys, catalog)


def search(client, route, **options):
    return assert_response(client.post(route + "/knowledge/search", json={"context_id": "reviewed", "query": "opinion", **options}), 200)


def test_verified_provision_separation_and_reconciliation(d2):
    repo, route, foreign, root, manifest, page, _ = d2
    settings = factory(root, manifest)
    with client_for(repo, knowledge_factory=settings) as c:
        overview = assert_response(c.get(route + "/knowledge"), 200)
        assert overview["domain"] == "D2" and len(overview["contexts"]) == 1
        assert search(c, foreign)["state"] == "applicability_unknown"
        assert search(c, route, context_id=None)["state"] == "applicability_unknown"
        result = search(c, route)
        assert result["state"] == "matches" and len(result["passages"]) == 1
        hit = result["passages"][0]
        assert hit["domain"] == "D2" and hit["claim_scope"] == "authoritative_context_only"
        assert hit["related_passages"][0]["clause"] == "test-2"
        anchor = hit["citation"]
        assert page.read_text()[anchor["start"]:anchor["end"]] == anchor["excerpt"]
        proof = dict(context_id="reviewed", corpus_id=result["corpus_id"], passage_id=hit["passage_id"])
        response = c.post(route + "/knowledge/citation", json=proof)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        assert response.json()["citation"] == anchor
        assert c.post(foreign + "/knowledge/citation", json=proof).status_code == 409
        assert search(c, route, query='"opinion" OR DROP TABLE')["state"] == "no_match"
        assert c.post(route+"/knowledge/search", json={"query": "x"*241}).status_code == 422
        assert c.post(route+"/knowledge/search", json={"query": "opinion", "domain": "D4"}).status_code == 422
        assert c.post(route+"/knowledge/search", json={"query": "x"*17000}).status_code == 413


@pytest.mark.parametrize(("change", "expected"), [
    ({"state": "pending_review"}, "source_unavailable"),
    ({"state": "withdrawn"}, "stale_or_revoked"),
    ({"state": "revoked"}, "stale_or_revoked"),
    ({"effective_from": None}, "historical_edition_unavailable"),
    ({"jurisdiction": "GB"}, "not_applicable"),
    ({"frameworks": ["AS"]}, "not_applicable"),
    ({"bases": ["Consolidated"]}, "not_applicable"),
])
def test_applicability_before_bm25(d2, change, expected):
    repo, route, _, root, manifest, _, _ = d2
    manifest["editions"][0].update(change)
    with client_for(repo, knowledge_factory=factory(root, manifest)) as c:
        result = search(c, route)
        assert not result["passages"] and result["decisions"][0]["state"] == expected


def test_future_edition_cannot_change_scores_and_overlap_fails_closed(d2):
    repo, route, _, root, manifest, _, _ = d2
    with client_for(repo, knowledge_factory=factory(root, manifest)) as c:
        original = search(c, route)["passages"]
    future = dict(manifest["editions"][0], edition_id="two", supersedes="one", amendment="Synthetic transition",
                  published_on="2024-07-01", available_on="2024-07-01", effective_from="2024-07-01")
    manifest["editions"].append(future)
    with client_for(repo, knowledge_factory=factory(root, manifest)) as c:
        assert search(c, route)["passages"] == original
    future.update(published_on="2024-01-01", available_on="2024-01-01", effective_from="2023-01-01")
    with client_for(repo, knowledge_factory=factory(root, manifest)) as c:
        assert search(c, route)["decisions"][0]["state"] == "ambiguous_applicability"
    manifest["editions"][0]["effective_before"] = "2023-01-01"
    manifest["contexts"][0]["findings"] = {"two": "applicable"}
    with client_for(repo, knowledge_factory=factory(root, manifest)) as c:
        assert search(c, route)["passages"][0]["edition_id"] == "two"


def test_rights_exemption_scope_signature_and_locator_fail_closed(d2):
    repo, route, _, root, manifest, _, _ = d2
    for mutation, status in (
        (lambda m: m["editions"][0]["rights"].update(indexing=False), "rights_restricted"),
        (lambda m: m["contexts"][0]["findings"].update(one="not_applicable"), "not_applicable"),
        (lambda m: m["editions"][0]["passages"][0].update(start=1), "stale_or_revoked"),
    ):
        candidate = deepcopy(manifest)
        mutation(candidate)
        with client_for(repo, knowledge_factory=factory(root, candidate)) as c:
            assert search(c, route)["decisions"][0]["state"] == status
    settings = factory(root, manifest, catalog={})
    with client_for(repo, knowledge_factory=settings) as c:
        assert search(c, route)["state"] == "stale_or_revoked"
    settings = factory(root, manifest)
    (root/"signatures.json").write_text("{}")
    with client_for(repo, knowledge_factory=settings) as c:
        assert search(c, route)["state"] == "stale_or_revoked"


def test_tamper_missing_original_and_revocation_during_ranking(d2, monkeypatch):
    repo, route, _, root, manifest, page, original = d2
    settings = factory(root, manifest)
    with client_for(repo, knowledge_factory=settings) as c:
        assert search(c, route)["state"] == "matches"
        page.write_bytes(b"different")
        assert search(c, route)["state"] == "stale_or_revoked"
        page.write_bytes(BODY)
        data = original.read_bytes()
        original.unlink()
        assert search(c, route)["state"] == "stale_or_revoked"
        original.write_bytes(data)
        actual = knowledge.rank

        def rank_and_revoke(*args):
            hits = actual(*args)
            (root/"release.json").unlink()
            return hits

        monkeypatch.setattr(knowledge, "rank", rank_and_revoke)
        assert c.post(route+"/knowledge/search", json={"context_id":"reviewed","query":"opinion"}).status_code == 409
    with client_for(repo, knowledge_factory=settings) as reopened:
        assert search(reopened, route)["state"] == "stale_or_revoked"


def test_bounded_pdf_preparation_stages_only_unsigned_idempotent_data(tmp_path):
    source = tmp_path/"synthetic.pdf"
    pdf = synthetic_source("Synthetic local knowledge fixture\nThe scope and exception must be reviewed together.")
    source.write_bytes(pdf)
    target = tmp_path/"staged"
    first = stage(source, target, sha(pdf), [1], 1)
    assert stage(source, target, sha(pdf), [1], 1) == first
    assert first["state"] == "pending_review" and not (target/"release.json").exists()
    with pytest.raises(ValueError, match="verified original"):
        stage(source, target, "a"*64, [1], 1)
    source.write_bytes(b"x"*(knowledge.MAX_SOURCE+1))
    with pytest.raises(ValueError, match="oversized"):
        stage(source, target, sha(pdf), [1], 1)


def test_embedding_migration_keeps_permanent_target_when_global_changes(tmp_path, monkeypatch):
    path = tmp_path/"historical.sqlite3"
    repo = Repository(path)
    repo.initialize()
    with closing(repo.connect()) as con, con:
        for table in ("document_embedding_sets", "document_chunks", "document_chunk_sets"):
            con.execute(f"DROP TABLE {table}")
        con.execute("DROP INDEX extraction_chunk_scope")
        con.execute("DELETE FROM schema_migrations WHERE version IN (6,7)")
        con.execute("PRAGMA user_version=5")
    repo = Repository(path)
    monkeypatch.setattr(store_module, "VERSION", 8)
    assert repo.migrate_chunks()
    assert repo.migrate_embeddings()
    assert repo.migrate_embeddings() is None
    with closing(repo.connect()) as con:
        assert con.execute("PRAGMA user_version").fetchone()[0] == 7
        assert not con.execute("SELECT 1 FROM schema_migrations WHERE version=8").fetchone()
        assert not con.execute("PRAGMA foreign_key_check").fetchone()
