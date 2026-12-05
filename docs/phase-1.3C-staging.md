# Phase 1.3C single-upload workbook staging

## Design

The Original workbooks form previously sent the original files in both preview and confirmation. Both requests opened the Excel workbooks and scanned their sheets. The new workflow parses the selected file batch once, then retains that intermediate data while an analyst reviews the proposed mapping. In ETL terms, the preview produces a temporary extraction snapshot and the save request supplies transform rules for that snapshot.

```mermaid
sequenceDiagram
    participant UI as WorkbookForm
    participant API as FastAPI
    participant Parser as Workbook scanner
    participant Stage as Process memory
    participant DB as SQLite
    UI->>API: Multipart files for staged preview
    API->>Parser: Open sheets and detect blocks
    Parser-->>API: Parsed cells and proposed mappings
    API->>Stage: Store parsed blocks with expiry
    API-->>UI: Upload ID, TTL and block proposals
    UI->>API: JSON upload ID and reviewed mapping
    API->>Stage: Claim parsed blocks exclusively
    API->>DB: Validate mapping, then persist transactionally
    alt Write committed
        DB-->>API: Saved record
        API->>Stage: Remove batch and record consumed status
        API-->>UI: 201 saved case summary
    else Mapping or database failure
        API->>Stage: Release claim within original TTL
        API-->>UI: Explain failure and permit retry
    end
```

`backend/main.py` calls `backend/workbooks.py::scan_workbooks` once after the existing file and batch size checks. Each retained `Block` holds parsed row tuples, a source coordinate lookup and preview metadata. The parser restores neither workbook files nor Pandas frames during confirmation. `mapped_case()` validates the reviewed selections against the staged block IDs and lines and looks up the original cells. The Moneycontrol profile, `XLS` and `XLSX` readers, reporting scope checks, raw values, labels, coordinates, units and descriptive statement observations use the same path as the legacy import. The final write still uses `Repository.store()`. Cache keys are unchanged and subsequent reads use the committed SQLite snapshot. Phase 1.3C adds no SQL migration, storage table, backup or dependency.

## API and user workflow

1. Send repeated multipart `files` to `POST /api/import/workbooks/preview?stage=true`.
2. Read `upload_id`, `expires_in_seconds` and `blocks` from the response. `blocks` has the former preview array shape. Change field mappings, periods and inferred reporting metadata as needed.
3. Send JSON with the chosen settings to `POST /api/import/workbooks/confirm`. Use `?replace=true` only when the analyst has authorized archiving conflicting prior amounts as a revision.

```json
{
  "upload_id": "PASTE_THE_43_CHARACTER_ID_FROM_PREVIEW_HERE",
  "mapping": {
    "company": "Synthetic Example",
    "symbol": "SYNTH",
    "universe": "Listed",
    "blocks": [
      {
        "id": "0:0:1:years_in_columns",
        "basis": "Standalone",
        "currency": "INR",
        "unit": "lakhs",
        "periods": [1, 2],
        "mapping": {"revenue": 2}
      }
    ]
  }
}
```

The example uses zero-based source positions. The save response remains the saved-case summary. When the user adds or removes a workbook, the UI can pass the last ID as the optional multipart `previous_upload_id` to release its unused batch before staging the new selection. Removing all files or closing the dialog lets the current stage expire unless a new preview replaces it. Expired or lost batches can be uploaded again using **Preview selected files again**. This opens a fresh review. The legacy preview without `stage=true` still returns an array. The legacy multipart confirmation still accepts `files` and the `mapping` text field and retains the previous double-parse behavior for existing callers. CSV, template import and custom Excel manual mapping continue through their existing endpoints.

| HTTP | Condition and action |
| --- | --- |
| 400 | Malformed upload ID. Start a fresh preview. |
| 404 | Unknown, replaced or forgotten upload ID. Preview again. |
| 409 | Another confirmation has claimed the batch, or the write encountered a financial conflict. Wait for an active save or review the conflicting figures and approve the revision only if appropriate. |
| 410 | The batch expired or was already consumed. Preview again if expired. Check saved cases if consumed, including after a lost HTTP response. |
| 413 | Existing workbook limits, parsed batch exceeds the staging budget, or confirmation exceeds 500,000 bytes. Reduce the input batch or mapping size. |
| 415 | Confirmation media type is unsupported. Send JSON. |
| 422 | Missing ID, invalid mapping or workbook, or zero recognized blocks. Correct the review or use manual mapping for an unsupported layout. |
| 503 | Preview already running, staging full, or SQLite write failed. Wait, free or expire a batch, or retry the same review after SQLite recovers. |

The staging-specific errors add a machine-readable `code` beside the human-readable `detail`. Validation and rolled-back writes release a claimed batch without refreshing its original expiration. A claim that began before expiration may finish. Replaying a successfully committed ID cannot trigger a second write. If a process dies or a response is lost after the write commits, check the saved case before importing again.

