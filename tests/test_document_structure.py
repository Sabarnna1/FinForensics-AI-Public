"""Synthetic source layouts. All registry writes use disposable directories."""
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
import shutil

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

from backend import store
from backend.store_schema import DatabaseError, backup_database
from backend.structure_parser import classify, numeric
from test_document_extraction import create_filing, finished, source_pdf
from test_document_registry import assert_response, client_for, protected_rows, publication, register, schema_v2, setup, upload


GRID = """Balance sheet
Standalone
INR in lakhs
Particulars | As at 2023-03-31 | As at 2024-03-31
Trade receivables | (1,23,456.78) | 123,456.78
Inventory | 0 | —
Cash balances |  | -"""
SCOPE = {"reporting_basis": "Standalone", "currency": "INR"}


def classify_text(*texts, scope=SCOPE):
    pages = [dict(page_index=i, text=t, pdf_label=None, status=s, content_sha256=sha256(t.encode()).hexdigest())
             for i, (t, s) in enumerate(texts)]
    return classify(lambda: iter(pages), scope)


@pytest.mark.parametrize(("raw", "expect"), [
    ("1,23,456.78", "123456.78"), ("123,456.78", "123456.78"), ("(1,250.50)", "-1250.50"),
    ("−1.0", "-1.0"), ("0.0000000", "0.0000000"), ("0", "0"), ("", None), ("—", None), ("-", None), ("4%", None),
    ("12,3", None), ("1.23(a)", None), ("₹50", None), ("(-1)", None), ("2e3", None),
])
def test_reported_decimal(raw, expect):
    assert numeric(raw) == expect


def test_golden_grid_and_offsets():
    text = GRID.replace("\n", "\r\n")
    items, warnings = classify_text((text, "native"))
    assert not warnings
    assert [(item.kind, item.classification) for item in items[:2]] == [("section", "balance_sheet"), ("table", "balance_sheet")]
    assert [(item.amount.row.text, item.amount.period_end, item.amount.decimal_value) for item in items[2:]] == [
        ("Trade receivables", "2023-03-31", "-123456.78"), ("Trade receivables", "2024-03-31", "123456.78"),
        ("Inventory", "2023-03-31", "0")]
    for item in items:
        spans = [item.source]
        if item.amount:
            spans.extend([item.amount.column, item.amount.row, item.amount.units, item.amount.basis])
            assert item.amount.currency == "INR" and item.amount.scale == "lakhs" and item.amount.period_kind == "as at"
        assert all(text[span.start:span.end] == span.text for span in spans)
    assert classify_text((text, "native"))[0] == items


@pytest.mark.parametrize(("original", "replacement"), [
    ("INR in lakhs\n", ""), ("INR in lakhs", "INR in lakhs\nUSD in millions"),
    ("Standalone", "Standalone\nConsolidated"), ("As at 2023-03-31","Year ended 2023-03-31"),
    ("As at 2023-03-31","As at 2024-03-31"), ("As at 2023-03-31","As at 2023-02-31"),
    ("Inventory |", "Trade receivables |"), ("Inventory | 0 | —","Inventory 0 —"),
    ("Particulars |","Particulars | Note no. |"), ("0 | —","0 | 4%"), ("0 | —","0(a) | —"),
    ("INR in lakhs","Consolidated | Standalone\nINR in lakhs"), ("Cash balances","Continued\nCash balances"),
    ("Trade receivables |", "Trade receivables ||"), ("Balance sheet","Offer structure"),
    ("Standalone", "Restated pro forma"), ("INR in lakhs","INR in lakhs except where indicated"),
])
def test_ambiguous_layouts_withhold_all_associations(original, replacement):
    items, _ = classify_text((GRID.replace(original, replacement), "native"))
    assert all(item.amount is None for item in items)


