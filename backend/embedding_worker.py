"""Offline BGE CPU worker. The protocol carries bounded batches only."""

from hashlib import file_digest
import json
import os
from pathlib import Path
import sys


MODEL = "BAAI/bge-small-en-v1.5"
REVISION = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
ARTIFACTS = {
    "model.onnx": (133093490, "828e1496d7fabb79cfa4dcd84fa38625c0d3d21da474a00f08db0f559940cf35"),
    "tokenizer.json": (711396, "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66"),
}
RUNTIME_VERSION = "1.32.0"
TOKENIZER_VERSION = "0.23.3"
DIMENSION = 384
BATCH = 8
MAX_TOKENS = 512
MAX_FRAME = 48 * 1024
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
CONFIG = {
    "model": MODEL, "revision": REVISION, "artifacts": ARTIFACTS, "runtime": RUNTIME_VERSION,
    "tokenizers": TOKENIZER_VERSION, "pooling": "first_token", "dimensions": DIMENSION,
    "max_tokens": MAX_TOKENS, "query_prefix": QUERY_PREFIX, "passage": "exact_chunk_text",
    "serialization": "normalized-little-endian-float32", "threads": 2, "batch": BATCH,
    "optimization": "basic", "execution": "sequential_cpu", "version": 1,
}


class Encoder:
    def __init__(self, model_dir):
        import numpy as np
        import onnxruntime as ort
        import tokenizers

        if (ort.__version__, tokenizers.__version__) != (RUNTIME_VERSION, TOKENIZER_VERSION):
            raise ValueError("Unapproved runtime")
        for name, (size, checksum) in ARTIFACTS.items():
            path = model_dir / name
            with path.open("rb") as source:
                if path.stat().st_size != size or file_digest(source, "sha256").hexdigest() != checksum:
                    raise ValueError("Unapproved artifact")
        self.np = np
        self.tokenizer = tokenizers.Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self.tokenizer.no_truncation()
        self.tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
        ort.disable_telemetry_events()
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
        self.session = ort.InferenceSession(str(model_dir / "model.onnx"), options, providers=["CPUExecutionProvider"])

    def encode(self, texts, query=False):
        np = self.np
        batch = self.tokenizer.encode_batch([QUERY_PREFIX + text for text in texts] if query else texts)
        if len(batch[0].ids) > MAX_TOKENS:
            raise OverflowError("token_limit")
        inputs = {name: np.asarray([getattr(tokens, attr) for tokens in batch], dtype=np.int64)
                  for name, attr in (("input_ids", "ids"), ("attention_mask", "attention_mask"), ("token_type_ids", "type_ids"))}
        matrix = self.session.run(["last_hidden_state"], inputs)[0][:, 0]
        norms = np.linalg.norm(matrix.astype(np.float64), axis=1, keepdims=True)
        if matrix.shape != (len(texts), DIMENSION) or not np.all(np.isfinite(norms) & (norms > 0)):
            raise ValueError("Invalid embedding")
        return (matrix / norms).astype("<f4")


def send(value):
    print(json.dumps(value, separators=(",", ":")), flush=True)


def run(model_dir):
    # Isolated Python omits the script directory. Reuse the existing Windows/Linux resource guard.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from pdf_structure import limit_resources

    try:
        limit_resources(1536 * 1024**2, 600)
        encoder = Encoder(model_dir)
    except Exception:
        send({"error": "unavailable"})
        return
    send({"ready": True, "pid": os.getpid()})
    for line in iter(lambda: sys.stdin.buffer.readline(MAX_FRAME + 1), b""):
        if len(line) > MAX_FRAME:
            return
        try:
            request = json.loads(line)
            texts, is_query = request["texts"], request["query"]
            if type(is_query) is not bool or not 1 <= len(texts) <= (1 if is_query else BATCH):
                raise ValueError("Invalid batch")
            if any(not isinstance(text, str) or not 1 <= len(text) <= 1200 for text in texts):
                raise ValueError("Invalid passage")
            send({"matrix": encoder.encode(texts, is_query).tobytes().hex()})
        except OverflowError:
            send({"error": "token_limit"})
        except Exception:
            send({"error": "failed"})


if __name__ == "__main__":
    run(Path(sys.argv[1]))