## Limits, expiry and security

| Environment variable | Default | Meaning |
| --- | ---: | --- |
| `FINFORENSICS_STAGING_TTL_SECONDS` | 900 | Absolute TTL from insertion, timed with a monotonic clock |
| `FINFORENSICS_STAGING_MAX_UPLOADS` | 8 | Maximum retained pending batches, including active confirmations |
| `FINFORENSICS_STAGING_MAX_BYTES` | 67,108,864 | Estimated retained parsed object bytes per API process |

All settings must be positive integers. Expiry is checked on staging operations and by a lifecycle task every 30 seconds or the TTL, whichever is shorter. Successful writes immediately release the parsed cells. The store keeps only a recent status and ID for recent expirations and successful saves, bounded to 256 statuses and one TTL from removal. Older IDs return the unknown-preview response. Stage size counts row objects, cells and preview metadata, accounting for shared references within a batch. This is a retained-object budget. FastAPI multipart handling can spool uploads temporarily and parser allocations, metadata and Python allocator overhead can increase peak process memory. A lock admits one staged parser at a time. Other import routes retain their existing request handling.

The ID is a bearer capability generated from 32 cryptographically random bytes. Tokens move in form or JSON bodies and never appear in paths. Staging responses set `Cache-Control: no-store`, and staging logs omit tokens, workbook contents and parsed amounts. The parsed snapshot lives in the API process and disappears on restart. The app has no user authentication. Keep the API bound to loopback, run one API worker for preview and confirmation, and treat pending IDs as sensitive. A future multiuser design would need authenticated ownership checks, per-user quotas, request limits and an atomic shared claim mechanism before routing confirmations across workers. A process-local ID does not provide a durable import receipt across restarts.

## Performance benchmark

The harness used FastAPI TestClient on a fresh temporary SQLite database per workflow, alternating workflow order and reporting the median of three batches per path. Bytes are actual encoded HTTP request body lengths including multipart framing or JSON. Timings include request handling and response serialization and exclude client mapping review, payload construction, and network transfer time. Opens count calls to the Excel parser to open original workbooks.

The generated three-workbook batch contained 24 fiscal years in two reporting series and 127,574 source bytes.

| Metric | Legacy | Staged |
| --- | ---: | ---: |
| Preview request bytes | 128,230 | 128,230 |
| Confirmation request bytes | 129,851 | 1,369 |
| Total request bytes | 258,081 | 129,599 |
| Workbook opens per batch | 6 | 3 |
| Preview time | 11,212 ms | 12,551 ms |
| Confirmation time | 12,019 ms | 94 ms |
| Total preview and confirmation time | 23,177 ms | 12,645 ms |

A separate local Moneycontrol cross-check used the TCS Balance Sheet, Profit & Loss and Cash Flow originals with 419,218 source file bytes total.

| Metric | Legacy | Staged |
| --- | ---: | ---: |
| Preview request bytes | 419,856 | 419,856 |
| Confirmation request bytes | 422,527 | 2,325 |
| Total request bytes | 842,383 | 422,181 |
| Workbook opens per batch | 6 | 3 |
| Preview time | 5,524 ms | 6,318 ms |
| Confirmation time | 6,239 ms | 1,238 ms |
| Total preview and confirmation time | 11,763 ms | 7,556 ms |

A separate pre-change run measured a legacy median total of 12,002 ms with six opens and the same transferred bytes. The staged comparison cut total request bytes by about 50% and total processing time by about 36% in this benchmark. Preview was slower in the staged run. Preview still performs a full parse and also measures the retained block size. The measured totals do not establish production performance or isolate the cost of any one preview operation. The benchmark compared saved detail responses, and tests also compared persisted provenance and automatic statement observations from the two paths.

```cmd
.venv\Scripts\python.exe -m scripts.benchmark_staging
.venv\Scripts\python.exe -m scripts.benchmark_staging --directory references\sample_imports --company tcs --repetitions 3
```

The first command uses a generated workbook batch. The second requires local source files. The script reports timings and sizes without printing statements or saving source copies.

## Verification

All 83 Python tests passed, including the existing 74, the FAL coursework reconciliation and nine staging cases. The staging tests cover expiry and cleanup, byte and count limits, replacement, malformed and missing IDs, restart behavior, concurrent confirmation, consumed ID handling, mapping validation, conflict and SQLite rollback/retry, parser safety checks and equivalent synthetic and original Moneycontrol financial outputs and provenance. Pytest reported the pre-existing Starlette TestClient deprecation warning.

`npm test`, `npm run build` and `pip check` passed. `npm ls --depth=0` completed and listed two pre-existing extraneous optional packages in the local install. A loopback HTTP smoke test against Uvicorn and temporary SQLite exercised preview, JSON confirmation, rejection of a replayed ID, provenance in case detail, CSV/XLSX exports and SQLite WAL and integrity checks. Browser and desktop testing were intentionally skipped at the maintainer's request.
