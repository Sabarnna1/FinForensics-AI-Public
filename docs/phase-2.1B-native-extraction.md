# Phase 2.1B native PDF text and provenance

The Documents tab can now queue extraction for a reviewed issuer's registered filing version. Upload and registration keep the separate Phase 2.1A structural check. A local supervisor starts one isolated pypdf 7.2.0 worker and commits page results in short batches. The existing financial and AI report paths have no dependency on extracted text.

## Identity, review and availability

- The worker reads and hashes the registered original through the same file handle it passes to pypdf. It checks SHA-256, byte size, encryption and physical page count before reading text. A generation binds the workspace, legal issuer, series, filing version, source digest, parser version and full configuration. The final manifest hashes that identity and the ordered page locators, statuses, diagnostics and native-text hashes.
- Each page records zero-based index, one-based physical page number, optional PDF-declared label, parser-native text, text fingerprint, character count, diagnostic codes, processing time and duration. PDF labels come from the PDF's explicit label dictionary. Printed labels visible in page artwork may differ. The derived normalized view replaces CRLF and CR with LF and otherwise preserves the parser output. Word counts split native text on whitespace. No offsets, bounding boxes, table-cell locations or reconstructed financial values are supplied.
- Queued jobs survive restart. Running jobs reserve the local slot with a bounded lease. Tab closure leaves the job running. Cancellation and graceful server shutdown terminate the child and retain recorded diagnostics. A stale lease after an abrupt shutdown becomes an interrupted failure and can be retried. Identical default requests return the existing generation. An explicit retry or re-extraction creates a new one when the filing has no pending job. Generations are never shared across filings.
- Results are inspectable for review within the same authorized scope. Failed or cancelled attempts cannot activate. Activation requires explicit coverage review, a complete pass with native text and zero failed pages, matching page and manifest hashes, and a fresh original-byte check. Manifest verification reconciles the contiguous physical page indices, category counts, configuration fingerprint and recorded timings. The active selection changes atomically. A failed retry leaves the prior selection in place. Coverage of empty, suspected scanned or cautionary pages remains visible after activation. Activation records local review, with source assertions still subject to verification.
- As-of resolution uses the existing reviewed public-availability and operative dates before looking at extraction status for that exact version. An unavailable, pending or failed newer version cannot promote an older version. Extraction changes no publication or operative dates. An authorized operator can inspect a historical version separately. Revocation blocks generation and page access in the same transaction that deletes persisted text. A running reservation stays until child termination or lease expiry, preventing a late result from restoring revoked text.

## Coverage and resource limits

The registered page denominator includes blank and scanned pages. Attempted means a page has a committed result, including a classified failure. A page interrupted mid-parse stays unprocessed. Successful processing includes correctly classified empty and suspected scan pages. Native coverage is pages with native text and no flagged issue divided by registered pages. It measures text coverage, with no assertion about completeness or financial accuracy.

Review heuristics flag fewer than 24 alphanumeric characters, replacement or unusual glyphs, parser warnings, and runs of fragmented lines. A no-text page with an image XObject is a suspected scan and needs OCR review in a future phase. Missing native text can reflect an intentionally blank page, raster artwork, an inline image or a parser limitation. Neither this hint nor native text proves reading order or semantic accuracy. Inspect the original beside material evidence.

The worker has a 512 MiB memory limit, 300 seconds of CPU and 420 seconds of wall time, separate from structural staging. It accepts up to 2,000 registered pages, 64,000 native characters per page and 12 MiB native text per generation. The workspace permits one running job, four queued jobs, eight generations per filing, and a retained budget of 1,024 generations, 100,000 recorded pages and 256 MiB of native UTF-8 text. Batch writes are limited to four pages after the first page. Oversized pages produce an explicit failure instead of partial text. Timeouts and resource failures preserve already recorded pages and leave the rest unprocessed. The supervisor passes only a small OS environment and captures bounded JSON lines, with no provider credentials or raw parser logs. pypdf reads PDF streams and does not execute embedded actions or fetch external resources. Windows Job Object and Linux resource limits constrain work under the local operator's permissions. They do not provide an OS security sandbox.

