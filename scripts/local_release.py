"""Serve the synthetic competition workspace with hosting disabled."""

from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import sqlite3
import stat
import subprocess
import sys
from threading import Event, Thread
from time import monotonic
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener


ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT / "data" / "checkpoints" / "local-competition"
DATABASE = WORKSPACE / "evaluation.sqlite3"
HOST = "127.0.0.1"
API_PORT, UI_PORT = 8000, 3000
API, UI = f"http://{HOST}:{API_PORT}", f"http://{HOST}:{UI_PORT}"
SYSTEM_VARIABLES = {
    "PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "TMPDIR",
    "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "LANG", "LC_ALL", "NUMBER_OF_PROCESSORS",
}


def environment():
    return {key: value for key, value in os.environ.items() if key.upper() in SYSTEM_VARIABLES} | {
        "PYTHON_DOTENV_DISABLED": "1", "FINFORENSICS_RELEASE_MODE": "local",
        "FINFORENSICS_DB": str(DATABASE), "FINFORENSICS_CORS_ORIGINS": UI,
        "LLM_ENABLED": "false", "DOCUMENTARY_HOSTED_ENABLED": "false", "INTEGRATED_HOSTED_ENABLED": "false",
        "FINFORENSICS_SEMANTIC": "0", "FINFORENSICS_D2_ROOT": "",
        "NEXT_PUBLIC_API_URL": API, "NEXT_PUBLIC_BASE_PATH": "", "NEXT_TELEMETRY_DISABLED": "1",
        "FINFORENSICS_STATIC": "0", "FINFORENSICS_E2E_DIST": "data/checkpoints/local-competition/.next",
    }


def require_workspace():
    info = DATABASE.lstat()
    if DATABASE.resolve() != DATABASE or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("The demonstration database must be a regular, dedicated file.")
    freeze = ROOT / "evaluation" / "phase25"
    cases = json.loads((freeze / "cases.json").read_text(encoding="utf-8"))["cases"]
    expected = {("Listed:" + item["id"], item["issuer"]) for item in cases}
    receipt = json.loads((WORKSPACE / "results.json").read_text(encoding="utf-8"))
    identity = json.loads((freeze / "freeze.json").read_text(encoding="utf-8"))["identity"]
    if receipt.get("identity") != identity or receipt.get("hosted_requests") != 0:
        raise ValueError("This workspace does not match the frozen source-only demonstration.")
    with closing(sqlite3.connect(DATABASE.as_uri() + "?mode=ro", uri=True)) as con:
        if con.execute("PRAGMA user_version").fetchone() != (8,):
            raise ValueError("The demonstration requires its dedicated v8 workspace.")
        if set(con.execute("SELECT id, company FROM companies")) != expected:
            raise ValueError("This workspace contains cases outside the synthetic demonstration.")


def ready(url, process, stop):
    client = build_opener(ProxyHandler({}))
    deadline = monotonic() + 45
    while process.poll() is None and monotonic() < deadline and not stop.is_set():
        try:
            with client.open(url, timeout=1) as response:
                if response.status == 200:
                    return
        except (OSError, URLError):
            pass
        stop.wait(0.2)
    raise RuntimeError(f"Stopped waiting for the local service at {url}.")


def stop_service(process):
    if process.poll() is not None:
        return
    try:
        process.send_signal(signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGTERM)
        process.wait(timeout=8)
    except (OSError, subprocess.TimeoutExpired):
        if os.name == "nt":
            subprocess.run(["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        else:
            process.kill()
        process.wait(timeout=5)


def launch(env, node):
    if WORKSPACE.resolve() != WORKSPACE:
        raise ValueError("The demonstration workspace path must not be redirected.")
    for port in (API_PORT, UI_PORT):
        with socket.socket() as listener:
            if os.name == "nt":
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            listener.bind((HOST, port))
    next_cli = [node, str(ROOT / "node_modules" / "next" / "dist" / "bin" / "next")]
    if not WORKSPACE.exists():
        subprocess.run([sys.executable, "-m", "scripts.evaluate_phase25", "--output", str(WORKSPACE)],
                       cwd=ROOT, env=env, check=True)
    require_workspace()
    subprocess.run([*next_cli, "build"], cwd=ROOT, env=env, check=True)
    children = []
    stop = Event()
    group = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    commands = [
        ([sys.executable, "-m", "uvicorn", "backend.main:app", "--host", HOST, "--port", str(API_PORT),
          "--no-proxy-headers", "--no-access-log", "--no-server-header"], API + "/api/health"),
        ([*next_cli, "start", "--hostname", HOST, "--port", str(UI_PORT)], UI),
    ]
    try:
        for command, health_url in commands:
            process = subprocess.Popen(command, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, creationflags=group)
            children.append(process)
            ready(health_url, process, stop)
        print(f"Synthetic source-only demo ready at {UI}. Press Enter or Ctrl+C to stop.", flush=True)

        def wait_for_input():
            sys.stdin.readline()
            stop.set()

        if sys.stdin:
            Thread(target=wait_for_input, daemon=True).start()
        while not stop.wait(0.25):
            if any(child.poll() is not None for child in children):
                raise RuntimeError("A local service stopped unexpectedly.")
    except KeyboardInterrupt:
        pass
    finally:
        for process in reversed(children):
            stop_service(process)
        print("Local demonstration services stopped.", flush=True)


def main():
    node = shutil.which("node")
    if sys.version_info[:2] != (3, 13) or node is None:
        raise SystemExit("Install Python 3.13 and Node.js 20.9 or newer.")
    env = environment()
    version = subprocess.check_output([node, "-p", "process.versions.node"], env=env, text=True).strip()
    if tuple(map(int, version.split(".")[:2])) < (20, 9):
        raise SystemExit("Install Node.js 20.9 or newer.")
    if not (ROOT / "node_modules" / "next" / "dist" / "bin" / "next").is_file():
        raise SystemExit("Run npm ci from the project directory first.")
    try:
        launch(env, node)
    except (OSError, RuntimeError, ValueError, sqlite3.Error, subprocess.SubprocessError) as error:
        raise SystemExit(f"Local release stopped: {error}") from None


if __name__ == "__main__":
    main()
