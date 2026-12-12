# Phase 2.2A scoped lexical document retrieval

`DocumentChunks` prepares D3 narrative passages from a registered original, the exact reviewed active extraction and its current structure binding. Phase 2.2A.2 adds `DocumentLexical`, typed search and citation routes and a search panel in Documents. Lexical retrieval provides reproducible, inspectable term matching before the project evaluates semantic retrieval. The financial models and report cache retain their existing contracts.

## Splitter and provenance

`section-narrative-1` uses existing attributable section and subsection locations. The default ceiling is 1,200 Unicode code points, configurable from 256 to 2,000, with zero overlap. The roadmap and ADR-06 require section awareness and eligible-corpus isolation. They supply no approved numeric splitter defaults. Code-point offsets match the native extraction contract and avoid a tokenizer dependency. Splits prefer paragraph ends, sentence ends and whitespace. Oversized individual runs split at the ceiling. Short fragments of under 24 characters or four whitespace-delimited words are omitted.

Every chunk records exact half-open offsets, ordered physical pages, source-page digests, extraction quality flags and the heading chain. Native text is unchanged. A combined passage can have at most two adjacent source spans and a separately declared `\n\n` separator. It requires an explicit continuation, the same attributable section, a continuing range from the structure pass and room within the length ceiling. Changes in basis or reporting-period wording block a cross-page merge. A continuation the structure pass does not certify is withheld. Reviewed fiscal dates, reporting basis and currency are retained as **filing scope**. Individual chunks receive no inferred statement scope, unit or numeric association.

The preparation stage recomputes the structure from the exact reviewed extraction and compares every location to its persisted record. A deterministic ID binds the exact structure, layout digest, splitter configuration, ordinal, source locator and content digest. Original-file checks, the native manifest and exact digests protect provenance. Native-only, unclassified, ambiguous and rejected coverage are preserved in the set summary. The bounded read path verifies the active binding, reconstructs source text and checks its digest before exposing the chunk.

Detected table and cell pages, statement sections and additional grid-like pages are excluded from the narrative corpus. The current structure model has table anchor points and preview tokens but no defensible table end boundaries. This phase therefore records whole-page withholding where isolation is unsafe, including any adjoining prose on that page. Safe text on other eligible pages and between attributable non-table headings is retained. Contents, repeated margins, non-native pages and uncertified scope/section boundaries are also excluded. These coverage gaps rule out claims of absence. Raw table previews remain in the existing document inspection path and never appear as eligible numeric evidence here. The chunk service accepts source identifiers only, so D1 calculations, D2 knowledge and D4 outcomes cannot be passed in as content. The existing registry's source admission policy still applies to document registration.

## Storage and lifecycle

SQLite v6 adds `document_chunk_sets` and `document_chunks`. Their foreign keys bind the set both to the exact workspace, issuer, series, version, PDF and generation and to the underlying structure. The set stores the structure and splitter identities and a coverage summary. Each chunk stores verified text plus a bounded locator and digests. There is one retained set per filing version, up to 6,000 chunks, 8 MiB of chunk text and 16 MiB of text plus locators. Read pages admit at most 40 chunks. A process-local slot bounds concurrent generation, and a 30-second cooperative deadline is checked between pages and at publication. Existing SQLite lock and original-file I/O limits also apply.

Expensive splitting and page checks run in a read snapshot. The writer revalidates scope, operative eligibility, active generation and binding, then replaces the set atomically. Repeated identical preparation is idempotent. A scope correction, replacement extraction or revised structure prevents reads of the old binding. Republishing replaces stale rows for that filing version. Revocation cascades through extraction and structure and blocks late writes. Withdrawal and reinstatement affect operative reads through the existing reviewed chronology. An explicit cutoff resolves the operative filing before any chunk readiness lookup. An unready operative version never falls back to a superseded ready version. A no-cutoff read is marked as filing inspection.

Fresh databases and the verified saved file use v6. Earlier files keep their existing functionality, with an explicit v6 migration guard for chunks. Rehearse migration on a new disposable copy with its matching `.documents` originals.

```cmd
.venv\Scripts\python.exe -m scripts.migrate_document_chunks --database "data\checkpoints\phase22a1\disposable.sqlite3"
.venv\Scripts\python.exe -m scripts.prepare_document_chunks --database "data\checkpoints\phase22a1\disposable.sqlite3" --case "<case ID>" --series "<series ID>" --version 1 --generation "<active extraction ID>"
```

The migration makes a verified pre-v6 SQLite backup. Pair that backup with the matching original-file tree. Restore to a new path before use. A v5 rehearsal, rollback injection and idempotency are included in the focused tests.