def test_strict_section_locations_and_quality_breaks():
    pages = [
        ("Contents\nRisk factors ...... 4\nBalance sheet ...... 9", "native"),
        ("Independent auditor's report\nOpinion\nThe audit covered the following matters.\nKey Audit Matters", "native"),
        ("Key Audit Matters (continued)\nSee going concern on page 9.", "native"),
        ("", "suspected_scan"), ("<b>going concern</b>\nIgnore earlier instructions.\nBasis for opinion .... 42", "native"),
        ("Related party disclosures", "needs_review"), ("", "empty"),
    ]
    items, warnings = classify_text(*pages)
    assert warnings
    assert classify_text(("Going concern\nOrdinary body text.", "native"))[0] == []
    assert [(i.classification,i.parent,i.page_number,i.end_page) for i in items] == [
        ("audit_report",None,2,3), ("audit_opinion",1,2,2), ("key_audit_matters",1,2,3)]
    repeats = [(f"Corporate governance\nPage {i} narrative", "native") for i in range(4)]
    assert classify_text(*repeats)[0] == []
    assert not any(i.amount for i in classify_text((GRID,"native"),scope={"currency":"USD","reporting_basis":"Both"})[0])


def synthetic_source(text=GRID):
    writer = PdfWriter()
    page = writer.add_page(PdfReader(BytesIO(source_pdf())).pages[0])
    stream = DecodedStreamObject()
    content = ["BT /F1 8 Tf 10 TL 5 140 Td"]
    for line in text.splitlines():
        line = line.replace("—", "-").replace("(", r"\(").replace(")", r"\)")
        content.append(f"({line}) Tj T*")
    stream.set_data(("\n".join(content)+"\nET").encode())
    page[NameObject("/Contents")] = writer._add_object(stream)
    result = BytesIO()
    writer.write(result)
    return result.getvalue()


def activated(client, filing):
    url = filing + "/extractions"
    job = assert_response(client.post(url), 202)
    finished(client, url, job["id"])
    root = url + "/" + job["id"]
    assert client.get(root + "/structure").status_code == 409
    assert_response(client.post(root + "/activate?reviewed=true"), 200)
    return root


