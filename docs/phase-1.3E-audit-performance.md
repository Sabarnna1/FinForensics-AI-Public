# Phase 1.3E audit history and performance

## Statement audit

The **Revision history** tab is available on saved cases. It opens at the active reporting series and fiscal year and can show other series or years. Each version shows the revision ID and stored archive timestamp, current and archived figures, source-cell evidence, closing months, stated source and available market-equity metadata. Changed fields appear first. The full recorded field set can be expanded. A page can be downloaded as UTF-8 CSV.

| Endpoint | Result |
| --- | --- |
| `GET /api/cases/{key}/revisions` | A page of archived snapshots, current counterparts, field-by-field changes, reconciliation warnings and `next_before_id`. |
| `GET /api/cases/{key}/revisions/export` | CSV for the same page. A response with more history includes `X-Next-Before-Id`. |

Both accept optional `series` such as `Standalone:INR`, a fiscal ending `year`, `limit` from 1 to 50 with default 20, and `before_id`. Send the last page's cursor with the same filters to move to older entries. IDs descend regardless of timestamp ties. The dashboard requests ten versions at a time. An existing case with no archived snapshots for the filter returns an empty page. A missing case returns 404. For example:

```text
GET /api/cases/Listed%3AAUDIT/revisions?series=Standalone%3AINR&year=2026&limit=10
```

### Data path and financial interpretation

`backend/store.py::revision_page()` uses one read transaction. A bounded ID query applies scope and cursor filters, using `period_revisions_scope` for an exact case, basis, currency and year. The next query reads only the page rows, strips archived statement observations inside SQLite, and joins current payloads by the statement primary key. It does not query `digit_samples` or select current statement observations. Across all series, SQLite may need to sort more matching IDs. The application leaves the original archive payloads and timestamps untouched.

`backend/audit.py` compares every recorded canonical field that has an amount, source or reason code. A reported zero remains numeric. Null or absent amounts display as missing. Added, removed and modified amounts are distinct from changed evidence for an unchanged amount. Reconciliation uses the existing financial engine. Absolute change is current minus archived. Percentage change is 100 times the absolute change divided by a positive archived amount. A zero or negative baseline suppresses the percentage. Missing values, a changed fiscal closing month, a missing current statement or non-finite arithmetic can also suppress changes. These rules apply only to this audit comparison.

The comparison is against the currently saved statement. A later write can change the comparison shown on a later page or export. FinForensics archives certain confirmed replacements and corrections. The legacy `restated` field can reflect an application-level replacement, so it does not independently confirm an issuer restatement. The database stores an archive timestamp rather than an issuer filing or announcement time. Historical actor, reason and issuer announcement metadata are unavailable. An archive is an audit trail for review. It does not affect the risk score. CSV exports one bounded page, including provenance, reasons, statement metadata and warnings. Deleting or restoring revisions is outside this release.

### Storage and deployment

The existing schema version 1, indexes, WAL, foreign keys and revision write transaction remain in use. Phase 1.3E requires no migration or additional backup. The read path omits workbook-derived digit observations and independent Benford samples. Audit data stays in the existing local-only API.

## Performance methodology

```cmd
.venv\Scripts\python.exe -m scripts.benchmark_phase13 --repetitions 3
```

The benchmark creates disposable SQLite databases. The API fixture reuses the Phase 1.3B synthetic workload of eight cases with 48 statements and four eligible 2,501-observation samples each. It adds up to 60 archived versions for one period on the measured case. It uses FastAPI TestClient for complete in-process requests and measures repository-only audit separately. Cold means a fresh process-local application cache for each timed request. Warm means the same app after a fill. Cache-disabled runs still use the normalized repository. Values are milliseconds, with medians and observed minimum/maximum from three runs. No timing includes human mapping review or real network transfer.

| Current API operation | Cache disabled | Cold | Warm |
| --- | ---: | ---: | ---: |
| Dashboard case list | 35.59 [34.52–37.45] | 48.32 [41.38–50.49] | 23.36 [23.29–24.45] |
| Full company detail | 707.29 [707.02–734.35] | 593.28 [577.35–601.94] | 16.88 [16.53–17.19] |
| Historical range | 532.20 [526.08–533.58] | 420.76 [417.80–423.99] | 21.00 [18.33–22.35] |
| Annual Benford | 118.70 [117.03–120.53] | 122.51 [122.12–125.07] | 15.59 [13.64–18.00] |
| Pooled Benford | 650.77 [638.92–652.87] | 493.48 [490.55–509.00] | 17.97 [16.21–18.62] |
| CSV export | 966.37 [942.04–970.59] | 813.40 [756.88–837.93] | 346.38 [340.99–528.67] |
| XLSX export | 4,367.26 [4,230.14–4,374.37] | 4,191.64 [3,707.81–4,244.02] | 3,318.13 [3,235.54–3,647.64] |
| Audit page, ten items | 22.75 [22.27–24.72] | 26.60 [24.53–29.16] | 22.36 [20.83–23.38] |

Repository-only retrieval of the same audit page took 11.12 ms [10.27–11.63]. Audit reads have no application cache. The cold/warm labels identify the harness state for those rows rather than a cached audit operation.

