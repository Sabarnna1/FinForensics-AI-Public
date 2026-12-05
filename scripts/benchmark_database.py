"""Compare a trusted Phase 1.2 source checkpoint with the current repository."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from statistics import median
from tempfile import TemporaryDirectory
from threading import Event
from time import perf_counter, sleep
from types import ModuleType
from pathlib import Path
from zipfile import ZipFile

from backend.demo import demo_cases
from backend.models import CompanyCase, DigitSample
from backend.store import Repository, case_id
from backend.store_schema import sqlite


def population():
    template = demo_cases()[0].statements[0].model_dump(mode="json")
    template["end_month"] = 3
    source = {"file": "synthetic.xlsx", "sheet": "Consolidated", "cell": "B5",
              "label": "Synthetic ledger line", "unit": "crores", "raw": 50, "raw_value": "50"}
    template["observations"] = [{"statement": "Balance sheet", "source": source} for _ in range(8)]
    values = [float(10 ** ((index + .5) * 4 / 12000)) for index in range(12000)]
    for index in range(16):
        rows = [{**template, "fiscal_year": year, "basis": basis}
                for basis in ("Standalone", "Consolidated") for year in range(2003, 2027)]
        samples = [DigitSample(name="Synthetic transactions", source="Synthetic ledger", eligible=True,
                               population="synthetic", independent_across_years=True, unit="crores", currency="INR",
                               fiscal_year=year, basis="Consolidated", values=[amount * (year - 2022) for amount in values])
                   for year in range(2023, 2027)]
        yield CompanyCase(company=f"Synthetic benchmark {index}", symbol=f"BENCH{index:02}", universe="Listed",
                          statements=rows, samples=samples)


def measure(operation, repetitions=7):
    operation()
    samples = []
    for _ in range(repetitions):
        start = perf_counter()
        operation()
        samples.append((perf_counter() - start) * 1000)
    return median(samples)


def overlap(repo, write):
    started = Event()

    def timed_write():
        start = perf_counter()
        started.set()
        write()
        return (perf_counter() - start) * 1000

    with ThreadPoolExecutor(max_workers=1) as pool, closing(repo.connect()) as reader:
        reader.execute("BEGIN")
        reader.execute("SELECT COUNT(*) FROM sqlite_schema").fetchone()
        pending = pool.submit(timed_write)
        assert started.wait(5)
        sleep(.15)
        committed_before_release = pending.done()
        reader.commit()
        return committed_before_release, pending.result()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--legacy-checkpoint", type=Path, required=True,
                     help="Trusted local source ZIP containing the unmodified Phase 1.2 backend/store.py")
    arguments = cli.parse_args()
    with ZipFile(arguments.legacy_checkpoint) as source:
        legacy = ModuleType("backend.legacy_benchmark")
        legacy.__package__ = "backend"
        exec(compile(source.read("backend/store.py"), "phase12/backend/store.py", "exec"), legacy.__dict__)
    cases = list(population())
    first, key = cases[0], case_id(cases[0])
    template = first.statements[-1]
    print(f"SQLite {sqlite.sqlite_version}; 16 synthetic cases, 48 statements and 4 × 12,000 observations per case")
    print("Medians in ms. Repository reads only. Financial analysis is outside the timed region.")
    with TemporaryDirectory(prefix="finforensics-db-bench-") as directory:
        for label, kind in (("legacy", legacy.Repository), ("relational", Repository)):
            path = Path(directory) / f"{label}.sqlite3"
            repo = kind(path)
            repo.store(cases)
            listing = repo.list if label == "legacy" else repo.list_latest
            detail = (lambda: repo.get(key)) if label == "legacy" else (lambda: repo.get(key, include_observations=False))
            samples = (lambda: [item for item in repo.get(key).samples if item.fiscal_year == 2026]) if label == "legacy" else (
                lambda: repo.digit_scope(key, "Consolidated:INR", 2026, 2026))
            new_year = iter(range(2027, 2199))

            def write(add=False):
                year = next(new_year) if add else template.fiscal_year
                period = template.model_copy(update={"fiscal_year": year, "observations": [], "warnings": ["Synthetic edit"]})
                change = first.model_copy(update={"statements": [period], "sample": None, "samples": []})
                kwargs = {} if label == "legacy" else {"projection": "latest"}
                repo.store([change], merge=True, **kwargs)

            timings = {"list": measure(listing), "detail": measure(detail), "annual sample": measure(samples),
                       "add period": measure(lambda: write(True)), "merge period": measure(write)}
            concurrent, elapsed = overlap(repo, write)
            print(label, {name: round(value, 2) for name, value in timings.items()},
                  f"bytes={path.stat().st_size}, concurrent commit={concurrent}, overlap write={elapsed:.2f} ms")


if __name__ == "__main__":
    main()
