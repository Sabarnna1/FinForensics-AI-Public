"""Reproduce current API timings, repository reads and a paired XLSX renderer comparison."""

import argparse
import cProfile
import io
import pstats
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from fastapi.testclient import TestClient
from openpyxl import Workbook

from backend import analysis, exports
from backend.caching import AnalysisCache
from backend.main import create_app
from backend.store import Repository, case_id
from scripts.benchmark_caching import cells, request, timed
from scripts.benchmark_database import population
from scripts.benchmark_staging import fixture, measure


def dense_renderer(rows):
    """Original Phase 1.3C worksheet renderer, retained as the benchmark control."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Financial Analysis"
    sheet.append(exports.COLUMNS)
    for row in rows:
        sheet.append(row)
    sheet.freeze_panes = "I2"
    sheet.auto_filter.ref = sheet.dimensions
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def describe(samples):
    return f"{median(samples):,.2f} [{min(samples):,.2f}, {max(samples):,.2f}]"


def api_times(path, route, repetitions):
    results = []
    for enabled in (False, True):
        with TestClient(create_app(path, cache_enabled=enabled)) as client:
            request(client, route)
            results.append([timed(lambda: request(client, route))[0] for _ in range(repetitions)])
    cold = []
    for _ in range(repetitions):
        with TestClient(create_app(path)) as client:
            cold.append(timed(lambda: request(client, route))[0])
    return " / ".join(describe(values) for values in (results[0], cold, results[1]))


def direct_analysis_times(case, repetitions):
    warm_cache = AnalysisCache()
    expected = analysis.analyze(case)
    assert warm_cache.analyze(case) == expected
    results = []
    for operation in (lambda: analysis.analyze(case), lambda: AnalysisCache().analyze(case),
                      lambda: warm_cache.analyze(case)):
        runs = []
        for _ in range(repetitions):
            duration, actual = timed(operation)
            assert actual == expected
            runs.append(duration)
        results.append(describe(runs))
    return " / ".join(results)


def xlsx_comparison(path, route, case, repetitions):
    optimized = exports.render_xlsx
    timings = {"dense": [], "sparse": []}
    with TestClient(create_app(path)) as client:
        request(client, route)
        for index in range(repetitions):
            paired = {}
            renderers = [("dense", dense_renderer), ("sparse", optimized)]
            for label, renderer in renderers if index % 2 == 0 else reversed(renderers):
                with patch.object(exports, "render_xlsx", renderer):
                    duration, paired[label] = timed(lambda: request(client, route))
                    timings[label].append(duration)
            assert cells(paired["dense"]) == cells(paired["sparse"])
    print("Paired warm XLSX API:", {label: describe(values) for label, values in timings.items()}, flush=True)

    cache = AnalysisCache()
    exports.export_case(case, "csv", analyzer=cache.analyze)
    for label, renderer in (("dense", dense_renderer), ("sparse", optimized)):
        profiler = cProfile.Profile()
        phases = {"analysis": 0.0, "render": 0.0, "save": 0.0}
        save = Workbook.save

        def time_phase(name, operation):
            def measured(*args, **kwargs):
                start = perf_counter()
                try:
                    return operation(*args, **kwargs)
                finally:
                    phases[name] += (perf_counter() - start) * 1000
            return measured

        with patch.object(Workbook, "save", time_phase("save", save)), patch.object(
            exports, "render_xlsx", time_phase("render", renderer)
        ):
            duration, _ = timed(lambda: profiler.runcall(exports.export_case, case, "xlsx",
                                                         analyzer=time_phase("analysis", cache.analyze)))
        stats = pstats.Stats(profiler)
        compression = sum(value[2] for key, value in stats.stats.items()
                          if "zlib.Compress" in key[2]) * 1000
        print(f"Profile {label} (instrumented, ms): total={duration:.2f}, analysis={phases['analysis']:.2f}, "
              f"row construction/other={duration - phases['analysis'] - phases['render']:.2f}, "
              f"worksheet population={phases['render'] - phases['save']:.2f}, "
              f"save/XML/ZIP={phases['save']:.2f}, zlib compression={compression:.2f}", flush=True)
        stats.strip_dirs().sort_stats("tottime").print_stats(7)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repetitions", type=int, default=3)
    args = parser.parse_args()
    if args.repetitions < 2:
        parser.error("Use at least two repetitions")
    repetitions = args.repetitions
    history = list(population())[:8]
    for case in history:
        for sample in case.samples:
            sample.values = sample.values[:2500] + [10000]
    case = history[0]
    key = case_id(case)
    root = "/api/cases/" + key
    with TemporaryDirectory(prefix="finforensics-phase13-") as folder:
        path = Path(folder) / "benchmark.sqlite3"
        repository = Repository(path)
        repository.initialize()
        repository.store(history)
        base = case.statements[-1]
        for index in range(60):
            revised = base.model_copy(update={"amounts": {**base.amounts, "revenue": 10000 + index}})
            repository.store([case.model_copy(update={"statements": [revised], "samples": []})], merge=True, replace=True)
        hydrated = repository.get(key, include_observations=False)
        audit_scope = f"{base.basis}:{base.currency}", base.fiscal_year
        print("8 synthetic cases; 48 statements and 4 x 2501 observations per case; 60 archived versions.", flush=True)
        print("API milliseconds, median [min, max]: disabled / cold / warm.", flush=True)
        routes = {
            "Dashboard list": "/api/cases",
            "Full detail": root,
            "Historical range": root + "?start=2021&end=2025",
            "Annual Benford": root + "/digits/history?start=2026&end=2026",
            "Pooled Benford": root + "/digits/history",
            "CSV export": root + "/export/csv",
            "XLSX export": root + "/export/xlsx",
            "Revision page": root + f"/revisions?series={audit_scope[0]}&year={audit_scope[1]}&limit=10",
        }
        for label, route in routes.items():
            print(label + ": " + api_times(path, route, repetitions), flush=True)
        print("Direct financial analysis (hydrated input):", direct_analysis_times(hydrated, repetitions), flush=True)
        print("Repository revision page:", describe([timed(lambda: repository.revision_page(
            key, *audit_scope, limit=10))[0] for _ in range(repetitions)]), flush=True)
        xlsx_comparison(path, routes["XLSX export"], hydrated, repetitions)
        files = fixture()
        runs = []
        for index in range(repetitions):
            with TestClient(create_app(Path(folder) / f"staging-{index}.sqlite3")) as client:
                stats, _ = measure(client, files, "STAGING", True)
                runs.append(stats)
        print("Staged workflow:", {field: describe([stats[field] for stats in runs])
              for field in ("preview_ms", "confirm_ms", "total_ms", "total_body_bytes", "workbook_opens")}, flush=True)


if __name__ == "__main__":
    main()
