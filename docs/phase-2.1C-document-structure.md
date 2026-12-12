# Phase 2.1C document structure and evidence review

The Documents panel generates section and table locations from the active, reviewed native extraction of a registered filing. It distinguishes proposed headings, supported cell associations awaiting visual review, reviewed locations and ambiguous table candidates. The owner accepted the automated competition-scope workflow, and the saved database is on verified v5. Use a disposable v5 database for destructive tests and fixture acceptance.

## HLD and LLD

```mermaid
flowchart LR
    A[Registered original PDF] --> B[Native extraction and coverage review]
    B --> C[Exact active generation]
    C --> D[Verify original, manifest and scope]
    T[Reviewed publication chronology] --> D
    D --> E[Bounded deterministic structure pass]
    E --> F[Scoped SQLite locations]
    F --> G[Documents inspection and visual review]
    A --> G
```

D3 document generation has its own scoped routes and SQLite records. D1 calculations, report identities, financial evidence and provider paths keep their existing dependencies. Use the existing original download to compare a physical page with native text and its source spans. D2 curated knowledge and D4 research outcomes are outside this processing path.

The FastAPI structure service obtains one local processing slot, hashes the registered original through the custody helper and verifies the active v4 extraction manifest. A read snapshot streams the native page rows twice for repeated-edge detection and ordered classification. The parser verifies the existing text digests, and bounded results are published atomically after checking custody and scope again. The SQLite writer does no PDF parsing or structure classification. Native PDF parsing continues to run in the existing isolated and resource-limited Phase 2.1B worker. The structure pass reads bounded plain text in the API thread pool. It needs no new parser dependencies, coordinate reconstruction or background job infrastructure.

Schema v5 adds `document_structures` and `document_structure_items`. The first binds one current result to a generation through its extraction foreign key and a versioned hash. That hash includes workspace, issuer, series, version, original SHA-256, extraction configuration, manifest, activation timestamp and filing scope review. The second has a generation-local ordinal and a composite foreign key to the exact extraction page. It holds typed source spans and one local review timestamp and rationale per location. It cascades when the extraction is revoked. A compatible duplicate request reopens the current result. A changed scope or method requires a new result. A new active extraction needs its own structure and review.

Source offsets are zero-based Python Unicode code-point offsets in the exact stored native page text, using a half-open interval `[start, end)`. The raw page text is preserved, including line endings. Heading matching may fold case or whitespace internally. The locators and excerpts still resolve against the original string. The physical page number is one-based. A PDF-declared label is included only when the extraction recorded one. A printed number visible in the PDF can differ from both. The application verifies page digests and displayed spans before serving the locations.

## Classification and admission

The heading matcher covers supported statement, note, audit, governance and offer-document section types. It suppresses certain contents pages and dot leaders, repeated margin headings and wrapped cross-references. Hierarchy follows compatible section headings and crosses pages only for explicitly recognized continuations. Audit subheadings need independent auditor report context. Other text stays accessible through the native page and original PDF. End pages are candidate boundaries. Sections with missing or review-flagged native text can be missed.

A supported cell needs a single native page with a recognized statement heading, explicit basis and unit, an eligible dated header and a complete row. Multiple periods require an explicit pipe or tab grid with consistent column counts, unique valid dates and defensible row identifiers. The narrow space-separated branch accepts one dated column and one reported token per row. The parser uses the chronological labels as displayed, including reversed order, and distinguishes an as-at date from a year-ended date. It rejects repeated row labels, malformed and mixed headers, contradictory scope, unsupported continuations and mixed units rather than guessing the association. Rectangular source layout is a proposal and still requires an analyst to compare the original rendered page before review.

A parsed decimal retains the raw token and its source precision, including Indian or international grouping, accounting parentheses, an explicit minus and reported zero. Blanks and dashes yield no numeric record. Footnoted, percentage, mixed-unit and ambiguous tokens are unsupported in the admitted grammar. Exact row labels remain separately attributed, with no conversion into canonical financial inputs. The panel shows raw and interpreted values at the reported scale for supported cells. An ambiguous table may show up to four unassociated page tokens for navigation. The preview gives only the original text and offsets. Its review request returns `409 structure_withheld`.

The full input is bounded by the existing extraction limits, including 2,000 pages and 64,000 characters per page. The structure pass bounds processing to 2,048 lines per page and 2,048 characters per line, proposes at most 80 locations per page and rejects results beyond 6,000 locations or 4 MiB of serialized payload. The API returns up to 40 locations at a time with a physical-page filter. It retains the review, scan, empty and failed page counts. Open the source page for warnings and inspect the original where text is incomplete. Missing locations do not establish that the original lacks a disclosure.

## API and review

Routes are relative to `/api/cases/{case_id}/documents/{series_id}/versions/{version}/extractions/{generation}/structure`.

| Operation | Behavior |
| --- | --- |
| `GET` | Opens the current result or a stale/unavailable status. Accepts optional `after`, `limit`, `page` and `as_of`. |
| `POST` | Runs one bounded pass or reopens the identical result. Accepts optional `as_of`. |
| `POST /{ordinal}/review` | Accepts a current binding, explicit confirmation and a 1–500 character rationale for the exact supported cell or heading location. |

Historical filing inspection uses the currently authorized original by exact version. A supplied cutoff resolves the operative filing first. Missing public clocks, withdrawal, uncertainty or a newer operative version with no reviewable structure withhold the requested evidence. Reinstatement is evaluated against its reviewed date. Upload, extraction and review dates do not establish past public availability.

After an extraction switch, old structure is inaccessible and the new generation starts without locations or inherited review. A scope change invalidates the binding. Revoke a filing to cut off its generation, locations and original access. A concurrent pass rechecks the scoped source before publication, and rollback leaves the prior committed result intact. Reviewed source locations remain local. The API uses existing loopback, Host, browser-origin, metadata body size and no-store controls. React displays document strings as plain text. Structure generation and local review do not invoke hosted inference.

## Disposable owner acceptance

Open two Windows CMD windows. Pick a fresh database filename if the one shown already exists. The database health check initializes a fresh file at v5.