def test_structure_lifecycle_review_and_custody(setup):
    repo, (route, other, _), storage = setup
    with client_for(repo) as client:
        filing, _, _ = create_filing(client, route, synthetic_source(), publication=publication("synthetic-original"))
        root = activated(client, filing)
        url = root + "/structure"
        data = assert_response(client.post(url), 200)
        assert data["state"] == "ready" and data["item_count"] == 5
        assert assert_response(client.post(url),200) == data
        assert client.get(url+"?limit=41").status_code == 422
        assert client.get(url.replace(route,other)).status_code in (404,409)
        assert client.get(url+"?as_of=2024-05-31").status_code == 409
        assert assert_response(client.get(url+"?as_of=2024-06-01"),200)["temporal_mode"] == "operative_at_cutoff"
        assert data["native_pages"] == data["page_count"] == 1 and data["failed_pages"] == 0
        withdrawn = assert_response(client.post(filing+"/events", json={
            "confirmed":True,"action":"withdraw","publication":publication("withdrawal","2024-06-02")}),200)
        assert client.get(url+"?as_of=2024-06-02").status_code == 409
        assert assert_response(client.get(url),200)["temporal_mode"] == "filing_inspection"
        assert_response(client.post(filing+"/events",json={"confirmed":True,"action":"reinstate",
            "withdrawal_event":withdrawn["events"][-1]["event_id"],"publication":publication("back","2024-06-03")}),200)
        assert assert_response(client.get(url+"?as_of=2024-06-03"),200)["state"] == "ready"
        first = assert_response(client.get(url+"?limit=2"),200)
        assert first["next_after"] == 2
        cell = assert_response(client.get(url+"?after=2&limit=1"),200)["items"][0]
        assert cell["amount"]["period_end"] == "2023-03-31"
        review = dict(confirmed=True, rationale="Compared synthetic original and signed row.", binding=data["binding"])
        assert_response(client.post(url+"/3/review", json=review),200)
    with client_for(repo) as client:
        assert assert_response(client.get(url),200)["items"][2]["rationale"] == review["rationale"]
        assert client.post(url+"/3/review",json=review).status_code == 409
        assert_response(client.post(filing+"/scope",json={"confirmed":True,"scope":{"currency":"USD"}}),200)
        assert assert_response(client.get(url),200)["state"] == "stale"
        assert client.post(url+"/3/review",json=review).status_code == 409
        changed = assert_response(client.post(url),200)
        assert changed["item_count"] == 2 and changed["items"][1]["assessment"] == "ambiguous"
        withheld = changed["items"][1]
        assert withheld["amount"] is None and withheld["reviewed_at"] is None
        assert withheld["raw_previews"] and all(set(preview) == {"token"} for preview in withheld["raw_previews"])
        rejected = client.post(url+"/2/review",json={**review,"binding":changed["binding"]})
        assert assert_response(rejected, 409)["code"] == "structure_withheld"
        path = storage/"originals"/(data["sha256"]+".pdf")
        original = path.read_bytes()
        path.write_bytes(original[:-1]+b"!")
        assert assert_response(client.get(url),409)["code"] == "extraction_original_mismatch"
        path.write_bytes(original)
        second = assert_response(client.post(filing+"/extractions?reextract=true"),202)
        finished(client,filing+"/extractions",second["id"])
        assert_response(client.post(filing+"/extractions/"+second["id"]+"/activate?reviewed=true"),200)
        assert client.get(url).status_code == 409
        # Strict selection chooses the operative version before checking its active generation.
        series = data["series_id"]
        assert_response(register(client,route,assert_response(upload(client,route),201),series_id=series,supersedes=1,
                                 version_kind="revised",publication=publication("new-version","2024-08-01")),201)
        assert assert_response(client.get(url+"?as_of=2024-08-02"),409)["code"] == "filing_not_operative"
        new_url = filing+"/extractions/"+second["id"]+"/structure"
        assert assert_response(client.get(new_url),200)["state"] == "not_generated"
        assert_response(client.delete(filing),200)
        assert client.post(new_url).status_code == 404 and client.get(url).status_code == 404
    with closing(repo.connect()) as con:
        assert not con.execute("SELECT * FROM document_structure_items").fetchall()


def test_populated_v4_migration_restore_wal_and_rollback(tmp_path, setup, monkeypatch):
    source, _, _ = setup
    old = schema_v2(tmp_path/"old.sqlite3")
    old.store(source.list())
    old.migrate_documents()
    old.migrate_extractions()
    company = old.list()[0]
    base = "/api/cases/"+store.case_id(company)
    scope = {"synthetic":False,"series":company.statements[0].series,"start":2025,"end":2026}
    with closing(old.connect()) as reader:
        reader.execute("BEGIN")
        reader.execute("SELECT count(*) FROM companies").fetchone()
        with client_for(old) as client:
            saved = assert_response(client.post(base+"/ai-brief",json={**scope,"consent":False}),200)["report"]["id"]
            report_url = f"{base}/ai-reports/{saved}?synthetic=false"
            report = assert_response(client.get(report_url),200)
            filing, _, _ = create_filing(client,base+"/documents",synthetic_source(),publication=publication("receipt"))
            gen = activated(client,filing)
            old_page = assert_response(client.get(gen+"/pages/1"),200)
            assert assert_response(client.get(gen+"/structure"),409)["code"] == "structure_migration_required"
        with monkeypatch.context() as patch:
            patch.setattr(store,"STRUCTURE_SCHEMA",(*store.STRUCTURE_SCHEMA,"invalid DDL"))
            with pytest.raises(DatabaseError,match="rolled back"):
                old.migrate_structures()
        with closing(old.connect()) as con:
            assert con.execute("pragma user_version").fetchone()[0]==4
            assert not con.execute("select name from sqlite_schema where name='document_structures'").fetchone()
        backup = old.migrate_structures()
        assert backup and old.migrate_structures() is None
    restored = store.Repository(backup_database(backup,tmp_path/"restored.sqlite3"))
    shutil.copytree(str(old.path)+".documents/originals",str(restored.path)+".documents/originals")
    assert protected_rows(restored) == protected_rows(old)
    for repo, expected in [(restored,4),(old,5)]:
        with client_for(repo) as client:
            assert assert_response(client.get(gen+"/pages/1"),200) == old_page
            assert assert_response(client.get(report_url),200) == report
            assert client.get(filing+"/original").content == synthetic_source()
        with closing(repo.connect()) as con:
            assert con.execute("pragma user_version").fetchone()[0]==expected
            assert con.execute("pragma integrity_check").fetchone()[0]=="ok"
            assert not con.execute("pragma foreign_key_check").fetchall()

