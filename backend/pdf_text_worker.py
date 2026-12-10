"""Isolated, bounded native extraction of one verified PDF."""

import hashlib
import json
import logging
import os
from pathlib import Path
import stat
import sys
from threading import Timer
import time
import unicodedata
from datetime import datetime, timezone

if __package__:
    from .pdf_structure import limit_resources
else:
    # Isolated Python does not add the script directory to its import path.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from pdf_structure import limit_resources


CONFIG = {
    "method": "native-plain-v1", "normalization": "line-endings-v1",
    "memory_bytes": 512 * 1024**2, "cpu_seconds": 300,
    "wall_seconds": 420, "max_pages": 2000, "max_page_chars": 64_000,
    "max_output_bytes": 12 * 1024**2, "max_input_bytes": 64 * 1024**2,
}
CONFIG_HASH = hashlib.sha256(json.dumps(CONFIG, sort_keys=True).encode()).hexdigest()


class ParserWarnings(logging.Handler):
    seen = False

    def emit(self, record):
        self.seen = True


def verified_pdf(path, sha256, size):
    info = os.lstat(path)
    if (not stat.S_ISREG(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("Unsafe original")
    stream = open(path, "rb", opener=lambda name, flags: os.open(name, flags | getattr(os, "O_NOFOLLOW", 0)))
    try:
        if not 0 < size <= CONFIG["max_input_bytes"] or os.fstat(stream.fileno()).st_size != size:
            raise ValueError("Incorrect size")
        digest = hashlib.sha256()
        remaining = size
        while remaining:
            block = stream.read(min(65536, remaining))
            if not block:
                raise ValueError("Short original")
            digest.update(block)
            remaining -= len(block)
        if stream.read(1) or digest.hexdigest() != sha256:
            raise ValueError("Incorrect digest")
        stream.seek(0)
        return stream
    except BaseException:
        stream.close()
        raise


def has_image_resource(page):
    resources = page.get("/Resources")
    objects = resources.get_object().get("/XObject") if resources else None
    return bool(objects and any(obj.get_object().get("/Subtype") == "/Image" for obj in objects.get_object().values()))


def page_result(page, warnings, remaining):
    start = time.monotonic()
    flags = []
    try:
        text = page.extract_text(extraction_mode="plain") or ""
        if len(text) > CONFIG["max_page_chars"] or len(text.encode("utf-8", "surrogatepass")) > remaining:
            return "", "failed", ["output_limit"], start
        if not text.strip():
            status = "suspected_scan" if has_image_resource(page) else "empty"
        else:
            if sum(c.isalnum() for c in text) < 24:
                flags.append("little_native_text")
            lines = [line for line in text.splitlines() if line.strip()]
            if len(lines) >= 12 and sum(len(line.split()) == 1 for line in lines) * 10 >= 7 * len(lines):
                flags.append("fragmented_lines")
            if any(c == "\ufffd" or (c not in "\r\n\t" and unicodedata.category(c) in {"Cc", "Cs", "Co"}) for c in text):
                flags.append("unusual_glyphs")
            status = "native"
        if warnings.seen:
            flags.append("parser_warning")
        if flags and status == "native":
            status = "needs_review"
        return text, status, flags, start
    except (MemoryError, RecursionError):
        raise
    except Exception:
        return "", "failed", ["page_parse_failed"], start


def extract(path, sha256, size, page_count, engine_version):
    try:
        limit_resources(CONFIG["memory_bytes"], CONFIG["cpu_seconds"])
        import pypdf
    except (ImportError, OSError, ValueError):
        return "worker_unavailable"
    if pypdf.__version__ != engine_version:
        return "engine_changed"
    try:
        stream = verified_pdf(path, sha256, size)
    except (OSError, ValueError):
        return "original_mismatch"
    warning_handler = ParserWarnings()
    logger = logging.getLogger("pypdf")
    logger.addHandler(warning_handler)
    logger.propagate = False
    logger.setLevel(logging.WARNING)
    try:
        with stream:
            reader = pypdf.PdfReader(stream, strict=True)
            if reader.is_encrypted or not 0 < page_count <= CONFIG["max_pages"] or len(reader.pages) != page_count:
                return "invalid_original"
            labels = None
            if "/PageLabels" in reader.root_object:
                try:
                    labels = reader.page_labels
                except (MemoryError, RecursionError):
                    raise
                except Exception:
                    pass
            remaining = CONFIG["max_output_bytes"]
            for index, page in enumerate(reader.pages):
                warning_handler.seen = False
                label = labels[index] if labels and index < len(labels) else None
                if label and (len(label) > 128 or not label.isprintable()):
                    label = None
                text, status, flags, start = page_result(page, warning_handler, remaining)
                remaining -= len(text.encode("utf-8", "surrogatepass"))
                # Invalid Unicode cannot be stored by SQLite. Do not silently replace it.
                if any(unicodedata.category(c) == "Cs" for c in text):
                    text, status, flags = "", "failed", ["invalid_unicode"]
                print(json.dumps({"page_index": index, "pdf_label": label, "text": text, "status": status,
                                  "warnings": flags, "elapsed_ms": int((time.monotonic() - start) * 1000),
                                  "processed_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds")}), flush=True)
        return "completed"
    except (MemoryError, RecursionError):
        return "resource_limit"
    except Exception:
        return "invalid_original"
    finally:
        logger.removeHandler(warning_handler)


if __name__ == "__main__":
    deadline = Timer(CONFIG["wall_seconds"], os._exit, args=(124,))
    deadline.daemon = True
    deadline.start()
    try:
        print(json.dumps({"result": extract(sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), sys.argv[5])}), flush=True)
    finally:
        deadline.cancel()
