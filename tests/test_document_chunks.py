"""Synthetic chunk acceptance. Actual source text is never a tracked fixture."""

from datetime import date
from contextlib import closing
from hashlib import sha256
import json

import pytest

from backend import chunk_splitter, document_chunks, store
from backend.chunk_splitter import JOIN, SplitterConfig, build_chunks
from backend.document_chunks import DocumentChunks
from backend.document_extraction import DocumentExtraction
from backend.document_storage import DocumentError, DocumentLimits
from backend.document_store import DocumentStore
from backend.document_structure import DocumentStructure
from backend.store_schema import DatabaseError, sqlite
from backend.structure_parser import classify
from test_document_extraction import create_filing, finished
from test_document_registry import assert_response, client_for, link, protected_rows, publication, register, schema_v2, setup, upload
from test_document_structure import activated, synthetic_source

PROSE = "The committee reviewed controls and tested supporting operational records."
CONTINUED = "The committee also inspected the evidence available during the meeting."


def split(entries, config=SplitterConfig()):
    records = [dict(text=text, status=status, content_sha256=sha256(text.encode()).hexdigest(),
                    page_index=index, pdf_label=None, warnings="[]")
               for index, (text, status) in enumerate(entries)]
    pages = lambda: iter(records)
    items, _ = classify(pages, {})
    return build_chunks(pages, items, config, lambda: None)


def test_deterministic_continuation_unicode_offsets_and_section_boundary():
    first = "Corporate Governance\r\n" + PROSE + " Café."
    second = "Corporate Governance (continued)\n" + CONTINUED
    fixture = [(first, "native"), (second, "native"), ("Risk Factors\n" + PROSE, "native")]
    chunks, stats = split(fixture)
    assert (chunks, stats) == split(fixture)
    assert chunks[0]["text"] == first.splitlines()[1] + JOIN + CONTINUED
    assert [s["page"] for s in chunks[0]["spans"]] == [1, 2]
    assert chunks[0]["headings"][-1]["classification"] == "governance"
    assert chunks[1]["headings"][-1]["classification"] == "risk_factors"
    for chunk in chunks:
        assert JOIN.join(fixture[s["page"]-1][0][s["start"]:s["end"]] for s in chunk["spans"]) == chunk["text"]
    # The earlier structure pass does not certify a continuing range when it
    # closes that range at a new heading on the next page.
    partial, partial_stats = split([(first,"native"),(second+"\nRisk Factors\n"+PROSE,"native")])
    assert len(partial) == 2 and all(len(c["spans"]) == 1 for c in partial)
    assert partial_stats["excluded_spans"]["unclassified"]


def test_contents_quality_grid_and_unclassified_spans_are_withheld():
    entries = [("Contents\nRisk Factors ...... 19\nCorporate Governance ...... 83", "native"),
               ("Corporate Governance\n"+PROSE, "needs_review"),
               ("Unclassified material that cannot be attributed to any reviewed heading.", "native"),
               ("Corporate Governance\n"+PROSE+"\nBalance Sheet\nParticulars | 2024 | 2025\nSales | 13 | 19", "native"),
               ("Corporate Governance\n"+PROSE+"\nItem A  2024  2025\nItem B  1.20  3.45", "native"),
               ("Risk Factors\n"+PROSE, "native")]
    chunks, stats = split(entries)
    assert all(s["page"] == 6 for chunk in chunks for s in chunk["spans"])
    assert chunks[0]["text"] == PROSE
    assert stats["withheld_table_pages"] == [4, 5]
    assert stats["excluded_pages"]["contents"] == stats["excluded_pages"]["needs_review"] == 1
    assert stats["excluded_spans"]["unclassified"]


def test_repeated_margins_context_break_and_gap_prevent_mixing():
    fixture = [("Corporate Governance\n"+PROSE+"\nIssuer navigation", "native"),
               ("Corporate Governance (continued)\n"+CONTINUED+"\nIssuer navigation", "native"),
               ("", "suspected_scan"),
               ("Corporate Governance (continued)\nUnattributed continuation follows here.\nIssuer navigation", "native"),
               ("Risk Factors\n"+PROSE+"\nStandalone\nA second perimeter has different subject matter.", "native")]
    chunks, stats = split(fixture)
    assert stats["excluded_spans"]["repeated_margin"] == 3
    assert all("navigation" not in c["text"] and "second perimeter" not in c["text"] for c in chunks)
    assert all(s["page"] != 4 for c in chunks for s in c["spans"])
    mixed, _ = split([("Corporate Governance\nThe standalone scope is explicitly stated in this paragraph.", "native"),
                      ("Corporate Governance (continued)\nThe consolidated scope is separately stated in this paragraph.", "native")])
    assert len(mixed) == 2 and all(len(c["spans"]) == 1 for c in mixed)


