"""One warm, bounded, offline CPU subprocess with lazily validated artifacts."""

from concurrent.futures import ThreadPoolExecutor, TimeoutError
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from threading import Lock
from time import monotonic

from .document_storage import DocumentError
from .embedding_worker import ARTIFACTS, BATCH, DIMENSION, MAX_FRAME, RUNTIME_VERSION, TOKENIZER_VERSION


def worker_error(code):
    descriptions = {
        "unavailable": (503, "Install the pinned local runtime and verified model files, or use lexical search."),
        "token_limit": (422, "An input exceeds the model's 512-token budget. No passages were truncated."),
        "deadline": (503, "Local embedding exceeded its execution budget. Try lexical search."),
        "failed": (503, "The local embedding worker could not complete the operation. Try lexical search."),
    }
    status, message = descriptions[code]
    return DocumentError(status, "semantic_" + code, message)


class EmbeddingRuntime:
    def __init__(self, enabled, model_dir):
        self.enabled = enabled
        self.model_dir = Path(model_dir).resolve() if enabled else None
        self.process = None
        self.worker_pid = None
        self.lock = Lock()
        self.executor = None

    @classmethod
    def from_env(cls):
        return cls(os.getenv("FINFORENSICS_SEMANTIC") == "1",
                   os.getenv("FINFORENSICS_EMBEDDING_MODEL_DIR", "models/bge-small-en-v1.5"))

    def availability(self):
        if not self.enabled:
            return "disabled"
        try:
            if (version("onnxruntime"), version("tokenizers")) != (RUNTIME_VERSION, TOKENIZER_VERSION):
                return "unavailable"
            if any((self.model_dir / name).stat().st_size != spec[0] for name, spec in ARTIFACTS.items()):
                return "unavailable"
        except (PackageNotFoundError, OSError):
            return "unavailable"
        return "available"

    def _run(self, deadline, operation, *args):
        if monotonic() >= deadline:
            raise worker_error("deadline")
        if self.executor is None:
            self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="embedding-pipe")
        try:
            return self.executor.submit(operation, *args).result(timeout=max(0, deadline - monotonic()))
        except TimeoutError as error:
            self._stop()
            raise worker_error("deadline") from error
        except (OSError, ValueError) as error:
            self._stop()
            raise worker_error("failed") from error

    def _read(self):
        raw = self.process.stdout.readline(MAX_FRAME + 1)
        if not raw or len(raw) > MAX_FRAME:
            raise ValueError("Invalid worker response")
        return json.loads(raw)

    def _start(self, deadline):
        if self.process is not None and self.process.poll() is None:
            return
        self._stop()
        env = {key: os.environ[key] for key in ("SystemRoot", "WINDIR", "PATH", "TEMP", "TMP", "TMPDIR") if key in os.environ}
        env.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="2", TOKENIZERS_PARALLELISM="false", HF_HUB_OFFLINE="1",
                   HF_HUB_DISABLE_TELEMETRY="1")
        try:
            self.process = subprocess.Popen([sys.executable, "-I", "-u", str(Path(__file__).with_name("embedding_worker.py")),
                                             str(self.model_dir)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                            stderr=subprocess.DEVNULL, env=env)
        except OSError as error:
            raise worker_error("unavailable") from error
        hello = self._run(deadline, self._read)
        if hello.get("ready") is not True or type(hello.get("pid")) is not int or hello["pid"] <= 0:
            self._stop()
            raise worker_error("unavailable")
        self.worker_pid = hello["pid"]

    def _exchange(self, texts, query):
        payload = json.dumps({"texts": texts, "query": query}, ensure_ascii=False).encode() + b"\n"
        if len(payload) > MAX_FRAME:
            raise ValueError("Embedding frame exceeds its bound")
        self.process.stdin.write(payload)
        self.process.stdin.flush()
        value = self._read()
        if "error" in value:
            raise worker_error(value["error"] if value["error"] == "token_limit" else "failed")
        matrix = bytes.fromhex(value.get("matrix", ""))
        if len(matrix) != len(texts) * 4 * DIMENSION:
            raise ValueError("Unexpected worker reply size")
        return matrix

    def embed(self, texts, *, query, deadline):
        if not self.lock.acquire(blocking=False):
            raise DocumentError(429, "semantic_busy", "The local embedding worker is busy.")
        try:
            if self.availability() != "available":
                raise worker_error("unavailable")
            self._start(deadline)
            try:
                return b"".join(self._run(deadline, self._exchange, texts[i:i+BATCH], query)
                                for i in range(0, len(texts), BATCH))
            except DocumentError as error:
                if error.code != "semantic_token_limit":
                    self._stop()
                raise
        finally:
            self.lock.release()

    def _stop(self):
        if self.process is not None:
            if self.process.poll() is None:
                if os.name == "nt":
                    # A Windows venv executable can launch a separate interpreter before the handshake.
                    taskkill = str(Path(os.getenv("SystemRoot", r"C:\Windows")) / "System32/taskkill.exe")
                    try:
                        subprocess.run([taskkill, "/PID", str(self.process.pid), "/T", "/F"],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       creationflags=subprocess.CREATE_NO_WINDOW, timeout=5, check=True)
                    except (OSError, subprocess.SubprocessError):
                        if self.worker_pid not in (None, self.process.pid):
                            try:
                                os.kill(self.worker_pid, signal.SIGTERM)
                            except OSError:
                                pass
                if self.process.poll() is None:
                    self.process.kill()
                self.process.wait(timeout=3)
            self.process.stdin.close()
            self.process.stdout.close()
            self.process = None
            self.worker_pid = None

    def close(self):
        with self.lock:
            self._stop()
            if self.executor is not None:
                self.executor.shutdown()
                self.executor = None
