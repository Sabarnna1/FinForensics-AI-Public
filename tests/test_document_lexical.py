"""Scoped lexical ranking tests over generated documents and disposable databases."""
from contextlib import closing
from time import monotonic

import pytest

from backend import document_lexical
from backend.document_lexical import DocumentLexical, query_expression, rank
from backend.document_storage import DocumentError
from backend.store_schema import sqlite
from test_document_chunks import service
from test_document_extraction import create_filing
from test_document_registry import assert_response, client_for, link, publication, register, setup, upload
from test_document_structure import activated, synthetic_source

BODY = "The committee reviewed portfolio controls and supporting operational records."
INSPECTION = {"mode": "filing_inspection", "version": 1}
HISTORICAL = {"mode": "as_of", "as_of": "2024-06-01"}
SEARCH = {"query": "committee controls", "top_k": 5}


def lexical(route, series):
    return route + "/" + series + "/lexical"


def ready_filing(client, route, second=BODY):
    filing, series, _ = create_filing(client, route, synthetic_source(
        "Risk Factors\n" + BODY + "\nCorporate Governance\n" + second),
        publication=publication("lexical-" + route.split("/")[-2]))
    url = activated(client, filing)
    assert_response(client.post(url + "/structure"), 200)
    return filing, url, lexical(route, series)


def signatures(response):
    return [(row["chunk_id"], row["score"], row["text"]) for row in response["items"]]


@pytest.mark.parametrize(("raw", "expected"), [
    ('"Trade receivables" and auditor\'s', '"Trade" AND "receivables" AND "and" AND "auditor" AND "s"'),
    ("C.F.O.—FY2026", '"C" AND "F" AND "O" AND "FY2026"'),
    ("OR NEAR(foo*) AND nOT --", '"OR" AND "NEAR" AND "foo" AND "AND" AND "nOT"'),
    ("cafe\u0301 \u0928\u0940\u0924\u093f", '"café" AND "नीति"'),
])
def test_query_contains_only_quoted_literal_terms(raw, expected):
    assert query_expression(raw) == expected


@pytest.mark.parametrize("query", ["", '"***:"', "word\x00another", "x"*65, "x "*13, " "*241])
def test_invalid_query_is_explicit(query):
    with pytest.raises(DocumentError, match="Use 1–12 words"):
        query_expression(query)


def test_application_sqlite_unicode_and_tie_semantics():
    docs = [{"ordinal": i, "text": "Café नीति controls (CFO)"} for i in (3, 1, 2)]
    first = rank(docs, query_expression('cafe नीति "CFO"'), 3, monotonic()+2)
    assert [ordinal for ordinal, _ in first] == [1, 2, 3]
    assert len({score for _, score in first}) == 1
    assert rank(list(reversed(docs)), query_expression("controls"), 3, monotonic()+2) == \
           rank(docs, query_expression("controls"), 3, monotonic()+2)


def test_synthetic_related_party_and_accounting_policy_coverage(setup):
    repo,(route,_,_),_=setup
    pdf = synthetic_source("Notes to the financial statements\nNote 21: Related party disclosures\n"
                           "The related party service arrangement was subject to approval and independent review.\n"
                           "Accounting policies\nLong lived assets are depreciated over assessed useful lives.")
    with client_for(repo) as client:
        filing,series,_=create_filing(client,route,pdf,publication=publication("narratives"))
        url=activated(client,filing)
        assert_response(client.post(url+"/structure"),200)
        root=lexical(route,series)
        assert_response(client.post(root+"/prepare",json=INSPECTION),200)
        for section,query in [("related_party","service arrangement"),("accounting_policies","useful lives")]:
            result=assert_response(client.post(root+"/search",json={**INSPECTION,"section":section,"query":query}),200)
            assert len(result["items"])==1 and result["items"][0]["headings"][-1]["classification"]==section