def test_length_configuration_and_bounded_splitting(monkeypatch):
    fixture = [("Risk Factors\n"+(PROSE+"\n\n")*12, "native")]
    chunks, _ = split(fixture, SplitterConfig(256))
    assert len(chunks)>1
    assert all(1 <= len(c["text"]) <= 256 for c in chunks)
    assert all(c["text"].endswith(".") for c in chunks)
    with pytest.raises(ValueError):
        SplitterConfig(2001)
    monkeypatch.setattr(chunk_splitter,"MAX_CHUNKS",1)
    with pytest.raises(ValueError,match="chunk_capacity"):
        split(fixture, SplitterConfig(256))
    monkeypatch.setattr(chunk_splitter,"MAX_BYTES",1)
    with pytest.raises(ValueError,match="chunk_capacity"):
        split([("Risk Factors\n"+PROSE, "native")])


def service(repo):
    return DocumentChunks(DocumentStructure(DocumentExtraction(DocumentStore(repo,DocumentLimits()))))


def registered(client, route):
    filing, series, number = create_filing(client, route, synthetic_source("Risk Factors\n"+PROSE),
                                           publication=publication("chunk-synthetic"))
    generation = activated(client,filing)
    assert_response(client.post(generation+"/structure"),200)
    return filing, (route.removeprefix("/api/cases/").removesuffix("/documents"),series,number,generation.split("/")[-1],None)


def rejects(code,call):
    with pytest.raises(DocumentError) as error:
        call()
    assert error.value.code == code


def test_scope_stable_ids_tamper_staleness_and_retention(setup):
    repo, (route, other, _), storage = setup
    chunks = service(repo)
    with client_for(repo) as client:
        filing, key = registered(client,route)
        assert_response(link(client,other,"Other synthetic issuer"),201)
        other_case = other.removeprefix("/api/cases/").removesuffix("/documents")
        with closing(repo.connect()) as con, con:
            con.execute("CREATE TABLE synthetic_evaluation_outcomes(value TEXT)")
            con.execute("INSERT INTO synthetic_evaluation_outcomes VALUES('D4_DO_NOT_PROJECT')")
            with pytest.raises(sqlite.IntegrityError):
                con.execute("INSERT INTO document_workspaces VALUES('independent_workspace')")
        before = protected_rows(repo)
        result = chunks.prepare(key)
        assert result == chunks.prepare(key)
        read = chunks.read(key)
        assert result["stats"]["chunks"] == 1
        assert read["items"] == chunks.read(key)["items"]
        assert "D4_DO_NOT_PROJECT" not in json.dumps(read)
        assert result["config"]["domain"] == "D3" and result["config"]["claim_scope"] == "narrative_only"
        assert read["items"][0]["text"] == PROSE
        assert chunks.read((*key[:4],date(2024,6,1)))["temporal_mode"] == "operative_at_cutoff"
        with pytest.raises(DocumentError):
            chunks.read((other_case,*key[1:]))
        rejects("filing_not_operative",lambda: chunks.read((*key[:2],99,*key[3:4],date(2024,6,1))))
        with pytest.raises(DocumentError):
            chunks.prepare((*key[:3],"a"*32,None))
        original = storage/"originals"/(result["original_sha256"]+".pdf")
        contents = original.read_bytes()
        original.write_bytes(contents[:-1]+b"!")
        rejects("extraction_original_mismatch",lambda: chunks.read(key))
        original.write_bytes(contents)
        with closing(repo.connect()) as con, con:
            con.execute("UPDATE document_extraction_pages SET text=text||' forged' WHERE generation_id=?", (key[3],))
        rejects("extraction_page_mismatch",lambda: chunks.read(key))
        with closing(repo.connect()) as con, con:
            con.execute("UPDATE document_extraction_pages SET text=substr(text,1,length(text)-7) WHERE generation_id=?", (key[3],))
        changed = chunks.prepare(key,SplitterConfig(512))
        assert changed["stats"]["chunks"] == 1
        assert chunks.read(key,config=SplitterConfig(512))["items"][0]["chunk_id"] != read["items"][0]["chunk_id"]
        rejects("chunk_unavailable",lambda: chunks.read(key))
        assert_response(client.post(filing+"/scope",json={"confirmed":True,"scope":{"currency":"USD"}}),200)
        rejects("chunk_requires_structure",lambda: chunks.read(key,config=SplitterConfig(512)))
        new = assert_response(client.post(filing+"/extractions?reextract=true"),202)
        finished(client,filing+"/extractions",new["id"])
        generation_url=filing+"/extractions/"+new["id"]
        assert_response(client.post(generation_url+"/activate?reviewed=true"),200)
        assert_response(client.post(generation_url+"/structure"),200)
        rejects("structure_requires_active",lambda: chunks.read(key))
        chunks.prepare((*key[:3],new["id"],None))
        with closing(repo.connect()) as con:
            assert con.execute("SELECT generation_id FROM document_chunk_sets").fetchone()[0] == new["id"]
        assert_response(client.delete(filing),200)
        with pytest.raises(DocumentError):
            chunks.read((*key[:3],new["id"],None))
        with closing(repo.connect()) as con:
            assert not con.execute("SELECT 1 FROM document_chunks").fetchone()
        assert protected_rows(repo) == before


