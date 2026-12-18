"""Durable, conservative accounting for competition provider dispatches."""

from contextlib import closing
from dataclasses import dataclass
import os
from pathlib import Path
import stat
from time import time

from .providers import BriefError
from .store_schema import sqlite


def unavailable():
    return BriefError(503, "hosted_budget_unavailable", "Hosted analysis is paused or its accounting is unavailable.")


def quota():
    return BriefError(429, "hosted_budget_limit", "The hosted analysis allowance is busy or exhausted. Continue with source evidence.")


def safe_path(path):
    if not path.is_absolute() or path.resolve() != path or not path.parent.is_dir():
        raise ValueError("Choose a dedicated absolute provider ledger path.")
    return path


def initialize_ledger(path):
    path = safe_path(path)
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    with closing(sqlite.connect(path)) as con, con:
        con.execute("""CREATE TABLE dispatch (
            id INTEGER PRIMARY KEY, workspace TEXT NOT NULL, started REAL NOT NULL,
            tokens INTEGER NOT NULL, active INTEGER NOT NULL CHECK(active IN (0, 1))
        ) STRICT""")
        con.execute("PRAGMA user_version=1")


@dataclass(frozen=True)
class BudgetLimits:
    total_requests: int = 8
    total_tokens: int = 56000
    workspace_requests: int = 2
    workspace_tokens: int = 14000
    minute_requests: int = 2
    minute_tokens: int = 8000
    concurrent: int = 1

    def __post_init__(self):
        if not (1 <= self.workspace_requests <= self.total_requests <= 100
                and 1 <= self.minute_requests <= self.total_requests
                and 1 <= self.concurrent <= self.minute_requests
                and 1500 <= self.minute_tokens <= min(8000, self.total_tokens)
                and 1500 <= self.workspace_tokens <= self.total_tokens <= 200000):
            raise ValueError("Invalid competition provider budget limits.")


class ProviderBudget:
    def __init__(self, path, limits, paused, *, clock=time):
        self.path = safe_path(path)
        self.limits = limits
        self.paused = paused
        self.clock = clock
        with closing(self.connect()) as con:
            if con.execute("PRAGMA user_version").fetchone() != (1,):
                raise ValueError("Initialize the provider ledger offline before activation.")
            con.execute("SELECT id, workspace, started, tokens, active FROM dispatch LIMIT 0")

    def connect(self):
        info = self.path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or getattr(info, "st_file_attributes", 0) & 0x400
                or (os.name != "nt" and info.st_mode & 0o077)):
            raise ValueError("The provider ledger must be a private regular file.")
        return sqlite.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=2)

    def reserve(self, workspace, tokens):
        if self.paused():
            raise unavailable()
        limit = self.limits
        now = self.clock()
        try:
            with closing(self.connect()) as con, con:
                con.execute("BEGIN IMMEDIATE")
                rows = con.execute("SELECT workspace,started,tokens,active FROM dispatch").fetchall()
                personal = [r for r in rows if r[0] == workspace]
                recent = [r for r in rows if r[1] > now - 60]
                if (any(r[1] > now for r in rows)
                        or sum(r[3] for r in rows) >= limit.concurrent
                        or len(rows) >= limit.total_requests or len(personal) >= limit.workspace_requests
                        or len(recent) >= limit.minute_requests
                        or any(sum(r[2] for r in previous) + tokens > cap for previous, cap in
                               ((rows, limit.total_tokens), (personal, limit.workspace_tokens),
                                (recent, limit.minute_tokens)))):
                    raise quota()
                return con.execute("INSERT INTO dispatch(workspace,started,tokens,active) VALUES(?,?,?,1)",
                                   (workspace, now, tokens)).lastrowid
        except (OSError, ValueError, sqlite.Error):
            raise unavailable() from None

    def finish(self, reservation, usage):
        # Ambiguous or missing usage retains the durable full reservation.
        actual = None
        if usage and all(type(getattr(usage, key, None)) is int for key in
                         ("prompt_tokens", "completion_tokens", "total_tokens")):
            if usage.total_tokens > 0 and usage.prompt_tokens + usage.completion_tokens == usage.total_tokens:
                actual = usage.total_tokens
        try:
            with closing(self.connect()) as con, con:
                con.execute("UPDATE dispatch SET tokens=COALESCE(?,tokens), active=0 WHERE id=? AND active=1",
                            (actual, reservation))
        except (OSError, ValueError, sqlite.Error):
            # Keep the active reservation on disk and fail closed, including across restart.
            raise unavailable() from None
