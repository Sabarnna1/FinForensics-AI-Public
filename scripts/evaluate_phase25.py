"""Replay the frozen synthetic evaluation on a fresh disposable SQLite file."""

import argparse
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from io import BytesIO
import json
from math import isclose
from pathlib import Path
import platform
from statistics import mean, median
from textwrap import wrap
from time import monotonic, perf_counter, sleep

from fastapi.testclient import TestClient
import httpx
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from backend.analysis import analyze_period
from backend.brief_budget import compact_json
from backend.embedding_runtime import EmbeddingRuntime
from backend.integrated_synthesis import FORMAT, SYSTEM
from backend.main import create_app
from backend.models import CompanyCase, Statement
from backend.providers import GroqProvider, Settings
from backend.store import Repository


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "evaluation/phase25"
IDENTITY_FILES = ("cases.json", "reviewer-key.json", "design.json")


def digest(data):
    return sha256(data).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def source_pdf(case):
    buffer = BytesIO()
    canvas = Canvas(buffer, pagesize=A4, invariant=1)
    canvas.setTitle(f"Synthetic filing {case['id']} FY{case['filing_year']}")
    for heading, paragraph in case["pages"]:
        text = canvas.beginText(46, 780)
        text.setFont("Helvetica", 11)
        for line in [heading, *paragraph.splitlines()]:
            for wrapped in wrap(line, 86):
                text.textLine(wrapped)
        text.textLine("")
        text.textLine(f"Synthetic research fixture, {case['id']}, FY{case['filing_year']}")
        canvas.drawText(text)
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def frozen_identity(catalog):
    return {
        "files": {name: digest(compact_json(load(FIXTURES / name)).encode()) for name in IDENTITY_FILES},
        "pdf_sha256": {case["id"]: digest(source_pdf(case)) for case in catalog["cases"]},
        "prompt_sha256": digest(SYSTEM.encode()),
        "schema_sha256": digest(compact_json(FORMAT).encode()),
        "financial_reference": "independent-decimal-v1",
    }


def checked_inputs():
    data, key, design = (load(FIXTURES / name) for name in IDENTITY_FILES)
    freeze = load(FIXTURES / "freeze.json")
    if frozen_identity(data) != freeze["identity"]:
        raise ValueError("Frozen inputs, reviewer key, source bytes, prompt or schema changed")
    if {case["id"] for case in data["cases"]} != set(key["cases"]):
        raise ValueError("Frozen case and reviewer identities differ")
    return data, key, design, freeze


def statement(catalog, case, current):
    year = 2026 if current else 2025
    interval = catalog["scope"]["fiscal_interval_current" if current else "fiscal_interval_previous"]
    values = dict(zip(catalog["columns"], case["current" if current else "previous"], strict=True))
    values["continuing_profit"] = values["profit"]
    source = f"Synthetic evaluation {case['id']} FY{year}"
    trace = {key: {"file": f"{case['id']}-statements.csv", "sheet": "CSV", "cell": f"R{3 if current else 2}C{index + 8}",
                   "label": key, "unit": "crores", "raw": value}
             for index, (key, value) in enumerate(values.items()) if value is not None}
    market = {"value": case["market_equity"], "as_of": interval[1], "source": source} if current and "market_equity" in case else None
    return Statement(fiscal_year=year, fiscal_start=interval[0], fiscal_end=interval[1], basis=catalog["basis"],
                     currency=catalog["currency"], source=source, amounts=values, provenance=trace, market_equity=market)


