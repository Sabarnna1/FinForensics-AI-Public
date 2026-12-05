"""Measure cold and warm Phase 1.3B requests using synthetic SQLite data."""

import argparse
from io import BytesIO
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from backend import analysis
from backend.caching import AnalysisCache
from backend.main import create_app
from backend.store import Repository, case_id
from scripts.benchmark_database import population


def timed(operation):
    start = perf_counter()
    result = operation()
    return (perf_counter() - start) * 1000, result


def request(client, route):
    response = client.get(route + ("&" if "?" in route else "?") + "synthetic=false")
    response.raise_for_status()
    return response.content


def cells(content):
    workbook = load_workbook(BytesIO(content), read_only=True)
    try:
        return list(workbook.active.values)
    finally:
        workbook.close()


def measure_route(path, route, repetitions):
    with TestClient(create_app(path, cache_enabled=False)) as client:
        reference = request(client, route)
        baseline = median(timed(lambda: request(client, route))[0] for _ in range(repetitions))
    cold = []
    for _ in range(repetitions):
        with TestClient(create_app(path)) as client:
            duration, result = timed(lambda: request(client, route))
            cold.append(duration)
    assert cells(reference) == cells(result) if route.endswith("xlsx") else reference == result
    app = create_app(path)
    with TestClient(app) as client:
        request(client, route)
        warm = median(timed(lambda: request(client, route))[0] for _ in range(repetitions))
    return baseline, median(cold), warm, app.state.analysis_cache.stats()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repetitions", type=int, default=5)
    repetitions = parser.parse_args().repetitions
    if repetitions < 1:
        parser.error("repetitions must be positive")
    history = list(population())[:8]
    for case in history:
        for sample in case.samples:
            sample.values = sample.values[:2500] + [10000]
    case = history[0]
    key = case_id(case)
    root = "/api/cases/" + key
    with TemporaryDirectory(prefix="finforensics-cache-bench-") as folder:
        path = Path(folder) / "synthetic.sqlite3"
        repository = Repository(path)
        repository.store(history)
        routes = {
            "Dashboard list": "/api/cases",
            "Full detail": root,
            "Historical range": root + "?start=2021&end=2025",
            "Annual Benford": root + "/digits/history?start=2026&end=2026",
            "Pooled Benford": root + "/digits/history",
            "CSV export": root + "/export/csv",
            "XLSX export": root + "/export/xlsx",
        }
        print("8 synthetic cases; 48 statements and 4 x 2501 observations per case.", flush=True)
        print("Medians in ms: disabled / cold / warm; warm cache hits/misses by tier.", flush=True)
        for name, route in routes.items():
            disabled, cold, warm, stats = measure_route(path, route, repetitions)
            counters = " ".join(f"{k}={v.get('hits', 0)}/{v.get('misses', 0)}" for k, v in stats.items() if v["entries"])
            print(f"{name}: {disabled:.2f} / {cold:.2f} / {warm:.2f}; {counters}", flush=True)
        hydrated = repository.get(key, include_observations=False)
        expected = analysis.analyze(hydrated)
        dedicated = AnalysisCache()
        assert dedicated.analyze(hydrated) == expected
        uncached = median(timed(lambda: analysis.analyze(hydrated))[0] for _ in range(repetitions))
        cold = median(timed(lambda: AnalysisCache().analyze(hydrated))[0] for _ in range(repetitions))
        warm = median(timed(lambda: dedicated.analyze(hydrated))[0] for _ in range(repetitions))
        print(f"Repeated analysis: {uncached:.2f} / {cold:.2f} / {warm:.2f}", flush=True)
        a, b = hydrated.samples[:2]
        simulation_new, simulation_reused = [], []
        for _ in range(repetitions):
            service = AnalysisCache()
            duration, _ = timed(lambda: service.annual("issuer-a", a))
            simulation_new.append(duration)
            duration, result = timed(lambda: service.annual("issuer-b", b))
            assert result == analysis.analyze_digits(b) and service.nulls.stats()["hits"] == 1
            simulation_reused.append(duration)
        print(f"New / reused null with distinct observed data: {median(simulation_new):.2f} / {median(simulation_reused):.2f} ms")
        print("Analysis cache entries and encoded payload bytes:", dedicated.stats())
        print("SQLite file bytes with cache disabled or enabled:", path.stat().st_size)


if __name__ == "__main__":
    main()
