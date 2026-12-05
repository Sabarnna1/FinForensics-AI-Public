"""Export the real FastAPI contract without running startup or opening SQLite."""

import json
import sys

from backend.main import app


if __name__ == "__main__":
    sys.stdout.buffer.write((json.dumps(app.openapi(), ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8"))