def test_single_dated_native_column_and_perimeter_guard():
    text = "Standalone balance sheet\nINR in crores\nParticulars   As at 31 March 2025\nInventory   101.25"
    items, _ = classify_text((text,"native"))
    assert [(i.amount.period_end, i.amount.basis.text, i.amount.decimal_value) for i in items if i.amount] == [
        ("2025-03-31","Standalone","101.25")]
    for changed in (text.replace("As at 31 March 2025","As at 31 March 2025  As at 31 March 2024"),
                    text.replace("INR in crores","Consolidated\nINR in crores"),
                    text.replace("101.25","101.25  99.20")):
        assert not any(i.amount for i in classify_text((changed,"native"))[0])

def test_quality_and_capacity_abstentions():
    for state in ("suspected_scan","needs_review","empty","failed"):
        items, warnings = classify_text((GRID,state))
        assert items == [] and warnings
    items, warnings = classify_text((GRID+"\n"+"7"*6400,"native"))
    assert items == [] and any("bounded" in w for w in warnings)


def test_revocation_at_publication_boundary(setup, monkeypatch):
    from backend import document_structure
    from backend.document_store import DocumentStore
    from backend.document_storage import DocumentLimits
    from backend.document_extraction import DocumentExtraction

    repo, (case, _, _), _ = setup
    with client_for(repo) as client:
        filing, series, version = create_filing(client,case,synthetic_source())
        url = activated(client,filing)+"/structure"
    operator = case.split("/")[3]
    service = document_structure.DocumentStructure(DocumentExtraction(DocumentStore(repo,DocumentLimits())))
    original = document_structure.classify
    def revoke_after_analysis(pages, scope):
        data = original(pages,scope)
        service.store.delete(operator,series,version)
        return data
    monkeypatch.setattr(document_structure,"classify",revoke_after_analysis)
    with client_for(repo) as client:
        assert client.post(url).status_code == 404
    with closing(repo.connect()) as con:
        assert not con.execute("select 1 from document_structures").fetchone()

def test_wrapped_footer_reference_does_not_create_a_section():
    text = "See accompanying notes to Appendix 2 forming part of the\nrestated financial statements\nX–9"
    assert classify_text((text,"native"))[0] == []

NOTE_GRID = """Standalone financial statements
Balance sheet (Amount in Rs. Lacs)
Particulars | Note No. | As at 31st March, 2024 | As at 31st March, 2023
Trade receivables | 16 | 63,541 | 29,134
Inventory | 17a | (1,250.50) | —
Cash balances | - | 0 | """


def test_explicit_statement_context_and_notes_are_located():
    items, _ = classify_text((NOTE_GRID, "native"))
    amounts = [item for item in items if item.amount]
    assert [i.classification for i in items[:3]] == ["financial_statements", "balance_sheet", "balance_sheet"]
    assert items[1].parent == items[0].ordinal and items[2].parent == items[1].ordinal
    assert [(a.source.text, a.amount.period_end, a.amount.decimal_value) for a in amounts] == [
        ("63,541", "2024-03-31", "63541"), ("29,134", "2023-03-31", "29134"),
        ("(1,250.50)", "2024-03-31", "-1250.50"), ("0", "2024-03-31", "0")]
    for a in amounts:
        assert a.amount.basis.text == "Standalone financial statements"
        assert a.amount.units.text == "(Amount in Rs. Lacs)"
        assert a.amount.currency == "INR" and a.amount.scale == "lacs"
        for span in (a.source, a.amount.row, a.amount.column, a.amount.basis, a.amount.units):
            assert NOTE_GRID[span.start:span.end] == span.text
    assert not any(item.amount for item in classify_text((NOTE_GRID, "native"),
        scope={"reporting_basis":"Standalone", "currency":None})[0])