def reference_values(previous, current):
    """Independent two-period arithmetic from the published coursework operands."""
    old, new = ({key: Decimal(str(val)) if val is not None else None for key, val in row.amounts.items()}
                for row in (previous, current))
    sales, assets, profit, cfo = (new[k] for k in ("revenue", "total_assets", "profit", "operating_cash_flow"))
    sales_growth_factor = sales / old["revenue"]
    working = new["current_assets"] - new["current_liabilities"]
    def residual(row):
        return (row["total_assets"] - sum(row[k] for k in ("current_assets", "ppe", "cwip", "noncurrent_investments"))) / row["total_assets"]
    def dep_rate(row):
        return row["depreciation"] / (row["ppe"] + row["intangibles"] + row["depreciation"])
    def leverage(row):
        return (row["current_liabilities"] + row["long_term_debt"]) / row["total_assets"]
    indices = {
        "DSRI": new["receivables"] * old["revenue"] / (sales * old["receivables"]),
        "GMI": (1 - old["cost_of_sales"] / old["revenue"]) / (1 - new["cost_of_sales"] / sales),
        "AQI": residual(new) / residual(old), "SGI": sales_growth_factor,
        "DEPI": dep_rate(old) / dep_rate(new), "SGAI": new["sga"] * old["revenue"] / (sales * old["sga"]),
        "LVGI": leverage(new) / leverage(old), "TATA": (profit - cfo) / assets if cfo is not None else None,
    }
    m = None
    if cfo is not None:
        coefficients = (".920", ".528", ".404", ".892", ".115", "-.172", "-.327", "4.697")
        m = Decimal("-4.840") + sum(Decimal(c) * value for c, value in zip(coefficients, indices.values(), strict=True))
    z = None
    if current.market_equity:
        ebit = sales - new["total_expenses"] + new["finance_cost"]
        z = ((Decimal("1.2") * working + Decimal("1.4") * new["retained_earnings"] + Decimal("3.3") * ebit
              + Decimal(".999") * sales) / assets + Decimal(".6") * Decimal(str(current.market_equity.value)) / new["debt"])
    signals = {"CASH": cfo / profit if cfo is not None else None,
               "REC": new["receivables"] / old["receivables"] - sales_growth_factor,
               "INV": new["inventory"] / old["inventory"] - new["cost_of_sales"] / old["cost_of_sales"],
               "ACC": (profit - cfo) / ((assets + old["total_assets"]) / 2) if cfo is not None else None,
               "LEV": new["debt"] / assets}
    limits = {"CASH": (".70", 3), "REC": (".15", 3), "INV": (".15", 2), "ACC": (".08", 3), "LEV": (".55", 1)}
    weights = {key: weight for key, (_, weight) in limits.items() if signals[key] is not None}
    flagged = [key for key in weights if (signals[key] < Decimal(limits[key][0]) if key == "CASH" else signals[key] > Decimal(limits[key][0]))]
    review = (Decimal(100) * sum(weights[key] for key in flagged) / sum(weights.values())).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return {**indices, **signals, "BENEISH": m, "ALTMAN": z, "WC": working, "CFO": cfo, "PAT": profit,
            "REVIEW": review}, flagged


def financial_result(case, key, tolerance):
    previous, current = sorted(case.statements, key=lambda row: row.fiscal_year)
    expected, flags = reference_values(previous, current)
    start = perf_counter()
    result = analyze_period(current, previous, case)
    elapsed = (perf_counter() - start) * 1000
    groups = result["beneish"]["indices"] + result["signals"] + result["supplementary"]
    observations = {item["id"]: item for item in groups}
    observed = {item["id"]: item["value"] for item in groups}
    observed.update(BENEISH=result["beneish"]["score"], ALTMAN=result["altman"]["score"],
                    REVIEW=result["review_score"], CFO=result["cfo"], PAT=result["pat"])
    records = []
    for name, value in expected.items():
        expected_value = float(value) if value is not None else None
        actual = observed[name]
        error = abs(actual - expected_value) if actual is not None and expected_value is not None else None
        passed = (actual is expected_value if expected_value is None else actual is not None and
                  isclose(actual, expected_value, abs_tol=tolerance["absolute"], rel_tol=tolerance["relative"]))
        reason = (observations.get(name, {}).get("unavailable_reason") or
                  (result["altman"]["status"] if name == "ALTMAN" else result["beneish"]["status"] if name == "BENEISH" else "CFO missing from the frozen statement")) if actual is None else None
        records.append(dict(id=f"FY2026.{name}", expected=expected_value, observed=actual, absolute_error=error,
                            matched=passed, unavailable_reason=reason))
    actual_flags = [item["id"] for item in result["signals"] if item["flagged"]]
    return dict(calculations=records, expected_flags=key["flags"], flags=actual_flags,
                flags_matched=flags == actual_flags == key["flags"], review_key_matched=int(expected["REVIEW"]) == key["review_score"],
                benford_ks="unavailable_no_reviewed_transaction_population", latency_ms=elapsed,
                basis=current.basis, currency=current.currency, year=current.fiscal_year, input_locators=current.model_dump(mode="json")["provenance"])


