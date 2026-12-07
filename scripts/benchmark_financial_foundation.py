"""Measure local financial paths with identical synthetic data before and after changes."""

import argparse
from datetime import date
import json
import os
from pathlib import Path
import platform
from statistics import median, quantiles
from tempfile import TemporaryDirectory
from time import perf_counter

from fastapi.testclient import TestClient

from backend.analysis import analyze
from backend.brief_budget import plan_brief
from backend.brief_evidence import prepare_evidence
from backend.brief_service import SYSTEM_PROMPT
from backend.demo import demo_cases
from backend.main import create_app
from backend.providers import Settings
from backend.store import Repository, case_id
from backend.store_schema import sqlite
from scripts.benchmark_staging import fixture, mapping_for


def measure(operation):
    start = perf_counter()
    result = operation()
    return (perf_counter() - start) * 1000, result


def stats(times):
    return {"n": len(times), "median_ms": round(median(times), 3),
            "p95_ms": round(quantiles(times, n=20, method="inclusive")[-1], 3) if len(times) >= 20 else None}


def read(client, route, **kwargs):
    response = client.get(route, **kwargs)
    response.raise_for_status()
    return response


def write(client, route, **kwargs):
    response = client.post(route, **kwargs)
    response.raise_for_status()
    return response.json()


def run(path, iterations, *, receivables_scope=False):
    cases = demo_cases()
    case = cases[2]
    if receivables_scope:
        # Use explicitly comparable synthetic filings and a positive gap in the selected range.
        rows = [row.model_copy(update={"fiscal_start": date(row.fiscal_year - 1, 4, 1),
                                      "fiscal_end": date(row.fiscal_year, 3, 31), "end_month": 3, "restated": True})
                for row in case.statements]
        rows[0] = rows[0].model_copy(update={"amounts": {**rows[0].amounts, "receivables": 140}})
        case = cases[2] = case.model_copy(update={"statements": rows})
    key = case_id(case)
    base = f"/api/cases/{key}"
    series = case.statements[0].series
    scope = {"synthetic": False, "series": series, "start": 2025, "end": 2026}
    latest = case.statements[0]
    changed = latest.model_copy(update={"amounts": {**latest.amounts, "revenue": latest.amounts["revenue"] + 1}})
    repo = Repository(path)
    repo.store(cases)
    repo.store([case.model_copy(update={"statements": [changed], "sample": None, "samples": []})], merge=True, replace=True)
    case = repo.get(key)
    settings = Settings(enabled=True, provider="mock")
    routes = {
        "company_list": ("/api/cases", {"synthetic": False}),
        "company_detail": (base, {"synthetic": False}),
        "historical_range": (base, {**scope, "start": 2020}),
        "financial_revisions": (base + "/revisions", {"series": series, "year": 2026}),
        "annual_benford": (base + "/digits/history", {**scope, "start": 2026}),
        "pooled_benford": (base + "/digits/history", scope),
    }
    if receivables_scope:
        routes.update({"financial_csv": (base + "/export/csv", scope), "financial_xlsx": (base + "/export/xlsx", scope)})
    app = create_app(path, llm_settings=settings)
    with TestClient(app) as client:
        created = write(client, base + "/ai-brief", json={**scope, "consent": False})
        report_id = created["report"]["id"]
        routes["saved_ai_report"] = (f"{base}/ai-reports/{report_id}", {"synthetic": False})
        for route, params in routes.values():
            read(client, route, params=params)
        warm = {name: stats([measure(lambda: read(client, route, params=params))[0] for _ in range(iterations)])
                for name, (route, params) in routes.items()}
        cache = app.state.analysis_cache.stats()
        budget = lambda: write(client, base + "/ai-brief/budget", json={**scope, "consent": False})
        budget_sample = budget()
        warm["ai_budget_and_candidates"] = stats([measure(budget)[0] for _ in range(iterations)])

    with TestClient(create_app(path.with_name("workbooks.sqlite3"), llm_settings=settings)) as client:
        files = fixture()
        preview_ms, confirm_ms, payload_bytes, block_count = [], [], sum(len(f[1][1]) for f in files), 0
        for attempt in range(11):
            elapsed, preview = measure(lambda: write(client, "/api/import/workbooks/preview?stage=true", files=files))
            block_count = len(preview["blocks"])
            mapping = mapping_for(preview["blocks"], f"PHASE203B-{attempt}")
            saved_ms, _ = measure(lambda: write(client, "/api/import/workbooks/confirm",
                json={"upload_id": preview["upload_id"], "mapping": mapping}))
            if attempt:
                preview_ms.append(elapsed)
                confirm_ms.append(saved_ms)
        warm.update(workbook_preview=stats(preview_ms), workbook_confirmation=stats(confirm_ms))

    # Use a fresh application cache on each first request, with process and OS already loaded.
    cold = {}
    for name in ("company_list", "company_detail", "historical_range", "financial_revisions", "saved_ai_report"):
        route, params = routes[name]
        times = []
        for _ in range(5):
            with TestClient(create_app(path, llm_settings=settings)) as fresh:
                times.append(measure(lambda: read(fresh, route, params=params))[0])
        cold[name] = stats(times)

    result = analyze(case, series=series, start=2025, end=2026)
    evidence = prepare_evidence(case, result, False)
    direct = {name: stats([measure(operation)[0] for _ in range(iterations)]) for name, operation in {
        "historical_no_cache": lambda: analyze(case, series=series, start=2020, end=2026, include_digits=False),
        "evidence_projection": lambda: prepare_evidence(case, result, False),
        "candidate_plan": lambda: plan_brief(SYSTEM_PROMPT, evidence, settings),
    }.items()}
    return {"synthetic_cases": len(cases), "initial_statements": sum(len(c.statements) for c in cases),
            "workbook_bytes": payload_bytes, "workbook_blocks": block_count, "tokenizer": budget_sample["tokenizer"],
            "receivables_scope": receivables_scope, "ai_budget": {key: budget_sample[key] for key in (
                "estimated_input_tokens", "estimated_total_tokens", "candidates", "evidence_records")}, "warm": warm, "cold": cold,
            "direct": direct, "cache_after_warm_reads": cache, "hosted_calls": 0,
            "environment": {"python": platform.python_version(), "sqlite": sqlite.sqlite_version,
                            "system": platform.system(), "logical_cpus": os.cpu_count()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=24)
    parser.add_argument("--receivables-scope", action="store_true", help="Time an eligible disclosed-interval case and its exports")
    args = parser.parse_args()
    if args.iterations < 20:
        parser.error("Use at least 20 observations for the warm p95")
    with TemporaryDirectory(prefix="finforensics-foundation-bench-") as directory:
        print(json.dumps(run(Path(directory) / "benchmark.sqlite3", args.iterations, receivables_scope=args.receivables_scope), indent=2))


if __name__ == "__main__":
    main()
