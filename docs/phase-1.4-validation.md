# Phase 1.4 quantitative release validation

## Baseline and method

Phase 1.3D had an offline FastAPI OpenAPI exporter, checked-in TypeScript contracts and CI drift checks. Phase 1.3E had bounded audit history, page CSV and a sparse XLSX renderer. The inherited suite passed 90 tests. Phase 1.4 uses separate layers of verification: independent workbook reconciliation, statistical and numerical regression, temporary SQLite integration, real HTTP through Uvicorn, and Chrome through Playwright. All modifying flows use disposable databases. Financial models and statistical methods retain their Phase 1 definitions.

## Original financial data

Read the original Moneycontrol balance sheet, profit and loss, and cash-flow cells independently with openpyxl. Compare their positions, raw values, labels, amount units and normalized values with the saved statement. Import each statement separately, repeat the batch through the existing route, then confirm the same originals through the staged workflow. Exercise reporting basis separately. The original vendor files omit units and currency, so these checks explicitly use the app's reviewed INR crore assumption. Generated fixtures independently test scaling and currency isolation.

| Company and reporting basis | FY pair | Independently reconciled FAL M-Score |
| --- | --- | ---: |
| TCS consolidated | 2026 / 2025 | −2.3418641783 |
| TCS standalone | 2026 / 2025 | −2.3887956451 |
| ITC consolidated | 2026 / 2025 | −2.6182311871 |
| ITC standalone | 2026 / 2025 | −2.6400591973 |
| Colgate standalone | 2026 / 2025 | −3.3296804030 |
| Colgate consolidated | 2010 / 2009 | −2.4029646485 |
| Meesho consolidated | 2026 / 2025 | 9.5921759461 |
| Meesho standalone | 2026 / 2025 | Unavailable · prior trade receivables were reported as zero |

The test reconciles all eight Beneish components or independently predicts their unavailable status. The largest recorded absolute M-Score difference across available values was approximately 1.8 × 10⁻¹⁵. It also compares CFO/PAT, trade-receivable and inventory growth gaps, accruals, debt leverage, working capital, major derived amounts and evidence status. Meesho's high consolidated score reflects extreme source movements. Confirm model suitability and use the source context in any interpretation. The supplied Colgate consolidated series ends in FY2010.

Available Altman components reconcile against source figures. Final real-company Altman scores remain unavailable because the supplied originals lack separately identified retained earnings. Public manufacturing also needs sourced, dated market equity. Synthetic fixtures reconcile complete FAL, original and non-manufacturing Altman arithmetic and issuer exclusions. The original statement line items are suitable for descriptive digit summaries only. Both annual and comparable pooled descriptive selections were checked in the four-company suite. The FAL coursework comparator and the independently reviewed discrete Monte Carlo path are tested separately with their own statistics, cutoffs and suitability gates.

Independent source details and fingerprints live in the ignored local workbook report. Run with `FINFORENSICS_WRITE_LOCAL_VALIDATION=1` to regenerate it. [Financial methodology](financial-methodology.md)

## Defects fixed and security controls

| Finding | Correction |
| --- | --- |
| CORS alone allowed cross-origin browser form requests to reach write handlers. | Reject untrusted browser write origins before handlers run. Explicitly allow the configured frontend and the API's own origin. Originless terminal clients continue to work. |
| An arbitrary HTTP Host header could reach the loopback API. | The normal server accepts localhost and 127.0.0.1 Host names. The application factory can supply an explicit Host allowlist. |
| Multipart parsing preceded workbook/file size validation, and staging accumulated bytes before checking its aggregate cap. | FastAPI limits complete request bodies to 26,000,000 bytes including multipart overhead. The workbook parser keeps its 5 MB per file, 12-file count, and 25 MB batch limits. The batch reader checks cumulative bytes before retaining the next buffer. |
| An incomplete OOXML package could fail during workbook initialization with a server error. | Known workbook read errors produce an actionable 422, and failed previews remain retryable. Client filenames are reduced to the basename across operating systems. |
| XML-invalid controls in saved text could abort XLSX exports, and strings such as `#N/A` were interpreted as spreadsheet error cells. | XLSX escapes XML-invalid characters as visible code points and writes error-looking source values as literal text. SQLite and API source values retain the exact original. |
| The package manifest repeated the API generation script entries. | Keep one entry for each command. |
| Browser controls exposed ambiguous names for several dropdowns. The descriptive digit view repeated its suitability message. | Give reporting, mapping, model, digit and audit dropdowns accessible names matching visible labels. Show the shared suitability explanation once. |
| A visually hidden table heading escaped the mobile scroll area, and Chrome requested a missing favicon. | Contain positioned table content within its own scroll area and constrain filter and chart columns. Serve a favicon based on the existing workspace icon. |

