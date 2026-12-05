# FinForensics AI

**Read Between the Balance Sheets.**

FinForensics AI is a local forensic research workspace for Indian listed companies and IPO candidates. It maps financial workbooks to comparable annual statements, calculates deterministic forensic screens, and traces results to the underlying inputs. Phase 1.4 validated the quantitative workflows. Phase 2.0.1B adds opt-in AI interpretation with citation and financial claim checks. [Release validation](docs/phase-1.4-validation.md) · [AI interpretation](docs/phase-2.0-llm.md)

## Run on Windows CMD

Use Python 3.13 and Node.js 22 or 24. Run these commands from the repository root. In a new checkout, install dependencies once.

```cmd
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
npm ci
```

Start the API in the first CMD window.

```cmd
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Start Next.js in the second CMD window.

```cmd
npm run dev -- --hostname 127.0.0.1 --port 3000
```

To restart, press Ctrl+C in each running CMD window and run its command again. Existing cases load from the same database. Defaults work without an environment file. Copy `.env.example` to `.env` if the database path, API URL, or CORS origins need to change.

| Service | Address |
| --- | --- |
| Dashboard | http://127.0.0.1:3000 |
| API documentation | http://127.0.0.1:8000/docs |
| API health | http://127.0.0.1:8000/api/health |

## Import and analyze

1. Open **Add financials → Original workbooks**. Use **Choose Excel Files** or drop unmodified XLSX or XLS files for one issuer. Profit and loss, balance sheet, and cash flow can be selected together. You can add or remove individual files before saving. Changing the file list refreshes the suggested mappings and requires confirming the selection again.
2. Review the suggested mappings. Each field offers the original sheet row or column label as an option. Select one period when a worksheet presents original and restated columns for the same year. Unmapped figures stay missing. Save within 15 minutes by default. If the preview expires or the API restarts, use **Preview selected files again** and review the new mapping.
3. Open the saved company. Pick the reporting series, the historical range, and the review year. A preset is enabled when all years in its trailing window are present. **All** and **Custom** can span gaps. A visible FY can retain its preceding-year comparison when the comparison year is outside the selected display range.
4. Use **Year-wise review** for flags, **Mapping diagnostics** for available, missing and derived inputs, and **Historical signals** for trends. Expand any Beneish component to inspect its required inputs by year. Unavailable observations appear as chart gaps. The **Financial interpretation** panel explains reported zeros and negative book equity separately from calculation status and scoring. Sector is optional and helps interpret the context.
5. **Benford & KS** previews automatic Moneycontrol statement samples after import. Choose a statement family and one year or the selected range. Those samples show descriptive frequencies and KS distance. For inference, submit a separate, independently reviewed transaction sample and confirm suitability. Use consistent population identifiers and units for eligible annual pooling.
6. For Altman, use **Add or edit fiscal years** to confirm issuer type and model. Supply separately identified retained earnings. Public manufacturing variants also need dated market equity in the same currency as the case, entered in crore. The dashboard lists missing inputs.
7. Download the selected range in CSV or Excel, export the complete case, or append fiscal years. Re-import the original Moneycontrol workbooks under the same universe and symbol to recover mappings or statement digit observations from cases saved before Phase 1.2.
8. On a saved company, open **Revision history** to compare an archived statement with its current saved figures, provenance and warnings. Filter by year and reporting series. Download the visible audit page as CSV. An archived update does not confirm an issuer restatement.

### Supported inputs

| Input | Behavior |
| --- | --- |
| Moneycontrol Excel | Uses a dedicated profile for Balance Sheet, Profit & Loss and Cash Flow originals. Keep the normal **Original workbooks** upload flow. The profile uses populated annual amount rows, keeps separate reporting series and excludes Growth % sheets. The 15 local originals, including duplicate downloads, omit currency and units. The app suggests INR crore and asks for confirmation. |
| Screener-style Excel | Detects annual `Report Date` blocks and exact labels such as `Sales`, `Net Profit`, and cash from operating activity. Tested with a generated Screener-style workbook. A native Screener download was absent from the supplied sample folder. |
| Generic Excel | Supports annual periods arranged by rows or columns and multiple recognizable statement blocks. The automatic scan uses known labels. Use **Excel manual mapping** for other layouts, custom labels, or older standard templates. |
| Standard financial templates and CSV | Use one row per fiscal year, reporting basis and currency. Legacy headers still work. Optional `currency`, `unit`, `end_month`, and `restated` columns make assumptions explicit. Append rows for any supported fiscal year. Use `?blank=true` on either financial template endpoint for headers only. |
| Excel reader formats | Uses openpyxl for XLSX and xlrd for binary XLS. The provided source workbooks and automated fixture workbooks were XLSX. Excel cells use cached values, and missing caches remain unavailable. |

Accepted units are base units, thousands, lakhs, millions, crores and billions. Known units normalize to crores of their own currency. The app makes no exchange-rate conversions. Annual identifiers can use ending years, fiscal year ranges, month-year labels or dates. When the source cannot establish that a period is annual, verify it before saving. Files are limited to 5 MB each, up to 12 workbooks per batch and 25 MB combined. These are file-processing limits. Analysis covers the full available history within the fiscal year schema of 1900–2199.

An import adds data by universe, symbol, fiscal year, basis and currency. Matching nonconflicting fields can be combined. A conflicting value or a changed year end requires explicit revision approval. SQLite archives the previous period version.

## Upgrade saved data to Phase 1.3A

Stop any Phase 1.2 API process before opening its database with Phase 1.3A. Install the updated Python requirements. FastAPI initializes a new database or migrates the old database on startup. A legacy migration creates a verified sibling `*.pre-v1-*.sqlite3` backup before changing tables. The following command runs the same migration explicitly and reports its integrity and row counts.

```cmd
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m backend.database migrate data\finforensics.sqlite3
```

Use the actual database path if `FINFORENSICS_DB` points elsewhere. [SQLite schema, backup and recovery guide](docs/phase-1.3A-database.md)

Phase 1.3B needs no database migration. The API starts with empty caches after restart and continues loading the same saved cases. [Cache design and benchmark](docs/phase-1.3B-caching.md)

Phase 1.3C also uses schema version 1. Start one API worker for workbook review. By default it retains up to eight pending batches and 64 MiB of parsed data for up to 900 seconds. The `FINFORENSICS_STAGING_*` settings in `.env.example` override those limits. [Staging API, limits and benchmark](docs/phase-1.3C-staging.md)

Phases 1.3D and 1.3E use the same schema and existing backups. Rerun Python dependency installation and `npm ci` on upgrade to install the pinned contract tooling. [Audit API and Phase 1.3 benchmarks](docs/phase-1.3E-audit-performance.md)

## Verify

```cmd
.venv\Scripts\python.exe -m pytest -q
npm run api:check
npm test
npm run build
npm run test:e2e
```

Backend tests cover arbitrary history lengths, gaps, reporting boundaries, workbook mapping, units, Benford suitability, revisions, legacy persistence, and exports. Coursework and supplied-workbook tests run when the local reference files are available. The workbook import and historical controls make no live financial-data or LLM calls.

The browser suite requires installed Chrome and the original TCS workbooks under `references/sample_imports`. It launches headless and starts disposable loopback servers and a temporary database. The API is intended for localhost and checks browser write origins and local Host names. `FINFORENSICS_CORS_ORIGINS` must include any alternate frontend origin.

See the [Phase 1.2 validation report](docs/phase-1.2-validation.md) for results and instructions to reproduce the private cell-by-cell comparison.

After changing API schemas, run `npm run api:generate` to refresh `docs/openapi.json` and `app/api.generated.ts`. Use `npm run api:export` to export just the OpenAPI schema. Generation works from the repository root without a running API or database. [Contract generation and CI](docs/phase-1.3D-api-contracts.md)

## Project and release

Phase 2.0 adds opt-in AI interpretation through a server-side Groq adapter and an offline mock. The feature is disabled by default. Choose **AI Financial Analyst** on a case to inspect availability and generate a scoped brief after reviewing what would be sent. [Settings, privacy and setup](docs/phase-2.0-llm.md)

The architecture and methodology documentation detail ingestion, persistence, exports, exact FAL formulas and validation. Annual report and prospectus investigation, document extraction, embeddings and retrieval-augmented generation (RAG) are roadmap items. [Architecture](docs/architecture.md) · [Financial methodology](docs/financial-methodology.md) · [Research context](docs/RESEARCH_CONTEXT.md)

The Git snapshot includes source, generated API contracts, dependency manifests, tests and the `.env.example` template. Credentials, local data, uploads, source workbooks and private research are excluded. The app is designed for localhost. The repository also includes an optional manual GitHub Pages workflow for a separately deployed HTTPS API. Repository privacy and Pages visibility are separate settings.