def test_cutoff_handles_withdrawal_reinstatement_and_newer_unready(setup):
    repo, (route, _, _), _ = setup
    chunks = service(repo)
    with client_for(repo) as client:
        filing, key = registered(client,route)
        chunks.prepare(key)
        withdrawn = assert_response(client.post(filing+"/events",json={
            "confirmed":True,"action":"withdraw","publication":publication("withdrawal","2024-06-02")}),200)
        rejects("filing_not_operative",lambda: chunks.read((*key[:4],date(2024,6,2))))
        assert chunks.read(key)["temporal_mode"] == "filing_inspection"
        assert_response(client.post(filing+"/events",json={"confirmed":True,"action":"reinstate",
            "withdrawal_event":withdrawn["events"][-1]["event_id"],"publication":publication("back","2024-06-03")}),200)
        assert chunks.read((*key[:4],date(2024,6,3)))["items"]
        replacement=assert_response(upload(client,route,synthetic_source("Risk Factors\n"+CONTINUED)),201)
        assert_response(register(client,route,replacement,series_id=key[1],supersedes=1,
                                 version_kind="revised",publication=publication("new","2024-08-01")),201)
        rejects("filing_not_operative",lambda: chunks.prepare((*key[:4],date(2024,8,1))))
        assert chunks.read((*key[:4],date(2024,7,1)))["items"]


def test_deadline_structural_tampering_and_late_revocation_rollback(setup,monkeypatch):
    repo,(route,_,_),_ = setup
    chunks = service(repo)
    with client_for(repo) as client:
        filing,key = registered(client,route)
        with monkeypatch.context() as patch:
            patch.setattr(document_chunks,"MAX_SECONDS",-1)
            rejects("chunk_capacity",lambda: chunks.prepare(key))
        with closing(repo.connect()) as con, con:
            assert not con.execute("SELECT 1 FROM document_chunk_sets").fetchone()
            row=con.execute("SELECT payload FROM document_structure_items WHERE generation_id=? AND ordinal=1",(key[3],))
            payload=row.fetchone()[0]
            corrupted=json.loads(payload)
            corrupted["classification"]="governance"
            con.execute("UPDATE document_structure_items SET payload=? WHERE generation_id=? AND ordinal=1",
                        (json.dumps(corrupted),key[3]))
        rejects("chunk_source_mismatch",lambda: chunks.prepare(key))
        with closing(repo.connect()) as con, con:
            con.execute("UPDATE document_structure_items SET payload=? WHERE generation_id=? AND ordinal=1",(payload,key[3]))
        build=document_chunks.build_chunks

        def revoked(*args):
            result=build(*args)
            assert_response(client.delete(filing),200)
            return result

        monkeypatch.setattr(document_chunks,"build_chunks",revoked)
        with pytest.raises(DocumentError) as late:
            chunks.prepare(key)
        assert late.value.status == 404
        with closing(repo.connect()) as con:
            assert not con.execute("SELECT 1 FROM document_chunk_sets").fetchone()


def test_explicit_v5_migration_backup_and_financial_parity(tmp_path,setup,monkeypatch):
    fresh,_,_ = setup
    old=schema_v2(tmp_path/"before.sqlite3")
    old.store(fresh.list())
    old.migrate_documents()
    old.migrate_extractions()
    old.migrate_structures()
    key=store.case_id(old.list()[0])
    with client_for(old) as client:
        _,args=registered(client,f"/api/cases/{key}/documents")
        rejects("chunk_migration_required",lambda: service(old).prepare(args))
    financial=protected_rows(old)
    with monkeypatch.context() as patch:
        patch.setattr(store,"CHUNK_SCHEMA",(*store.CHUNK_SCHEMA,"invalid DDL"))
        with pytest.raises(DatabaseError,match="rolled back"):
            old.migrate_chunks()
    with closing(old.connect()) as con:
        assert con.execute("PRAGMA user_version").fetchone()[0]==5
        assert not con.execute("SELECT 1 FROM sqlite_schema WHERE name='document_chunk_sets'").fetchone()
    backup = old.migrate_chunks()
    assert backup.is_file() and old.migrate_chunks() is None
    assert protected_rows(store.Repository(backup)) == protected_rows(old) == financial
    assert service(old).prepare(args)["stats"]["chunks"] == 1
    with closing(old.connect()) as con:
        assert con.execute("PRAGMA user_version").fetchone()[0]==6
        assert con.execute("PRAGMA integrity_check").fetchone()[0]=="ok"
        assert not con.execute("PRAGMA foreign_key_check").fetchall()