Page text lives in SQLite so page progress, content digests and revocation can commit together. A composite foreign key includes the original hash alongside the exact version. Per-generation counters keep polling independent of page text. One-page retrieval and metadata-only pagination bound response sizes. An individual page request checks the page digest, rehashes the current original outside the database transaction, and rechecks custody before returning text. Missing or changed originals block inspection and activation. No temporary extraction files are created. Retained text budgets do not bound the exact physical size of SQLite, its WAL or backups. Deletion is logical and transactional. SQLite remnants, backups, downloads and previously copied text can persist. The existing original-file cleanup operation can retry a pending physical unlink after a worker releases the file.

## HLD and LLD supplement v1

```mermaid
flowchart LR
    UI[Documents tab] --> API[Scoped loopback API]
    API --> S[(SQLite v4)]
    Q[Local supervisor] -->|Claim one job| S
    Q --> W[Resource-limited pypdf process]
    O[Private original PDF] -->|Verify bytes and read| W
    W -->|Bounded page messages| Q
    Q -->|Save page batches and finalize| S
    API -->|Review and activate| S
    F[Financial analysis and AI reports] -->|Existing records only| S
```

`document_routes.py` checks local access and identifies the saved case. `document_extraction.py` resolves the issuer and exact registered filing, claims the queue slot through SQLite, supervises the subprocess and validates each page record. `pdf_text_worker.py` verifies the original and emits one record per physical page. `document_extractions` holds generation identity, status, counters, lease and manifest. `document_extraction_pages` holds one row per generation and zero-based page index. The worker has no database connection. Finalization and replacement of the active pointer are separate transactions. `app/document-extraction.tsx` polls generation metadata once a second while work is pending and loads page text on request.

Phase 2.1C should resolve the operative filing before checking its exact active generation. Its input identity should contain workspace, issuer, series, filing version, original SHA-256, generation ID, configuration fingerprint and physical page locator. Preserve page statuses across section and table work. Missing native text and partial coverage block any conclusion based on an apparently absent disclosure. Treat extracted strings as untrusted source data, including text that looks like code or instructions. Financial computations, curated knowledge, issuer evidence and evaluation outcomes have separate access and use boundaries.

## API and review workflow

Under `/api/cases/{case_id}/documents/{series_id}/versions/{version}/extractions`, GET lists generations and POST queues an extraction. Pass `reextract=true` for an intentional new attempt. GET `/{generation}` reports progress and diagnostics. POST `/{generation}/cancel` cancels pending work. POST `/{generation}/activate?reviewed=true` activates an eligible generation. GET `/{generation}/pages?after=0&limit=30` lists bounded page metadata and GET `/{generation}/pages/{number}` returns one page and its provenance. All routes use the existing loopback, Host, origin and issuer controls and return no-store responses.

### Owner acceptance on a disposable database

Use a new filename for each manual run. Start the backend in one Windows CMD window.

```cmd
cd /d E:\AI-Projects\FinForensics-AI
set "FINFORENSICS_DB=data\phase21b-owner-acceptance.sqlite3"
set "PYTHON_DOTENV_DISABLED=1"
set "LLM_ENABLED=false"
.venv\Scripts\python.exe -m backend.database migrate "%FINFORENSICS_DB%"
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Start the frontend in another CMD window and open `http://127.0.0.1:3000`.

```cmd
cd /d E:\AI-Projects\FinForensics-AI
set "NEXT_PUBLIC_API_URL=http://127.0.0.1:8000"
npm.cmd run dev -- --hostname 127.0.0.1 --port 3000
```

