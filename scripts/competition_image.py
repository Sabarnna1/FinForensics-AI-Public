"""Run one loopback gateway and one deliberately small edge process."""

import os
from pathlib import Path
import re
from secrets import token_urlsafe
import signal
import subprocess
import sys
from time import monotonic, sleep
from urllib.parse import urlsplit

from backend.hosted_config import private_directory
from .competition_hosted import initialize


def main():
    origin = os.environ.get("FINFORENSICS_HOSTED_ORIGIN", "")
    host = urlsplit(origin).netloc
    port = int(os.getenv("PORT", "8080"))
    if (origin != "https://" + host or not re.fullmatch(r"[a-z0-9.-]+(?::[0-9]{1,5})?", host)
            or not 1024 <= port <= 65535 or port == 8000):
        raise ValueError("Set a valid HTTPS competition origin and non-privileged public edge port.")
    runtime = Path(os.getenv("FINFORENSICS_RUNTIME_DIR", "/run/finforensics"))
    if runtime not in (Path("/run/finforensics"), Path("/dev/shm/finforensics")) or runtime.resolve() != runtime:
        raise ValueError("Use the packaged runtime directory or its private /dev/shm alternative.")
    runtime.mkdir(mode=0o700, exist_ok=True)
    private_directory(runtime)
    if runtime.stat().st_uid != os.geteuid():
        raise ValueError("The runtime directory must belong to the service user.")
    root = runtime / "sessions"
    if not root.exists():
        initialize(root)
    spool = runtime / "spool"
    spool.mkdir(mode=0o700, exist_ok=True)
    private_directory(spool)
    if spool.stat().st_uid != os.geteuid():
        raise ValueError("The spool must belong to the service user.")
    token = token_urlsafe(32)
    config = runtime / "nginx.conf"
    template = Path(__file__).with_name("competition-nginx.conf").read_text()
    for key, value in {"RUNTIME": str(runtime), "PORT": str(port), "HOST": host,
                       "TOKEN": token, "BODY": "512k"}.items():
        template = template.replace("@" + key + "@", value)
    fd = os.open(config, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as handle:
        handle.write(template)
    env = dict(os.environ, TMPDIR=str(spool), FINFORENSICS_HOSTED_ROOT=str(root),
               FINFORENSICS_HOSTED_FRONTEND=str(Path("site").resolve()),
               FINFORENSICS_HOSTED_EDGE_TOKEN=token)
    children = []
    stopping = False

    def stop(_signal, _frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    exit_code = 0
    try:
        children.append(subprocess.Popen([sys.executable, "-m", "scripts.competition_hosted", "serve"], env=env))
        children.append(subprocess.Popen(["nginx", "-c", str(config), "-g", "daemon off;"],
                                         env={"PATH": os.environ["PATH"], "LANG": "C.UTF-8"}))
        while not stopping:
            if any(child.poll() is not None for child in children):
                exit_code = 1
                break
            sleep(0.2)
    finally:
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
        deadline = monotonic() + 35
        for child in reversed(children):
            try:
                child.wait(timeout=max(0, deadline - monotonic()))
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        config.unlink(missing_ok=True)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