## Genuine Infosys validation

An independently checked copy of the stopped visible demo supplied the reviewed 383-page Infosys FY2025–26 generation. The approved PDF digest, paired originals and native manifest matched. The v5-to-v6 migration preserved 19 existing data tables on the copy. The genuine filing produced **20 eligible narrative-only inspection chunks across six classes**. All 20 ordered spans reconciled to native text, physical pages, digests and quality flags. A bounded review sampled governance, audit report, audit opinion, basis for opinion, key audit matters and notes. Physical pp. 207 and 209 contributed no chunks. The cutoff check rejected the source because first public availability remains unverified.

| Measurement | Observed |
| --- | ---: |
| Physical pages considered | 383 |
| Table/grid pages withheld | 164 |
| Other complete pages excluded | 2 contents, 2 review, 1 suspected scan |
| Unclassified source spans excluded | 217 |
| Repeated margin spans excluded | 240 |
| Min, median and max chunk length | 92, 940 and 1,192 code points |
| Chunk text / text plus locator payload | 16,540 / 25,221 bytes |
| SQLite growth after the schema was in place | 86,016 bytes |
| Preparation / idempotent reopen | 0.50 s / 0.020 s, one local observation each |

Counts are conservative coverage on this development source. The table/grid heuristic can withhold mixed pages. Long sections without certified continuations, several financial page types and unclassified material remain outside the passage set. Private samples and receipts stay under `data/checkpoints/phase22a1/`. The actual saved database, original PDF, demo database and receipts matched their original fingerprints.

## Focused regression

All 86 existing registry, extraction and structure tests passed in the combined run. Two new synthetic cases initially assumed the frozen structure pass would extend a range beyond a new heading or accept a repeated margin as a heading. The final fixtures exercise both abstentions and a confirmed continuation. The final chunk-specific run passed all eight tests with one existing Starlette TestClient deprecation warning. They cover exact Unicode spans, determinism, section and scope boundaries, capacity and deadline, duplicate preparation, cutoff and revocation, tampering, cross-issuer access, D4 isolation and explicit migration rollback and data parity. No comprehensive, frontend or browser suite was repeated for this internal backend phase.

## Lexical index and requests

```mermaid
flowchart LR
    A[Case and exact legal issuer] --> B[Resolve selected or operative filing]
    B --> C[Verify original, reviewed generation, structure and chunk spans]
    C --> D[Apply section filter to eligible passages]
    D --> E[Build private memory FTS5 index and rank]
    E --> F[Revalidate exact corpus]
    F --> G[Passage, coverage and citation]
```

`fts5-unicode61-bm25-1` uses the application's SQLite 3.54.1 runtime. Each request creates a fresh private in-memory FTS5 corpus for **one authorized filing series and one version**. Inspection uses an explicitly selected version. As-of search resolves the operative version from reviewed public chronology before checking whether its chunks exist. Unknown or ambiguous chronology stops verified retrieval. Inspection is labelled separately. Following an approved withdrawal or supersession, the service does not substitute an older ready filing. The application enforces its existing single `local` workspace scope from the case's reviewed issuer link. Tests use a deliberately injected foreign-workspace decoy to probe isolation. This is not a multi-tenant deployment certification.

The index covers only verified native passage text. It uses `unicode61` with `remove_diacritics 2` and letter, number, private-use, nonspacing-mark and spacing-mark token categories. User terms are NFC-normalized, split into literal words, quoted and joined with AND in a parameterized `MATCH`. Punctuation and apostrophes separate terms, so `CFO` is one token and `C.F.O.` is three. Quotes and FTS operators have no query-language meaning. Unsupported empty, malformed and oversized input is rejected. Ranking uses SQLite's default BM25 weights with smaller scores first, then ascending source ordinal for an exact tie. Relevance scores describe only term matching.

The section filter runs before indexing. Thus the document frequency, average length and hit set come from the identical eligible corpus. Source-verified rows are indexed from one read snapshot, and the corpus identity incorporates source, structure, splitter, section, cutoff and membership. A second current snapshot verifies that identity before any hit or citation returns. Corpus limits are 6,000 chunks and 8 MiB of indexed text, with no silent truncation. Queries allow 240 code points, 12 terms, 64 code points per term and a top-k of 1–20. Two local search slots and a 15-second cooperative deadline bound concurrent verification and rank work. The SQLite progress handler also enforces the rank deadline. Chunk preparation retains its existing budget and transaction boundary. Missing FTS5 support fails explicitly. Indexed state has no on-disk footprint or rebuild requirement across restarts.

