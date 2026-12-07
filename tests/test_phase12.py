import hashlib
import json
import os
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from pydantic import ValidationError
import pytest

from backend.analysis import analyze, statement_digits
from backend.main import create_app
from backend.models import CompanyCase, Statement


SAMPLES = Path("references/sample_imports")
FILES = ("balance-sheet", "profit-loss", "cash-flow")
SCOPES = [
    ("tcs", "Consolidated", 2026, "nonfinancial_nonmanufacturing"),
    ("tcs", "Standalone", 2026, "nonfinancial_nonmanufacturing"),
    ("itc", "Consolidated", 2026, "public_manufacturing"),
    ("itc", "Standalone", 2026, "public_manufacturing"),
    ("colgate", "Standalone", 2026, "public_manufacturing"),
    ("colgate", "Consolidated", 2010, "public_manufacturing"),
    ("meesho", "Consolidated", 2026, "nonfinancial_nonmanufacturing"),
    ("meesho", "Standalone", 2026, "nonfinancial_nonmanufacturing"),
]


def upload(client, files, symbol, classification=None):
    preview = client.post("/api/import/workbooks/preview", files=files)
    assert preview.status_code == 200, preview.text
    blocks = preview.json()
    assert blocks and all(block["adapter"] == "moneycontrol" for block in blocks)
    assert all("Growth" not in block["sheet"] for block in blocks)
    assert all(block["basis"] for block in blocks)
    mapping = {"company": symbol, "symbol": symbol, "universe": "IPO" if symbol == "meesho" else "Listed",
               "blocks": [{"id": block["id"], "basis": block["basis"], "mapping": block["mapping"],
                           "currency": block["currency"] or "INR", "unit": block["unit"] or "crores",
                           "periods": [item["position"] for item in block["periods"]]} for block in blocks]}
    if classification:
        mapping.update(company_type=classification,
                       altman_variant="original" if classification == "public_manufacturing" else "nonmanufacturing")
    response = client.post("/api/import/workbooks", files=files, data={"mapping": json.dumps(mapping)})
    assert response.status_code == 201, response.text
    return response.json()


def source_files(symbol):
    paths = [SAMPLES / f"{symbol}-{kind}.xlsx" for kind in FILES]
    if not all(path.is_file() for path in paths):
        pytest.skip("Original private Moneycontrol workbooks are required")
    return [("files", (file.name, file.read_bytes())) for file in paths]


def confirm_originals(client, files, symbol, classification):
    response = client.post("/api/import/workbooks/preview?stage=true", files=files)
    assert response.status_code == 200, response.text
    staged = response.json()
    mapping = {
        "company": symbol, "symbol": symbol, "universe": "IPO" if symbol == "meesho" else "Listed",
        "company_type": classification, "altman_variant": "original" if classification == "public_manufacturing" else "nonmanufacturing",
        "blocks": [{"id": block["id"], "basis": block["basis"], "mapping": block["mapping"],
                    "currency": block["currency"] or "INR", "unit": block["unit"] or "crores",
                    "periods": [item["position"] for item in block["periods"]]} for block in staged["blocks"]],
    }
    confirmed = client.post("/api/import/workbooks/confirm", json={"upload_id": staged["upload_id"], "mapping": mapping})
    assert confirmed.status_code == 201, confirmed.text
    return confirmed.json()


def source_cells(symbol, basis, year):
    shift = int(basis == "Consolidated")
    mappings = (
        {"owners_equity": 8, "long_term_debt": 10 + shift, "short_term_debt": 16 + shift,
         "noncurrent_liabilities": 14 + shift, "current_liabilities": 20 + shift,
         **({"minority_interest": 9} if shift else {}), "ppe": 24 + shift, "intangibles": 25 + shift,
         "cwip": 26 + shift, "noncurrent_investments": 29, "inventory": 36, "receivables": 37,
         "trade_payables": 17 + shift, "current_assets": 41, "total_assets": 42},
        {"revenue": 5, "finance_cost": 15, "depreciation": 16, "sga": 17, "total_expenses": 18,
         "reported_pbt": 21, "continuing_profit": 29, "profit": 30},
        {"operating_cash_flow": 3},
    )
    traces = {}
    for kind, fields in zip(FILES, mappings):
        file = f"{symbol}-{kind}.xlsx"
        workbook = load_workbook(SAMPLES / file, read_only=True, data_only=True)
        try:
            records = list(workbook[basis].values)
            column = records[0].index(f"Mar {year % 100:02}")
            for field, row in fields.items():
                label, raw = records[row - 1][0], records[row - 1][column]
                traces[field] = (file, f"{get_column_letter(column + 1)}{row}", label, raw, float(str(raw).replace(",", "")))
        finally:
            workbook.close()
    return traces