```cmd
cd /d E:\AI-Projects\FinForensics-AI
set "FINFORENSICS_DB=%CD%\data\phase21c-owner-acceptance.sqlite3"
set "PYTHON_DOTENV_DISABLED=1"
set "LLM_ENABLED=false"
.venv\Scripts\python.exe -m backend.database migrate "%FINFORENSICS_DB%"
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

```cmd
cd /d E:\AI-Projects\FinForensics-AI
set "NEXT_PUBLIC_API_URL=http://127.0.0.1:8000"
npm.cmd run dev -- --hostname 127.0.0.1 --port 3000
```

1. Open `http://127.0.0.1:3000`. Save a disposable case, open **Documents**, confirm the legal issuer, and **Stage PDF** and **Register PDF** for a permissioned original. Record only scope and publication dates that can be verified.
2. Inspect the filing and use **Extract native text**. Compare limitations and sample physical pages with **Download original**. Confirm coverage review and choose **Activate generation**.
3. Choose **Generate document structure**. Use **Structure physical page** and **Apply filters**. For the reviewed Ricoh and JD examples below, inspect the table candidate locations and confirm the notice withholding unsupported columns and scope.
4. Select a location. **Inspect source page** loads the corresponding native text. **Exact provenance** shows issuer, filing and generation identities, SHA-256 and the native offset range. Compare the same physical page in the original PDF. For a supported location, enter a review note, confirm the visual comparison and choose **Save location review**.
5. Refresh the browser and restart the backend against the same disposable file. Reopen the filing and verify the generation, location and review persist. Try a verified historical cutoff and an earlier cutoff that predates availability.
6. In the disposable file, start and activate a new extraction. Verify the new generation begins without structure or inherited review. Correct the filing scope and check that previously generated locations become stale. Revoke a disposable filing and verify the original and all extraction and structure locations become inaccessible.

For the positive review path, generate the test-only PDF in a separate CMD window, then upload it as a clearly named synthetic filing. Its dated trade-receivables row has two explicit comparative columns and an accounting negative.

```cmd
cd /d E:\AI-Projects\FinForensics-AI
setlocal
set "PYTHONPATH=%CD%\tests"
.venv\Scripts\python.exe -c "from pathlib import Path; from test_document_structure import synthetic_source; Path('data/phase21c-synthetic-table.pdf').write_bytes(synthetic_source())"
endlocal
```

The earlier Adani owner acceptance SQLite file has a revoked filing and no extraction generation or registered original to reuse. A new permissioned registration is needed for that source.

## Migration and rollback

The saved database can stay on v4 while owner acceptance uses fresh disposable v5. After separate authorization to migrate, stop the app and any other DB readers or writers. Use new destination names. Prepare a matched backup of the SQLite database and its companion original-file tree where present. Compare original sizes and SHA-256 values against the snapshot. Independently restore once before applying v5 to any saved file.

```cmd
.venv\Scripts\python.exe -m backend.database backup "data\finforensics.sqlite3" "data\phase21c-verified-v4.sqlite3"
.venv\Scripts\python.exe -m backend.database backup "data\phase21c-verified-v4.sqlite3" "data\phase21c-v4-rehearsal.sqlite3"
if exist "data\finforensics.sqlite3.documents\originals" robocopy "data\finforensics.sqlite3.documents\originals" "data\phase21c-verified-v4.sqlite3.documents\originals" /E /R:0 /W:0
if exist "data\phase21c-verified-v4.sqlite3.documents\originals" robocopy "data\phase21c-verified-v4.sqlite3.documents\originals" "data\phase21c-v4-rehearsal.sqlite3.documents\originals" /E /R:0 /W:0
.venv\Scripts\python.exe -m backend.database migrate "data\phase21c-v4-rehearsal.sqlite3"
.venv\Scripts\python.exe -m scripts.migrate_document_structures --database "data\phase21c-v4-rehearsal.sqlite3"
```

A Robocopy exit code of 8 or higher means the copy failed. Verify the rehearsal has the expected v4 state before its migration, then inspect v5 integrity, foreign keys and logical parity. Only with explicit approval and successful rehearsal, run `.venv\Scripts\python.exe -m scripts.migrate_document_structures --database "data\finforensics.sqlite3"`. The migration makes a separate WAL-aware pre-v5 database backup and applies the two tables and page index in one transaction. Rerunning v5 verifies integrity without applying DDL again.

For rollback, restore the pre-v5 snapshot to a new filename and use its paired originals. Keep both copies for investigation. In the startup command set `FINFORENSICS_DB` to the restored path.

```cmd
.venv\Scripts\python.exe -m backend.database backup "data\phase21c-verified-v4.sqlite3" "data\phase21c-restored-v4.sqlite3"
if exist "data\phase21c-verified-v4.sqlite3.documents\originals" robocopy "data\phase21c-verified-v4.sqlite3.documents\originals" "data\phase21c-restored-v4.sqlite3.documents\originals" /E /R:0 /W:0
.venv\Scripts\python.exe -m backend.database migrate "data\phase21c-restored-v4.sqlite3"
```

## Validation and release gates

G-DOC local controls cover original custody, exact pages and generations, scoped access, publication chronology, incomplete operative versions, withdrawal, reinstatement and revocation. G-CLAIMS local controls cover supervised admission of a supported synthetic association, explicit abstention, immutable source spans and plain-text rendering. The owner accepted the automated workflow for the reduced competition scope. Genuine numeric admission remains unverified and deferred.


### Genuine-source gold sample

The five physical pages were rendered from the exact permissioned originals with bundled Poppler. The gold observations were recorded from those images before comparing the new parser output. The original file digests matched the registered fixture bytes. Fresh disposable databases made with the final extraction path provided the active manifests, since the older benchmark schema lacked the final extraction counters. The resumed validation copied those fresh databases and paired originals to separate files. Detailed gold rows, images and hashes are local development receipts excluded from Git.

| Fixture | Physical pages visually reviewed | Expected and located headings | Expected and detected tables | Complete numeric anchors admitted |
| --- | --- | --- | --- | --- |
| Ricoh annual report | 87 and 109 | 2 of 2 | 2 of 2 | 0 of 2 |
| JD RHP | 152 and 154–155 | 2 of 2 | 2 of 2 | 0 of 2 |

The audited narrative on JD p. 152 had no statement table, and the detector emitted none. The wrapped footnote on JD p. 154 initially emitted an extra restated-financials section. The final comparison had zero extra section classifications across these five pages. The selected tables expose note-number columns, separated or multi-level headings, multi-period values, and reporting basis that the parser cannot prove within its supported layout. Visual review could identify the sampled rows, amounts, signs, periods and displayed units. All four complete machine associations were withheld, so the genuine sample gives 0% association coverage, 4 of 4 abstentions and no accuracy estimate for emitted associations. These results apply to the selected development pages. A DRHP and a positive genuine numeric association set remain open.

The full two-document runs produced 10 Ricoh locations (six headings and four ambiguous tables) and 38 JD locations (13 headings and 25 ambiguous tables). All 160 persisted heading and preview spans reconciled with their native text. The counts outside the five-page gold sample describe output volume. The synthetic gold cases verified four complete associated decimals across two supported layouts, including reversed period order, explicit zero and an accounting negative. Seventeen adversarial layouts withheld numeric associations. Persisted synthetic review and readback exercised exact spans, original custody and generation isolation.