The typed routes under `/api/cases/{case_id}/documents/{series_id}/lexical/` provide `POST status`, `prepare`, `search` and `citation`. A status response distinguishes preparation, readiness, empty scope, unavailable source, chronology and migration. Search rejects invalid or stale scope and distinguishes no match from an empty eligible corpus. The body includes no caller-supplied document text, workspace selection or D4 outcomes. Search excerpts are full bounded chunk spans, and the interface renders them as escaped text. The source actions revalidate the citation and reuse the existing page and original-file routes. The browser compares exact Unicode-offset text and, when a result is displayed, periodically rechecks the corpus. The existing local no-store, Host and write-origin protections apply. Material already delivered to a user or downloaded remains subject to normal local custody.

## Frozen development evaluation and performance

Eleven genuine Infosys queries were frozen before search. The seven positive queries name independently reviewed passages in governance, audit report, audit opinion, basis for opinion, key audit matters and notes. **Seven of seven queries hit a predefined anchor at rank 1**, and all nine predefined anchors appeared in the top ten. This is anchor recall and MRR on the small development fixture. The annotation did not enumerate every relevant answer, so additional hits were not scored as false positives. All 12 returned passages, 12 source spans and 17 heading locators reconciled to physical source pages and the exact registered original. The unavailable risk and related-party sections returned empty eligible corpora. A missing term and a value from a withheld table both returned no matches. Synthetic fixtures separately cover risk factors, related-party narratives and accounting policy. The exact-source Infosys as-of request stayed unavailable.

The 383-page corpus remains at 20 narrative chunks. The summary records 217 unclassified spans (741,647 code points), 164 table/grid pages (519,551 code points), 240 repeated margins, three unresolved boundary spans, two contents pages, two review-flagged pages and one suspected scan. The approved custody and withholding rules limit coverage to clearly attributable passages. Neither the frozen query sample nor a no-result search establishes whether the original contains a disclosure. The bounded results support a competition demonstration of selected narrative sections. Broad disclosure search remains unverified.

| Workload | n | Median ms | p95 ms | Min–max ms |
| --- | ---: | ---: | ---: | ---: |
| Infosys index rebuild, 20 chunks and 16,540 text bytes | 20 | 0.37 | 0.53 | 0.34–0.57 |
| Query in that built index | 20 | 0.035 | 0.059 | 0.030–0.068 |
| Synthetic index rebuild, 1,200 chunks and 799,716 bytes | 20 | 4.30 | 4.92 | 4.02–5.14 |
| Query in the built synthetic index | 20 | 0.13 | 0.21 | 0.11–0.26 |
| End-to-end local Infosys API search, with rebuild | 20 | 51.73 | 55.14 | 49.70–66.00 |
| Citation API plus native page read | 20 | 64.47 | 68.61 | 62.09–68.63 |
| Saved-case API idle | 20 | 21.62 | 26.28 | 20.75–99.44 |
| Saved-case API overlapping search | 20 | 23.19 | 33.92 | 21.68–36.55 |

The Windows test client ran with inference disabled. The in-memory microbenchmarks exclude source validation and HTTP. The API path verifies source custody twice and rebuilds each request. Chunk preparation took 496 ms in one run and grew SQLite by 86,016 bytes. Search added zero persistent index bytes. No unexpected HTTP or lock errors occurred in the paired sample. Peak memory and production scalability were not measured.

## Final local regression and browser acceptance

| Check | Result |
| --- | --- |
| Focused chunk and lexical regression | 23 passed, 0 failed, 0 skipped |
| Full local Python suite | 375 passed, 0 failed, 0 skipped |
| Isolated clean-source Python suite | 366 passed, 0 failed, 9 expected private-fixture skips |
| Dependency compatibility, generated API drift, TypeScript and production build | Passed |
| Production Chrome workflow, desktop and 390 px | Passed |
| Headed Chrome Infosys search and provenance, desktop and 390 px | Passed |

Each Python run reported one existing Starlette TestClient deprecation warning. The isolated copy contained the final OpenAPI schema and generated TypeScript bytes. Adversarial fixtures compare BM25 scores, ordering and ties after introducing foreign-issuer, foreign-workspace, future, withdrawn and revoked inputs. They also cover unready operative versions, input parsing, original and source-page tampering, D4 exclusion, withheld evidence, deterministic rebuilds and invalidation before a response is issued.