def test_scope_scores_ties_and_citation_survive_foreign_future_and_ineligible_documents(setup):
    repo,(route,foreign,_),_=setup
    with client_for(repo) as client:
        filing, url, root = ready_filing(client,route)
        assert assert_response(client.post(root+"/status",json=INSPECTION),200)["state"] == "not_prepared"
        prepared = assert_response(client.post(root+"/prepare",json=INSPECTION),200)
        assert prepared["eligible_chunks"]==2
        assert assert_response(client.post(root+"/prepare",json=INSPECTION),200)==prepared
        history = {**HISTORICAL,**SEARCH}
        baseline = assert_response(client.post(root+"/search",json=history),200)
        assert baseline["state"]=="matches"
        expected = signatures(baseline)
        assert len(expected)==2 and expected[0][1]==expected[1][1]
        assert [r["ordinal"] for r in baseline["items"]]==[1,2]
        assert baseline["source"]["temporal_mode"]=="operative_at_cutoff"
        assert assert_response(client.post(root+"/search",json={**history,"section":"notes"}),200)["state"]=="empty_corpus"
        assert assert_response(client.post(root+"/search",json={**history,"query":"committee OR SELECT DROP"}),200)["state"]=="no_match"
        citation = {**HISTORICAL,"corpus_id":baseline["corpus_id"],"chunk_id":expected[0][0]}
        cited = assert_response(client.post(root+"/citation",json=citation),200)
        assert cited["source"]==baseline["source"]
        page = assert_response(client.get(url+"/pages/1"),200)
        span = cited["passage"]["spans"][0]
        assert page["text"][span["start"]:span["end"]] == expected[0][2]
        assert page["sha256"]==cited["source"]["original_sha256"]
        assert page["content_sha256"]==span["page_sha256"]
        assert client.get(filing+"/original").content.startswith(b"%PDF-")

        _, _, foreign_root = ready_filing(client,foreign,BODY + " This belongs to the foreign issuer.")
        assert_response(client.post(foreign_root+"/prepare",json=INSPECTION),200)
        assert client.post(root.replace(route,foreign)+"/search",json=history).status_code==404
        with closing(repo.connect()) as con, con:
            # The production workspace constraint forbids creating a second workspace.
            # Inject a foreign workspace's corpus-shaped decoy to exercise eligible-first isolation anyway.
            con.execute("PRAGMA ignore_check_constraints=ON")
            con.execute("PRAGMA foreign_keys=OFF")
            con.execute("INSERT INTO document_workspaces VALUES ('foreign-workspace')")
            con.execute("""INSERT INTO document_chunk_sets
                SELECT 'foreign-generation','foreign-workspace',issuer_id,series_id,version,sha256,binding,structure_digest,config,summary
                FROM document_chunk_sets WHERE generation_id=?""",(url.split('/')[-1],))
            con.execute("""INSERT INTO document_chunks
                SELECT 'foreign-generation',ordinal,printf('%064d',ordinal),content_sha256,'committee controls workspace-only',locator
                FROM document_chunks WHERE generation_id=?""",(url.split('/')[-1],))
            con.execute("CREATE TABLE forbidden_evaluation_outcomes(workspace,text)")
            con.executemany("INSERT INTO forbidden_evaluation_outcomes VALUES(?,?)",
                            [("foreign-workspace", "committee controls supersecret")]*12)
        assert signatures(assert_response(client.post(root+"/search",json=history),200))==expected
        assert assert_response(client.post(root+"/search",json={**history,"query":"supersecret"}),200)["state"]=="no_match"
        assert assert_response(client.post(root+"/search",json={**history,"query":"workspace-only"}),200)["state"]=="no_match"
        with closing(repo.connect()) as con, con:
            con.execute("DELETE FROM document_chunk_sets WHERE generation_id='foreign-generation'")
            con.execute("DELETE FROM document_workspaces WHERE workspace='foreign-workspace'")

        preview = assert_response(upload(client,route,synthetic_source("Risk Factors\n"+BODY*4)),201)
        series = root.split("/")[-2]
        assert_response(register(client,route,preview,series_id=series,supersedes=1,version_kind="revised",
                                 publication=publication("future","2024-08-01")),201)
        future = {**history,"as_of":"2024-08-01"}
        assert assert_response(client.post(root+"/search",json=future),409)["code"]=="lexical_source_not_ready"
        new_filing = root.removesuffix("/lexical")+"/versions/2"
        new_url = activated(client,new_filing)
        assert_response(client.post(new_url+"/structure"),200)
        assert_response(client.post(root+"/prepare",json={"mode":"as_of","as_of":"2024-08-01"}),200)
        assert assert_response(client.post(root+"/search",json=future),200)["source"]["version"]==2
        withdrawn = assert_response(client.post(new_filing+"/events",json={"confirmed":True,"action":"withdraw",
            "publication":publication("withdraw","2024-08-02")}),200)
        no_fallback = {**history,"as_of":"2024-08-02"}
        assert assert_response(client.post(root+"/search",json=no_fallback),409)["code"]=="filing_not_operative"
        assert_response(client.post(new_filing+"/events",json={"confirmed":True,"action":"reinstate",
            "withdrawal_event":withdrawn["events"][-1]["event_id"],"publication":publication("reinstate","2024-08-03")}),200)
        assert assert_response(client.post(root+"/search",json={**history,"as_of":"2024-08-03"}),200)["source"]["version"]==2
        assert_response(client.delete(new_filing),200)
        assert signatures(assert_response(client.post(root+"/search",json=history),200))==expected
        assert assert_response(client.post(root+"/search",json={**history,"as_of":"2024-08-03"}),409)["code"]=="filing_not_operative"
    with client_for(repo) as reopened:
        assert signatures(assert_response(reopened.post(root+"/search",json=history),200))==expected
        assert assert_response(reopened.post(root+"/citation",json=citation),200)==cited