def answer(response, expected=200):
    if response.status_code != expected:
        raise RuntimeError(f"{response.request.url.path} returned {response.status_code}: {response.text[:500]}")
    return response.json()


def post(client, path, body=None, status=200):
    return answer(client.post(path, json=body), status)


def document_setup(client, root, case, blob):
    post(client, root + "/issuer", {"confirmed": True, "legal_name": case["issuer"]}, 201)
    upload = answer(client.post(root + "/stage", files={"file": (case["id"] + ".pdf", blob, "application/pdf")}), 201)
    year = case["filing_year"]
    filed = post(client, root + "/register", {
        "upload_id": upload["upload_id"], "confirmed": True,
        "filing": {"label": f"Synthetic FY{year} annual report", "document_type": "annual_report"},
        "scope": {"reporting_basis": "Consolidated", "currency": "INR", "fiscal_start": f"{year - 1}-04-01", "fiscal_end": f"{year}-03-31"},
    }, 201)["filing"]
    series = root + "/" + filed["series_id"]
    filing = f"{series}/versions/{filed['version']}"
    generations = filing + "/extractions"
    extraction = generations + "/" + post(client, generations, status=202)["id"]
    deadline = monotonic() + 45
    while monotonic() < deadline:
        page = answer(client.get(extraction))
        if page["state"] == "completed":
            break
        if page["state"] not in {"queued", "running"}:
            raise RuntimeError(f"Extracting {case['id']} returned {page['state']}")
        sleep(0.05)
    else:
        raise RuntimeError(f"Extracting {case['id']} exceeded the local deadline")
    post(client, extraction + "/activate?reviewed=true")
    post(client, extraction + "/structure")
    selection = {"mode": "filing_inspection", "version": filed["version"]}
    readiness = post(client, series + "/lexical/prepare", selection)
    metadata = answer(client.get(filing + "/metadata-suggestions"))
    pages = {page: answer(client.get(f"{extraction}/pages/{page}")) for page in range(1, len(case["pages"]) + 1)}
    return filed, series, selection, readiness, pages, metadata


def norm(value):
    return " ".join(value.casefold().split())


def check_passage(passage, pages):
    fragments = []
    for span in passage["spans"]:
        text = pages[span["page"]]["text"]
        assert span["page_sha256"] == digest(text.encode())
        fragments.append(text[span["start"]:span["end"]])
    return norm("\n".join(fragments)) == norm(passage["text"])


def matches_slot(passage, slot):
    return (slot["page"] in {span["page"] for span in passage["spans"]}
            and norm(slot["anchor"]) in norm(passage["text"]))


def retrieval_score(ranked, relevant):
    if not relevant:
        return dict(state="negative", returned=len(ranked), hit=None, precision=None, recall=None, rr=None)
    seen, first, precision_hits = set(), None, 0
    for rank, found in enumerate(ranked, 1):
        matched = set(found) & set(relevant)
        if matched and first is None:
            first = rank
        precision_hits += bool(matched - seen)
        seen.update(matched)
    return dict(state="positive", returned=len(ranked), relevant=len(relevant), recovered=len(seen),
                hit=int(first is not None), precision_hits=precision_hits, precision=precision_hits / len(ranked) if ranked else None,
                recall=len(seen) / len(relevant), rr=1 / first if first else 0)


def documentary_observations(client, series, selection, pages):
    rows = []
    for objective, basis in (("audit_report_readback", "Consolidated"), ("disclosed_business_risks", "Issuer"),
                             ("management_highlights", "Issuer")):
        report = post(client, series + "/investigations", {**selection, "objective": objective, "reporting_basis": basis})
        assert report["provider_state"] == "offline_source_only"
        for row in report["observations"]:
            assert check_passage(row["passage"], pages)
            rows.append(row)
    return rows


