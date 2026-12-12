"""Stage exact reviewed D2 source pages without admitting or signing them."""

import argparse
from importlib.metadata import version
import json
import os
from pathlib import Path
import subprocess
import sys

from backend.knowledge import MAX_SOURCE, bounded_read, sha


def write_exact(root, name, data):
    try:
        with (root / name).open("xb") as stream:
            stream.write(data)
    except FileExistsError:
        if bounded_read(root, name, MAX_SOURCE) != data:
            raise ValueError("Existing staged bytes differ.")


def stage(source, target, expected, selected, page_count):
    data = bounded_read(source.parent, source.name, MAX_SOURCE)
    if sha(data) != expected or not data.startswith(b"%PDF-"):
        raise ValueError("Source does not match the verified original.")
    if not 1 <= page_count <= 200 or any(not 1 <= i <= page_count for i in selected):
        raise ValueError("Select valid physical PDF pages numbered from one.")
    workers = Path(__file__).resolve().parents[1] / "backend"
    env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "TMPDIR") if key in os.environ}
    count = subprocess.run([sys.executable, "-I", str(workers / "pdf_structure.py"), str(source),
                            "200"], capture_output=True, env=env, check=True, timeout=15)
    if json.loads(count.stdout).get("pages") != page_count:
        raise ValueError("Source page count did not reconcile.")
    extracted = subprocess.run([sys.executable, "-I", str(workers / "pdf_text_worker.py"), str(source), expected,
                                str(len(data)), str(page_count), version("pypdf")], capture_output=True,
                               env=env, check=True, timeout=45)
    records = [json.loads(line) for line in extracted.stdout.splitlines()]
    if not records or records[-1] != {"result": "completed"}:
        raise ValueError("Bounded native extraction did not complete.")
    pages = {}
    for item in records[:-1]:
        physical = item["page_index"] + 1
        if physical in selected and item["status"] == "native" and not item["warnings"]:
            pages[physical] = item["text"].encode("utf-8")
    if set(pages) != set(selected):
        raise ValueError("A selected page failed native quality checks. Withhold it for manual review.")
    target.mkdir(parents=True, exist_ok=True)
    write_exact(target, expected + ".pdf", data)
    result = []
    for page, text in sorted(pages.items()):
        page_hash = sha(text)
        write_exact(target, f"{expected}.{page}.{page_hash}.txt", text)
        result.append(dict(page=page, page_sha256=page_hash, codepoints=len(text.decode("utf-8"))))
    return dict(source_sha256=expected, pages=result, state="pending_review")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--target", type=Path, required=True)
    parser.add_argument("--source-sha256", required=True)
    parser.add_argument("--page-count", type=int, required=True)
    parser.add_argument("--pages", type=int, nargs="+", required=True)
    parser.add_argument("--local-preparation-rights-reviewed", action="store_true", required=True)
    args = parser.parse_args()
    if len(args.pages) > 24 or version("pypdf") != "7.2.0":
        parser.error("Use at most 24 pages and the pinned pypdf version.")
    try:
        result = stage(args.source.resolve(), args.target.resolve(), args.source_sha256, args.pages, args.page_count)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Knowledge staging failed ({type(error).__name__}). No signed release was produced.\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
