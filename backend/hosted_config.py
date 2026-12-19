"""Explicit competition gateway configuration and offline invitations."""

from dataclasses import dataclass, field
from hashlib import sha256
import os
from pathlib import Path
import re
from secrets import token_urlsafe
import stat
from time import time
from urllib.parse import urlsplit

from .hosted_policy import verify_hard_storage

MODE = "competition-hosted"
ROOT_MARKER = ".finforensics-competition-v1"
PAUSE_MARKER = ".hosting-paused"
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}", re.ASCII)


def enabled(name):
    value = os.getenv(name, "0")
    if value not in {"0", "1"}:
        raise ValueError("Competition feature gates accept only 0 or 1.")
    return value == "1"


def release_mode():
    return os.getenv("FINFORENSICS_RELEASE_MODE", "local").strip().lower()


def private_directory(path):
    if not path.is_absolute() or path.resolve() != path:
        raise ValueError("Use an absolute storage directory without links.")
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise ValueError("Use a regular storage directory.")
    if os.name != "nt" and info.st_mode & 0o077:
        raise ValueError("Storage must be private to the service user.")
    return path


def checked_root(value):
    root = private_directory(Path(value))
    project = Path(__file__).resolve().parents[1]
    if (root.is_relative_to(project) or project.is_relative_to(root)
            or any((ancestor / ".git").exists() for ancestor in (root, *root.parents))):
        raise ValueError("Hosted storage must be separate from the source tree.")
    if any(part in {"checkpoints", ".git"} for part in root.parts):
        raise ValueError("Hosted storage cannot use private checkpoints.")
    database = os.getenv("FINFORENSICS_DB")
    if database and Path(database).resolve().is_relative_to(root):
        raise ValueError("Hosted storage cannot contain the local database.")
    return root


def digest(token):
    return sha256(token.encode("ascii")).hexdigest()


def issue_invite(root, ttl=86400):
    if type(ttl) is not int or not 60 <= ttl <= 172800:
        raise ValueError("Invitation lifetime must be 60 to 172800 seconds.")
    invites, _ = storage_layout(root)
    if os.name != "nt" and os.geteuid() != invites.stat().st_uid:
        raise ValueError("Run the invitation command as the owner of the invitation directory.")
    token = token_urlsafe(32)
    invitation = invites / digest(token)
    fd = os.open(invitation, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as handle:
        handle.write(str(int(time()) + ttl))
    return token


def storage_layout(root):
    root = checked_root(root)
    marker = root / ROOT_MARKER
    if not marker.is_file() or marker.is_symlink() or marker.read_bytes() != b"v1":
        raise ValueError("Initialize an empty dedicated competition storage root offline.")
    return private_directory(root / "invites"), private_directory(root / "workspaces")


@dataclass(frozen=True)
class HostedConfig:
    origin: str
    root: Path
    frontend: Path
    max_workspaces: int = 4
    lifetime: int = 3600
    idle: int = 1200
    access_mode: str = "anonymous"
    creations_per_minute: int = 4
    concurrent_requests: int = 2
    workspace_bytes: int = 32 * 1024 * 1024
    uploads: bool = False
    global_bytes: int = 128 * 1024 * 1024
    edge_token: str = field(default="", repr=False)
    edge_rate: int = 24

    def __post_init__(self):
        try:
            parsed = urlsplit(self.origin)
            port = parsed.port
            host = parsed.hostname
            valid = bool(host and re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", host)
                         and self.origin == f"https://{host}" + (f":{port}" if port else ""))
        except ValueError:
            valid = False
        if not valid:
            raise ValueError("Hosted mode requires one explicit HTTPS origin.")
        storage_layout(self.root)
        frontend = self.frontend
        if (not frontend.is_absolute() or frontend.resolve() != frontend
                or frontend.is_relative_to(self.root) or self.root.is_relative_to(frontend)
                or not (frontend / "index.html").is_file()
                or (frontend / "index.html").is_symlink()
                or b'content="competition-hosted"' not in (frontend / "index.html").read_bytes()):
            raise ValueError("Hosted mode requires a separate production frontend export.")
        if (type(self.max_workspaces) is not int or not 1 <= self.max_workspaces <= 8
                or type(self.idle) is not int or type(self.lifetime) is not int
                or not 60 <= self.idle <= self.lifetime <= 14400):
            raise ValueError("Invalid hosted workspace or session limits.")
        if (self.access_mode not in {"anonymous", "invitation"}
                or not 1 <= self.creations_per_minute <= 12
                or not 1 <= self.concurrent_requests <= 8
                or not 8 * 1024 * 1024 <= self.workspace_bytes <= 256 * 1024 * 1024):
            raise ValueError("Invalid hosted access or resource configuration.")
        if not (16 * 1024**2 <= self.global_bytes <= 256 * 1024**2
                and self.workspace_bytes <= self.global_bytes and 2 <= self.edge_rate <= 120):
            raise ValueError("Invalid competition global storage or edge rate limit.")
        if self.edge_token and not TOKEN.fullmatch(self.edge_token):
            raise ValueError("Use a random 32-byte base64url competition edge token.")
        if self.uploads:
            if not self.edge_token:
                raise ValueError("Uploads require an authenticated competition ingress.")
            verify_hard_storage(self.root, self.global_bytes)

    @classmethod
    def from_env(cls):
        if release_mode() != MODE:
            raise ValueError("Set the explicit competition hosted release mode.")
        return cls(os.getenv("FINFORENSICS_HOSTED_ORIGIN", ""),
                   Path(os.getenv("FINFORENSICS_HOSTED_ROOT", "")),
                   Path(os.getenv("FINFORENSICS_HOSTED_FRONTEND", "")),
                   int(os.getenv("FINFORENSICS_HOSTED_MAX_WORKSPACES", "4")),
                   int(os.getenv("FINFORENSICS_HOSTED_LIFETIME", "3600")),
                   int(os.getenv("FINFORENSICS_HOSTED_IDLE", "1200")),
                   os.getenv("FINFORENSICS_HOSTED_ACCESS", "anonymous"),
                   int(os.getenv("FINFORENSICS_HOSTED_CREATIONS_PER_MINUTE", "4")),
                   int(os.getenv("FINFORENSICS_HOSTED_CONCURRENCY", "2")),
                   int(os.getenv("FINFORENSICS_HOSTED_WORKSPACE_BYTES", str(32 * 1024 * 1024))),
                   enabled("FINFORENSICS_HOSTED_UPLOADS"),
                   int(os.getenv("FINFORENSICS_HOSTED_GLOBAL_BYTES", str(128 * 1024 * 1024))),
                   os.getenv("FINFORENSICS_HOSTED_EDGE_TOKEN", ""),
                   int(os.getenv("FINFORENSICS_HOSTED_EDGE_RATE", "24")))