def test_replacement_integrity_and_late_publication_fail_closed(setup, monkeypatch):
    repo, (route, _, _), storage = setup
    with client_for(repo) as client:
        filing, url, root = ready_filing(client,route)
        assert_response(client.post(root+"/prepare",json=INSPECTION),200)
        request = {**INSPECTION,**SEARCH}
        first = assert_response(client.post(root+"/search",json=request),200)
        old = {**INSPECTION,"chunk_id":first["items"][0]["chunk_id"],"corpus_id":first["corpus_id"]}
        original=storage/"originals"/(first["source"]["original_sha256"]+".pdf")
        raw=original.read_bytes()
        original.write_bytes(raw[:-1]+b"!")
        assert assert_response(client.post(root+"/search",json=request),409)["code"]=="extraction_original_mismatch"
        original.write_bytes(raw)

        actual_rank=document_lexical.rank
        generation=url.split("/")[-1]

        def tamper(*args):
            result=actual_rank(*args)
            with closing(repo.connect()) as con, con:
                con.execute("UPDATE document_extraction_pages SET text=text||'!' WHERE generation_id=?", (generation,))
            return result

        with monkeypatch.context() as patch:
            patch.setattr(document_lexical,"rank",tamper)
            assert assert_response(client.post(root+"/search",json=request),409)["code"]=="extraction_page_mismatch"
        with closing(repo.connect()) as con, con:
            con.execute("UPDATE document_extraction_pages SET text=substr(text,1,length(text)-1) WHERE generation_id=?", (generation,))
            con.execute("UPDATE document_structure_items SET payload=json_set(payload,'$.classification','notes') WHERE generation_id=?", (generation,))
        assert assert_response(client.post(root+"/citation",json=old),409)["code"]=="lexical_stale"
        assert assert_response(client.post(root+"/prepare",json=INSPECTION),409)["code"]=="chunk_source_mismatch"
        assert_response(client.post(filing+"/scope",json={"confirmed":True,"scope":{"currency":"INR"}}),200)
        assert assert_response(client.post(root+"/search",json=request),409)["code"]=="lexical_source_not_ready"

        created=assert_response(client.post(filing+"/extractions?reextract=true"),202)
        from test_document_extraction import finished
        finished(client,filing+"/extractions",created["id"])
        new=filing+"/extractions/"+created["id"]
        assert_response(client.post(new+"/activate?reviewed=true"),200)
        assert_response(client.post(new+"/structure"),200)
        assert_response(client.post(root+"/prepare",json=INSPECTION),200)
        assert assert_response(client.post(root+"/citation",json=old),409)["code"]=="lexical_stale"

        def revoke(*args):
            result=actual_rank(*args)
            assert_response(client.delete(filing),200)
            return result

        with monkeypatch.context() as patch:
            patch.setattr(document_lexical,"rank",revoke)
            assert client.post(root+"/search",json=request).status_code==404
        assert client.post(root+"/citation",json=old).status_code==404
        with closing(repo.connect()) as con:
            assert not con.execute("SELECT 1 FROM document_chunks").fetchone()


def test_withheld_grid_chronology_and_limits(setup, monkeypatch):
    repo,(route,_,_),_=setup
    with client_for(repo) as client:
        filing,series,_=create_filing(client,route,synthetic_source(
            "Standalone Balance Sheet\nINR in crores\nParticulars | As at 2024-03-31\nReceivables | 827491.44"))
        url=activated(client,filing)
        assert_response(client.post(url+"/structure"),200)
        root=lexical(route,series)
        assert assert_response(client.post(root+"/status",json=HISTORICAL),200)["state"]=="unverified_chronology"
        assert assert_response(client.post(root+"/search",json={**HISTORICAL,**SEARCH}),409)["code"]=="lexical_chronology_unverified"
        assert assert_response(client.post(root+"/prepare",json=INSPECTION),200)["state"]=="empty_corpus"
        empty=assert_response(client.post(root+"/search",json={**INSPECTION,"query":"827491.44"}),200)
        assert empty["state"]=="empty_corpus" and empty["coverage"]["withheld_table_page_count"]==1
        assert client.post(root+"/search",json={**INSPECTION,"query":"x"*241}).status_code==422
        monkeypatch.setattr(document_lexical,"MAX_SECONDS",-1)
        with pytest.raises(DocumentError) as error:
            DocumentLexical(service(repo)).search(route.removeprefix("/api/cases/").removesuffix("/documents"),series,
                                                 document_lexical_test_query())
        assert error.value.code=="lexical_capacity"


def document_lexical_test_query():
    from backend.lexical_contracts import LexicalQuery
    return LexicalQuery(**INSPECTION,**SEARCH)
