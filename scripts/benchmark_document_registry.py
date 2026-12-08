"""Offline registry timing with disposable data and permissioned original PDFs."""

import argparse
import io
import json
import platform
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

import pypdf
from fastapi.testclient import TestClient

from backend import document_storage
from backend.demo import demo_cases
from backend.main import create_app
from backend.providers import Settings
from backend.store import Repository, case_id
from backend.store_schema import sqlite
from scripts.benchmark_financial_foundation import measure, stats


def synthetic_pdf():
    writer = pypdf.PdfWriter()
    writer.add_blank_page(72, 72)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def run(path, pdfs, iterations):
    files = [synthetic_pdf(), *pdfs]
    results = []
    for index, source in enumerate(files):
        timings = {name: [] for name in ("upload_and_review", "stage_hash_copy", "structural_worker",
                                         "register_new", "stage_duplicate", "list", "detail")}
        for iteration in range(iterations + 1):
            # Every first registration installs a new blob on the same local filesystem.
            database = path / f"synthetic-{index}-{iteration}.sqlite3"
            case = demo_cases()[0]
            repo = Repository(database)
            repo.store([case])
            base = f"/api/cases/{case_id(case)}/documents"
            probe, hashes = document_storage.inspect_pdf, document_storage.hashes
            worker_ms, stage_hash_ms = [], []

            def timed_probe(*args):
                elapsed, result = measure(lambda: probe(*args))
                worker_ms.append(elapsed)
                return result

            def timed_hashes(*args, **kwargs):
                elapsed, result = measure(lambda: hashes(*args, **kwargs))
                stage_hash_ms.append(elapsed)
                return result

            with TestClient(create_app(database, llm_settings=Settings()), client=("127.0.0.1", 50000)) as client:
                client.post(base + "/issuer", json={"confirmed": True, "legal_name": "Synthetic benchmark scope"}).raise_for_status()

                def stage():
                    stream = source.open("rb") if isinstance(source, Path) else io.BytesIO(source)
                    with stream:
                        response = client.post(base + "/stage", files={"file": ("benchmark.pdf", stream, "application/pdf")})
                    response.raise_for_status()
                    return response.json()

                with patch.object(document_storage, "inspect_pdf", timed_probe), patch.object(document_storage, "hashes", timed_hashes):
                    stage_ms, preview = measure(stage)
                registration_ms, created = measure(lambda: client.post(base + "/register", json={
                    "upload_id": preview["upload_id"], "confirmed": True,
                    "filing": {"document_type": "annual_report", "label": "Registry benchmark fixture"},
                }))
                created.raise_for_status()
                identity = created.json()["filing"]
                duplicate_ms, duplicate = measure(stage)
                if duplicate["existing_registrations"] != [{"series_id": identity["series_id"], "version": 1}]:
                    raise RuntimeError("Benchmark duplicate identity did not match the original registration.")
                client.delete(f"{base}/stage/{duplicate['upload_id']}").raise_for_status()
                detail_route = f"{base}/{identity['series_id']}/versions/1"
                if iteration:
                    for name, elapsed in (("upload_and_review", stage_ms), ("stage_hash_copy", stage_hash_ms[0]),
                                          ("structural_worker", worker_ms[0]), ("register_new", registration_ms),
                                          ("stage_duplicate", duplicate_ms)):
                        timings[name].append(elapsed)
                    for _ in range(5):
                        for name, route in (("list", base), ("detail", detail_route)):
                            elapsed, response = measure(lambda: client.get(route))
                            response.raise_for_status()
                            timings[name].append(elapsed)
                client.delete(detail_route).raise_for_status()
        results.append({"fixture": "synthetic_blank" if index == 0 else f"permissioned_original_{index}",
                        "bytes": preview["byte_count"], "pages": preview["page_count"],
                        "timings": {name: stats(values) for name, values in timings.items()}})
    return {"fixtures": results, "memory_limit_mib": 256, "peak_memory_measured": False, "hosted_calls": 0,
            "python": platform.python_version(), "platform": platform.system(), "sqlite": sqlite.sqlite_version,
            "pypdf": pypdf.__version__, "worker_restarted_each_upload": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", action="append", default=[], type=Path, help="Permissioned PDF used read-only. Path and contents are omitted from results.")
    parser.add_argument("--iterations", default=5, type=int)
    args = parser.parse_args()
    if not (1 <= args.iterations <= 12 and len(args.pdf) <= 4):
        parser.error("Use one to twelve iterations and at most four permissioned PDFs.")
    start = perf_counter()
    # Place disposable files on the workspace volume for comparable local I/O.
    root = Path("data/checkpoints")
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="document-benchmark-", dir=root) as folder:
        result = run(Path(folder), args.pdf, args.iterations)
    result["total_seconds"] = round(perf_counter() - start, 3)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