def expected_period(current, previous):
    def features(row):
        cost = row["total_expenses"] - row["finance_cost"] - row["sga"]
        return (row["receivables"] / row["revenue"], 1 - cost / row["revenue"],
                1 - (row["current_assets"] + row["ppe"] + row["cwip"] + row["noncurrent_investments"]) / row["total_assets"],
                row["depreciation"] / (row["ppe"] + row["intangibles"] + row["depreciation"]),
                row["sga"] / row["revenue"], (row["current_liabilities"] + row["long_term_debt"]) / row["total_assets"], cost)

    a, b = features(current), features(previous)
    c, p = current, previous
    indices = {"DSRI": a[0] / b[0] if b[0] > 0 else None, "GMI": b[1] / a[1] if min(a[1], b[1]) > 0 else None,
               "AQI": a[2] / b[2] if a[2] >= 0 and b[2] > 0 else None, "SGI": c["revenue"] / p["revenue"],
               "DEPI": b[3] / a[3], "SGAI": a[4] / b[4], "LVGI": a[5] / b[5],
               "TATA": (c["continuing_profit"] - c["operating_cash_flow"]) / c["total_assets"]}
    coefficients = (.92, .528, .404, .892, .115, -.172, -.327, 4.697)
    score = -4.84 + sum(coef * v for coef, v in zip(coefficients, indices.values())) if None not in indices.values() else None
    signals = {"CASH": c["operating_cash_flow"] / c["profit"] if c["profit"] > 0 else None,
               "REC": c["receivables"] / p["receivables"] - c["revenue"] / p["revenue"] if p["receivables"] > 0 else None,
               "INV": c["inventory"] / p["inventory"] - a[6] / b[6] if p["inventory"] > 0 else None,
               "ACC": (c["profit"] - c["operating_cash_flow"]) / ((c["total_assets"] + p["total_assets"]) / 2),
               "LEV": (c["long_term_debt"] + c["short_term_debt"]) / c["total_assets"]}
    return indices, score, signals, a[6]


def comparison(expected, actual):
    if expected is None:
        assert actual is None
        return "Unavailable", "Unavailable", "—"
    assert actual == pytest.approx(expected, abs=1e-11)
    return f"{expected:.10f}", f"{actual:.10f}", f"{actual - expected:.2g}"