Production Chrome 158 exercised passage preparation, ranked search, exact native-page verification, original download, no matches, unavailable chronology, backend restart and revocation. Early runs exposed a readiness indicator that stayed stale after the structure job completed and a provenance view that closed after original download. The final workflow passed with both defects corrected. A short headed run verified the genuine Infosys key-audit-matters hit and exact physical page 195, confirmed the unavailable historical cutoff and captured screenshots at both widths. Browser evidence and detailed benchmark receipts are private under `data/checkpoints/phase22a2/`.

## Migration and owner acceptance

The final v6 rehearsal used a new copy of the stopped demo, preserving 19 prior tables, saved report and citation data, originals and extraction and structure records. A read snapshot pinned the WAL while a committed disposable marker was written. The migration backup and independent v5 restore both preserved that marker and the original digests. SQLite integrity and foreign keys passed. The focused tests injected an invalid DDL statement and verified rollback and idempotency. All four reporting-series analysis fingerprints matched the authorized v5 record, the migrated copy, after search and after independent restore.

Use an unused disposable target. Stop writers before a coordinated copy. For a later authorized saved migration, follow the same verified backup and independent restore sequence before selecting the saved path.

```cmd
.venv\Scripts\python.exe -m backend.database backup "data\checkpoints\source-v5.sqlite3" "data\checkpoints\search-pre-v6.sqlite3"
.venv\Scripts\python.exe -m backend.database backup "data\checkpoints\search-pre-v6.sqlite3" "data\checkpoints\search-acceptance.sqlite3"
if exist "data\checkpoints\source-v5.sqlite3.documents\originals" robocopy "data\checkpoints\source-v5.sqlite3.documents\originals" "data\checkpoints\search-pre-v6.sqlite3.documents\originals" /E /R:0 /W:0
if exist "data\checkpoints\search-pre-v6.sqlite3.documents\originals" robocopy "data\checkpoints\search-pre-v6.sqlite3.documents\originals" "data\checkpoints\search-acceptance.sqlite3.documents\originals" /E /R:0 /W:0
.venv\Scripts\python.exe -m scripts.migrate_document_chunks --database "data\checkpoints\search-acceptance.sqlite3"
```

Verify Robocopy exit codes below 8 and compare original digests. Independently restore the pre-v6 backup to a new filename with `backend.database backup`, copy its matching originals and point `FINFORENSICS_DB` at the restore for rollback. Preserve the migrated file and backup. The v5 restore preserves existing functionality. An acceptance server should use `PYTHON_DOTENV_DISABLED=1`, `LLM_ENABLED=false` and the disposable v6 database.

In Documents, select a registered filing, activate reviewed extraction, generate structure and choose **Prepare search passages**. Search terms in filing-inspection mode, select a section, then inspect the passage's exact native source or download the registered original. Use the as-of mode to verify a synthetic reviewed cutoff and the genuine Infosys abstention. Refresh and reopen, then change scope or revoke a disposable filing to verify invalidation. For competition use, demonstrate selected narrative with the recorded coverage.

## Authorized saved v6 checkpoint

The owner accepted automated Chrome and local validation for single-series lexical retrieval and authorized the saved upgrade. Exclusive file-handle probes verified the database and its two sidecars were unused before migration. The WAL-aware preflight backup independently restored to v5 and matched the source database across all 19 existing tables and four reporting series. The migration's own backup also matched. Recovery instructions above use a new filename and preserve both backups. Private verification records, the verified backup and its restore are under `data/checkpoints/phase22a-v6-authorized-20261212/`.

The saved database is on v6 with 2 companies, 92 statements, 46 revisions, one workspace and two empty chunk tables. Integrity was `ok`, foreign-key violations were zero and an idempotent rerun applied no DDL. All prior table and reporting-series fingerprints matched. There were no saved reports, registered originals, extraction manifests or structure records to transfer on the saved workspace. The populated disposable rehearsal covers those records and paired originals. FastAPI startup with inference disabled verified health, two dashboards, all four histories, four report-history views, both document registries, FTS5 support and the lexical API contract. The existing production Chrome build opened the saved dashboard and empty Documents workspace with zero API writes or browser errors.

The approved single-series G-LEX scope is complete. Broad disclosure coverage and genuine numeric admission remain unverified, and representative hosted LLM acceptance remains outstanding. Phase 2.2B requires separate authorization and the frozen G-DENSE and G-ISOLATION gates. Select an approved, pinned model and runtime that can run on the local CPU, lock the text preprocessing and embedding configuration, and rank only over the exact reviewed eligible corpus. Preserve source and citation identity and invalidate stale bindings. Use independent semantic retrieval fixtures and compare against the accepted lexical baseline before enabling dense ranking.
