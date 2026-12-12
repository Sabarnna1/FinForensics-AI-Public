"""Prepare local D3 chunks and print counts without disclosing document text."""

import argparse
from datetime import date
import json
from pathlib import Path

from backend.chunk_splitter import SplitterConfig
from backend.document_chunks import DocumentChunks
from backend.document_extraction import DocumentExtraction
from backend.document_storage import DocumentError, DocumentLimits
from backend.document_store import DocumentStore
from backend.document_structure import DocumentStructure
from backend.store import Repository


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--case", required=True)
    parser.add_argument("--series", required=True)
    parser.add_argument("--version", required=True, type=int)
    parser.add_argument("--generation", required=True)
    parser.add_argument("--as-of", type=date.fromisoformat)
    parser.add_argument("--max-chars", type=int, choices=[SplitterConfig().max_chars], default=SplitterConfig().max_chars,
                        help="Production retrieval uses only the approved default splitter configuration.")
    args = parser.parse_args()
    if not args.database.is_file():
        parser.error("Select an existing database.")
    store = DocumentStore(Repository(args.database), DocumentLimits())
    chunks = DocumentChunks(DocumentStructure(DocumentExtraction(store)))
    try:
        result = chunks.prepare((args.case, args.series, args.version, args.generation, args.as_of),
                                SplitterConfig(args.max_chars))
    except ValueError as error:
        parser.error(str(error))
    except DocumentError as error:
        parser.exit(1, f"{error.code}: {error}\n")
    print(json.dumps({key: result[key] for key in ("temporal_mode", "as_of", "config", "stats")}, indent=2))


if __name__ == "__main__":
    main()