def test_original_moneycontrol_reconciles_to_source_cells_and_api(tmp_path):
    client = TestClient(create_app(tmp_path / "phase12.sqlite3"))
    keys = {}
    sections = []
    for symbol, basis, year, classification in SCOPES:
        if symbol not in keys:
            files = source_files(symbol)
            # Commit the three uploads separately to exercise persistence and case merging.
            first = upload(client, files[:1], symbol, classification)
            assert first["sector"] == "Unknown"
            assert upload(client, files[1:2], symbol)["id"] == first["id"]
            assert upload(client, files[2:], symbol)["id"] == first["id"]
            # The already-ingested originals must also be idempotent when submitted together.
            assert upload(client, files, symbol)["id"] == first["id"]
            assert confirm_originals(client, files, symbol, classification)["id"] == first["id"]
            keys[symbol] = first["id"]

        route = f"/api/cases/{keys[symbol]}"
        query = {"series": f"{basis}:INR", "synthetic": "false", "start": year - 1, "end": year}
        response = client.get(route, params=query)
        assert response.status_code == 200, response.text
        detail = response.json()
        assert {item["basis"] for item in detail["series"]} == {"Standalone", "Consolidated"}
        assert detail["case"]["company_type"] == classification
        period = next(item for item in detail["analysis"]["periods"] if item["year"] == year)
        assert period["prior_year"] == year - 1
        canonical = {item["fiscal_year"]: item for item in detail["case"]["statements"] if item["basis"] == basis}
        source_report = []
        figures = []
        for fiscal in (year, year - 1):
            source = source_cells(symbol, basis, fiscal)
            figures.append({name: entry[-1] for name, entry in source.items()})
            for name, (file, cell, label, raw, amount) in source.items():
                row = canonical[fiscal]
                saved = row["provenance"][name]
                assert (saved["file"], saved["sheet"], saved["cell"], saved["label"]) == (file, basis, cell, label)
                assert saved["raw_value"] == str(raw)
                expected, actual, delta = comparison(amount, row["amounts"][name])
                source_report.append(f"| {fiscal} | {name} | {file} · {basis}!{cell} · {label} | {expected} | {actual} | {delta} |")

        expected_indices, score, expected_signals, cost = expected_period(*figures)
        inputs = {item["field"]: item for item in period["financial_inputs"]}
        current = figures[0]
        expected_derived = {"cost_of_sales": cost, "debt": current["long_term_debt"] + current["short_term_debt"],
                            "equity": current["owners_equity"] + current.get("minority_interest", 0),
                            "total_liabilities": current["current_liabilities"] + current["noncurrent_liabilities"]}
        output_report = []
        for name, value in expected_derived.items():
            entry = inputs[name]
            assert entry["sources"], name
            if entry["status"] == "available":
                assert name == "equity" and basis == "Standalone" and entry["sources"][0]["label"] == "Total Shareholders Funds"
            else:
                assert entry["status"] == "derived" and entry["formula"], name
            output_report.append((name, *comparison(value, entry["value"]), entry["formula"] or "Reported owners' equity"))
        for item in period["beneish"]["indices"]:
            output_report.append((item["id"], *comparison(expected_indices[item["id"]], item["value"]),
                                  item["unavailable_reason"] or item["formula"]))
            assert item["inputs"]
        assert period["beneish"]["status"] == ("calculated" if score is not None else "insufficient_inputs")
        output_report.append(("M-Score", *comparison(score, period["beneish"]["score"]), "Threshold −1.78"))
        for item in period["signals"]:
            output_report.append((item["id"], *comparison(expected_signals[item["id"]], item["value"]),
                                  item["unavailable_reason"] or item["formula"]))
        receivables = period["receivables_comparison"]
        output_report.append((receivables["methodology_id"], *comparison(expected_signals["REC"], receivables["value"]),
                              receivables["reason"] or receivables["formula"]))
        assert receivables["investigation_lead"] is (expected_signals["REC"] is not None and expected_signals["REC"] > 0)
        assert len(receivables["inputs"]) == 4
        for operand in receivables["inputs"]:
            original = canonical[operand["year"]]["provenance"][operand["field"]]
            assert operand["sources"] == [original]
        working_capital = next(item for item in period["supplementary"] if item["id"] == "WC")
        output_report.append(("WC", *comparison(current["current_assets"] - current["current_liabilities"],
                                                working_capital["value"]), working_capital["formula"]))

        alt = period["altman"]
        assert alt["status"] == "insufficient_inputs" and alt["score"] is None
        alt_expected = [(current["current_assets"] - current["current_liabilities"]) / current["total_assets"], None,
                        (current["reported_pbt"] + current["finance_cost"]) / current["total_assets"],
                        None if classification == "public_manufacturing" else expected_derived["equity"] / expected_derived["total_liabilities"]]
        if classification == "public_manufacturing":
            alt_expected.append(current["revenue"] / current["total_assets"])
        for item, target in zip(alt["components"], alt_expected, strict=True):
            output_report.append(("Altman " + item["id"], *comparison(target, item["value"]),
                                  item["unavailable_reason"] or item["formula"]))
        assert inputs["retained_earnings"]["value"] is None
        if symbol == "meesho":
            assert inputs["inventory"]["value"] == 0
            assert inputs["inventory"]["status"] == "available"
            assert expected_signals["INV"] is None

        digit_notes = []
        for kind in ("Balance sheet", "Profit and loss", "Cash flow"):
            annual = client.get(route + "/statement-digits", params={**query, "start": year, "statement": kind}).json()
            pooled = client.get(route + "/statement-digits", params={**query, "statement": kind}).json()
            assert annual["years"] == [year]
            assert pooled["years"] == [year - 1, year]
            summaries = []
            for sample in (annual, pooled):
                assert sample["entries"] and sample["files"] and sample["excluded"]
                assert all(entry["source"]["sheet"] == basis for entry in sample["entries"])
                assert all(entry["value"] != 0 for entry in sample["entries"] if entry["reason"] is None)
                result = sample["result"]
                if result:
                    assert result["p_value"] is None and result["flagged"] is None and not result["suitable"]
                    assert sum(digit["count"] for digit in result["digits"]) == sample["included"]
                    assert result["statistic"] == pytest.approx(max(abs(digit["cumulative_gap"]) for digit in result["digits"]))
                summaries.append(f"n={sample['included']}, D={result['statistic']:.5f}" if result else f"n={sample['included']}, D unavailable")
            digit_notes.append(f"- {kind}: annual {summaries[0]}. Two-year description {summaries[1]}. No inference.")
        proof = [f"## {symbol.upper()} · {basis} · FY{year} vs FY{year-1}", "",
                 f"Altman variant: {alt['model']}. Score unavailable. The source has no separately identified retained earnings, "
                 + ("and no market equity." if classification == "public_manufacturing" else "and total reserves were not substituted."), "",
                 "| FY | Field | Workbook / evidence | Expected | API | Difference |", "| --- | --- | --- | ---: | ---: | ---: |",
                 *source_report, "", "| Output | Expected | API | Difference | Formula or reason |",
                 "| --- | ---: | ---: | ---: | --- |",
                 *["| " + " | ".join(str(v).replace("|", "¦") for v in row) + " |" for row in output_report], "",
                 *digit_notes, ""]
        sections.extend(proof)

    if os.environ.get("FINFORENSICS_WRITE_LOCAL_VALIDATION") == "1":
        checksums = [f"- `{path.name}` `{hashlib.sha256(path.read_bytes()).hexdigest()}`"
                     for path in sorted(SAMPLES.glob("*.xlsx"))]
        Path("docs/moneycontrol-validation.local.md").write_text("\n".join([
            "# Phase 1.2 Moneycontrol validation", "", "Private local report. Figures were read from the original workbook cells with openpyxl independently of application parsing. The exports omit the amount unit and currency. The import explicitly used INR crore. Successive one-file imports, workbook batch re-import, SQLite reads, and API results were checked. Numeric values were compared before rounding.", "",
            "The previously blank supplemental investment heading no longer hides the populated asset row. An explicit zero remains an available amount. A zero prior receivable or inventory denominator suppresses the associated calculation. Colgate’s recent history is standalone. Its provided consolidated data ends in FY2010. Statement observations remain descriptive because financial disclosures can be dependent or constrained.", "",
            *sections, "## Original sample fingerprints", "", *checksums, "",
        ]), encoding="utf-8")