1. Select **My cases** and **Add financials**. Save an authorized Adani Enterprises financial case. Open **Documents**, review and **Confirm issuer**, choose the exact FY2025 annual report, then **Stage PDF**. Check that it shows 609 physical pages. Review the scope and availability evidence you can substantiate and select **Register PDF**. Unknown public dates may remain unknown.
2. Open the filing with **Inspect**. Verify registration left extraction pending. Select **Extract native text**. Watch **Queued**, then **Extracting**. The numerator should reflect recorded physical pages. Compare it with the separate native coverage count. If extraction fails or stops, record the last page, elapsed time and displayed reason. Leave the current limits in place.
3. At completion, select several **Physical PDF page** numbers with **Inspect page** or use **Browse page results**. Open **Download original**, match physical pages in a viewer, and compare a financial table, a negative amount, a narrative passage and any suspected scan. Check **Exact page provenance** for the filing, generation, physical page and digests. Keep printed folios separate.
4. If the result is eligible and acceptable, check **I reviewed coverage and page limitations**, then select **Activate generation**. Refresh the browser, reopen the filing, and verify the same generation is active. Restart the backend against the same disposable path and verify the active generation and a sample page again.
5. Select **Start new extraction**, then **Cancel extraction** while it runs. Verify the previous active generation remains available and the new one records cancellation. Select **Retry extraction**. Check that a successful retry has a new generation ID and awaits separate activation.
6. In the disposable case, select **Delete version** and confirm. Verify the original link and extraction panel disappear. Refresh and verify the deleted filing cannot serve pages or accept a new extraction.

## Explicit migration and restore

New databases start at v4. An existing v3 database can still use financial, report and registry features. Its native extraction routes return `extraction_migration_required`. The owner-authorized saved database migration is complete. Follow this procedure for any other authorized v3 file, or use the rollback section to restore a backup.

After owner authorization, stop the backend and other SQLite clients and confirm the saved file is still v3. Use unused filenames. Back up the database with SQLite's backup API and copy the original-file tree separately if it exists. Verify its registered digests against the database copy. Keep the paired backup private.

```cmd
.venv\Scripts\python.exe -m backend.database backup "data\finforensics.sqlite3" "data\finforensics-verified-v3.sqlite3"
.venv\Scripts\python.exe -m backend.database backup "data\finforensics-verified-v3.sqlite3" "data\finforensics-v3-restore-rehearsal.sqlite3"
.venv\Scripts\python.exe -m backend.database migrate "data\finforensics-v3-restore-rehearsal.sqlite3"
```

If `data\finforensics.sqlite3.documents\originals` exists, copy its contents into the verified v3 backup's companion directory. A Robocopy exit code of 8 or higher indicates failure. Check the restored copy reports v3, integrity OK and expected financial and registry records. Proceed only when the paired snapshot and restore verify.

```cmd
robocopy "data\finforensics.sqlite3.documents\originals" "data\finforensics-verified-v3.sqlite3.documents\originals" /E /R:0 /W:0
robocopy "data\finforensics-verified-v3.sqlite3.documents\originals" "data\finforensics-v3-restore-rehearsal.sqlite3.documents\originals" /E /R:0 /W:0
```

```cmd
.venv\Scripts\python.exe -m scripts.migrate_document_extractions --database "data\finforensics.sqlite3"
.venv\Scripts\python.exe -m backend.database migrate "data\finforensics.sqlite3"
```

Verify v4 integrity, foreign keys, financial parity, and registry and report preservation before starting the application. Restore the printed pre-v4 backup to a separate filename and verify it independently. For rollback, stop clients, preserve the v4 file, and point the backend at the restored v3 file with its coordinated originals.

```cmd
set "PRE_V4_BACKUP=PASTE_EXACT_PRINTED_BACKUP_PATH"
.venv\Scripts\python.exe -m backend.database backup "%PRE_V4_BACKUP%" "data\finforensics-restored-v3.sqlite3"
.venv\Scripts\python.exe -m backend.database migrate "data\finforensics-restored-v3.sqlite3"
robocopy "data\finforensics-verified-v3.sqlite3.documents\originals" "data\finforensics-restored-v3.sqlite3.documents\originals" /E /R:0 /W:0
set "FINFORENSICS_DB=data\finforensics-restored-v3.sqlite3"
```