On the same hydrated financial fixture in a separate three-run capture, direct analysis took 519.46 ms [450.21–610.01] with no cache, 518.12 ms [503.72–518.59] cold and 30.09 ms [30.04–31.72] warm. This excludes SQLite and HTTP. The harness checks identical analysis results in all three modes.

The separate synthetic three-workbook staging fixture opened three files and transferred 129,607 request-body bytes. Preview took 9,695.60 ms [8,951.41–11,548.00], staged confirmation 90.95 ms [64.10–175.44] and total processing 9,871.04 ms [9,015.51–11,638.95]. Parsing remains most of that workflow. The same fixture shape in the Phase 1.3C benchmark used a different synthetic identifier in the reviewed mapping and transferred 129,599 bytes.

## XLSX investigation

Phase 1.3B recorded 9,835.80 ms with cache disabled, 7,469.98 ms cold and 13,712.64 ms warm. The historical run did not instrument rendering stages. The current paired warm-cache test alternated the previous dense renderer and the new sparse renderer on the same app, request and fixture. The dense median was **4,143.30 ms** [4,003.07–5,606.43], and sparse was **3,598.06 ms** [3,499.61–4,133.05], a **13.2%** reduction in this paired run. It compared worksheet cell contents on every pair. The historical warm-versus-cold regression was not reproduced. The previous runs' spread and the current overlapping ranges limit attribution of that original anomaly.

| Instrumented direct export stage | Dense (ms) | Sparse (ms) |
| --- | ---: | ---: |
| Cached analysis | 60.37 | 58.16 |
| Row construction and other work | 830.92 | 825.04 |
| Workbook and cell population | 2,270.38 | 1,299.50 |
| Save, XML and ZIP (inclusive) | 6,162.64 | 6,261.52 |
| zlib compression (within save) | 132.83 | 118.90 |

The instrumented single-run sample adds profiler overhead and is separate from the request medians. Openpyxl populated about 170,000 cells in the dense path to emit roughly 63,000 worksheet cells. The sparse path skips creating cells for `None` because the writer already omits them. It preserves values, sheet dimensions, filters, freeze panes, formulas as text, monetary reasons and provenance. Regression tests compare the actual worksheet XML with the previous renderer on a synthetic export. XML cell serialization was the largest measured remaining cost. Compression and cached analysis were much smaller in this run. No memory-pressure cause was established and no new export cache was introduced.

## Phase 1.3 measured results in context

| Phase and workload | Earlier result | Later result |
| --- | --- | --- |
| 1.3A repository list on 16 synthetic long-history cases | 467.59 ms | 4.62 ms |
| 1.3A repository detail with submitted samples | 28.31 ms | 42.46 ms |
| 1.3A repository annual sample retrieval | 28.35 ms | 10.66 ms |
| 1.3A repository add / merge | 41.96 / 36.82 ms | 6.73 / 3.40 ms |
| 1.3A repository writer during a held read | 159.59 ms | 17.97 ms |
| 1.3A database file size after identical operations | 16,879,616 bytes | 17,801,216 bytes |
| 1.3B complete API list, cache disabled versus warm | 55.09 ms | 39.21 ms |
| 1.3B complete API detail, cache disabled versus warm | 3,530.84 ms | 47.46 ms |
| 1.3B complete API historical range, cache disabled versus warm | 1,522.68 ms | 64.27 ms |
| 1.3B complete API annual Benford, cache disabled versus warm | 368.74 ms | 42.92 ms |
| 1.3B complete API pooled Benford, cache disabled versus warm | 1,516.04 ms | 41.61 ms |
| 1.3B complete API CSV, cache disabled versus warm | 1,162.22 ms | 437.44 ms |
| 1.3B shared simulation configuration, new versus reused null distribution | 145.36 ms | 66.78 ms |
| 1.3C complete synthetic import, double upload versus staging | 23,177 ms and 258,081 bytes | 12,645 ms and 129,599 bytes |
| 1.3E paired complete API XLSX, dense versus sparse | 4,143.30 ms | 3,598.06 ms |

The original results retain their own fixture and environment context. Repository-only results, full requests and profiled renderer timings measure different work. The current benchmark supports within-run comparisons. It does not establish production capacity. The complete earlier result sets remain available. [Database normalization](phase-1.3A-database.md#performance-baseline) · [Caching](phase-1.3B-caching.md) · [Workbook staging](phase-1.3C-staging.md)

## Verification and remaining work

All 90 Python tests passed, including the original 83 and the FAL coursework checks. The seven added tests cover documented API shapes, audit pagination, unchanged archive payloads and timestamps, zero and missing values, percent suppression, CSV provenance, indexed queries, database integrity and worksheet XML parity. The existing real Moneycontrol and staging parity tests also passed. Python reported the existing Starlette TestClient deprecation warning.

OpenAPI and TypeScript generation, drift checks, TypeScript validation, the production build and Python dependency checks passed. The npm dependency tree check listed two pre-existing extraneous optional packages. A live Uvicorn loopback check against a disposable SQLite file verified the schema, staged conflict and retry, rejected token reuse, cached detail, audit retrieval, CSV and XLSX, WAL, foreign keys and database integrity. Browser and desktop testing were intentionally skipped at the maintainer's request.

Audit remains bounded and read-only. XLSX export still builds the full workbook synchronously. Broad audit filters may sort many archive IDs. The existing single-process workbook staging and SQLite write concurrency limits still apply.