@pytest.mark.parametrize("variant,company_type,coefficients,x4", [
    ("fal", "public_manufacturing", (1.2, 1.4, 3.3, .6, .999), 2.5),
    ("original", "public_manufacturing", (1.2, 1.4, 3.3, .6, .999), 1.25),
    ("nonmanufacturing", "nonfinancial_nonmanufacturing", (6.56, 3.26, 6.72, 1.05), .5),
])
def test_synthetic_altman_variants_and_exclusions(variant, company_type, coefficients, x4):
    year = Statement(fiscal_year=2025, basis="Consolidated", source="Synthetic fixture", end_month=3, amounts={
        "current_assets": 60, "current_liabilities": 25, "noncurrent_liabilities": 15, "retained_earnings": 10,
        "reserves_and_surplus": 88, "equity": 20, "total_assets": 100, "revenue": 120, "total_expenses": 100,
        "finance_cost": 3, "reported_pbt": 17, "long_term_debt": 15, "short_term_debt": 5,
    }, market_equity={"value": 50, "as_of": "2025-03-31", "source": "Synthetic close"})
    case = CompanyCase(company="Synthetic", symbol="SYN", universe="Listed", statements=[year],
                       altman_variant=variant, company_type=company_type)
    first = analyze(case)["periods"][0]["altman"]
    expected = (.35, .1, .23 if variant == "fal" else .2, x4, 1.2)
    assert first["score"] == pytest.approx(sum(c * x for c, x in zip(coefficients, expected)))
    assert first["status"] == "calculated" and first["zone"]
    year.amounts["retained_earnings"] = None
    assert analyze(case)["periods"][0]["altman"]["score"] is None
    case.company_type = "financial"
    ineligible = analyze(case)["periods"][0]
    assert ineligible["altman"]["status"] == ineligible["beneish"]["status"] == "not_applicable"