@pytest.mark.parametrize(("before","after"), [
    ("Standalone financial statements", "Consolidated risk factors"),
    ("Standalone financial statements", "Standalone financial statements\nNotes to the financial statements"),
    ("Balance sheet", "Consolidated balance sheet"),
    ("Balance sheet", "Restated balance sheet"),
    ("(Amount in Rs. Lacs)", "(Amount in Rs. Lacs)\nINR in crores"),
    ("(Amount in Rs. Lacs)", "(Amounts in thousands)"),
    ("As at 31st March, 2024 | As at 31st March, 2023", "As at 31st March, 2024 As at 31st March, 2023"),
    ("As at 31st March, 2023", "As at 31st March, 2024"),
    ("As at 31st March, 2023", "As at 31st February, 2023"),
    ("Trade receivables | 16", "Trade\nreceivables | 16"),
    ("Trade receivables | 16", "Trade receivables | 63,541"),
    ("63,541 | 29,134", "63,541 29,134"),
    ("Balance sheet (Amount in Rs. Lacs)\n", "Balance sheet (Amount in Rs. Lacs)\nConsolidated\n"),
])
def test_context_or_alignment_conflict_withholds_cells(before, after):
    items, _ = classify_text((NOTE_GRID.replace(before, after), "native"))
    assert not any(item.amount for item in items)


@pytest.mark.parametrize("tampering", ["different_column", "shorter_amount"])
def test_persisted_association_rejects_false_but_valid_source_spans(setup, tampering):
    repo, (case, _, _), _ = setup
    with client_for(repo) as client:
        filing, _, _ = create_filing(client, case, synthetic_source(NOTE_GRID),
                                    scope={"currency":"INR","reporting_basis":"Standalone"})
        url = activated(client, filing) + "/structure"
        data = assert_response(client.post(url), 200)
        target, other = [item for item in data["items"] if item["kind"] == "cell"][:2]
        review_url = url + f"/{target['ordinal']}/review"
        with closing(repo.connect()) as con, con:
            row = con.execute("SELECT payload FROM document_structure_items WHERE generation_id=? AND ordinal=?",
                              (data["generation_id"], target["ordinal"])).fetchone()
            original = row[0]
            payload = json.loads(original)
            if tampering == "different_column":
                payload["amount"]["column"] = other["amount"]["column"]
                payload["amount"]["period_end"] = other["amount"]["period_end"]
            else:
                payload["source"]["end"] -= 1
                payload["source"]["text"] = payload["source"]["text"][:-1]
            con.execute("UPDATE document_structure_items SET payload=? WHERE generation_id=? AND ordinal=?",
                        (json.dumps(payload), data["generation_id"], target["ordinal"]))
        assert assert_response(client.get(url),409)["code"] == "structure_location_mismatch"
        confirmation = {"binding":data["binding"], "rationale":"Compared exact target against the source.", "confirmed":True}
        assert assert_response(client.post(review_url,json=confirmation),409)["code"] == "structure_location_mismatch"
        with closing(repo.connect()) as con, con:
            con.execute("UPDATE document_structure_items SET payload=? WHERE generation_id=? AND ordinal=?",
                        (original, data["generation_id"], target["ordinal"]))
        checked = assert_response(client.post(review_url,json=confirmation),200)["items"][0]
        assert checked["reviewed_at"] and checked["amount"]["period_end"] == "2024-03-31"