### Integrity and compatibility

The saved database and sidecars were fingerprinted before implementation and rechecked read-only. All 309 protected fingerprints, including private inputs and the owner handover, matched. The saved file remains v4 with two companies, 92 statements and 46 revisions. An upgraded disposable snapshot and an independent restore of its v4 backup preserved all 17 existing data tables and reproduced all four analysis fingerprints recorded at the 2.1B checkpoint. SQLite integrity was OK and foreign-key violations were zero. A separate populated fixture verified committed WAL data, paired originals, an active extraction manifest, saved report and citation payloads, idempotency and injected rollback.

The generated schema comparison preserved all 44 existing OpenAPI paths and 98 component schemas. Two new paths expose three operations. The source scan found zero matching credential patterns and no pending private-source or database artifacts. Phase 2.1B CI remains the verified remote checkpoint. All 2.1C checks are local.

### Automated checks

| Check | Result |
| --- | --- |
| Focused document registry, extraction and structure tests | 70 passed, 0 failed, 0 skipped |
| Full local Python regression | 336 passed, 0 failed, 0 skipped |
| Isolated clean-source regression | 327 passed, 0 failed, 9 expected private coursework and workbook skips, 0 unexpected skips |
| Python dependency check | Passed |
| OpenAPI and generated TypeScript | Generated and drift check passed |
| Next.js TypeScript and production build | Passed |
| Chrome production workflow | Passed on desktop and at 390 px |

Each Python run recorded one existing Starlette TestClient deprecation warning. Browser assertions verified detection and withholding, a saved section review, review reopening after refresh, revocation, escaped source text and financial regression. The Python workflow reopened the same disposable SQLite file in a new app instance to check review persistence. Owner-side manual acceptance against a genuine filing is still open.

### Performance

The genuine structure runs used the same exact PDF bytes and prior activated native text. Each full structure build ran once in a new disposable copy on Windows with Python 3.13.9 and pypdf 7.2.0. Inspection used 12 file-verified reads per document. Concurrent validation load can affect absolute times. Build timings include classification, publication and a result read. They exclude native PDF extraction and visual review.

| Fixture | Physical pages | Build wall time | Median inspection | Serialized location payload |
| --- | ---: | ---: | ---: | ---: |
| Ricoh annual report | 128 | 0.44 s | 117.2 ms | 4,741 B |
| JD RHP | 301 | 1.09 s | 153.4 ms | 21,525 B |

The copied SQLite files had enough allocated space for the new rows without increasing page count during replacement. Payload bytes give the measured retained content size. Peak memory was not measured.

Financial comparison alternated calls between the committed 2.1B source archive and 2.1C. Both processes used the same synthetic case, saved mock report, import workbook bytes, cache warmups and explicit local tokenizer cache. The budget requests agreed on the tokenizer, input estimate, candidate count and financial evidence count. The archived checkout originally used the fallback estimator, which explained the mismatch in the initial budget timings. The corrected run used matching tokenizer settings for both checkouts.

| Financial operation | Samples per tree | 2.1B median / p95 ms | 2.1C median / p95 ms |
| --- | ---: | ---: | ---: |
| Company list | 24 | 21.96 / 25.83 | 21.69 / 25.40 |
| Company detail | 24 | 16.16 / 18.28 | 16.50 / 19.88 |
| Financial history | 24 | 16.81 / 19.87 | 16.91 / 19.81 |
| Saved report | 24 | 40.80 / 46.77 | 41.61 / 47.24 |
| Financial evidence and candidate budget | 24 | 45.64 / 94.18 | 45.35 / 94.95 |
| Workbook preview | 10 | 3,011.03 / — | 2,629.08 / — |
| Workbook confirmation | 10 | 93.87 / — | 67.28 / — |

A separate overlap probe measured one 301-page document structure build while reading the financial API from the same disposable database. Median list latency was 20.91 ms idle over 24 requests and 50.67 ms over 19 overlapping requests. Median detail latency was 17.12 ms idle over 24 requests and 42.90 ms over 18 overlapping requests. No financial request failed or reported a SQLite lock. The overlapping sample is too small for a useful p95. The phase adds no structure work to a financial request. This probe captures shared local CPU and I/O contention.

## Phase 2.1C.1 genuine table association follow-up

The four original anchors remain withheld. Each contains a visually identifiable amount, row and printed date column. The complete machine association also requires attributable reporting basis, currency and scale. None of the four pages has an explicit standalone or consolidated declaration in the statement or its immediate heading. The corresponding audit material identifies the issuing company or the restated annexures. The no-subsidiary disclosures elsewhere concern a different section or date and do not establish the reporting perimeter of every comparative column.

| Primary anchor | Why native evidence abstained |
| --- | --- |
| Ricoh physical p. 87, profit and loss | The note reference is a separate visual column. Native text flattens it into the row alongside two values. The split column headers say As at, while the statement title says for the year ended. The scale is separate and the table lacks explicit perimeter. |
| Ricoh physical p. 109, cash flow | The native order puts the title and unit after the dated rows. The two period headers are split, repeated labels occur, and raw spacing cannot establish column membership. The statement lacks explicit perimeter. |
| JD RHP physical p. 154, restated balance sheet | The native text starts with the scale, note heading and fragments of each of three date headers. The title appears later and some rows wrap. The restated annexure establishes presentation but does not state a standalone or consolidated perimeter. The footnote still creates no extra section. |
| JD RHP physical p. 155, restated profit and loss | Outline and note references precede three financial amounts. The period captions and dates are on separate lines, and notes, totals and wrapped labels disrupt the native grid. The restated designation does not establish the comparative perimeter. |

Two original pages outside the prior numeric gold sample were checked visually. Ricoh p. 86 has a balance-sheet title and unit on the same line. The new method finds the heading and table and retains the numeric abstention. JD p. 156 is a restated cash-flow table with split headers and no visible unit on that page. Its table remains visible with no association. The JD p. 152 auditor narrative still produces no section or table. The private receipt retains visually selected amounts and the exact source identities.

### Bounded change and custody

`document-structure-3` accepts an explicit adjacent standalone or consolidated financial-statements heading as the basis for its following statement. It can locate an inline printed unit heading, recognize complete calendar dates with ordinal days and admit a separately delimited note-reference column without interpreting its tokens as amounts. Conflicting bases or units, invalid or duplicate years, ambiguous delimiters, wrapped labels and restated tables remain withheld. Restated titles remain identified in the source location. Review still requires the operator to compare the exact page and context.