def test_statement_digit_pool_keeps_equal_values_from_distinct_lines():
    def entry(label, cell, unit="crores", raw=50, reason=None):
        return {"statement": "Balance sheet", "reason": reason, "source": {
            "file": "synthetic.xlsx", "sheet": "Standalone", "cell": cell, "label": label, "unit": unit, "raw": raw}}

    newer = Statement(fiscal_year=2026, source="Synthetic", basis="Standalone", end_month=3, observations=[
        entry("Trade receivables", "B3"), entry("Trade receivables", "B3"), entry("Inventory", "B4"),
        entry("Total current assets", "B5", reason="Subtotal"), entry("Short term borrowings", "B6", raw=0),
    ])
    older = Statement(fiscal_year=2025, source="Synthetic", basis="Standalone", end_month=3,
                      observations=[entry("Trade receivables", "C3", unit="lakhs")])
    case = CompanyCase(company="Synthetic", symbol="SYN", universe="Listed", statements=[newer, older])
    annual = statement_digits(case, newer.series, "Balance sheet", 2026, 2026)
    assert annual["included"] == 2 and annual["result"]["n"] == 2
    assert annual["result"]["digits"][4]["count"] == 2
    assert sorted(annual["excluded"].values()) == [1, 1, 1]
    assert not annual["result"]["suitable"] and annual["result"]["p_value"] is None
    assert statement_digits(case, newer.series, "Balance sheet")["result"] is None


def test_applicable_public_manufacturing_requires_market_equity(tmp_path):
    client = TestClient(create_app(tmp_path / "market.sqlite3"))
    year = {"fiscal_year": 2026, "basis": "Standalone", "end_month": 3, "source": "Synthetic fixture",
            "amounts": {"current_assets": 60, "current_liabilities": 25, "noncurrent_liabilities": 15,
                        "retained_earnings": 10, "equity": 20, "total_assets": 100, "revenue": 120, "reported_ebit": 20}}
    case = {"company": "Synthetic", "symbol": "SYN", "universe": "Listed", "sector": "",
            "altman_variant": "original", "company_type": "public_manufacturing", "statements": [year]}
    initial = client.post("/api/cases", json=case)
    assert initial.status_code == 201, initial.text
    result = initial.json()["analysis"]["periods"][0]["altman"]
    assert result["score"] is None and "Market equity" in result["components"][3]["unavailable_reason"]
    assert initial.json()["case"]["sector"] == "Unknown"
    with pytest.raises(ValidationError, match="fiscal closing month"):
        Statement(**year, market_equity={"as_of": "2026-02-28", "value": 50, "source": "Synthetic"})
    year["market_equity"] = {"as_of": "2026-03-31", "value": 50, "source": "Synthetic fiscal close"}
    calculated = client.post("/api/cases", json=case)
    assert calculated.status_code == 201, calculated.text
    key = calculated.json()["id"]
    assert calculated.json()["analysis"]["periods"][0]["altman"]["zone"] == "Safe"
    updated = client.get(f"/api/cases/{key}/export/csv", params={"synthetic": "false"})
    assert "Manual market equity" in updated.text and "Synthetic fiscal close" in updated.text
    year["market_equity"]["value"] = 10
    assert client.post("/api/cases", json=case).status_code == 409
    changed = client.post("/api/cases?replace=true", json=case)
    assert changed.status_code == 201 and changed.json()["analysis"]["periods"][0]["altman"]["zone"] == "Grey"