Skip the Robocopy step if there were no originals. Verify registered hashes before opening originals from a restored snapshot.

### Saved v4 checkpoint

The saved database was upgraded from v3 to v4 after all application services were stopped. A WAL-aware preflight snapshot restored and verified as v3 before the upgrade. The migration created a separate pre-v4 backup, which independently restored as v3 after the upgrade. Both restores had matching record fingerprints, valid foreign keys and SQLite integrity `ok`. Exact backup locations and verification fingerprints remain in the ignored local checkpoint receipt.

Before and after, there were two companies, 92 financial statements, 46 financial revisions, zero digit samples, one document workspace, zero registered filings or originals and zero AI reports or report leases. The financial, registry and report-table fingerprints matched. All four deterministic financial series reproduced exactly. The saved database passed SQLite integrity and had zero foreign-key violations. Both new extraction tables and their indexes and constraints matched the expected schema. Extraction history remained empty, and an idempotent rerun left the data and migration history unchanged.

With hosted inference disabled, FastAPI and a production Next.js build ran against the saved v4 file. The read-only Chrome smoke check opened both saved dashboards, their year-wise views, empty report histories and Documents views. API checks verified all four financial reporting series, all four report-history scopes and the extraction route contract. The first smoke attempt used a conditional heading as its dashboard assertion. The corrected check used the selected company heading and passed. The owner acceptance PDF and extraction artifacts stayed in the disposable database.

### Owner-observed acceptance

The owner tested the genuine Adani Enterprises FY2025 annual report in a disposable database. The 17.3 MiB PDF had 609 physical pages. The system recorded 609 of 609 pages in approximately 62 seconds, or 9.82 pages per second. There were 491 native-text pages and 118 pages requiring review, approximately 80.6% native-text coverage. The interface recorded zero suspected scans, empty pages, failures or unprocessed pages. Its warnings included limited native text and unusual or replacement characters.

The owner confirmed the original remained accessible after restarting the backend, activated the extraction generation and reopened it in the active state. The timing is a manual observation. Coverage counts describe processing and review status. Financial table relationships and the interpretation of individual pages still require source review.

## Development measurements

Two permissioned development originals ran end to end through disposable registries on Windows with pypdf 7.2.0. One run per source included queueing, native extraction and SQLite page persistence. The original receipts were retained after the review corrections. The final activation and page-serving changes were validated on disposable fixtures.

| Source type | Bytes | Pages | Native | Suspected scan | Empty | Failed | Wall time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Annual report | 12,871,871 | 128 | 101 | 24 | 3 | 0 | 54.94 s |
| RHP | 8,679,204 | 301 | 301 | 0 | 0 | 0 | 55.93 s |

Both saved generations had contiguous page indices and matching native-text digests on every page. The visual and stored-text checks matched all 14 selected number strings on Ricoh physical pp. 87 and 109 and JD RHP physical pp. 154–155. They included Indian grouping, decimals and accounting parentheses. JD physical p. 152 retained a selected auditor narrative phrase. Selected strings from the parallel offer and eligibility blocks survived on JD physical p. 1. Five checks matched the repeated Ricoh report header. Ricoh pp. 1 and 4 were marked suspected scans. Physical p. 3 had visible artwork and narrative despite its empty extraction classification, and p. 126 showed a lined notes page. The current scan detector checks top-level image resources and misses some visible content. Financial table associations and complete multi-column reading order remain unverified.

| Full-run receipt or selected-page probe | Annual report | RHP |
| --- | ---: | ---: |
| Full-run pages per second | 2.33 | 5.38 |
| Full-run page processing median / p95 | 22 / 1,712 ms | 153 / 410 ms |
| Full-run summed page processing | 53.46 s | 54.70 s |
| Native UTF-8 text / disposable database file | 254,060 / 659,456 B | 1,193,759 / 1,904,640 B |
| Selected pages rechecked, identical native text | 11 / 11 | 13 / 13 |
| Probe parser import / original verification / page-tree open | 211 / 37 / 79 ms | 201 / 21 / 354 ms |
| Probe peak working set | 124.4 MiB | 85.1 MiB |

