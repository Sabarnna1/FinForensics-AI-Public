"""Audited routes and upload admission for the competition gateway."""

import os
from pathlib import Path
import re
import sys
import tempfile

KIB = 1024
MIB = 1024 * KIB
JSON_BYTES = 128 * KIB
CSV_BYTES = 512 * KIB

CASE = r"/api/cases/[^/]+"
DOCS = CASE + r"/documents"
ID = r"[a-f0-9]{32}"
SERIES = DOCS + "/" + ID
VERSION = SERIES + r"/versions/[1-9][0-9]{0,3}"
EXTRACTION = VERSION + "/extractions/" + ID
INTEGRATED = DOCS + "/integrated"
READ = re.compile("|".join((
    r"/api/(?:health|fields|cases|ai/status|templates/financials\.(?:csv|xlsx))",
    CASE + r"(?:/(?:revisions(?:/export)?|export/(?:csv|xlsx)|digits/history|statement-digits|ai-reports(?:/" + ID + r")?))?",
    DOCS,
    SERIES + r"/(?:versions|operative|investigations?/" + ID + ")",
    VERSION + r"(?:/(?:original|metadata-suggestions|extractions))?",
    EXTRACTION + r"(?:/pages(?:/[1-9][0-9]{0,3})?|/structure)?",
    INTEGRATED + r"/(?:status|reports(?:/" + ID + ")?)",
)))
SOURCE = re.compile("|".join((
    SERIES + r"/lexical/(?:status|prepare|search|citation)",
    SERIES + r"/investigations",
    INTEGRATED + r"/(?:prepare|reconcile|reports(?:/" + ID + "/pdf)?)",
)))
HOSTED_AI = re.compile("|".join((
    SERIES + r"/investigations/" + ID + r"/hosted(?:/preview)?",
    INTEGRATED + r"/synthesis(?:/preview)?",
)))
WRITES = re.compile(r"/api/cases|" + DOCS + "/issuer")


def rules(method, path, *, uploads=False, inference=False):
    """Return the maximum body and permitted content type. None denies a route."""
    if method in {"GET", "HEAD"} and READ.fullmatch(path):
        return 0, None
    if method != "POST":
        return None
    if SOURCE.fullmatch(path) or (uploads and WRITES.fullmatch(path)) or (inference and HOSTED_AI.fullmatch(path)):
        return JSON_BYTES, "application/json"
    if uploads and path == "/api/import/csv":
        return CSV_BYTES, "multipart/form-data"
    return None


def verify_hard_storage(root, maximum, *, mounts=Path("/proc/self/mountinfo")):
    """Require an actual separately mounted Linux tmpfs and a temporary spool on it."""
    if sys.platform != "linux" or not 16 * MIB <= maximum <= 256 * MIB:
        raise ValueError("Upload mode requires a bounded Linux tmpfs.")
    # Supported deployment uses no spaces or mountinfo escape sequences.
    spool = Path(os.getenv("TMPDIR", ""))
    if (not spool.is_absolute() or spool.resolve() != spool or not spool.is_dir()
            or spool.is_relative_to(root) or Path(tempfile.gettempdir()).resolve() != spool):
        raise ValueError("Configure a dedicated multipart spool on the same tmpfs.")
    for entry in mounts.read_text(encoding="utf-8").splitlines():
        left, right = entry.split(" - ", 1)
        fields = left.split()
        flags = set(fields[5].split(","))
        mounted = Path(fields[4])
        if (right.split()[0] == "tmpfs" and {"nodev", "nosuid", "noexec"} <= flags
                and root.is_relative_to(mounted) and spool.is_relative_to(mounted)):
            capacity = os.statvfs(mounted)
            if (0 < capacity.f_blocks * capacity.f_frsize <= maximum
                    and root.stat().st_dev == spool.stat().st_dev == mounted.stat().st_dev):
                return
    raise ValueError("The workspace and multipart spool must share a verified bounded tmpfs.")


def available_bytes(root):
    if sys.platform != "linux":
        return None
    stats = os.statvfs(root)
    return stats.f_bavail * stats.f_frsize


def storage_bytes(root):
    total = 0
    for entry in root.rglob("*"):
        if not entry.is_symlink() and entry.is_file():
            info = entry.stat()
            total += max(info.st_size, getattr(info, "st_blocks", 0) * 512)
    return total
