# FinForensics AI technical handover

**Current implementation** Phase 2.4D checkpoint and Phase 2.4E local review, application version `0.3.0`

**Audience** A data engineer familiar with Python, SQL, PySpark, and ETL who is new to full-stack and LLM development  
**Scope** The current repository implementation, its operating limits, and explicitly labelled future options. Paths are relative to the project root.

[High-level design](#1-high-level-design) · [Frontend](#3-low-level-frontend-design) · [API](#4-api-and-service-design) · [Storage](#5-data-model-and-sqlite) · [Excel ingestion](#6-excel-and-financial-mapping-pipeline) · [Financial logic](#7-financial-and-statistical-functions) · [Local setup](#9-local-setup-and-process-communication) · [Production](#11-security-scalability-and-production-operation) · [LLM integration](#12-ai-financial-interpretation)

[B.1 data dictionary, implementation walkthrough and validation](docs/phase-2.0.3B.1-financial-foundation.md) · [B.2 current HLD, LLD, formula and verification](docs/phase-2.0.3B.2-receivables-comparison.md)

[2.1A document HLD, LLD, validation and migration runbook](docs/phase-2.1A-document-registry.md)

[2.1B native extraction, owner acceptance and v4 recovery](docs/phase-2.1B-native-extraction.md)

[2.1C source-located structure, reviewed evidence and v5 rehearsal](docs/phase-2.1C-document-structure.md)

## 1. High-level design

FinForensics AI is a local forensic financial screening workspace for Indian listed companies and IPO candidates. A user supplies statement figures or transaction amounts. The application maps statement fields, checks comparability, stores source evidence, computes deterministic screening results, and exposes its reasoning in charts, tables and downloadable files. Results identify items for review and do not establish issuer misconduct.

The system runs as two independent processes. **Next.js serves the web UI**, then the user's browser executes the React application. **FastAPI owns the data plane**, including file parsing, financial validation, scoring and database access. SQLite stores saved cases on the Python host. For an ETL analogy, the browser mapping dialog is a human-reviewed staging screen, the Python mapping and validation are the transform, SQLite is the local serving layer, and charts and downloads are views of freshly computed results. The implementation runs in one Python process by default and has no Spark jobs or distributed execution.

```mermaid
flowchart LR
    U["Analyst and local source files"] --> B["Browser · React dashboard"]
    N["Next.js · port 3000 or static out directory"] -->|HTML CSS JavaScript| B
    B -->|"JSON, multipart files, download requests"| G["Loopback Host, write-origin and request limits"]
    G --> A["FastAPI and Uvicorn · port 8000"]
    A --> M["Pandas workbook and CSV readers"]
    M --> P["Alias mapping, scaling and Pydantic validation"]
    M --> T["Temporary workbook staging"]
    T -->|Reviewed upload ID| P
    P --> D[("SQLite · cases and period revisions")]
    D --> F["Financial ratios and NumPy/SciPy Benford engine"]
    S["Synthetic cases generated in Python"] --> F
    F --> C["Bounded calculation and simulation caches"]
    C --> A
    D --> R["Read-only archived/current comparison"]
    R --> A
    A -. offline OpenAPI export .-> TSC["Generated TypeScript API contracts"]
    TSC -. compile time .-> N
    A -->|"Evidence JSON, CSV and XLSX"| B
```

| Implemented | Future or outside Phase 1.4 |
| --- | --- |
| Manual statements, financial CSV, standard Excel, reviewed original-workbook mapping, an evidence dashboard and exports | Scheduled ingestion, market feeds, OCR and distributed processing |
| Local PDF registry, reviewed extraction, exact section and table locations, raw previews and explicit withholding. Synthetic numeric review remains available. | Genuine financial table reconstruction and numeric admission are deferred to post-competition academic development. Documentary interpretation remains future work. |
| Full annual histories by basis and currency, FAL ratios, three Altman variants, descriptive Moneycontrol digit samples and eligible transaction inference | Foreign exchange conversion, quarterly scoring and benchmark datasets |
| Local SQLite, transactional revision snapshots, filtered read-only audit pages and audit CSV | Multiuser authorization, tenant isolation, revision restoration, database migrations for a shared service and a managed database |
| Offline OpenAPI export and TypeScript generation with CI drift checks | Client runtime schema validation |
| Static frontend export configuration and a manual GitHub Pages workflow | A provisioned production API, authenticated public release and deployed cloud infrastructure |
| Opt-in Groq financial interpretation and offline mock, with numeric evidence citations | Ollama transport and hosted documentary interpretation |
| Local SQLite FTS5 retrieval of scope-verified documentary narrative, with optional local CPU semantic ranking on v7 | Hybrid ranking and representative retrieval evaluation |
| Phase 2.2C signed local D2 release verification, applicability filtering and separate authority citations | Genuine admission, G-KNOW and G-LEGAL remain open. Independent rights and regulatory review is required. CARO and cash-flow authority acquisition are deferred. |
| Phase 2.3 bounded D3 audit report readback, exact citations and expiring review, plus Phase 2.3A.2 opt-in documentary transport and single-use consent | Broader hosted acceptance beyond the two tested Infosys audit scopes, independent material-claim review, durable documentary reports and D1/D3 integration. [Phase 2.3A.2 implementation](docs/phase-2.3A.2-documentary-groq.md) |
| Phase 2.3B issuer-disclosed risks and management-reported highlights with exact narrative readback | Wider prepared-section coverage, independent interpretation review, model prioritization quality and any live business-disclosure acceptance. [Phase 2.3B implementation](docs/phase-2.3B-business-disclosures.md) |
| Phase 2.4 integrated evidence, consented review-required prose, local v8 reports and A4 PDF export | Phase 2.4 is checkpointed. Primary v7 migration, genuine integrated inference, independently verified compatible dates and independent claims, financial and privacy reviews remain open. [Implementation and operating guide](docs/phase-2.4-integrated-investigation.md) |
| Phase 2.4D shared source picker, action hierarchy, filing chronology presentation and responsive review surfaces | Checkpoint `70164fd7d311df26e4f5854e5cb7fa4de7c03ee4`. Backend CI reported 444 passed, nine expected skips and two warnings. Frontend checks passed. [Frontend guide](docs/phase-2.4D-ui-standardization.md) · [Checkpoint CI (original private CI)](https://github.com/Sabarnna1/FinForensics-AI/actions/runs/49491054407) |
| Phase 2.4E source metadata and guided reconciliation | Local suggestions reuse verified native extraction and workbook headings. Operator review uses the existing scope and financial revision flows. Genuine Infosys financial period review, Packet F and the primary v8 migration remain gated. [Metadata guide](docs/phase-2.4E-metadata-reconciliation.md) |
| First genuine integrated hosted trial | One Groq request on the authorized synthetic packet returned HTTP 200 with 2,370 actual tokens. The application withheld all five leads and provided source-only evidence. Headed report review, offline restart, PDF readback and revocation withholding passed. Hosted analytical output remains unaccepted. [Trial results](docs/phase-2.4-integrated-investigation.md#first-genuine-integrated-provider-trial) |
| Phase 2.4F integrated synthesis quality | The nested schema returned HTTP 400 before generation. One separately authorized synthetic send with the corrected flat v3 schema returned HTTP 200 and four application-valid leads. Preliminary review found a grounded billing question, an unsupported inventory link and incomplete coverage. The review-required draft reopened after restart and exported an offline PDF with prose and excerpts withheld. Independent review remains pending. [Implementation and trial results](docs/phase-2.4F-synthesis-quality.md) |
| Integrated reasoning comparison | Phase 2.4F checkpoint `331a70ef7832fe5630d2eb0f5ba299b210875766` and test-only cache correction `016bfcb72be9d927043c899611c46cfb877f93b5` are on private main. Both correction CI jobs passed. One authorized Medium send returned five application-valid leads, with partial analytical acceptance. The review-required report reopened after an offline restart and retained Medium metadata. The reasoning checkpoint keeps Low as default. [Configuration and comparison](docs/phase-2.4F-synthesis-quality.md#checkpoint-and-controlled-medium-comparison) |
| Phase 2.5 development evaluation | Reasoning checkpoint `1014eb8a3c625c576ea0e77a81a29f95d3ca5df7` retains the Low default. Five frozen synthetic cases reconciled 86 eligible financial values. Semantic retrieval returned unrelated candidates on all five negatives. Two authorized Low hosted trials passed provider schema and both failed local relationship binding. Source-only fallback, headless restart, offline PDF and revocation passed. Independently adjudicated genuine comparison and review remain pending. [Technical evaluation and demo](docs/phase-2.5-evaluation.md) |

### Technology stack and design rationale

| Layer | Actual implementation | Why it fits this application |
| --- | --- | --- |
| Frontend framework | Next.js App Router `16.4.6`, React/React DOM `19.3.1`, TypeScript `5.9.3` as resolved by `package-lock.json` | A typed browser application with a root route and a static export option. JSX renders components from props and state. |
| Presentation | Tailwind CSS `4.3.5` and custom CSS, Recharts `3.11.3` | Flexible layout and responsive charts for annual values and first-digit distributions. The browser only formats and visualizes values. |
| API and validation | FastAPI `0.165.0`, Uvicorn `0.55.0`, Pydantic models | Python owns the financial workflow behind HTTP routes. Uvicorn is the ASGI server process. FastAPI parses inputs and publishes an OpenAPI contract. |
| Ingestion | Pandas `3.1.1`, Python `csv`, openpyxl `3.1.5`, xlrd `2.0.2`, python-multipart `0.0.34` | Pandas represents bounded in-memory tables. openpyxl reads and writes XLSX and xlrd reads binary XLS. Python's CSV parser retains physical source line coordinates. |
| Analytics | Python functions, NumPy `2.5.5`, SciPy `1.18.1` | Explicit formulas are easy to reconcile against coursework. Vectorized arrays and a multinomial sampler handle digit goodness-of-fit. |
| Persistence | `pysqlite3` with bundled, patched SQLite | One local file, simple transactional case updates and no database service to operate. |
| Configuration and tests | python-dotenv `1.2.4`, defusedxml `0.7.1`, pytest `9.2.0`, httpx `0.29.0` | Local environment loading, defensive XML dependency, and API and calculation regression coverage. |

`package.json` records semver ranges, Node `>=20.9`, and npm scripts. `package-lock.json` fixes the tested install. The README recommends Python 3.13 and Node 22 or 24. CI uses Python 3.13 and Node 24. Python packages listed in `requirements.txt` are pinned, with transitive dependencies resolved by pip.

## 2. Project structure

```text
FinForensics-AI/
├── app/
│   ├── layout.tsx          Root HTML shell, metadata and CSS import
│   ├── page.tsx            Dashboard, methodology view, selection and API state
│   ├── api.ts              TypeScript API shapes, fetch helpers, display and CSV helpers
│   ├── api.generated.ts    Generated API schemas, paths and operations
│   ├── entry.tsx           Modal, manual entry, CSV, manual Excel and sample entry
│   ├── workbook.tsx       Original-workbook review, company metadata and unit choices
│   ├── history.tsx        Range eligibility and year-wise review table
│   ├── evidence.tsx       Ratios, trend charts, Benford panel and source figures
│   ├── diagnostics.tsx    Financial completeness, Altman and statement sample views
│   ├── revisions.tsx      Scoped revision comparisons, cursor navigation and CSV link
│   ├── input-evidence.tsx  Reusable source and derivation evidence table
│   ├── icons.tsx           Shared icons
│   └── globals.css        Tailwind entry and responsive styling
├── backend/
│   ├── main.py             FastAPI routes, file limits, response formatting and CORS
│   ├── local_access.py     Browser write-origin guard for the local API
│   ├── models.py           Pydantic models, financial field dictionary and scales
│   ├── contracts.py        Pydantic contracts for HTTP responses and staged confirmation
│   ├── audit.py            Archived/current amount and provenance comparison
│   ├── imports.py          CSV, explicit Excel mapping and digit-column import
│   ├── workbooks.py        Detection, ranking, preview and original-workbook mapping
│   ├── staging.py          Bounded parsed workbook staging and upload ID lifecycle
│   ├── analysis.py         Period matching, financial calculations and Benford analysis
│   ├── moneycontrol.py     Reviewed vendor signatures, accounting labels and digit population rules
│   ├── store.py            SQLite access, merges, revision snapshots and sample writes
│   ├── store_schema.py     Versioned SQLite tables, indexes and connection configuration
│   ├── caching.py          Bounded calculation, response and simulation caches
│   ├── exports.py          Long-form case CSV and XLSX
│   ├── demo.py             In-memory synthetic companies and digit samples
│   └── providers.py        Async Groq and mock brief adapters
├── tests/                  Financial, coursework, storage, contract and audit regressions
├── docs/                   Architecture, methodology, OpenAPI snapshot and phase reports
├── scripts/                Offline contract generation and synthetic benchmark harnesses
├── references/             Private coursework and sample_imports/, ignored by Git
├── data/                   Default local SQLite location, created when needed
├── .github/workflows/      test.yml and disabled public release workflow
├── .openai/hosting.json    Static artifact directory declaration for Sites
├── .env.example            Public configuration template without secrets
├── .gitignore              Local data, dependencies and build exclusions
├── next.config.ts          Export mode and optional project base path
├── postcss.config.mjs      Tailwind PostCSS integration
├── tsconfig.json           TypeScript configuration
├── package.json            Node scripts and dependency ranges
├── package-lock.json       Resolved Node dependency graph
├── requirements.txt        Pinned Python dependencies
└── AGENTS.md / README.md / TECHNICAL_HANDOVER.md
```

`.venv/`, `node_modules/`, `.next/`, and `out/` are generated or installed locally. FastAPI checks the database schema during startup. Synthetic cases are produced independently of saved cases.

## 3. Low-level frontend design

`app/layout.tsx` supplies the shell. `app/page.tsx` is a client component. Its hash navigation switches views on the same page. React hydrates the rendered shell in the browser and performs case fetches after mount. There is no Next.js API proxy, browser database, global state library or client-side financial scoring engine.

| Component | State and operations |
| --- | --- |
| `Dashboard` in `app/page.tsx` | Owns demo/saved mode, case list and detail, field catalog, search, universe, risk, sort, fiscal year, reporting series, range bounds, modal/evidence tab and loading/errors. Uses `useMemo` for the visible screened list. Effects fetch catalog/list and selected detail, use `AbortController` on cleanup, and refresh after a save through a revision counter. |
| `ImportDialog`, `Manual`, `DigitsDialog` in `app/entry.tsx` | Keep drafts in component-local state. Manual entry adds arbitrary available annual periods and omits unchanged financial fields on edit. Manual Excel preview adjusts the sheet/header and mapping. Digit entry handles pasted amounts or file/column selection with scope and suitability metadata. |
| `WorkbookForm` in `app/workbook.tsx` | Holds selected `File` objects, an upload ID, block proposals and reviewed field/period choices. Preview uploads the files and confirmation sends JSON with the ID and mapping. An unavailable ID prompts a fresh preview. |
| `canSelectRange` and `Timeline` in `app/history.tsx` | A preset requires every year in its trailing calendar window. All and Custom may include gaps. The yearly review opens a chosen period’s detailed ratios and warnings. |
| `TrendChart`, `RatioTable`, `DigitPanel`, `StatementEvidence` in `app/evidence.tsx` | Present API-derived observations. The trend fills missing calendar-year positions with null values so gaps appear visually. The chart can switch among the eight Beneish variables, the M-Score, CFO versus PAT and other tracked signals. The evidence table expands original source references. |
| `request<T>`, `json`, `upload`, `uploadBatch` in `app/api.ts` | TypeScript contracts describe expected responses. The browser uses Fetch with JSON or FormData. `request<T>` parses API errors and returns typed JSON. It performs no independent runtime schema validation. Download endpoints return files directly. |
| `RevisionHistory` in `app/revisions.tsx` | Owns an independent audit series and year filter, the cursor stack and request state. Uses the active analysis selection as its initial scope. The CSV link carries the visible page's parameters. |

For a new engineer, a React component is a function that returns HTML-like JSX. A state setter rerenders the view. An effect makes a browser request when a dependency changes. Browser state lasts for the current page, while the saved data lives in SQLite behind FastAPI. Date filtering of financial rows is normally client-side once a series has loaded. Ranged Benford uses a new server calculation through `/digits/history`. Case exports apply the range on the server. The original screener CSV uses browser-side construction of the visible latest-period list.

## 4. API and service design

`backend/main.py` exposes `app = create_app()`. Tests call `create_app(database_path=...)` to isolate storage. Async upload handlers read the file bytes and dispatch blocking parse/storage work to Starlette's thread pool. Sync routes run in FastAPI's normal sync-handler execution model. A case summary calculates only the newest selected-series period with digit analysis disabled. A case detail carries all statement inputs, reporting-series summaries, and analysis for the selected series/range, and omits the raw `sample` and `samples` arrays. Saved-case reads use a content-keyed process-local response cache. Cold reads reconstruct inputs, and overlapping requests can reuse period and digit results.

### Endpoint reference

All paths below are relative to the API origin. `key` is case-sensitive in a URL and takes the form `Listed:VANTARA` or `IPO:DEMO`. The client URL-encodes keys. JSON is returned except for downloads. Read endpoints with a `synthetic` parameter default it to `true`. Use `synthetic=false` for cases persisted by write endpoints. An example `series` value is `Consolidated:INR`. The `start` and `end` parameters are inclusive financial years.

| Method and path | Request | Successful response |
| --- | --- | --- |
| GET `/api/health` | None | 200, application version and status |
| GET `/api/cases/{key}/statement-digits` | Query `statement`, `series`, `start`, `end`, `synthetic` | 200, descriptive statement sample and full source observation preview |
| GET `/api/fields` | None | 200, required metadata keys, optional metadata keys, financial key-label map |
| GET `/api/cases` | Optional `synthetic` | 200, list of latest-case summaries |
| GET `/api/cases/{key}` | Optional `synthetic`, `series`, `start`, `end` | 200, case detail including `analysis` and a top-level `series` list |
| POST `/api/cases` | JSON `CompanyCase`, optional query `replace` | 201, saved case detail |
| GET `/api/cases/{key}/export/{format_}` | `csv` or `xlsx`, optional scope parameters | 200 attachment. Omitting `series` includes all matching series. |
| GET `/api/cases/{key}/revisions` | Saved cases. Optional `series`, `year`, `before_id` and `limit` | 200, snapshots, current counterparts, changes and pagination cursor |
| GET `/api/cases/{key}/revisions/export` | Same audit filters and cursor | 200 CSV for the requested page. When more rows exist, returns `X-Next-Before-Id`. |
| PUT `/api/cases/{key}/digits` | JSON `DigitSample` | 200, updated saved-case detail |
| POST `/api/cases/{key}/digits/import` | Multipart `file`, `name`, `source`, optional suitability/scope fields and `sheet`, `column` and `first_row` for Excel | 200, updated saved-case detail |
| GET `/api/cases/{key}/digits/history` | Optional `synthetic`, `series`, `start`, `end` | 200, `annual`, `pooled`, `pool_reason`, and `years` |
| POST `/api/import/csv` | Multipart `file`, optional query `replace` | 201, list of saved-case summaries |
| POST `/api/import/excel/preview` | Multipart `file`, optional `sheet` and one-based `header_row` | 200, `sheets`, `sheet`, `headers` and up to eight preview rows |
| POST `/api/import/excel` | Multipart `file` and JSON text field `mapping`, optional query `replace` | 201, list of saved-case summaries |
| POST `/api/import/workbooks/preview` | Multipart repeated `files`, optional `stage=true` and `previous_upload_id` form field | 200, legacy block array or staged `upload_id`, `expires_in_seconds` and `blocks` |
| POST `/api/import/workbooks/confirm` | JSON `upload_id` and `mapping`, optional query `replace` | 201, one saved-case summary |
| POST `/api/import/workbooks` | Legacy multipart repeated `files` and JSON text field `mapping`, optional query `replace` | 201, one saved-case summary |
| GET `/api/templates/{kind}` | `financials.csv`, `financials.xlsx`, or `digits.csv`. Pass `blank=true` for header-only financial templates. | 200 attachment |
| GET `/docs`, `/redoc`, `/openapi.json` | None | FastAPI-generated API documentation or OpenAPI document |

The Excel digit form defaults to column 1 and first data row 2. With no `sheet` value, the route parses the file as a CSV with a single `amount` column. The file import accepts `eligible`, `fiscal_year`, `basis`, `currency`, `unit`, `population`, and `independent_across_years`. A scoped sample requires a saved year with matching basis and currency. An unassigned sample remains available for compatibility and does not participate in annual pooling.

FastAPI is the source for the API contract. Run `npm run api:generate` from the project root to update `docs/openapi.json` and `app/api.generated.ts` without starting Uvicorn. CI runs `npm run api:check` to detect drift. A generated type is a compile-time description. The client still handles network and validation errors defensively. [Contract generation](docs/phase-1.3D-api-contracts.md)

### Concrete request and response examples

The snippets can be used with a local API. In excerpts, only the fields needed to explain the shape are shown. Create test cases in a disposable database if you want to preserve a live workspace.

```http
GET /api/health
```

```json
{"status": "ok", "version": "0.3.0"}
```

```http
POST /api/cases
Content-Type: application/json
```

```json
{
  "company": "Handover Example",
  "symbol": "HANDOVER",
  "universe": "Listed",
  "sector": "Industrials",
  "statements": [
    {
      "fiscal_year": 2025,
      "basis": "Consolidated",
      "currency": "INR",
      "end_month": 3,
      "source": "Example annual report",
      "amounts": {"revenue": 120, "profit": 10, "operating_cash_flow": 6, "total_assets": 200}
    }
  ]
}
```

The 201 response contains the saved inputs, selected analysis and series. For this payload the case ID is `Listed:HANDOVER`, the series is `Consolidated:INR`, FY2025 has `prior_year: null`, the Beneish score is null, and CFO/PAT is 0.6 with a flag. Only one of five weighted signals is evaluable, so the review priority is `Insufficient data`. The following command retrieves that case.

```cmd
curl.exe "http://127.0.0.1:8000/api/cases/Listed%3AHANDOVER?synthetic=false&series=Consolidated%3AINR&start=2025&end=2025"
```

```json
{
  "id": "Listed:HANDOVER",
  "synthetic": false,
  "series": [{"id": "Consolidated:INR", "basis": "Consolidated", "currency": "INR", "years": [2025]}],
  "analysis": {
    "series": "Consolidated:INR",
    "periods": [{"year": 2025, "prior_year": null, "cfo": 6.0, "pat": 10.0,
      "beneish": {"score": null, "threshold": -1.78, "flagged": null},
      "review_score": null, "priority": "Insufficient data", "coverage": 1, "flag_count": 1}]
  }
}
```

Save an annual specimen with `PUT /api/cases/Listed%3AHANDOVER/digits`. Example payload:

```json
{
  "name": "Three example invoices",
  "source": "Illustrative ledger",
  "fiscal_year": 2025,
  "basis": "Consolidated",
  "currency": "INR",
  "unit": "units",
  "population": "Domestic invoices",
  "eligible": true,
  "independent_across_years": false,
  "values": [120, 3050, 98321]
}
```

The 200 response is a case detail. `GET /api/cases/Listed%3AHANDOVER/digits/history?synthetic=false` returns `years: [2025]`, an annual report for FY2025 with `n: 3`, `suitable: false` and `p_value: null`, and `pooled: null` with a reason. This illustrates a valid upload whose sample is ineligible for inference.

```cmd
curl.exe -F "file=@statements.csv" "http://127.0.0.1:8000/api/import/csv"
curl.exe -F "files=@balance-sheet.xlsx" -F "files=@cash-flow.xlsx" "http://127.0.0.1:8000/api/import/workbooks/preview?stage=true"
curl.exe -H "Content-Type: application/json" --data-binary "@confirmation.json" "http://127.0.0.1:8000/api/import/workbooks/confirm"
curl.exe -o forensic-analysis.xlsx "http://127.0.0.1:8000/api/cases/Listed%3AHANDOVER/export/xlsx?synthetic=false"
```

`confirmation.json` contains two top-level fields. Put the preview token in `upload_id` and the reviewed company and block mapping object in `mapping`. Each row of `blocks` has an `id`, file/sheet, orientation, source header position, reported periods with `year` and `position`, detected or proposed metadata, candidate source labels in `lines`, suggested `mapping`, line metadata, and warnings. For an example `Consolidated` sheet with a units label on row 1, `Indicator | Mar 24 | Mar 25` on row 2 and total assets on row 3, the following is an excerpt of the `blocks` array.

```json
[
  {
    "id": "0:0:1:years_in_columns",
    "file": "balance-sheet.xlsx",
    "sheet": "Consolidated",
    "header": 2,
    "orientation": "years_in_columns",
    "basis": "Consolidated",
    "currency": "INR",
    "unit": "crores",
    "periods": [
      {"year": 2024, "month": 3, "label": "Mar 24", "position": 1},
      {"year": 2025, "month": 3, "label": "Mar 25", "position": 2}
    ],
    "lines": {"2": "Total Assets"},
    "mapping": {"total_assets": 2}
  }
]
```

The corresponding `mapping.json` for one statement selects both periods. Use the preview IDs from your files and include the selected blocks for any other statements to merge.

```json
{
  "company": "Handover Example",
  "symbol": "HANDOVER",
  "universe": "Listed",
  "sector": "Industrials",
  "blocks": [{
    "id": "0:0:1:years_in_columns",
    "basis": "Consolidated",
    "currency": "INR",
    "unit": "crores",
    "periods": [1, 2],
    "mapping": {"total_assets": 2}
  }]
}
```

In this illustrative block the zero-based source header is row index 1, so the fiscal columns are B and C and `total_assets` links to spreadsheet row 3. At original-workbook commit the API returns a **single** summary. Financial CSV and manual Excel commit return **arrays**. For manual Excel, the following `layout: "table"` mapping uses `sheet`, one-based `header_row` and zero-based `columns`, including the required metadata columns.

```json
{
  "layout": "table",
  "sheet": "Financials",
  "header_row": 1,
  "columns": {"symbol": 0, "company": 1, "universe": 2, "sector": 3,
              "fiscal_year": 4, "basis": 5, "source": 6, "revenue": 7}
}
```

The manual `layout: "statements"` accepts company metadata, `field_rows` keyed by canonical field with `sheet` and one-based `row`, and a `periods` array where each entry has fiscal year, basis, source, a per-sheet one-based `columns` map and optional currency, unit and end month. Both manual mapping formats are defined in `backend/imports.py`. The reviewed original-workbook payload uses `backend/workbooks.py`.

## 5. Data model and SQLite

The SQLite file defaults to `data/finforensics.sqlite3`. Phase 1.3A separates company metadata, narrow annual statement rows, digit samples, revision snapshots and migration history. The application uses `pysqlite3` to provide a patched SQLite runtime on Windows. Every operation creates its own connection with WAL, foreign keys, FULL synchronous mode and a ten-second busy timeout. Concurrent readers keep their own snapshots. Commits still serialize through one writer.

```mermaid
erDiagram
    COMPANIES ||--|{ FINANCIAL_STATEMENTS : owns
    COMPANIES ||--o{ DIGIT_SAMPLES : owns
    FINANCIAL_STATEMENTS o|--o| DIGIT_SAMPLES : scopes_annual_sample
    COMPANIES ||--o{ PERIOD_REVISIONS : retains
    SCHEMA_MIGRATIONS {
        integer version PK
        text applied_at
        text backup_file
    }
```

The statement primary key starts with the case and reporting series and ends with fiscal year. Closing month is a separate column. Statement JSON carries amounts, source-cell provenance, warnings and dated market equity. Candidate statement observations occupy a separate column so ordinary case reads can omit them. Annual samples reference their exact statement, and a partial unique index permits one unassigned sample per case. Archived revisions retain their standalone statement snapshots after a current period is replaced.

On startup the API uses `Repository.initialize()`. It verifies the schema and preserves existing files at their explicit migration level. New databases use v7. The owner-authorized saved file uses v7. V2 introduced saved reports, v3 the registry, v4 native extraction, v5 structure and v6 version-bound narrative chunks. `DocumentLexical` resolves the exact case, issuer, filing series and eligible version before it reads any passages. FTS5 builds an isolated in-memory index for each search. V7 adds a source-bound vector matrix per chunk set. Experimental semantic mode is opt-in and uses the same reviewed source scope and independent exact ranking. [Financial database runbook](docs/phase-1.3A-database.md) · [Authorized v6 verification and recovery](docs/phase-2.2A-chunking.md#authorized-saved-v6-checkpoint) · [Optional local v7 search](docs/phase-2.2B-semantic-retrieval.md)

| Pydantic model in `backend/models.py` | Shape and rules |
| --- | --- |
| `CompanyCase` | Company, symbol, universe, sector and at least one statement. Symbol is uppercased and restricted to 30 supported characters. Universe is `Listed` or `IPO`. Record ID is `{universe}:{symbol}`. |
| `Statement` | Fiscal ending year 1900–2199, basis, currency, optional closing month, source, restatement flag, canonical amounts, provenance and warnings. Basis is `Consolidated` or `Standalone`. Currency is a three-letter uppercase code and defaults to INR. Statement identity within a case is reporting series plus year. |
| `SourceCell` | Original file, sheet, cell, source label, unit and parsed raw number. A normalized amount is stored separately in `Statement.amounts`. |
| `DigitSample` | Name, source, suitability confirmation, optional fiscal scope, unit, comparable population identifier, independence confirmation and amount/blank values. Assigned samples are unique per case, year, basis and currency. |

```python
# backend/models.py — identity accessors used by backend/store.py
@property
def series(self):
    return f"{self.basis}:{self.currency}"

@property
def period_key(self):
    return self.series, self.fiscal_year
```

Merges read only existing statements at the submitted period keys. `BEGIN IMMEDIATE` establishes the writer lock before reading prior versions, and the same transaction covers archive insertion and statement upsert. Case lists rank reporting series in SQL and fetch the latest period plus its possible predecessor. Sample arrays are loaded separately. The dedicated digit-history route selects the requested bounds through the annual sample index.

A conflict in overlapping values, known fiscal dates, or an existing documented input needs `replace=true`. Approved revisions archive the previous payload. A documented fiscal interval change replaces the entire reviewed statement. Manual entry displays that scope change and requests confirmation of all the figures before submitting a complete replacement. Imports preserve saved amounts when the incoming value is blank. A manual case save can explicitly clear an amount or documented input with revision approval. Mixed known and unknown closing months and differences in restatement markers produce review warnings. Annual digit samples retain their separate case/year/series keys.

## 6. Excel and financial mapping pipeline

`backend/imports.py::excel_file()` reads XLSX through openpyxl and XLS through xlrd. `sheet_frame()` passes Pandas a sheet, bounds, and a no-header option so coordinates stay meaningful. The application uses cached results for formula cells. Bounded OOXML inspection identifies cells with missing formula results and saved spreadsheet errors. Legacy XLS has no separate missing-cache diagnostic. The parser handles saved values without executing formulas or macros.

There are three financial file paths:

1. **Financial CSV** — `csv_cases()` reads UTF-8 with optional BOM. Normalized headers are checked for uniqueness and width. The standard metadata keys are required. `currency`, `unit`, `end_month`, `restated`, `fiscal_start` and `fiscal_end` are optional. Original headers and physical line locations are retained. Legacy templates default to INR crore.
2. **Manual/standard Excel** — `preview_excel()` shows the chosen header and sample rows. `excel_cases()` dispatches to the explicit tabular or per-sheet row/column mapping described in the API section. The standard financial workbook has one row per case period.
3. **Original workbooks** — `scan_workbooks()` and `detect_sheet()` propose a set of annual blocks. `direct_case()` validates the reviewed selection and assembles one company case from the batch. The workbook can contain more than one recognized statement block, and one company can span multiple files.

Original-workbook detection recognizes annual header conventions such as `Indicator`, `Report Date` and `Fiscal Year`, plus year or date forms including `FY 2024-25`, `Mar 26` and date cells. The direct mapper supports dates down rows and across columns. Growth and other excluded sheet types are deliberately skipped. Duplicate period labels in a block require a reviewed selection. Detection alone cannot prove an ambiguous period is annual. The user confirms one issuer, scope and usable sources.

`ALIASES` in `backend/workbooks.py` is the generic mapping vocabulary. `FIELD_GROUP` assigns fields to profit and loss, balance sheet or cash flow. `mapping_options()` leaves competing populated candidates for review. `backend/moneycontrol.py::profile` uses verified signatures and exact labels. Each selected line maps to one field. `clean_label()`, `annual()` and `scoped_lines()` identify fiscal periods and qualify line-level units, currencies and reporting bases.

| Source accounting label | Canonical mapping |
| --- | --- |
| Revenue From Operations [Net] / Net Operating Revenue | `revenue` |
| Profit/Loss For The Period / PAT | `profit` |
| Profit/Loss From Continuing Operations | `continuing_profit`, kept separate from reported PAT |
| Net CashFlow From Operating Activities / CFO | `operating_cash_flow` |
| Trade Receivables, Inventories, Total Assets | `receivables`, `inventory`, `total_assets` |
| Other Expenses | `sga` under the Moneycontrol-style coursework proxy. Generic sources need reliable SG&A or a reviewed mapping. |
| Total Shareholders Funds | `owners_equity`, with standalone `equity` derived from the same source. Consolidated total equity remains separately defined. |
| Total Liabilities | Ambiguous because it may exclude equity. The automatic mapping requires a more specific label for `total_liabilities_equity`. |

Per-period and per-line declarations can qualify the statement metadata. The backend rejects a conflict with explicitly declared scope or incompatible selected source lines. Each accepted monetary amount is normalized in its own currency. For example, 1,234 INR lakh becomes 12.34 INR crore. The implemented factors for units, thousands, lakhs, millions, crores and billions are `1e-7`, `1e-4`, `0.01`, `0.1`, `1` and `100`, respectively. Foreign currency remains a separate series. The original-workbook path treats recognized missing markers as null and warns when a mapped populated field cannot be used. CSV and manual upload validation can reject malformed numeric input. Staged confirmation uses the previously parsed cells. Block IDs are positional aids that remain valid for the original batch.

The supplied Moneycontrol-style XLSX files cover TCS, ITC, Meesho and Colgate, including duplicate downloads. Those files lack currency and scale declarations, so INR crore is suggested for user confirmation. A generated Screener-style workbook verifies the annual multi-block layout. No native Screener file or binary XLS fixture was present in the supplied test material. Vendor-specific headings and financial fields remain subject to review. Workbooks missing inputs needed by the FAL model produce null results.

## 7. Financial and statistical functions

The `receivables-growth-gap-1` view uses the existing REC calculation for qualified net trade receivables and net operating revenue over two comparable fiscal years. It adds operand provenance, data availability, scope diagnostics and a descriptive investigation question. The legacy threshold and weighted score are unchanged. The six documented manual fields remain evidence only. [Methodology and source requirements](docs/phase-2.0.3B.2-receivables-comparison.md#active-calculation-and-guardrails)

`backend/analysis.py` is the canonical computation module. A useful SQL analogy is:

```sql
-- Analogy for the Python calculation layer.
SELECT cur.*, prev.fiscal_year AS prior_year
FROM financial_statements AS cur
LEFT JOIN financial_statements AS prev
  ON prev.case_id = cur.case_id
 AND prev.basis = cur.basis
 AND prev.currency = cur.currency
 AND prev.fiscal_year = cur.fiscal_year - 1
 AND (prev.end_month = cur.end_month
      OR (prev.end_month IS NULL AND cur.end_month IS NULL));
```

`history_series()` groups records by basis and currency and sorts each by fiscal year. It ranks candidate series by latest period, preference for consolidated at a tied latest year, series length and currency. `analyze()` resolves the immediate preceding year by exact key. Adjacent rows in a table can be several years apart. A change in month or a month known for only one period prevents the pair. Both months unknown preserve Phase 1 behavior. Range bounds filter the years returned. An eligible prior year outside the display range can still support a calculation.

- `number()` in `backend/models.py` parses finite numeric amounts, including grouped commas and parentheses. It rejects invalid inputs and supports null. It enforces a magnitude bound of 10¹⁵. Financial validation rejects negative values for fields outside the signed-field set.
- `ratio()`, `growth()`, `combine()` and `negate()` preserve missing values. Zero denominators and, by default, negative denominators produce null. Computed EBIT/PBT growth and certain leverage ratios allow signed denominators. A supplied zero remains a real observation.
- `metrics()` derives per-statement values without overwriting the source amounts. Missing COGS including D&A may be derived as total expenses less finance cost and SG&A if all components exist. Missing total interest-bearing debt may be derived from long- and short-term borrowings.
- `analyze_period()` computes eight model variables and their weighted contributions, five weighted review signals, and supplementary figures. `observation()` packages a value, formula, units, threshold, direction, explanation and flag. `availability()` explains missing inputs or denominator constraints.
- `reconcile()` checks assets against liabilities and equity, current plus non-current assets against total assets, opening cash plus cash change against closing cash, and short- plus long-term borrowings against reported debt. A warning needs a difference larger than the greater of 0.03 crore or 0.1% of the larger absolute amount. Checks with missing inputs remain unevaluated. Restatements, incomplete statements and ingest warnings remain visible.

### FAL eight-variable Beneish model

Here `t` is the review year, `p` is the comparable previous year, and sales is net operating revenue. FAL refers to the project’s reconciled coursework specification.

| Component | Formula | Coefficient | Directional review flag |
| --- | --- | ---: | --- |
| DSRI | (Receivables / sales) at t ÷ (receivables / sales) at p | +0.920 | > 1 |
| GMI | Gross margin at p ÷ gross margin at t. The margin uses COGS including D&A. | +0.528 | > 1 |
| AQI | Residual asset share at t ÷ at p. Share = 1 − (current assets + tangible PPE + CWIP + non-current investments) / total assets. | +0.404 | > 1 |
| SGI | Sales at t ÷ at p | +0.892 | > 1 |
| DEPI | Depreciation rate at p ÷ at t. Rate = D&A / (tangible PPE + intangibles + D&A). | +0.115 | > 1 |
| SGAI | (SG&A / sales) at t ÷ at p | −0.172 | < 1 |
| LVGI | ((Current liabilities + long-term borrowings) / total assets) at t ÷ at p | −0.327 | < 1 |
| TATA | (Continuing profit − CFO) at t ÷ closing total assets at t | +4.697 | > 0 |

```python
# backend/analysis.py — model aggregation
score = combine(*(item["contribution"] for item in indices))
m_score = None if score is None else INTERCEPT + score
```

The intercept is −4.840 and an M-Score greater than −1.78 flags review. All eight contributions must be available. A complete N-year consecutive series generates N−1 M-Scores. TATA can be calculated for a first or unpaired year if its current-year inputs exist. The midterm cheat sheet describes reported period profit for TATA. The validated Assignment 3 implementation references continuing operations, so the calculation keeps that mapping. The two profit lines were equal in the reference years. The project uses the coursework TATA coefficient of 4.697. The published Beneish table uses 4.679. [Published Beneish research](https://rpc.cfainstitute.org/research/financial-analysts-journal/1999/the-detection-of-earnings-manipulation)

The separate weighted review score uses these rules.

| Signal | Formula and threshold | Weight |
| --- | --- | ---: |
| CASH | CFO / PAT < 0.70 | 3 |
| REC | Receivables growth minus sales growth > 0.15 | 3 |
| INV | Inventory growth minus COGS growth > 0.15 | 2 |
| ACC | (PAT − CFO) / mean of prior and current total assets > 0.08 | 3 |
| LEV | Interest-bearing debt / closing assets > 0.55 | 1 |

With at least three available signals, the calculation rounds `100 × flagged weight / available weight` to the nearest integer using a half-up calculation for this nonnegative score. High starts at 60 and Moderate at 30. The remaining available scores are Low. Below the coverage requirement, the priority is `Insufficient data`. Additional observations include coursework CFO/PAT below 1, adjusted PAT cash conversion, CFO coverage for debt, current liabilities and estimated CapEx, working-capital days, cash conversion cycle, growth, gross margin before D&A, debt/equity and operating, financial and combined leverage.

### Benford and discrete KS

`analyze_digits()` extracts the first significant digit from the absolute value of each nonzero observed amount. The expected probability for digit `d` is `log10(1 + 1/d)`. It returns counts, observed and expected frequencies, and the cumulative gap at each of nine digits. The KS statistic is the maximum absolute cumulative gap.

Inference requires at least 41 nonzero observations, a magnitude span of at least 100×, and a suitability confirmation. With a suitable sample, SciPy generates 30,000 multinomial vectors with a fixed NumPy seed of 1729 and computes an empirical null for the discrete KS statistic. The p-value uses `(1 + simulations with D >= observed D) / 30001`, allowing a small numerical tolerance. The 5% flag uses `p <= 0.05`. An unsuitable sample can still produce descriptive figures without a p-value. A separate coursework comparator uses three significant digits, rounded reference percentages and `1.36 / sqrt(n)` for its displayed cutoff. The continuous cutoff is not the application’s inferential decision rule.

`digit_history()` scopes annual analyses by case, basis, currency and visible year set. It pools at least two user-confirmed comparable, non-overlapping annual samples with identical population identifier and unit. It rejects identical observation vectors and pools exceeding 20,000 entries. The combined sample must still qualify for inference. Neither annual nor pooled samples are manufactured from statement subtotals.

## 8. End-to-end execution

```mermaid
sequenceDiagram
    actor Analyst
    participant UI as React dashboard
    participant API as FastAPI
    participant ETL as Pandas and mapper
    participant Stage as In-memory staging
    participant DB as SQLite
    participant Calc as Analysis engine
    Analyst->>UI: Select original workbook files
    UI->>API: POST /api/import/workbooks/preview?stage=true
    API->>ETL: Read sheets and detect annual blocks
    ETL-->>API: Parsed blocks and proposals
    API->>Stage: Retain parsed blocks by upload ID
    API-->>UI: Upload ID and mapping proposals
    Analyst->>UI: Review fields, periods and scope
    UI->>API: POST upload ID and reviewed mapping to /confirm
    API->>Stage: Claim parsed blocks
    API->>ETL: Validate mapping and normalize cells
    API->>DB: Merge reviewed case in a transaction
    DB-->>API: Saved company inputs
    API->>Stage: Consume ID and remove staged data
    API-->>UI: 201 saved-case summary
    UI->>API: GET saved cases and selected case detail
    API->>DB: Read company inputs
    API->>Calc: Group, match periods and compute evidence
    Calc-->>UI: Ratios and diagnostics via API
    Analyst->>UI: Inspect or download evidence
    UI->>API: GET scoped CSV or XLSX export
    API->>Calc: Recompute selected history
    API-->>UI: Download attachment
```

For CSV or manual entry, the entry point changes but the persistence and analysis layers remain the same. For Benford, the user supplies a distinct reviewed population via JSON or file import. `Repository.set_sample()` stores it independently of statement calculation. The ranged digit endpoint uses the requested years to select populations and rerun pooling eligibility. A full case export can include an unassigned sample with blank scope.

### Revision history request

```mermaid
sequenceDiagram
    actor Analyst
    participant UI as app/revisions.tsx
    participant API as FastAPI
    participant Store as Repository.revision_page
    participant DB as SQLite snapshot
    participant Audit as backend/audit.py
    Analyst->>UI: Choose series and fiscal year
    UI->>API: GET revision page with optional cursor
    API->>Store: Read one bounded page
    Store->>DB: Select latest matching IDs and join current statements
    DB-->>Store: Archived and current payloads without digit arrays
    Store-->>API: Statements and original archive timestamps
    API->>Audit: Compare canonical amounts, provenance and warnings
    Audit-->>UI: JSON page and older-page cursor via API
    Analyst->>UI: Download current page
    UI->>API: GET revision export with the same filters
    API-->>UI: CSV attachment
```

The audit reader is similar to a dimension lookup over archived facts. It uses the existing composite scope index, joins at case, basis, currency and fiscal year, then reports differences against the current saved version. It preserves the archive payload and original timestamp. Changes carry no risk score and an archive does not show whether an issuer published a restatement. The audit app has no deletion or restoration action. [Audit API, comparison policy and benchmark](docs/phase-1.3E-audit-performance.md)

### Phase 1.2 source and model contract

Moneycontrol's workbook review uses the same upload components and routes. The deterministic profile in `backend/moneycontrol.py` requires recognized signatures with usable annual amounts. A blank supplemental heading therefore loses to a populated numeric row, including a row containing reported zeros. `direct_case()` records financial inputs and separately captures source observations from the original lines. `store.merge_period()` merges complementary canonical fields and refreshes observations for the incoming statement family. Phase 1.3A stores the period-level data in `financial_statements`.

Each statement can include `observations` and a `market_equity` record with `value`, `as_of` and `source`. Each case has optional sector, `company_type` and `altman_variant`. Old rows read with defaults. The application requires re-import for raw rows omitted by older versions.

The analysis API adds per-period `financial_inputs`, `beneish.status` and `altman`, with explicit missing fields, available source cells, formulas and period scope. Case detail omits the bulk raw statement observations. They are read when the separate digit route is called. Exports include reported and derived amounts, Altman ratios, and transaction digit results.

```http
GET /api/cases/Listed%3ATCS/statement-digits?synthetic=false&series=Consolidated%3AINR&statement=Balance%20sheet&start=2026&end=2026
```

The response contains the population type, reporting basis, currency, years, file list, included count, exclusion counts, nonzero magnitude range and source entries. `result.digits` contains observed and expected frequencies and cumulative gaps, while `result.statistic` holds the descriptive distance. For these financial line items, `result.suitable` is false and `result.p_value` and `result.flagged` are null. Sparse or incompatible populations can have a null `result`. The transaction workflow continues through the existing digit routes.

`backend/analysis.py::altman()` checks explicit issuer applicability, computes every available annual ratio, and returns a score only when the selected variant has all inputs. The three variants differ in EBIT, X4, sales turnover and cutoff treatment. Refer to the [financial methodology](docs/financial-methodology.md) for the full formulas and [Phase 1.2 validation](docs/phase-1.2-validation.md) for fixture coverage.

`backend/exports.py::export_case()` emits the same long-form columns to CSV and one XLSX worksheet named `Financial Analysis`. Record types include model and weighted-review summaries, ratios, mapped statement inputs, validation messages and digit observations. Rows carry current filing and available prior filing, period, basis and currency. Evidence rows can include file, sheet, cell, source label, unit and raw input. CSV uses a UTF-8 BOM and Excel adds filters and frozen panes. The separate screener CSV in `app/api.ts::downloadCsv()` exports only the rows in the visible latest-period summary.

### Error behavior and operational diagnosis

| Situation | Behavior in the current code |
| --- | --- |
| Saved or demo case is absent | 404. Make sure the URL has the correct key and `synthetic` mode. |
| Financial conflict with an existing case | 409 from `PeriodConflict`. Review the overlapping values and confirm revision only when appropriate. |
| Invalid mapping, duplicate selected years, malformed numeric input, empty upload, unsupported file or empty analysis range | Generally 422. Upload routes convert known parsing and validation errors to a message. Framework-level validation can return a list of field errors. |
| File over 5 MB or batch over 25 MB | 413. Up to 12 original files are accepted per batch. |
| Mapped fields missing from the underlying exhibit | Ratio outputs remain null and carry the applicable reason. Reconciliation issue and incomplete year warnings surface separately. |
| Browser fetch fails before an HTTP response | The client shows a connectivity error. Check both process ports, matching CORS origin, and the built API URL. |
| Unhandled error such as a database I/O failure | Can surface as a framework 500. There is no application-wide typed error envelope, queue, retry or incident recovery workflow. |

An import is synchronous from the user's perspective. File-processing limits include up to 35 sheets, 320 selected columns, 5,000 financial data rows in the tabular path or worksheet rows in a direct scan, and XLSX checks of 3,000 ZIP entries and 70 MB of declared expanded data. The direct scanner ignores columns outside its supported window. Each digit sample permits up to 20,000 values and the pooled path applies the same bound to the aggregate. Parsing completes before the write transaction. If a write fails, the transaction rolls back the batch. The staged ID remains usable within its original TTL. [Staging error codes and retry behavior](docs/phase-1.3C-staging.md)

## 9. Local setup and process communication

Run from the project root. The default browser origin is `http://127.0.0.1:3000`. The API origin is `http://127.0.0.1:8000`. A browser origin includes scheme, hostname and port, so a port change needs an appropriate CORS allow-list. FastAPI reads comma-separated `FINFORENSICS_CORS_ORIGINS` and allows GET, POST, PUT, DELETE and the Content-Type request header. The defaults include both `localhost:3000` and `127.0.0.1:3000` under HTTP. Commands against local tooling can succeed even if the browser rejects a cross-origin request.

### First-time setup on Windows CMD

```cmd
cd /d E:\AI-Projects\FinForensics-AI
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
npm ci
```

### Backend launch or restart in terminal 1

```cmd
cd /d E:\AI-Projects\FinForensics-AI
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log
```

### Frontend launch or restart in terminal 2

```cmd
cd /d E:\AI-Projects\FinForensics-AI
npm run dev -- --hostname 127.0.0.1 --port 3000
```

Stop existing processes in their own terminals with Ctrl+C before restarting. The dashboard is at `http://127.0.0.1:3000`, Swagger UI is at `http://127.0.0.1:8000/docs`, and the liveness endpoint is `http://127.0.0.1:8000/api/health`. Startup validates the schema and the liveness endpoint reports the running API version. For a different local database, set `FINFORENSICS_DB` in the API terminal before starting Uvicorn. Relative database paths are resolved from the Python working directory.

| Environment variable | Used by | Meaning |
| --- | --- | --- |
| `FINFORENSICS_DB` | FastAPI | Database file, default `data/finforensics.sqlite3` |
| `FINFORENSICS_CORS_ORIGINS` | FastAPI | Comma-separated exact frontend origins |
| `FINFORENSICS_STAGING_TTL_SECONDS`, `FINFORENSICS_STAGING_MAX_UPLOADS`, `FINFORENSICS_STAGING_MAX_BYTES` | FastAPI | Per-process staging limits. Defaults are 900 seconds, eight batches and 64 MiB of estimated parsed data. |
| `NEXT_PUBLIC_API_URL` | Browser bundle | API origin, default `http://127.0.0.1:8000`. This is public configuration and is baked into production bundles. Rebuild when it changes. |
| `FINFORENSICS_STATIC` | `next.config.ts` | Set to `1` for static export to `out/` |
| `NEXT_PUBLIC_BASE_PATH` | `next.config.ts` | Optional path prefix such as a GitHub repository path |

`.env.example` lists the API and frontend defaults. Keep any future private setting in server configuration and outside `NEXT_PUBLIC_*`. The `npm start` script runs `next dev`. For a normal build, a production Node process would use `npm run build` then `npx next start`. A static export needs an HTTP static host.

## 10. Testing and verification

| Suite | Scope |
| --- | --- |
| `tests/test_phase1.py` | Original formulas and review thresholds, nulls and split bases, signed money, digit suitability, CSV and manual Excel paths, SQLite and template round trips |
| `tests/test_phase11.py` | 2, 3, 5, 7, 10, 15 and 61-year series, gaps and window boundaries, reconciliations, vertical and horizontal workbook layouts, unit and currency isolation, duplicate periods, provenance, legacy SQLite payload and archive, annual and pooled digit routes, and case exports |
| `tests/test_coursework.py` | Assignment 1 gross margin checks, Assignment 2 working-capital/cash/leverage figures, both Assignment 3 Beneish results and Benford reconciliation. Tests that need local workbooks skip when the files are unavailable. |
| `tests/test_staging.py` | Temporary upload lifecycle, capacity, concurrent claim, rollback and retry, source provenance and equivalent financial results |
| `tests/test_ai_reports.py` | Report migration and restore, exact reuse, stale inputs, historical citations, damaged records, lease cancellation and expiration, and transactional regeneration |

Phase 1.2 retains the original 35 tests, including the Assignment 3 M-Scores of about −2.6248402491 and −2.1113111704. `tests/test_phase12.py` adds independent cell and calculation reconciliation for six company/basis pairs, synthetic Altman cases, a market equity revision test, and digit selection tests. The Chrome smoke exercise used the original TCS files with an isolated SQLite database and checked the dashboard score, mapping diagnostics, automatic statement digits, and Altman setup state. See the [Phase 1.2 validation report](docs/phase-1.2-validation.md) for test totals and remaining limits. TestClient emits a dependency deprecation warning.

Phase 1.3A passed 66 tests, including the 61 Phase 1.2 tests and the five migration and storage tests in `tests/test_database.py`. The production frontend and live FastAPI passed checks against a migrated SQLite copy. See the [database runbook](docs/phase-1.3A-database.md) for the checkpoint, live migration, query plans and benchmark results.

Phase 1.3C passed 83 Python tests, TypeScript checks and a production frontend build. A live loopback API smoke test verified staged preview and confirmation, replay rejection, source evidence and exports with disposable SQLite storage. [Staging verification and benchmark](docs/phase-1.3C-staging.md)

Phases 1.3D and 1.3E passed 90 Python tests, contract generation and drift checks, TypeScript validation, the production build and disposable-database loopback HTTP checks. No browser or desktop application was used. [Audit and performance verification](docs/phase-1.3E-audit-performance.md)

Phase 1.4 passed 96 Python tests and the Chrome Playwright suite. The four-company workbook reconciliation covers eight reporting scopes and the full staged workflow. Browser tests use a temporary database and ephemeral loopback ports. The phase also validates the SQL archive integrity and records current benchmarks and the reproducible source checkpoint. [Phase 1.4 validation](docs/phase-1.4-validation.md)

```cmd
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m pip check
npm run api:check
npm test
npm run build
npm run test:e2e
```

`npm test` runs `next typegen && tsc --noEmit`. It has no browser test runner. `.github/workflows/test.yml` defines backend and frontend CI jobs on push and pull request. Private-workbook coverage requires that the files be available locally. Use fake examples for public tests.

## 11. Security, scalability and production operation

### What is in the code today

- Local commands bind both services to loopback. The API requires a local peer on all routes, rejects proxy headers and checks Host and browser write origins. The single operator has workspace access through the UI and direct API. Domain scope checks bind the evidence, source and report identities. Authentication and tenant authorization are outside the local trust model.
- Imports check types, numeric values, payload counts and bounded workbook structure. FastAPI limits each request to 26,000,000 bytes including framing. Pydantic models define canonical data shapes. SQL parameters bind IDs and payloads. Ordered aliases and explicit user confirmation reduce accidental scope mixing.
- CSV and XLSX exports guard formula-like string prefixes. Input files are parsed locally. Raw uploaded financial files are not preserved as files, but normalized data, provenance, prior statements and submitted digit amounts remain in the local database. The SQLite file is not application-encrypted.
- Git ignores `references/`, `*.sqlite*`, and local `.env*` files except `.env.example`. Keep custom data paths outside web assets and review the exact release inventory. Hosted generation is separately consent-gated and disabled by default.

### Current bottlenecks

- The staged original-workbook route parses once. Preview still incurs the full Pandas parse and holds parsed blocks for review in one API process. Staged IDs cannot move between workers or survive restart. Temporary request and parser allocations add to the retained staging budget. [Phase 1.3C staging guide](docs/phase-1.3C-staging.md)
- Case lists still scan indexed period keys to choose the default series. Full case detail reconstructs all statement inputs and can load large sample vectors because the API includes statistical results. SQLite permits one writer at a time per file. The revision table grows without retention tooling. [SQLite guidance on deployment and concurrency](https://sqlite.org/whentouse.html)
- Per-process LRU caches bound serialized responses, period and digit results, and simulated null distributions by count and payload size. A new process needs its own warm-up. Saved-case requests still read SQLite snapshots for freshness, and exports still render their documents. Adding workers consumes additional memory and does not remove SQLite's write serialization. [Phase 1.3B caching guide](docs/phase-1.3B-caching.md)
- Exact alias matching has predictable behavior and limited coverage for unseen financial formats. Missing fields require analyst judgment or stay unavailable. Tests exercise long histories and file fixtures. Concurrent capacity and service-level targets remain unmeasured.

### Cloud options and production measures — future designs

| Option | Fit and trade-off |
| --- | --- |
| GitHub Pages or another static asset host + separately hosted HTTPS FastAPI | Closest to the existing workflow. The static artifact contains the UI and public API URL. The Python app, data and access controls must live elsewhere. A public, read-only synthetic demo would need explicit backend controls that currently do not exist. [GitHub Pages workflows](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages) · [Next.js static exports](https://nextjs.org/docs/app/guides/static-exports) |
| Single Linux VM or container host + reverse proxy and persistent disk | Keep one API instance and SQLite on local persistent storage. The same HTTPS origin could serve the UI. Start with an access gateway, dedicated service user, tested database backups and restore, process supervision, and separate nonproduction storage. Same-origin proxying would require a compatible frontend API URL/build and route configuration. [FastAPI deployment concepts](https://fastapi.tiangolo.com/deployment/concepts/) |
| Managed Python/container service with a persistent volume | A small private pilot could use one instance and place `FINFORENSICS_DB` on the mounted volume. For example, Render’s persistent disk is attached to one service instance, which limits horizontal replicas and deployment options. Ephemeral container storage loses local database changes. [Render persistent disks](https://render.com/docs/disks) |
| Scaled multiuser deployment | Move cases and revisions to a managed relational store such as PostgreSQL with migrations, ownership columns and indexed period metadata. Consider object storage for deliberate source-file retention and a job worker/queue for imports and analysis. This changes the repository and operating model. No such components are delivered. |

The former Pages workflow has no deployment job or permissions. Backend and frontend start only in local operator mode. Protected hosted and synthetic public modes require separately reviewed and tested boundaries. [Phase 3.0 runbook and release gates](docs/phase-3.0-security-release-readiness.md)

Phase 3.0 is checkpointed at `9703f3912d24761c0c37a30971f15db3916ca105` with both private CI jobs passing. The Phase 3.1A launcher creates a dedicated v8 synthetic workspace, starts the loopback production app with hosting disabled and preserves its reports across restarts. The Windows headless release check passed. Publication and any cloud target remain separate approval decisions. [Local release guide](docs/phase-3.1A-local-release.md)

The local competition implementation is frozen at private checkpoint `fd040260374bf1536b746333e099d687299ae02a` with both CI jobs passing. The historical register and judge-facing draft are separate private review artifacts. The primary database remains v7 and Packet F stays withheld. The XLRI PGDM Finance capstone continues with independently reviewed empirical work. [Final private release CI (original private CI)](https://github.com/Sabarnna1/FinForensics-AI/actions/runs/49871568028)

For a shared production rollout, design HTTPS termination, identity and authorization for case reads, writes, downloads and digit data. Use a public synthetic-only route or separate demo backend if needed. Apply request limits at the proxy before multipart parsing, suitable timeouts, operational logging without statement contents, rate limits, health/readiness probes, monitoring, storage encryption and recoverable backups. Define a tested cutover and rollback before changing storage. Supply allowed CORS origins and frontend API origin explicitly. Run smoke tests against the built artifact and intended API.

## 12. AI financial interpretation

The optional panel requests local configuration and a budget estimate. Generation uses the selected company, reporting series, fiscal-year range and explicit hosted consent. `backend/brief_evidence.py` separates the compact projection from local workbook and cell provenance. `backend/brief_candidates.py` pre-binds each proposed finding to an intent, report section and exact citations in that scope. `backend/brief_semantics.py` checks comparability and unrounded thresholds and renders the findings from deterministic values.

Groq and the offline mock return ranked candidate IDs. `backend/brief_service.py` validates exact membership, rejects duplicate IDs and withholds the hosted selection when a check fails. Python assembles the brief, including rule-based findings and data limitations. `backend/providers.py` supports `strict_schema` and explicitly configured `json_object` modes. Both use the same local acceptance checks. The service reconciles reserved tokens against reported usage and enforces provider resets separately. The panel shows sanitized diagnostics and can request a labelled deterministic report when hosted generation fails.

`GET /api/ai/status` reports the configured mode and report-history availability. `POST /api/cases/{key}/ai-brief/budget` estimates the request locally. With schema v2, `POST /api/cases/{key}/ai-brief` can reopen an exact stored result, and `/ai-brief/regenerate` requests a new version. `/ai-brief/fallback` builds or reopens a deterministic report without invoking a provider. Credentials belong in the ignored server `.env`.

`backend/report_service.py` computes exact reuse identities and freshness for accepted payloads. `ReportStore` in `backend/store.py` persists validated briefs and cited source snapshots, separate from the financial facts and computation caches. `app/ai-analyst.tsx` uses the generated contracts for paginated history, reopening, regeneration and confirmed local deletion. The saved v7 report tables remain empty. On a disposable copy, one authorized Groq request for Adani Enterprises Consolidated INR FY2025–FY2026 passed structured output, deterministic financial reconciliation, citation checks, exact reuse and restart reopening. A separately approved Infosys Consolidated INR FY2024–FY2026 request passed the same technical checks. The two version-1 reports remained isolated and reopened without new inference at desktop and 390 px in Chrome. Independent claim and database/privacy review remain open. Live regeneration is untested. [Phase 2.3A.1 acceptance and documentary transport handoff](docs/phase-2.3A.1-financial-groq-acceptance.md) · [Report guide and Codex Evidence Pack](docs/phase-2.0-llm.md#phase-202--saved-financial-reports) · [V6 verification](docs/phase-2.2A-chunking.md#authorized-saved-v6-checkpoint)

The B.1 calculation and report projections carry the dated-period policy when exact fiscal dates are present. Optional cash-flow and receivables disclosures stay part of the local statement and audit record. A before/after replay reopened a synthetic report saved by the prior checkpoint with its exact evidence and no provider call. Tests also cover staleness from a changed predecessor and preservation of compatible reports after an evidence-only edit.

B.2 attaches a versioned comparison to the existing REC evidence fact only when the positive descriptive lead qualifies. The report's evidence and candidate fingerprints then reflect the new question. Previously saved reports remain readable, and unaffected scopes retain exact reuse. [B.2 report integration](docs/phase-2.0.3B.2-receivables-comparison.md#current-hld-and-lld-supplement)

The final review bound cache hits to the stored case, range and mode as well as the identity digest. Report history verifies the stored payload for each listed version. Unreadable versions remain available for local deletion. A cancellation during lease acquisition releases any lease acquired by that request. Report generation finishes its freshness read before committing the new version. The saved v1 database passed integrity and foreign-key checks. A disposable copy passed WAL-aware migration, idempotent rerun, repeated v2 startup, failed-DDL rollback and restoration, with matching financial results across every saved series. [Migration and acceptance instructions](docs/phase-2.0-llm.md#migration-and-recovery)

The authorized migration retained two companies, 92 statements and 46 revisions. Both INR reporting bases retain their FY2004–FY2026 coverage, and the four deterministic series matched the pre-migration results. SQLite integrity passed with zero foreign-key violations. The pre-v2 backup independently restored to a disposable v1 file. FastAPI and the production Next.js dashboard started against the saved database with inference disabled and showed empty report history. Both report tables remained empty. [Migration evidence and hosted acceptance walkthrough](docs/phase-2.0-llm.md#authorized-saved-database-migration)


See the [competition publication provenance](docs/publication-provenance.md) for the privacy-preserving history transfer and how to interpret historical CI references.