Readback and review recompute supported associations on each relevant immutable native page. A valid span from another year and a shortened raw amount now both fail verification. The method change makes older structure bindings stale and requires regeneration and fresh review. The SQLite and API contracts remain at the existing pending v5 design. No stored native text, extraction manifest or financial record is rewritten by this pass.

Pinned pypdf 7.2.0 plain and layout modes were compared on six original pages in an isolated, resource-limited probe, with original-byte verification and three timed text-extraction calls per page and mode. Plain text reproduced all six stored page digests. Layout mode made date and amount placement easier to inspect but differed from the stored native text and exposed no validated cell coordinates or new perimeter evidence. The four primary anchors took 8.51–31.43 ms in plain mode and 9.93–44.33 ms in layout mode, using the median of three runs per page. Layout output remains private diagnostic evidence. The application retains the pinned parser and requires no additional runtime adapter or dependency.

### Results and remaining acceptance

| Measure | Prior primary set | Focused primary recheck |
| --- | ---: | ---: |
| Visual gold anchors with a row, dated column and printed amount | 4 | 4 |
| Eligible anchors with complete reporting-basis evidence for admission | 0 | 0 |
| Detected financial tables | 4 | 4 |
| Machine-supported numeric candidates | 0 | 0 |
| Visually reviewed and admitted associations | 0 | 0 |
| Withheld numeric associations | 4 | 4 |

Both additional page anchors were withheld. There were zero incorrect admissions and no meaningful accuracy denominator for emitted genuine associations. Numeric coverage over the four primary anchors remains 0%. The focused run did not establish a positive genuine numeric association.

Classification of the selected stored pages had a median of 1.033 ms for three Ricoh pages and 1.812 ms for four JD pages, over 20 in-process repetitions per group. These timings exclude PDF parsing, integrity I/O and persistence. Regeneration on copied v5 databases grew Ricoh from 10 to 12 locations and from 4,741 to 5,806 serialized payload bytes. JD remained at 38 locations and 21,525 bytes. Integrity and foreign keys passed on both copies, with identical native text, manifests, scope, originals and financial records. Peak memory was not measured.

The final focused document suite passed 86 tests with no failures or skips and one existing Starlette TestClient deprecation warning. The earlier full Python, clean-source, generated contract, production build and browser results are historical. No dependency, schema or API model changed in 2.1C.1.

Phase 2.1C.2 still needs a permissioned positive genuine grid with explicit, attributable perimeter, currency, scale and dates. Compare each proposed association visually, exercise the operator review and reopen workflow, and retain the negative controls above. Run full local and clean-source suites, the production build and desktop/mobile Chrome workflow on the combined final patch. Repeat disposable migration and financial parity checks at the checkpoint and run broader performance checks for the per-page recomputation during numeric readback if the final review supports larger tables. Owner acceptance remains open.

## Phase 2.1C.2A bounded search for a genuine positive fixture

No qualifying positive fixture was found in the permissioned three-document sample. The existing Phase 2.1C.1 parser and evidence contracts were used unchanged.

| Source | Physical pages visually screened | Finding |
| --- | --- | --- |
| Ricoh annual report | 82, 86, 88 | The audit report and policy note identify the company and accounting framework. The balance sheet shows dated comparative columns, an explicit scale and a separate note column. None of these pages explicitly declares standalone or consolidated perimeter for the table. |
| JD RHP | 151, 157 | The audit and accounting-policy context identifies the issuer and the restated annexures. The perimeter of the comparative statements remains unspecified. |
| JD final prospectus | 2, 144, 147, 149, 150, 153, 154 | The financial section and auditor's report identify the annexures as restated. Their two comparative tables show dates and a printed scale. The issuer and group-company discussion supplies no explicit table perimeter. |

Before running the parser, the visual receipt fixed 11 row/date/value controls across Ricoh p. 86 and prospectus pp. 153–154, including comparative periods, signed amounts and a dash with no assigned numeric value. It preserved exact original hashes, physical pages, headings, row labels, printed dates and units. None of the 11 was eligible as positive gold because the reporting perimeter was unresolved. The prospectus and RHP reproduce the same restated annexures and provide no independent positive example. No source was downloaded or used from the revoked Adani filing.

| Evidence measure | Observed |
| --- | ---: |
| Preselected visual cell controls | 11 |
| Eligible positive gold associations | 0 |
| Machine-supported numeric candidates | 0 |
| Visually admitted numeric associations | 0 |
| Correct admitted associations | 0 |
| Incorrect admitted associations | 0 |
| Withheld visual controls | 11 |

Admission coverage across the visual controls is 0 of 11. Positive association accuracy and coverage among eligible gold cells are undefined. This is a bounded fixture result.

### Existing API verification

Current structure generation ran on fresh disposable copies for Ricoh and the RHP. The exact prospectus original was registered in a separate disposable database, extracted and activated after examining coverage and its two selected native pages. The prospectus had 295 processed pages, with 249 classified as native and zero failed pages. Selected source clips reconciled against the exact generation, original hash, manifest, configuration and page digests. Nine pages were checked through the API, eight with ambiguous tables and one with no candidate. Each attempted ambiguous-table review returned `409 structure_withheld`. Reopening the databases returned the same binding and no reviewed numeric rows.

Ricoh pp. 86, 87 and 109 and RHP pp. 154–156 retained their abstentions. RHP p. 152 remained the negative narrative control. RHP p. 154 produced only the expected balance-sheet section. The two new prospectus tables on pp. 153–154 each yielded one ambiguous table candidate. There was no eligible numeric row to admit, reopen or measure. Prior focused regression and browser results retain their earlier scope.

| Disposable source | Structure generation | Reopened page read median | Reopened reads |
| --- | ---: | ---: | ---: |
| Ricoh annual report | 270.13 ms | 39.29 ms | 9 |
| JD RHP | 466.68 ms | 51.15 ms | 12 |
| JD final prospectus | 350.82 ms | 37.59 ms | 6 |

Generation is one local API run per source. Reopened read timing covers a selected page of structure and its existing provenance checks, including when the table is withheld. The prospectus extraction took 41.34 s in one run, including API polling. Numeric readback overhead remains unmeasured.

### Required next fixture and Phase 2.1C.2B

Supply an independently permissioned original audited balance sheet, profit-and-loss statement or cash-flow statement. Its page or immediately attributable heading should identify standalone or consolidated scope, explicit currency and scale, and at least two dated reporting columns. The PDF should preserve readable text with recoverable column boundaries, stable row labels and several comparable amounts. An explicit INR or rupee symbol on the page is preferable if the printed unit uses an ambiguous Rs. abbreviation. Include the relevant physical page and any adjacent heading page.

