"""Compare workbook protocols on disposable databases. Run as a module from the repo root."""

import argparse
import io
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from fastapi.testclient import TestClient
from openpyxl import Workbook

from backend import workbooks
from backend.main import create_app


KINDS = {
    "profit-loss": ("Revenue from Operations", "Net Profit"),
    "balance-sheet": ("Total Assets", "Inventories", "Trade Receivables"),
    "cash-flow": ("Net Cash Flow from Operating Activities",),
}


def fixture():
    files = []
    for kind, labels in KINDS.items():
        book = Workbook()
        for index, basis in enumerate(("Standalone", "Consolidated")):
            sheet = book.active if index == 0 else book.create_sheet()
            sheet.title = basis
            sheet.append(["Indicator", *(f"Mar {year:02}" for year in range(3, 27))])
            for position, label in enumerate(labels):
                sheet.append([label, *(1000 * (position + 1) + year for year in range(24))])
            for position in range(150):
                sheet.append([f"Synthetic disclosure {position}", *(position * year for year in range(24))])
        stream = io.BytesIO()
        book.save(stream)
        files.append(("files", (f"synthetic-{kind}.xlsx", stream.getvalue())))
    return files


def mapping_for(blocks, symbol):
    return {"company": symbol, "symbol": symbol, "universe": "Listed", "blocks": [
        {"id": block["id"], "basis": block["basis"], "currency": block["currency"] or "INR",
         "unit": block["unit"] or "crores", "periods": [period["position"] for period in block["periods"]],
         "mapping": block["mapping"]} for block in blocks if block["mapping"]]}


def timed(client, path, **data):
    request = client.build_request("POST", path, **data)
    body_bytes = len(request.read())
    start = perf_counter()
    response = client.send(request)
    elapsed = (perf_counter() - start) * 1000
    response.raise_for_status()
    return response.json(), body_bytes, elapsed


def measure(client, files, symbol, staged):
    route = "/api/import/workbooks"
    with patch.object(workbooks, "excel_file", wraps=workbooks.excel_file) as opens:
        preview, preview_bytes, preview_ms = timed(client, route + "/preview" + ("?stage=true" if staged else ""), files=files)
        mapping = mapping_for(preview["blocks"] if staged else preview, symbol)
        if staged:
            saved, confirm_bytes, confirm_ms = timed(client, route + "/confirm", json={"upload_id": preview["upload_id"], "mapping": mapping})
        else:
            saved, confirm_bytes, confirm_ms = timed(client, route, files=files, data={"mapping": json.dumps(mapping)})
        metrics = {"preview_body_bytes": preview_bytes, "confirm_body_bytes": confirm_bytes,
                   "total_body_bytes": preview_bytes + confirm_bytes, "workbook_opens": opens.call_count,
                   "preview_ms": preview_ms, "confirm_ms": confirm_ms, "total_ms": preview_ms + confirm_ms}
    detail = client.get(f"/api/cases/{saved['id']}?synthetic=false").json()
    return metrics, detail


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path)
    parser.add_argument("--company", default="tcs")
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--legacy-only", action="store_true")
    args = parser.parse_args()
    files = [("files", (path.name, path.read_bytes())) for kind in KINDS
             if args.directory and (path := args.directory / f"{args.company}-{kind}.xlsx")]
    files = files if args.directory else fixture()
    modes = [False] if args.legacy_only else [False, True]
    results = {mode: [] for mode in modes}
    for index in range(args.repetitions):
        details = []
        for mode in modes if index % 2 == 0 else reversed(modes):
            with TemporaryDirectory() as folder, TestClient(create_app(Path(folder) / "bench.sqlite3")) as client:
                metrics, detail = measure(client, files, "BENCH", mode)
                results[mode].append(metrics)
                details.append(detail)
        assert all(detail == details[0] for detail in details)
    print(json.dumps({"batches_per_path": args.repetitions, "file_bytes": sum(len(data) for _, (_, data) in files),
                      "financial_detail_equal": len(modes) == 2,
                      "medians": {"staged" if mode else "legacy": {key: round(median(row[key] for row in runs), 2)
                                  for key in runs[0]} for mode, runs in results.items()}}, indent=2))


if __name__ == "__main__":
    main()
