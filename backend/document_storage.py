"""Application-owned original-file paths and bounded PDF staging."""

import hashlib
import json
import ntpath
import os
import re
import stat
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import BoundedSemaphore
from uuid import uuid4

from .document_contracts import printable


BLOCK_SIZE = 64 * 1024
MAX_FILE_BYTES = 24 * 1024 * 1024
PARSER_TIMEOUT = 12


class DocumentError(RuntimeError):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code


def storage_error():
    return DocumentError(503, "document_storage_unavailable", "Local document storage is unavailable. Check the storage folder and disk space.")


def too_large(limit):
    return DocumentError(413, "document_too_large", f"The PDF exceeds the configured limit of {limit:,} bytes.")


@dataclass(frozen=True)
class DocumentLimits:
    file_bytes: int = MAX_FILE_BYTES
    max_pages: int = 1000
    stage_seconds: int = 1800
    stages: int = 12

    def __post_init__(self):
        if not (1 <= self.file_bytes <= MAX_FILE_BYTES and 1 <= self.max_pages <= 2000
                and 60 <= self.stage_seconds <= 7200 and 1 <= self.stages <= 24):
            raise ValueError("Document limits exceed the supported local bounds.")

    @classmethod
    def from_env(cls):
        return cls(file_bytes=int(os.getenv("FINFORENSICS_PDF_MAX_BYTES", str(MAX_FILE_BYTES))),
                   max_pages=int(os.getenv("FINFORENSICS_PDF_MAX_PAGES", "1000")),
                   stage_seconds=int(os.getenv("FINFORENSICS_PDF_STAGE_TTL_SECONDS", "1800")))


def display_filename(name):
    try:
        printable(name)
        if not (5 <= len(name) <= 160 and name.lower().endswith(".pdf")
                and not name.startswith(".") and name == name.strip() and not ntpath.isreserved(name)
                and not re.search(r'[/\\:<>"|?*]', name)):
            raise ValueError
    except ValueError as error:
        raise DocumentError(422, "unsafe_pdf_filename", "Choose a .pdf filename without path separators or unsafe characters.") from error
    return name


def verified_stat(path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise storage_error()
    return info


def hashes(stream, destination=None, byte_limit=MAX_FILE_BYTES):
    hasher, size = hashlib.sha256(), 0
    while block := stream.read(BLOCK_SIZE):
        size += len(block)
        if size > byte_limit:
            raise too_large(byte_limit)
        hasher.update(block)
        if destination:
            destination.write(block)
    return hasher.hexdigest(), size


def publish_original(temporary, path):
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        move = ctypes.WinDLL("kernel32", use_last_error=True).MoveFileExW
        move.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
        if not move(str(temporary), str(path), 0x008):  # MOVEFILE_WRITE_THROUGH
            raise ctypes.WinError(ctypes.get_last_error())
    else:
        os.rename(temporary, path)
        folder = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)


def inspect_pdf(path, max_pages):
    errors = {
        "invalid_pdf_signature": (422, "The file does not have a supported PDF signature."),
        "malformed_pdf": (422, "The PDF catalog or page tree is malformed or incomplete."),
        "encrypted_pdf": (422, "Encrypted PDFs are unsupported. Use an authorized unencrypted original."),
        "pdf_page_limit": (422, f"The PDF exceeds the structural limit of {max_pages} pages."),
        "pdf_resource_limit": (422, "The PDF exceeded the structural inspection resource limits."),
        "pdf_validation_unavailable": (503, "Isolated PDF structural validation is unavailable on this installation."),
        "document_storage_unavailable": (503, "The staged original could not be read for structural inspection."),
    }
    # Isolated Python and a minimal OS environment keep provider settings out of the child.
    worker = Path(__file__).with_name("pdf_structure.py").resolve()
    environment = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG") if key in os.environ}
    try:
        run = subprocess.run([
            sys.executable, "-I", "-B", str(worker), str(path), str(max_pages),
        ], env=environment, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=PARSER_TIMEOUT, check=False)
        result = json.loads(run.stdout) if run.returncode == 0 else {"code": "pdf_resource_limit"}
    except subprocess.TimeoutExpired:
        result = {"code": "pdf_resource_limit"}
    except (OSError, ValueError):
        result = {"code": "pdf_validation_unavailable"}
    if isinstance(result, dict):
        pages = result.get("pages")
        if type(pages) is int and 1 <= pages <= max_pages:
            return pages
        code = result.get("code")
        if isinstance(code, str) and code in errors:
            status, message = errors[code]
            raise DocumentError(status, code, message)
    status, message = errors["pdf_validation_unavailable"]
    raise DocumentError(status, "pdf_validation_unavailable", message)


class DocumentStorage:
    def __init__(self, database, limits):
        self.root = database.with_name(database.name + ".documents")
        self.limits = limits
        self.slots = BoundedSemaphore(2)
        project = Path(__file__).resolve().parents[1]
        self.private = not any(self.root.is_relative_to(project / name) for name in ("public", "out", ".next"))

    def directory(self, name):
        if not self.private:
            raise storage_error()
        directory = self.root / name
        for component in (self.root, directory):
            component.mkdir(mode=0o700, exist_ok=True)
            if not stat.S_ISDIR(verified_stat(component).st_mode):
                raise storage_error()
        return directory

    def staged_path(self, upload_id):
        if not re.fullmatch(r"[a-f0-9]{32}", upload_id):
            raise storage_error()
        return self.directory("staging") / (upload_id + ".part")

    def original_path(self, sha256):
        if not re.fullmatch(r"[a-f0-9]{64}", sha256):
            raise storage_error()
        return self.directory("originals") / (sha256 + ".pdf")

    @contextmanager
    def stage(self, source, upload_id):
        path = self.staged_path(upload_id)
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600)
        try:
            with os.fdopen(fd, "wb") as destination:
                digest, size = hashes(source, destination, self.limits.file_bytes)
                if not size:
                    raise DocumentError(422, "empty_pdf", "The uploaded PDF is empty.")
                destination.flush()
                os.fsync(destination.fileno())
            pages = inspect_pdf(path, self.limits.max_pages)
            yield digest, size, pages
        except BaseException:
            self.remove(path)
            raise

    def install(self, upload_id, digest, size):
        """Install immutable bytes before the registry transaction commits."""
        path = self.original_path(digest)
        try:
            stream = self.open_verified(path, digest, size)
        except FileNotFoundError:
            pass
        else:
            stream.close()
            return
        staged = self.staged_path(upload_id)
        temporary = path.with_name(uuid4().hex + ".install")
        try:
            with self.open_regular(staged) as source:
                fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600)
                with os.fdopen(fd, "wb") as destination:
                    if hashes(source, destination, size) != (digest, size):
                        raise storage_error()
                    destination.flush()
                    os.fsync(destination.fileno())
            publish_original(temporary, path)
        finally:
            self.remove(temporary)

    @staticmethod
    def open_regular(path):
        if not stat.S_ISREG(verified_stat(path).st_mode):
            raise storage_error()
        return open(path, "rb", opener=lambda name, flags: os.open(name, flags | getattr(os, "O_NOFOLLOW", 0)))

    def open_verified(self, path, digest, size):
        stream = self.open_regular(path)
        try:
            if os.fstat(stream.fileno()).st_size != size or hashes(stream, byte_limit=size) != (digest, size):
                raise storage_error()
            stream.seek(0)
            return stream
        except BaseException:
            stream.close()
            raise

    @staticmethod
    def remove(path):
        try:
            verified_stat(path)
            path.unlink()
            return True
        except FileNotFoundError:
            return True
        except (OSError, DocumentError):
            return False