The existing XLSX limits check up to 3,000 ZIP entries, 70 MB declared expanded size, 35 sheets and bounded worksheet rows and columns. The parser does not execute workbook formulas. Formula-like strings are escaped in case and audit exports. Queries bind user-provided values. The UI renders company and source labels as React text. Upload filenames remain display metadata, and generated downloads use fixed or validated filenames. Staged IDs remain unpredictable, bounded, short-lived and process-local. Raw workbook content and staging IDs are omitted from normal logs. The Git ignore set covers private originals, databases and WAL, backups, .env files, common local credential formats, dependencies, and generated test artifacts.

## Database and backups

Read-only SQLite checks verified schema version **1**, WAL, the four-field statement primary key, the three sample and revision indexes, `integrity_check=ok` and a clean foreign-key check. The live file contained **1 case, 46 financial statements, 46 archived revisions and zero submitted digit samples**. All 46 statements had source provenance. Backups were readable and passed integrity checks. Both original migration checkpoints retained the one legacy case and 46 archive rows. The existing source checkpoint ZIP passed its CRC check. No live migration was required. Test databases verify concurrent readers and writers, rollback, annual sample persistence and Altman setting persistence.

## Build, browser and performance evidence

### Verification commands

```cmd
.venv\Scripts\python.exe -m pytest -q
npm run api:generate
npm run api:check
npm test
npm run build
npm run test:e2e
.venv\Scripts\python.exe -m scripts.benchmark_phase13 --repetitions 3
```

The browser command uses headless installed Chrome by default. Set `FINFORENSICS_BROWSER_CHANNEL=msedge` for installed Edge or `chromium` for Playwright's installed Chromium. It binds two ephemeral loopback ports, launches Uvicorn with a disposable database, builds and starts Next.js in an isolated directory, and uses local TCS originals. The runner stops both servers and removes its temporary database and build on completion. The separate `npm run build` also verifies the normal production build path.

The complete Python suite passed **96 tests**, including six added security and export regressions, the FAL checks, all eight original Moneycontrol scopes, database tests, cache and staging tests, and API contract tests. The focused Moneycontrol and coursework suite passed 12 tests. The existing Starlette TestClient deprecation warning remains. Contract generation and drift checks, TypeScript validation and the normal production build passed. A separate live loopback HTTP test verified OpenAPI parity, rejected Host and origin, allowed CSV import, archived revisions, cached detail, binary XLSX and SQLite integrity against a temporary database.

### Browser coverage

Headless installed Chrome **158.0.8127.37** completed the Playwright suite. The final run observed no unexpected console warning, console error or failed request. The expected 400 was generated by submitting a deliberately invalid upload ID to the real API. Time-based expiry was verified by Python staging tests.