def benchmark_retrieval(client, series, selection, pages, key, k, semantic):
    results = []
    for method in ("lexical", "semantic"):
        prefix = f"{series}/{method}"
        if method == "semantic":
            ready = (post(client, prefix + "/prepare", selection) if semantic else post(client, prefix + "/status", selection))
            if ready["state"] != "ready":
                results.append(dict(method=method, availability=ready["state"], reason=ready.get("reason")))
                continue
        for query in key["queries"]:
            started = perf_counter()
            result = post(client, prefix + "/search", {**selection, "query": query["text"], "top_k": k})
            elapsed = (perf_counter() - started) * 1000
            ranked = []
            for hit in result["items"]:
                matched = sorted({slot["page"] for slot in key["slots"] if matches_slot(hit, slot)})
                citation = post(client, prefix + "/citation", {**selection, "corpus_id": result["corpus_id"], "chunk_id": hit["chunk_id"]})
                assert citation["source"] == result["source"] and citation["passage"]["chunk_id"] == hit["chunk_id"]
                assert citation["passage"]["text"] == hit["text"] and check_passage(hit, pages)
                ranked.append(dict(chunk_id=hit["chunk_id"], pages=[span["page"] for span in hit["spans"]],
                                   eligible_relevant_pages=matched, score=hit["score"], locator_verified=True))
            measures = retrieval_score([r["eligible_relevant_pages"] for r in ranked], query["pages"])
            results.append(dict(method=method, query=query["text"], relevant_pages=query["pages"], rank=ranked,
                                latency_ms=elapsed, result_state=result["state"], **measures))
    return results


def portfolio_retrieval(results):
    summaries = {}
    for method in ("lexical", "semantic"):
        rows = [row for row in results if row["method"] == method and "state" in row]
        pos = [row for row in rows if row["state"] == "positive"]
        neg = [row for row in rows if row["state"] == "negative"]
        precision = [row["precision"] for row in pos if row["precision"] is not None]
        summaries[method] = dict(positive_queries=len(pos), positive_hits=sum(row["hit"] for row in pos),
                                 precision_denominator=len(precision), macro_precision=mean(precision) if precision else None,
                                 macro_recall=mean(row["recall"] for row in pos) if pos else None,
                                 mrr=mean(row["rr"] for row in pos) if pos else None,
                                 negative_queries=len(neg), empty_negative=sum(row["returned"] == 0 for row in neg),
                                 latency=timing([row["latency_ms"] for row in rows]))
    return summaries


def timing(samples):
    return dict(n=len(samples), median_ms=median(samples), min_ms=min(samples), max_ms=max(samples)) if samples else {"n": 0}


