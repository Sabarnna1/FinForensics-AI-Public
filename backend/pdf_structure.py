"""Process entry point for bounded PDF catalog and page-tree inspection."""

import json
import logging
import os
import re
import sys


MEMORY_BYTES = 256 * 1024 * 1024
CPU_SECONDS = 8


def limit_resources(memory_bytes=MEMORY_BYTES, cpu_seconds=CPU_SECONDS):
    if os.name != "nt":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1))
        return

    import ctypes as c
    from ctypes import wintypes as w

    class BasicLimits(c.Structure):
        _fields_ = [("process_time", c.c_int64), ("job_time", c.c_int64), ("flags", w.DWORD),
                    ("min_working_set", c.c_size_t), ("max_working_set", c.c_size_t), ("active", w.DWORD),
                    ("affinity", c.c_size_t), ("priority", w.DWORD), ("scheduling", w.DWORD)]

    class ExtendedLimits(c.Structure):
        _fields_ = [("basic", BasicLimits), ("io", c.c_uint64 * 6),
                    ("process_memory", c.c_size_t), ("job_memory", c.c_size_t),
                    ("process_peak", c.c_size_t), ("job_peak", c.c_size_t)]

    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [c.c_void_p, w.LPCWSTR]
    kernel.CreateJobObjectW.restype = w.HANDLE
    kernel.SetInformationJobObject.argtypes = [w.HANDLE, c.c_int, c.c_void_p, w.DWORD]
    kernel.GetCurrentProcess.restype = w.HANDLE
    kernel.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    kernel.CloseHandle.argtypes = [w.HANDLE]
    job = kernel.CreateJobObjectW(None, None)
    limits = ExtendedLimits()
    limits.basic.flags = 0x100 | 0x002  # Process memory and per-process CPU time.
    limits.basic.process_time = cpu_seconds * 10_000_000
    limits.process_memory = memory_bytes
    if not job:
        raise OSError("PDF worker could not create a memory-limited job")
    try:
        if (not kernel.SetInformationJobObject(job, 9, c.byref(limits), c.sizeof(limits))
                or not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess())):
            raise OSError("PDF worker could not enforce its resource limits")
    finally:
        # Membership and limits persist while the assigned process is alive.
        kernel.CloseHandle(job)


def inspect(path, max_pages):
    try:
        limit_resources()
        from pypdf import PdfReader
    except (ImportError, OSError, ValueError):
        return {"code": "pdf_validation_unavailable"}

    logging.disable(logging.CRITICAL)
    try:
        with open(path, "rb") as stream:
            if not re.match(rb"%PDF-(1\.[0-7]|2\.0)[\r\n]", stream.read(12)):
                return {"code": "invalid_pdf_signature"}
            stream.seek(-min(2048, stream.seek(0, os.SEEK_END)), os.SEEK_END)
            if not stream.read().rstrip(b"\x00\t\n\x0c\r ").endswith(b"%%EOF"):
                return {"code": "malformed_pdf"}
            stream.seek(0)
            reader = PdfReader(stream, strict=True)
            if reader.is_encrypted:
                return {"code": "encrypted_pdf"}
            declared_pages = reader.root_object["/Pages"]["/Count"]
            if not isinstance(declared_pages, int) or declared_pages < 1:
                return {"code": "malformed_pdf"}
            if declared_pages > max_pages:
                return {"code": "pdf_page_limit"}
            # Traverse the page tree, without opening page content streams.
            pages = len(reader.pages)
            if pages > max_pages:
                return {"code": "pdf_page_limit"}
            if pages != declared_pages:
                return {"code": "malformed_pdf"}
            return {"pages": pages}
    except (MemoryError, RecursionError):
        return {"code": "pdf_resource_limit"}
    except OSError:
        return {"code": "document_storage_unavailable"}
    except Exception:
        # Parser exceptions can contain uploaded bytes and local paths.
        return {"code": "malformed_pdf"}


if __name__ == "__main__":
    print(json.dumps(inspect(sys.argv[1], int(sys.argv[2]))))