With that fixture, establish 6–12 positive visual gold cells before running the existing parser. Compare period, row, raw token, sign, precision, basis and unit, then explicitly review supported cells and verify persistence and tamper rejection after reopen. Measure numeric readback. For final validation run focused and full Python, clean-source, API drift, TypeScript, production build and desktop/mobile browser checks, together with disposable v5 migration and restore, protected-data and financial parity checks. Owner acceptance and the genuine numeric admission gate remain open.

## Phase 2.1C.2B Infosys acquisition checkpoint

The authorized target is Infosys Limited's Integrated Annual Report 2025–26 for the financial year ended March 31, 2026. The official source returned HTTP 403 to direct HTTPS retrieval and an isolated Chrome session after network approval. The official PDF was accessible to the web index, which reported 383 pages. The index supplied no local original bytes for the filing registry. Local acquisition timestamp, byte size, SHA-256 and physical page count remain unverified, and the proposed physical-to-printed page mapping remains a lead. [Official report](https://www.infosys.com/investors/reports-filings/annual-report/annual/documents/infosys-ar-26.pdf)

Exchange correspondence documents an initial submission dated May 29, 2026, and a revision dated May 30 that identifies the official report URL. Those dates document the submission and revision. The precise first-public timestamp and the identity of the exact bytes still require review. The disposable registry has no Infosys filing or populated chronology from this task. [May 29 submission](https://nsearchives.nseindia.com/corporate/Infosys_29052026201312_Infosys_Integrated_Annual_Report_2025-26.pdf#page=1) · [May 30 revision](https://nsearchives.nseindia.com/corporate/INFY_30052026201240_SE_Integrated_Annual_Report_2025-26.pdf#page=1)

The acquisition block occurred before local PDF rendering. There are zero new visually verified gold cells and no parser run, numeric review, tamper test or latency sample for Infosys. The earlier 86 focused passes and genuine abstention controls retain their prior scope. The implementation is unchanged. The saved v4 database and all 335 protected fingerprints matched.

Resume with the exact official PDF at the ignored path `data/checkpoints/phase21c2b/infosys-ar-26.pdf`. Hash the bytes and render the target pages, checking printed folios 238 and 240 and adjacent context. Use the cash-flow page only if needed. Record the visual gold set before running the existing parser, then use a fresh disposable v5 database for generation, visual admission, reopening and tamper checks. Genuine positive admission and final Phase 2.1C validation remain gated.

### Resumed with the owner-supplied original

The owner placed the 8,933,457-byte original in the ignored validation directory. Windows download metadata records the official Infosys host and report path for both the source and referrer. Local file creation and last write were December 11, 2026 at 18:22:43–44 UTC. SHA-256 is `602f04ec2abfacbf28ca8ff6e592db51942c620af4c12287d3a717edb6cd078f`. The cover identifies the Infosys Integrated Annual Report 2025–26. The PDF contains 383 physical pages. The April 23, 2026 auditor signature was inspected on printed folio 237. The local download clock, audit signature, May 29 submission and May 30 revision remain separate. This issuer-hosted byte stream was not equated with an NSE copy, and the disposable fixture is used in filing-inspection mode with no as-of eligibility asserted.

Local renders verified physical p. 207 as printed folio 238, **Standalone Balance Sheet**. Physical p. 209 is printed folio 240, **Standalone Statement of Profit and Loss**. The cover, physical pp. 205–206 and 208, and p. 212 provided identity or adjacent context. Both target tables visibly state their standalone basis and INR crore scale. The income statement excludes equity share and per-share data from that scale.

The private visual gold receipt was frozen before invoking the parser. It contains 12 eligible source observations across six rows and both March 31, 2026 and March 31, 2025 columns, including two accounting negatives. A printed dash was recorded separately as a nonnumeric control. The observed gold is for this fixture only.

| Measure | Existing implementation |
| --- | ---: |
| Visually verified eligible gold cells | 12 |
| Detected tables at the two target pages | 2 |
| Machine-supported numeric candidates | 0 |
| Visually reviewed and admitted associations | 0 |
| Incorrect admitted associations | 0 |
| Withheld gold cells | 12 |
| Admission coverage | 0 of 12 |
| Accuracy among admissions | Undefined |

The current pypdf plain extraction decodes the visible rupee glyph as a backtick on both pages. The title appears after the rows in the balance-sheet native text. Both tables have a shared date heading and separately printed years. Extracted rows combine note references and monetary values with variable spacing, and several amounts contain inserted spaces within numeric groups. The income statement also has a unit exception for share data. These facts leave exact currency and comparative column attribution unsupported by the current native-text grammar. A bounded diagnostic with pinned pypdf 7.2.0 linked the backtick to the embedded RupeeForadian font. Layout mode helped expose dates and recovered an exact row and number string for one additional gold cell, while retaining the backtick on both pages. Exact token presence gives no independent proof of its complete accounting association. No parser change was made. Positive support for this fixture would require separate justification for glyph decoding and versioned column evidence bound to the original.

Native extraction ran in a fresh disposable v5 database in 14.65 s, with all 383 pages processed, 380 native, two flagged for review, one suspected scan and no failures. The two target pages were native and the generation was activated after coverage review. The current structure pass took 266.92 ms. Both table review attempts returned `409 structure_withheld`, and reopening preserved the original hash, generation, manifest and source spans without admitting any cells. In a separate SQLite backup with paired originals, changing saved native text while leaving its recorded digest intact caused both inspection and review to return `409 extraction_page_mismatch`. The disposable financial and report records matched before and after.

Median reopened inspection latency was 20.40 ms on p. 207 and 20.66 ms on p. 209, over 10 requests per page. These measurements cover withheld table inspection with provenance checks. Genuine numeric readback and persistence of admitted cells could not be measured. A focused selection passed 18 tests, including supported synthetic contexts, challenging layouts, wrapped footnotes, stale scope and swap/shortening rejection on synthetic cells. There were 38 deselections and one existing Starlette deprecation warning.

All 335 prior protected fingerprints and the newly recorded original digest matched. The actual saved database remains v4 with integrity `ok` and zero foreign-key violations. The parser, dependencies and API contracts are unchanged. Positive numeric admission and final Phase 2.1C validation remain gated. A fixture with recoverable currency and explicit native column boundaries, or separately authorized original-bound glyph and column evidence, is needed before another positive admission run.

## Phase 2.1C final bounded layout experiment

The two-page experiment used the same 8,933,457-byte, 383-page issuer PDF and the 12-cell visual gold receipt frozen before parser evaluation. The original and receipt SHA-256 values matched the earlier checkpoint. The balance sheet and profit-and-loss statement occupy physical pp. 207 and 209 (printed folios 238 and 240). The gold contains six standalone financial rows across the years ending March 31, 2026 and 2025, including two accounting negatives, in visually verified INR crore. First public availability of these exact bytes remains unverified. The filing was inspected without asserting as-of eligibility.

| Method | Gold row, column, period and signed tokens matched from geometry | Complete machine-supported candidates | Admitted | Withheld |
| --- | ---: | ---: | ---: | ---: |
| Existing pypdf 7.2.0 structure parser | Geometry comparison unavailable | 0 | 0 | 12 |
| PDFium via pypdfium2 5.14.0 diagnostic | 12 of 12 | 0 | 0 | 12 |
| pdfplumber 0.11.9 diagnostic | 12 of 12 | 0 | 0 | 12 |

Both diagnostics recovered character positions that separate the two years, note column, amount columns and rows. Reconstruction used proximity between glyphs and the observed alignment of the separate year labels. The raw tokens and interpreted signs matched the independently recorded visual amounts. Coordinates were normalized to top-left PDF points for the two unrotated 612 × 792 pages. Geometry payload digests were stable across three reads per page in each worker. These measurements cover one document and establish no general parser accuracy.

Both adapters emitted one `U+0060` (grave accent) and zero `U+20B9` (rupee) characters on each tested page. The original embedded TrueType resource shows an explicit `<60> <0060>` Unicode mapping for the relevant code in the RupeeForadian font. Neither target page supplied separate explicit INR wording in native text. The original visibly prints a rupee sign, but the machine association has no verified currency witness for the numeric evidence contract. Resolving this requires a verified glyph mapping or a separately designed and reviewed, original-bound unit witness. Layout coordinates alone cannot supply it. No adapter was integrated. No backtick substitution, D1 update, inferred unit, schema change or persisted geometry was introduced. Admission coverage is 0 of 12. There are zero correct and zero incorrect admitted associations, and accuracy among admissions is undefined.

| Diagnostic | Median page time, pp. 207 / 209 | Private geometry bytes, pp. 207 / 209 | Peak worker working set |
| --- | ---: | ---: | ---: |
| pypdfium2 5.14.0 | 10.41 / 8.69 ms | 77,811 / 79,264 | 38.5 MiB |
| pdfplumber 0.11.9 | 0.83 / 0.75 ms | 93,664 / 98,401 | 46.9 MiB |

Each worker performed three reads of each selected page on the bundled Windows AMD64 Python 3.12.14 runtime. Document opening took 23.29 ms for PDFium and 28.65 ms for pdfplumber. The PDFium page maxima were 92.02 and 9.95 ms. pdfplumber cached page character data after the first read, whose times were 381.73 and 163.59 ms. The medians measure adapter work, excluding application persistence and review. Memory is the measured peak of each whole worker. Each subprocess checked the original digest and size and had a 40 s wall deadline, 20 s CPU limit, 512 MiB memory limit and 10,000-character per-page cap. No full-report layout pass ran.

PDFium uses a native wheel and its Python wrapper offers Apache-2.0 or BSD-3-Clause licensing. Bundled PDFium and third-party notices would need to accompany distribution. The pinned release publishes Windows AMD64 and ARM64 and Linux x86-64 and AArch64 wheels. pdfplumber is MIT-licensed and publishes a Python wheel, with a larger dependency set that includes platform-specific packages. Only the bundled Windows AMD64 runtime was exercised for the two diagnostics. Windows Python 3.13, Linux and ARM64 runtime compatibility of an adopted dependency remains unverified. The existing Python 3.13 application environment and pypdf pin were used for the API tests and remain unchanged. [pypdfium2 release](https://pypi.org/project/pypdfium2/5.14.0/) · [PDFium platforms and distribution notes](https://pypdfium2.readthedocs.io/en/stable/platforms.html) · [pdfplumber release](https://pypi.org/project/pdfplumber/0.11.9/)

A fresh disposable v5 clone with paired originals verified the current API again. Both review attempts returned `409 structure_withheld`. Reopening preserved the same original hash, issuer, series, version, generation, configuration, manifest and native source spans, with no admitted values. The median reopened inspection times were 95.20 and 76.40 ms over 10 requests per page. Those sample times measure the withheld-table read path. Positive numeric readback latency and genuine approved-value persistence are unavailable. A second clone with altered native text and its original recorded digest returned `409 extraction_page_mismatch` for inspection and review. Disposable financial and report records matched. The supplementary JD RHP check produced no classification or table on p. 152, only the balance-sheet section on p. 154, and withheld the tables on pp. 154–156.

The focused registry, extraction and structure suite passed 86 tests with one existing Starlette TestClient deprecation warning. It includes synthetic numeric admission and rejection of amount or period tampering, stale generations and revoked evidence. Geometry is diagnostic only and has no production admission path to exercise. `pip check` reported no broken requirements. Earlier full, clean-source and browser results remain historical. All 366 protected fingerprints matched. The actual saved database remained v4 with integrity `ok`, zero foreign-key violations, two companies, 92 statements and 46 revisions. The pending v5 design is unchanged.

### Competition scope decision and final validation

The owner approved section-aware narrative evidence, exact physical-page provenance, table identification and inspection, explicit ambiguity and conservative withholding as the competition scope. Genuine structured numeric admission remains unverified and is explicitly deferred under G-DOC. G-CLAIMS covers the withholding and provenance boundaries exercised here. Advanced genuine financial table reconstruction moves to the post-competition academic backlog. The preserved synthetic association and review path remains regression coverage. D1 calculations and reports retain their existing rules.

Future retrieval must use the scoped service with the exact eligible filing, current active extraction and verified source binding. When a cutoff applies, resolve the operative filing first. For the competition scope, include genuine tables only as inspection material, with their withholding status and provenance attached. Exclude `raw_previews`, withheld table text and any number recovered from them from structured numeric projections, deterministic calculations and claim verification. A review of a section or table location cannot authorize a number. The future numeric admission gate requires an exact supported cell with a populated `amount`, explicit review, verified source and current binding. Those conditions do not grant competition eligibility to genuine PDF table values. Re-evaluate scope, custody and activation when reopening previously indexed material. Retrieval and hosted interpretation require separate authorization.

The final Infosys check reused the two authorized source pages and the existing active generation in a new v5 clone. All 12 visual gold cells remained withheld. Both API previews contained raw token spans and no structured amounts. Both review calls returned `409 structure_withheld`. Reopen preserved provenance and coverage. A separate clone with altered native text returned `409 extraction_page_mismatch` for both inspection and review. The historic gold observations and the genuine positive admission count of zero retain their earlier scope. The new check involved no fixture search, extraction or adapter work.

In a separate rehearsal, the fresh saved-data snapshot migrated from v4 to v5, then its pre-v5 backup restored to an independent v4 file. All 17 existing table fingerprints matched. The saved v4 baseline, upgraded copy and restored v4 copy reproduced all four deterministic reporting-series results. Integrity was `ok` and foreign-key violations were zero. The populated synthetic migration test also covered committed WAL rows, paired original bytes, extraction and report records, idempotency and injected rollback. All 366 protected fingerprints matched, including the saved v4 database and sidecars. The live file still has two companies, 92 statements and 46 revisions.

The earlier matched financial benchmark still describes the unchanged financial code path. This checkpoint repeated financial parity and browser workflows and did not repeat the performance programme. The final Infosys inspection sample measured 150.89 ms on p. 207 and 145.69 ms on p. 209 (median of 10 reopened reads per page) while other validation processes ran. These are withheld-table inspection timings. They provide no controlled performance comparison or positive numeric readback measurement.

| Final local check | Result |
| --- | --- |
| Focused structure and migration checks | 7 passed, 49 deselected, one existing warning |
| Full Python suite | 352 passed, zero failures or skips, one existing warning |
| Final isolated clean-source suite | 343 passed, nine expected private-fixture skips, zero failures or unexpected skips, one existing warning |
| Dependency check | `pip check` found no broken requirements |
| API generation and drift | OpenAPI and generated TypeScript match |
| Frontend and browser | TypeScript and production build passed. Chrome 158 passed desktop and 390 px workflows with mock inference. |

The warning was the existing Starlette TestClient `httpx` deprecation. The first isolated copy captured OpenAPI before contract generation finished and failed the schema snapshot check. A fresh copy hash-checked against the final contracts was rerun in full and passed. The browser covered upload, extraction, physical-page inspection, ambiguity, local review across refresh, withdrawal of access and financial workflows. The Python lifecycle test also reopened the database in a new application instance. The intended change list contains source, contracts, tests and documentation. The credential-pattern scan found no matches. Databases, PDFs, workbooks, private receipts and environment files are excluded from the pending checkpoint.

### Proposed checkpoint

The source baseline is `2488b2b914bf8cceb335dfb804561c519752e8b0`. The owner authorized the saved migration and a private-main checkpoint with `Add reviewed document structure and source-located documentary evidence`. The 23 files are listed below. Owner handover files and ignored validation receipts are outside the checkpoint.

| Area | Intended files |
| --- | --- |
| Backend | `backend/document_extraction.py`, `backend/document_routes.py`, `backend/document_store.py`, `backend/document_structure.py`, `backend/store.py`, `backend/store_schema.py`, `backend/structure_contracts.py`, `backend/structure_parser.py` |
| UI and contracts | `app/api.generated.ts`, `app/document-extraction.tsx`, `app/document-structure.tsx`, `app/documents.tsx`, `docs/openapi.json` |
| Checks and migration | `scripts/browser_workflows.mjs`, `scripts/migrate_document_structures.py`, `tests/test_document_structure.py` |
| Documentation | `README.md`, `TECHNICAL_HANDOVER.md`, `docs/architecture.md`, `docs/phase-1.3A-database.md`, `docs/phase-1.3D-api-contracts.md`, `docs/phase-2.0-llm.md`, `docs/phase-2.1C-document-structure.md` |

## Automated Chrome acceptance and performance

The owner delegated workflow acceptance to automation. Chrome 158.0.8127.108 ran through Playwright 1.65.2 against a production Next.js 16.4.6 build and FastAPI on Windows x64 (Python 3.13.9, Node 24.14.1, Core i5‑12450H). The main browser stack used a new v5 migration of a verified, disposable copy of the saved v4 database. `PYTHON_DOTENV_DISABLED=1` and `LLM_ENABLED=false` applied there. The existing workbook and AI browser scenarios used a separate disposable database with only the mock provider enabled and Groq credentials cleared. Dedicated loopback ports were selected for each stack.

| Workflow | Automated result |
| --- | --- |
| Financial review and imports | PASS. The existing Chrome scenarios exercised workbook staging and confirmation, series and fiscal range controls, Beneish, eligible and unavailable Altman states, Benford and KS, receivables, mapping and cell provenance, revisions, exports and mock saved reports. On the migrated saved-data copy, the displayed latest Beneish scores reconciled for all four reporting series and the complete financial analysis fingerprints were unchanged after document writes. |
| Genuine Infosys filing | PASS within the competition scope. The original SHA-256 matched. Browser registration left public dates unverified. Extraction recorded all 383 pages with 380 native, two for review, one suspected scan and zero failures. After explicit coverage review and activation, the structure view generated 90 locations. Physical pp. 207 and 209 reconciled to the native text and printed folios 238 and 240. The two table previews provided raw spans, neither offered an approval action and both direct review calls returned `409 structure_withheld`. All 12 frozen visual gold cells remain withheld. Genuine positive admission is deferred. |
| Synthetic positive evidence | PASS. Chrome inspected the synthetic standalone trade-receivables cell for March 31, 2023 and verified its INR-lakh unit, source parentheses and signed decimal. The reviewer explicitly confirmed it. Its exact amount and review persisted across refresh, a full Chrome close and reopen and backend and frontend restarts. |
| Lifecycle and custody | PASS. On the separate synthetic filing, a metadata correction made the old binding stale, a replacement extraction required its own structure, and withdrawal, reinstatement and revocation behaved as expected. The genuine original and active manifest remained available after restart. Focused API tests rejected shortened amount spans and period substitution and blocked publication after revocation. |
| Security and responsive layout | PASS. Browser coverage included escaped untrusted PDF text, document provenance, no horizontal page overflow at 390 px and expected desktop behavior. The local API rejected an invalid host, a foreign write origin and another case's access. Mock and disabled status were verified before use. |

The preview label still referred to a decimal reading after that field had been removed. The wording now explicitly identifies the preview as raw source text with no verified amount or association. This was the only application change in the acceptance pass. Production browser workflows ran on the corrected build. Three directly affected tamper and revocation tests passed with one existing Starlette warning, and API drift passed. The earlier 352 full and 343 clean-source passes (nine expected skips) remain the backend regression receipts. An initial supplementary attempt used an incorrect history locator and was rerun successfully. The main Chrome run had zero console errors and zero unexpected HTTP responses. The mock suite intentionally exercised eight error responses (one HTTP 400, one 422 and six 502). Chrome logged four cancelled requests in the main run and 12 in the mock suite. No other request failure was observed in those runs.

### Browser performance scorecard

User-facing timings use the runner's monotonic clock around Playwright actions, ending at a visible result or verified download. API browser timings measure request-to-response completion, including loopback transport. The initial load used a fresh browser context against an already-started server. Warm measurements used the same context. The p95 is the nearest observed rank and is reported for at least 20 observations. This is a local laboratory sample.

| Browser operation | n | Median ms | p95 ms | Min–max ms |
| --- | ---: | ---: | ---: | ---: |
| First dashboard usable | 1 | 357 | — | 357–357 |
| Warm dashboard usable | 20 | 111 | 160 | 66–187 |
| Open saved company | 20 | 239 | 447 | 192–461 |
| Switch reporting series | 20 | 218 | 447 | 156–524 |
| Open financial history | 20 | 160 | 183 | 72–298 |
| Open Altman tab | 20 | 52 | 91 | 38–131 |
| Reopen a saved mock report | 20 | 150 | 262 | 130–268 |
| Three-workbook preview / confirmed import | 1 each | 794 / 244 | — | Single run |
| Infosys upload / registration | 1 each | 1,518 / 231 | — | Single run |
| Infosys extraction, until completed in browser | 1 | 60,278 | — | Single run |
| Infosys structure, until source locations are usable | 1 | 626 | — | Single run |
| Physical-page filter | 21 | 100 | 124 | 88–188 |
| Open withheld table preview | 20 | 107 | 133 | 90–162 |
| Open exact provenance | 20 | 43 | 58 | 26–61 |
| Inspect exact source page | 2 | 83 | — | 66–99 |
| Download exact Infosys original | 3 | 340 | — | 335–361 |
| Review synthetic cell | 1 | 66 | — | Single run |
| Read back reviewed synthetic cell after restart | 20 | 80 | 105 | 56–107 |
| Restore reviewed synthetic location after page refresh / Chrome reopen / server restarts | 1 each | 1,637 / 3,051 / 1,978 | — | Single run each |

The initial navigation load event was 270 ms and the last warm reload load event was 92 ms. The matched second-tab experiment completed 12 company and series pairs both idle and during the genuine extraction. Median browser company opening was 523 ms idle and 406 ms during extraction, and median series switching was 403 ms and 404 ms. These small sequential samples establish observed responsiveness without proving a speedup. Browser-timed API responses for the case list were 7.67 ms median and 35.71 ms p95 (70 responses). Saved case reads were 27.64 ms median idle (51 responses) and 37.09 ms during the extraction phase (24). A saved mock report reopened during a separate 100-page synthetic extraction in 129 ms (one overlapping read). The 20 idle saved-report responses had a median request time of 75.89 ms and p95 of 195.36 ms. The three-workbook preview and confirm network intervals were 566 and 113 ms. No overlapping request failed with a SQLite lock, and reopening reports made zero generation calls. The one Infosys run took 59.44 s from the backend job's start to finish, compared with 60.28 s until the browser showed completion. The browser request intervals for stage, registration and structure were 1,445, 74 and 486 ms. This run used the bounded browser overlap workload. It is not a controlled comparison with earlier isolated extraction observations.

Windows process sampling used 250 ms intervals and followed only the launched process trees. The API peak working set was 183.72 MiB in the idle sample and 183.80 MiB in the extraction sample. The frontend process peaked at 104.03 MiB. The PDF worker peaked at 65.19 MiB and accumulated 57.06 CPU seconds between its first and last samples. The API process accumulated 0.58 CPU seconds idle and 2.61 CPU seconds in the longer extraction sample. SQLite allocated 5,877,760 bytes after the workflow, compared with a 3,739,648-byte seed. The retained original occupies 8,933,457 bytes and the 90 persisted structure locations have 46,176 bytes of serialized payload. Field Web Vitals and production scalability were outside this measurement.

### Integrity and acceptance disposition

All 366 protected files matched before and after. The actual saved database remained schema v4 with two companies, 92 statements, 46 revisions, integrity `ok` and zero foreign-key violations. Six financial and report tables matched between the disposable input and completed browser database. The active genuine generation's manifest and all 383 native-page hashes recomputed exactly. Screenshots, network status and timing samples, and resource receipts remain in the ignored `data/checkpoints/phase21c-browser-acceptance/` checkpoint. The original and synthetic evidence receipts remain separate.

Automated workflow acceptance is complete for the approved competition scope. No critical, high or medium application defect was observed. The low-severity preview copy defect was corrected. The local timing helper needed explicit listener cleanup after recording successful report and workbook actions. The two dedicated loopback ports were verified closed. The owner subsequently accepted the results and authorized the saved migration and Git checkpoint. Genuine numeric admission and hosted acceptance remain outside this result.

## Authorized saved v5 checkpoint

The authorized migration upgraded `data/finforensics.sqlite3` from v4 to v5. Exclusive access checks passed for the database, WAL and SHM before backup. The new WAL-aware preflight backup, `data/checkpoints/phase21c-v5-authorized-20261212/finforensics-pre-v5.sqlite3`, independently restored to `finforensics-independently-restored-v4.sqlite3` in the same ignored directory. The restore and disposable v5 rehearsal matched all 17 existing data tables and four reporting-series fingerprints. There were no original files or extraction manifests in the saved database to copy. Fixture PDFs, saved citations and populated manifests had separate disposable acceptance coverage. No acceptance fixtures were imported into the saved file.

The migration created a second verified backup at `data/finforensics.sqlite3.pre-v5-20261212T053309647827Z.sqlite3`. The upgraded database retains two companies, 92 financial statements, 46 revisions and one workspace. Report, citation, filing, original, extraction and structure records remain empty. All prior table and reporting-series fingerprints matched. SQLite integrity was `ok`, with zero foreign-key violations, and a repeat migration verified v5 without reapplying DDL. With inference disabled, FastAPI health, two dashboards, four series, report history and the registry passed. Chrome opened the saved dashboard and Documents panel on a production build with zero API writes. The smoke runner's shutdown poll timed out after its assertions passed. A subsequent listening-port and process check verified that both test servers had stopped.

Keep both backups. To recover, use the runbook to restore the independently verified v4 backup into a new filename and point `FINFORENSICS_DB` at that restored file. If the database has registered originals, restore its matching `.documents` tree alongside it. The actual checkpoint had no registered originals. Representative hosted financial LLM acceptance is still outstanding. The exact-commit remote and CI receipt is recorded locally after the push.