| Workflow | Result |
| --- | --- |
| Dashboard and case navigation | Synthetic and saved lists, search, universe and review-priority filters, score ordering, and saved-case persistence after reloading |
| Real workbook workflow | Keyboard-opened multi-file chooser, file removal, drag-and-drop, mapping edit, invalid-token recovery, one JSON-only confirmed save, and success feedback for the three original TCS files |
| Financial evidence | Consolidated and standalone switching, a trailing preset, a custom range, fiscal-year changes, Beneish component source evidence, missing-only completeness view and real-company Altman model configuration |
| Benford and numerical context | Annual and pooled descriptive TCS observations, annual and pooled independently reviewed synthetic samples, separate coursework comparator, a complete synthetic Altman score and undefined CFO/LTB alongside favourable zero-borrowing context |
| Audit and downloads | Accepted temporary TCS revision, scoped revision page, CSV and XLSX downloads, audit CSV, and retained source evidence |
| Responsive and keyboard | 1440 px desktop and 390 px mobile-width viewport, no document-wide horizontal overflow, keyboard-accessible audit and upload controls |

The browser suite covers Chrome. The real-workbook browser walkthrough uses TCS, with ITC, Colgate and Meesho covered by independent Python and API reconciliation. Browser widths came from Playwright viewport emulation.

### Performance

The three-repeat harness uses eight synthetic cases, 48 statements and four 2,501-observation samples per case, and a separate three-workbook staging fixture. Values below are in-process API medians in milliseconds unless shown otherwise. They exclude real network round trips and analyst review. [Phase 1.3 workload and earlier measurements](phase-1.3E-audit-performance.md)

| Workload | Cold | Warm |
| --- | ---: | ---: |
| Dashboard list | 45.53 | 21.27 |
| Full company detail | 558.64 | 19.52 |
| Historical range | 437.67 | 20.95 |
| Direct analysis after hydration | 562.77 | 31.41 |
| Annual Benford | 130.97 | 19.42 |
| Pooled Benford | 489.46 | 15.49 |
| CSV export | 835.88 | 366.40 |
| XLSX export | 5,293.48 | 3,764.17 |
| Ten archive versions through API | 27.04 | 27.48 |

Audit pages bypass the analysis cache. The corresponding repository query median was 9.45 ms. The three-workbook staged workflow opened each workbook once, transferred 129,601 request-body bytes, and took 6.95 s total, including a median 6.89 s preview and 71 ms confirmation. In the separately paired warm XLSX comparison, the dense renderer took 4.05 s [3.79–4.52] and the current sparse renderer took 3.96 s [3.85–4.13], with equivalent worksheet cells on the fixture. The ranges overlap. The instrumented current renderer spent 5.56 s in save and XML work and 0.13 s in zlib inside that stage. Profiling adds overhead. Workbook parsing and synchronous XLSX serialization still dominate their respective workflows. Across-phase timing movements are environment-sensitive. No further performance infrastructure was justified.

### Dependency checks

The npm advisory scan returned zero known vulnerabilities. The initial Python advisory scan flagged the virtual environment's pip 25.2. Upgrading that tool locally to pip 26.3 cleared the findings on rescan, and `pip check` found no dependency conflicts. These results describe the checked environment and advisory database at verification time.

## Public deployment requirements

Keep this release on loopback. A public deployment needs authentication, per-case and per-user authorization, tenant-isolated database, stage, cache and download access, HTTPS and trusted proxy configuration, request rate and concurrency limits, hardened workbook handling or isolated parsing with quotas, security logging with redaction, a secrets and backup policy, and independent security and load testing. Browser-origin and Host checks address a local trust boundary. They provide no user identity, permissions or tenant boundary.

## Release checkpoint and Phase 2 readiness

Git had no initial commit or configured author. The release uses an ignored, source-only ZIP at `data/checkpoints/phase-1.4/finforensics-phase14-source.zip`, with per-file SHA-256 values inside it and an archive checksum beside it. The file inventory includes generated contracts, npm lockfile, source, tests and release documentation. Live data, private source files, credentials, backups, dependency directories and temporary output are separate. There is no Git commit, tag or remote change for this checkpoint.

The evidence supports starting a local Phase 2 prototype. Keep generated explanations downstream of validated deterministic evidence, with source and numerical-status context, so model output cannot change a calculated score or conceal missing data. Public release and broader browser coverage remain separate gates.