The annual report had a lower typical page cost and a substantially slower tail. For example, sampled physical p. 4 took about 3.91 s and produced no native text. The timing data establish where the throughput differs. The root cause of each slow stream was not separately profiled. Peak working sets are for the two separate, bounded selected-page probes. Full-run peak memory and isolated persistence time remain unmeasured. The Phase 2.1A one-second owner observation measured registration. The separate 609-page extraction observation is [recorded above](#owner-observed-acceptance).

### Financial regression and worker contention

The paired idle benchmark used the same synthetic workbook bytes and saved-report fixture in Phase 2.1A and Phase 2.1B, alternating source trees on one logical CPU. The active experiment used a separate Phase 2.1B run with a 13,861,558 B, 480-page generated PDF. The worker advanced from page 1 to page 37 during the financial samples. Results are local API median / p95 in milliseconds. Workbook operations used 10 samples per tree. The other rows used 24 per condition.

| Operation | 2.1A paired idle | 2.1B paired idle | 2.1B contention test idle | 2.1B contention test active |
| --- | ---: | ---: | ---: | ---: |
| Company list | 4.44 / 5.18 | 4.62 / 5.30 | 5.39 / 7.12 | 7.41 / 12.82 |
| Company detail | 3.70 / 4.85 | 3.50 / 4.40 | 3.93 / 5.73 | 5.94 / 9.99 |
| Financial history | 3.98 / 6.78 | 3.51 / 5.15 | 4.16 / 5.44 | 5.92 / 8.21 |
| Evidence and candidate preparation | 10.16 / 11.07 | 10.50 / 12.51 | 10.89 / 13.17 | 14.86 / 23.93 |
| Saved report | 9.87 / 10.84 | 10.05 / 11.80 | 10.74 / 13.42 | 13.71 / 24.89 |
| Workbook preview | 354.84 | 350.91 | — | — |
| Workbook confirmation | 25.10 | 24.40 | — | — |

The contention run recorded no failed financial requests or database-lock errors. Four progress reads took 4.5–7.9 ms. Page inspection of the large synthetic original, including SHA-256 verification per request, measured 27.4 ms median and 39.7 ms p95 over 24 requests. One cancellation was observed in 276 ms including polling. These are single local workloads. Saved reports and evidence preparation used offline fixtures. Ordinary financial requests do not open PDF files or use extraction records in their cache identities.

## Validation

- The final targeted suite passed 30 tests, the full suite passed 296, and clean source passed 287 with nine expected private-fixture skips. Both full suites reported the existing Starlette TestClient deprecation warning.
- The disposable saved-data rehearsal upgraded a verified v3 snapshot to v4 and restored its migration backup to a separate v3 file. Both copies passed integrity and foreign-key checks. The two companies, 92 statements, 46 revisions, registry records and all four financial series matched. The saved snapshot had no AI reports. The populated synthetic rehearsal separately restored and reopened an existing report, its citations, a filing's publication history and its coordinated original bytes. It tested committed WAL data, idempotency and injected DDL rollback. Synthetic checks also covered concurrent queueing, active generation replacement, incomplete or changed manifests, cancellation, tampered or missing originals, cross-scope access and late-result denial after revocation.
- OpenAPI generation and drift checking, TypeScript, the production frontend build, Python dependency checks and Chrome desktop/mobile workflows passed. All existing route definitions matched the checkpoint. The only existing model difference was the additive `FilingVersion.extraction_status` values. The new routes expose scope-checked generation and physical-page results.
- All 313 protected fingerprints matched before the authorized migration. The diff scan found no credential-pattern matches or private inputs. The Chrome workflow verified escaped display of a synthetic HTML-like string and reopened the same active generation and page after reloading the browser. The saved migration and the owner-observed extraction were verified separately. Representative hosted inference acceptance remains open. Phase 2.1C will need its own validation of structure and table associations against the original physical pages.
