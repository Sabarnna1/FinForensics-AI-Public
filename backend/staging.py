"""Temporary, process-local storage for parsed original workbook batches."""

import os
import re
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass
from secrets import token_urlsafe
from sys import getsizeof
from threading import Lock
from time import monotonic

from .workbooks import Block


class StagingError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code = status, code


@dataclass(frozen=True)
class StagingLimits:
    ttl: int = 900
    count: int = 8
    bytes: int = 64 * 1024 * 1024

    @classmethod
    def from_env(cls):
        defaults = cls()
        return cls(int(os.getenv("FINFORENSICS_STAGING_TTL_SECONDS", defaults.ttl)),
                   int(os.getenv("FINFORENSICS_STAGING_MAX_UPLOADS", defaults.count)),
                   int(os.getenv("FINFORENSICS_STAGING_MAX_BYTES", defaults.bytes)))

    def __post_init__(self):
        if min(self.ttl, self.count, self.bytes) < 1:
            raise ValueError("Workbook staging settings must be positive integers")


def retained_size(blocks):
    """Estimate retained object bytes, including row cells and all preview metadata."""
    seen = set()

    def measure(value):
        identity = id(value)
        if identity in seen:
            return 0
        seen.add(identity)
        size = getsizeof(value)
        if isinstance(value, dict):
            return size + sum(measure(key) + measure(item) for key, item in value.items())
        if isinstance(value, (tuple, list)):
            return size + sum(map(measure, value))
        if isinstance(value, Block):
            return size + measure(vars(value))
        return size

    return measure(blocks)


@dataclass
class PendingUpload:
    blocks: list[Block]
    expires: float
    size: int
    in_use: bool = False


class WorkbookStaging:
    def __init__(self, limits, *, clock=monotonic):
        self.limits = limits
        self.clock = clock
        self._lock = Lock()
        self._uploads: dict[str, PendingUpload] = {}
        self._recent: OrderedDict[str, tuple[str, float]] = OrderedDict()
        self._bytes = 0
        self.preview_lock = Lock()

    def _remove(self, upload_id, reason, now):
        self._bytes -= self._uploads.pop(upload_id).size
        self._recent[upload_id] = (reason, now + self.limits.ttl)
        if len(self._recent) > 256:
            self._recent.popitem(last=False)

    def _expire(self, now):
        for upload_id, upload in list(self._uploads.items()):
            if not upload.in_use and now >= upload.expires:
                self._remove(upload_id, "expired", now)
        while self._recent and next(iter(self._recent.values()))[1] <= now:
            self._recent.popitem(last=False)

    def cleanup(self):
        with self._lock:
            self._expire(self.clock())

    def check_capacity(self):
        with self._lock:
            self._expire(self.clock())
            if len(self._uploads) >= self.limits.count or self._bytes >= self.limits.bytes:
                raise self._full()

    def discard(self, upload_id):
        with self._lock:
            upload = self._uploads.get(upload_id)
            if upload and not upload.in_use:
                self._bytes -= self._uploads.pop(upload_id).size

    @staticmethod
    def _full():
        return StagingError(503, "staging_full", "Workbook staging is full. Save a pending review or wait for it to expire, then preview again.")

    def put(self, blocks):
        size = retained_size(blocks)
        if size > self.limits.bytes:
            raise StagingError(413, "staging_batch_too_large", "The parsed workbook batch exceeds the staging memory limit. Preview fewer files at a time.")
        with self._lock:
            now = self.clock()
            self._expire(now)
            if len(self._uploads) >= self.limits.count or self._bytes + size > self.limits.bytes:
                raise self._full()
            upload_id = token_urlsafe(32)
            while upload_id in self._uploads or upload_id in self._recent:
                upload_id = token_urlsafe(32)
            self._uploads[upload_id] = PendingUpload(blocks, now + self.limits.ttl, size)
            self._bytes += size
            return upload_id

    @contextmanager
    def checkout(self, upload_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", upload_id):
            raise StagingError(400, "upload_id_invalid", "The workbook upload ID is invalid. Preview the selected files again.")
        with self._lock:
            self._expire(self.clock())
            upload = self._uploads.get(upload_id)
            if upload is None:
                reason = self._recent.get(upload_id, (None,))[0]
                if reason == "expired":
                    raise StagingError(410, "upload_expired", "This workbook preview expired. Preview the selected files again.")
                if reason == "consumed":
                    raise StagingError(410, "upload_consumed", "This workbook upload was already saved. Check your saved cases.")
                raise StagingError(404, "upload_not_found", "This workbook preview is no longer available. Preview the selected files again.")
            if upload.in_use:
                raise StagingError(409, "upload_in_use", "This workbook upload is already being saved. Wait for that request to finish.")
            upload.in_use = True
        try:
            yield upload.blocks
        except BaseException:
            with self._lock:
                upload.in_use = False
                self._expire(self.clock())
            raise
        else:
            with self._lock:
                self._remove(upload_id, "consumed", self.clock())