def export_csv(folder, case, columns):
    import csv
    with (folder / f"{case['id']}-statements.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["company", "symbol", "universe", "fiscal_year", "basis", "unit", "source", *columns, "continuing_profit"])
        for year, row in zip((2025, 2026), (case["previous"], case["current"]), strict=True):
            interval = f"{year - 1}-04-01 to {year}-03-31"
            writer.writerow([case["issuer"], case["id"], "Listed", interval, "Consolidated", "crores",
                             f"Synthetic evaluation {case['id']} FY{year}", *row, row[1]])


def evaluate(output, semantic=False):
    data, key, design, freeze = checked_inputs()
    output = output.resolve()
    allowed = (ROOT / "data/checkpoints").resolve()
    if allowed not in output.parents:
        raise ValueError("Evaluation output must be a fresh directory below data/checkpoints")
    output.mkdir(parents=True, exist_ok=False)
    repository = Repository(output / "evaluation.sqlite3")
    companies = [CompanyCase(company=case["issuer"], symbol=case["id"], universe="Listed", sector="Synthetic research",
                             statements=[statement(data, case, False), statement(data, case, True)],
                             **({"company_type": "public_manufacturing", "altman_variant": "fal"} if "market_equity" in case else {}))
                 for case in data["cases"]]
    repository.store(companies)
    repository.migrate_integrated()
    config = Settings(enabled=True, api_key="phase25-local-preview-only", retries=0, timeout=60)
    attempts = []

    def reject_transport(request):
        attempts.append(str(request.url))
        raise AssertionError("The offline evaluation must never transmit a request")

    mocked = GroqProvider(config, transport=httpx.MockTransport(reject_transport))
    runtime = EmbeddingRuntime(semantic, "models/bge-small-en-v1.5")
    application = create_app(repository.path, llm_settings=config, brief_provider=mocked, integrated_provider=mocked,
                             integrated_hosted=True, documentary_hosted=False, embedding_runtime=runtime)
    results, retrieval, reviews, prepared = [], [], [], []
    with TestClient(application, client=("127.0.0.1", 50000)) as client:
        for case, company in zip(data["cases"], companies, strict=True):
            identity = case["id"]
            expected = key["cases"][identity]
            folder = output / identity
            folder.mkdir()
            blob = source_pdf(case)
            (folder / f"{identity}-filing.pdf").write_bytes(blob)
            export_csv(folder, case, data["columns"])
            case_route = f"/api/cases/Listed:{identity}/documents"
            started = perf_counter()
            filed, series, selection, readiness, pages, metadata = document_setup(client, case_route, case, blob)
            setup_ms = (perf_counter() - started) * 1000
            assert filed["sha256"] == freeze["identity"]["pdf_sha256"][identity]
            rows = documentary_observations(client, series, selection, pages)
            doc_slots = [[r["observation_id"] for r in rows if r["kind"] == slot["kind"] and matches_slot(r["passage"], slot)]
                         for slot in expected["slots"]]
            metrics = benchmark_retrieval(client, series, selection, pages, expected, design["settings"]["retrieval_k"], semantic)
            retrieval.extend(dict(case_id=identity, **row) for row in metrics)
            root = case_route + "/integrated"
            scope = dict(synthetic=False, series="Consolidated:INR", start=2025, end=2026,
                         filing=dict(series_id=filed["series_id"], version=filed["version"]))
            reconciliation = post(client, root + "/reconcile", scope)
            expected_compatible = case["filing_year"] == 2026
            assert (reconciliation["state"] == "compatible") == expected_compatible
            wrong = None
            started = perf_counter()
            if expected_compatible:
                packet = post(client, root + "/prepare", scope)
            else:
                wrong = post(client, root + "/prepare", scope, 409)["code"]
                scope = {**scope, "filing": None}
                packet = post(client, root + "/prepare", scope)
                assert packet["state"] == "financial_only" and not packet["documents"]
            preparation_ms = (perf_counter() - started) * 1000
            cross = client.post(series.replace(f"Listed:{identity}", f"Listed:{next(x['id'] for x in data['cases'] if x['id'] != identity)}")
                                + "/lexical/search", json={**selection, "query": "disclosed business context"})
            assert cross.status_code in {403, 404, 409}
            report = post(client, root + "/reports", dict(scope=scope, fingerprint=packet["fingerprint"], confirmed=True))
            report_url = root + "/reports/" + report["report"]["id"]
            started = perf_counter()
            reopened = answer(client.get(report_url))
            reopen_ms = (perf_counter() - started) * 1000
            assert reopened["evidence"]["fingerprint"] == packet["fingerprint"]
            started = perf_counter()
            pdf = client.post(report_url + "/pdf", json={"confirmed": True})
            pdf_ms = (perf_counter() - started) * 1000
            assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
            (folder / "source-report.pdf").write_bytes(pdf.content)
            financial = financial_result(company, expected, design["financial_tolerance"])
            combined_docs = [o for d in packet["documents"] for o in d["observations"]]
            combined_slots = [[r["observation_id"] for r in combined_docs if r["kind"] == slot["kind"] and matches_slot(r["passage"], slot)]
                              for slot in expected["slots"]] if expected_compatible else None
            result = dict(case_id=identity, financial=financial, documentary=dict(observations=len(rows), slots=doc_slots,
                          eligible_chunks=readiness["eligible_chunks"], native_pages=len(pages), original_sha256=filed["sha256"]),
                          integrated_source=dict(state=packet["state"], scope=reconciliation["state"], relationship=packet["relationship_status"],
                          rejected_incompatible=wrong, cross_issuer_status=cross.status_code, slots=combined_slots,
                          report_id=report["report"]["id"], fingerprint=packet["fingerprint"]),
                          integrated_hosted={"state": "unavailable_not_dispatched", "metrics": None},
                          latency_ms=dict(document_setup=setup_ms, preparation=preparation_ms, reopen=reopen_ms, pdf=pdf_ms))
            results.append(result)
            save(folder / "document-evidence.json", dict(observations=rows, pages=pages, metadata=metadata, scope=filed["scope"]))
            save(folder / "source-report.json", reopened)
            save(folder / "retrieval.json", metrics)
            review = {"case_id": identity, "question": case["task"], "financial": financial, "scope": packet["scope"],
                      "source_locators": slots_with_sources(doc_slots, rows), "contrary_evidence": expected["abstain_from"],
                      "missing_records": expected["missing"], "review_questions": expected["questions"], "hosted_claims": [],
                      "independent_review": {"status": "pending", "decision": None, "rationale": None, "identity": None, "timestamp": None}}
            reviews.append(review)
            if identity in design["proposed_hosted_cases"]:
                preview = client.post(root + "/synthesis/preview", json=scope)
                if preview.status_code != 200:
                    prepared.append(dict(case_id=identity, status="preview_unavailable", code=preview.json().get("code")))
                    continue
                value = preview.json()
                raw = value.pop("outbound_json").encode()
                value.pop("approval_id")
                wire = json.loads(raw)
                assert digest(raw) == value["body_sha256"] and wire["model"] == config.model and wire["reasoning_effort"] == "low"
                assert wire["max_completion_tokens"] == config.completion_limit and wire["response_format"] == FORMAT
                projected = json.loads(wire["messages"][1]["content"])
                assert set(projected) == {"scope", "financial", "metric_guide", "trends", "documentary", "value_encoding", "limitations"}
                assert all(phrase not in raw.decode() for phrase in expected["questions"])
                (folder / "synthetic-hosted-outbound.json").write_bytes(raw)
                receipt = dict(case_id=identity, route=root, scope=scope, **value, model=config.model, reasoning_effort="low",
                               response_mode="strict_schema", prompt_sha256=freeze["identity"]["prompt_sha256"],
                               schema_sha256=freeze["identity"]["schema_sha256"], reviewer_key_sha256=freeze["identity"]["files"]["reviewer-key.json"],
                               synthetic_only=True, live_requests=0, automatic_retries=0, status="awaiting_exact_approval")
                save(folder / "preview-receipt.json", receipt)
                prepared.append(receipt)
    assert not attempts
    save(output / "review-register.json", reviews)
    save(output / "reviewer-record.json", reviewer_records(output, reviews))
    save(output / "results.json", dict(design=design["id"], identity=freeze["identity"], platform=platform.platform(),
                                      completed_utc=datetime.now(timezone.utc).isoformat(), cases=results,
                                      retrieval=portfolio_retrieval(retrieval), hosted_previews=prepared, hosted_requests=0))


def slots_with_sources(slot_ids, observations):
    ids = {ref for slot in slot_ids for ref in slot}
    return [dict(observation_id=row["observation_id"], source=row["passage"], kind=row["kind"])
            for row in observations if row["observation_id"] in ids]


def reviewer_records(output, reviews):
    records = []
    for row in reviews:
        case = output / row["case_id"]
        sources = load(case / "document-evidence.json")
        report = load(case / "source-report.json")
        records.append(dict(case_id=row["case_id"], question=row["question"], scope=report["evidence"]["scope"],
                            source_pdf=f"{row['case_id']}/{row['case_id']}-filing.pdf",
                            observations=sources["observations"],
                            financial=[{key: entry[key] for key in ("id", "observed", "unavailable_reason")}
                                       for entry in row["financial"]["calculations"]],
                            financial_locators=row["financial"]["input_locators"],
                            supporting_ids=[], contrary_ids=[], missing_records=[], hosted_claims=row["hosted_claims"],
                            independent_review=row["independent_review"]))
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="New directory beneath data/checkpoints")
    parser.add_argument("--semantic", action="store_true", help="Use installed and pinned local BGE model")
    args = parser.parse_args()
    evaluate(args.output, args.semantic)


if __name__ == "__main__":
    main()
