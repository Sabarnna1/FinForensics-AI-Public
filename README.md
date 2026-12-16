# FinForensics AI

### Read Between the Balance Sheets.

A research-driven financial forensic intelligence workspace for Indian listed companies and IPO candidates. FinForensics AI combines deterministic financial analysis with evidence-constrained AI interpretation to identify reporting concerns, explain their context and guide further investigation.

![Status](https://img.shields.io/badge/status-active%20development-blue) ![Python](https://img.shields.io/badge/Python-3.13-blue) ![Next.js](https://img.shields.io/badge/Next.js-frontend-black) ![FastAPI](https://img.shields.io/badge/FastAPI-backend-009688)

> **Project status:** Local quantitative analysis, reviewed documentary retrieval and integrated investigations are implemented. Integrated synthesis is opt-in and review required. Integrated report storage and PDF export require an explicitly migrated v8 database. The saved workspace remains on v7.

## Why FinForensics AI?

Financial ratios alone cannot establish misconduct. Annual reports and prospectuses contain accounting policies, audit observations, related-party disclosures and explanations that may contextualise financial abnormalities. This project aims to connect those sources while preserving numerical accuracy, provenance and uncertainty.

## Current capabilities

| Capability | Description |
|---|---|
| Financial ingestion | Moneycontrol Excel, generic Excel and CSV with reviewable field mappings |
| Quantitative screens | Beneish M-Score, Altman Z-score variants, earnings quality and historical signals |
| Statistical analysis | Benford digit frequencies and KS analysis; inferential testing requires a suitable reviewed sample |
| Historical analysis | Dynamic fiscal-year ranges, separate reporting series, missing-input diagnostics |
| Receivables investigation | A descriptive comparison of net receivables and net operating revenue growth, including source inputs, a historical trend and eligible investigation questions |
| Financial input safeguards | Optional source-backed cash-flow and receivables facts, exact fiscal dates when disclosed, and reviewed mappings for competing source rows |
| Auditability | Source-cell provenance, archived revisions and CSV/Excel exports |
| AI Financial Analyst | Opt-in Groq interpretation with validated evidence citations and versioned local report history on SQLite v2 |
| Issuer documents | Reviewed PDF upload, private originals, filing versions and publication history on SQLite v3 |
| Native PDF extraction | Bounded page extraction, coverage review and generation activation on SQLite v4 or later |
| Documentary structure | The owner accepted automated Chrome coverage of source-located sections, table identification, raw previews and explicit withholding. Genuine numeric admission is deferred. |
| Lexical document search | The saved database is on verified SQLite v7. Search one scoped filing series for eligible narrative passages in filing-inspection or verified as-of mode, then inspect exact page citations or download the registered original. |
| Optional semantic document search | On a local v7 database, a pinned CPU model ranks the same reviewed narrative by similarity. Lexical search remains the default on the saved v7 database. [Offline setup and acceptance](docs/phase-2.2B-semantic-retrieval.md) |
| Authoritative knowledge | Phase 2.2C is complete for knowledge infrastructure. The D2 panel lists official source links and can search independently signed releases. Zero genuine editions are admitted. Scoped lexical issuer search remains the competition fallback while independent rights and applicability reviews are pending. [D2 admission and fallback](docs/phase-2.2C-authoritative-knowledge.md) |
| Documentary investigation | Review annual-report auditor passages, linked qualifications and exact citations in a source draft. Mock selection is optional. Documentary Groq transport is off by default and requires exact packet consent in a controlled acceptance environment. Regulatory interpretation remains withheld. [Documentary workflow](docs/phase-2.3A.2-documentary-groq.md) |
| Business disclosures | Review issuer-disclosed business risks and management-reported highlights as separate objectives. See possible risks, reported events, forecasts and qualifiers in their exact source context. [Business disclosure workflow](docs/phase-2.3B-business-disclosures.md) |
| Integrated investigation | Bind deterministic financial evidence and reviewed filing excerpts to a compatible issuer, series and exact period. Prepare a source-only report, preview consented analytical leads and use v8 review history and offline PDF export. [Phase 2.4 workflow and gates](docs/phase-2.4-integrated-investigation.md) |
| Source metadata and reconciliation | Review detected workbook periods and source-linked suggestions from an activated PDF extraction. Compare the financial period with a reviewed filing and continue with financial-only evidence if they cannot yet be reconciled. [Metadata workflow](docs/phase-2.4E-metadata-reconciliation.md) |
| Reproducible evaluation | Run five frozen synthetic cases, compare lexical and pinned semantic retrieval, and open saved source-only reports and offline PDFs with disposable storage. [Evaluation and demo](docs/phase-2.5-evaluation.md) |
| Engineering | SQLite persistence, bounded caches, staged workbook imports and generated API contracts |

## Architecture

```mermaid
flowchart TD
    U[User] --> F[Next.js dashboard]
    F <-->|REST API| B[FastAPI backend]
    B --> I[Workbook ingestion and mapping]
    I --> D[(SQLite)]
    D --> Q[Deterministic financial engine]
    Q --> E[Scoped evidence ledger]
    E --> L[Groq LLM - opt-in]
    L --> V[Structured output and claim validation]
    V --> F
    Q --> F
    F --> P[Reviewed issuer PDF upload]
    P --> S[Private original files and filing registry]
    S --> D
    S --> X[Bounded native page extraction]
    X -.-> R[Hybrid retrieval - planned]
    K[Curated accounting knowledge - planned] -.-> R
    R -.-> E
```

Python owns financial calculations. The LLM interprets verified financial evidence. Local lexical search surfaces narrative disclosures, with page provenance and explicit coverage limitations. Documentary LLM interpretation and curated guidance remain future work. [Phase 2.2A search and migration guide](docs/phase-2.2A-chunking.md)

## Research programme

Eight research workstreams guide the next development stages:

| Workstream | Intended contribution |
|---|---|
| 01 — Quantitative models | Verified formulas, assumptions and model applicability |
| 02 — Earnings quality | Financial warning signals and alternative explanations |
| 03 — Qualitative forensics | Documentary investigation rules and evidence requirements |
| 04 — Governance and related parties | Auditor, promoter and related-party analysis |
| 05 — Indian accounting standards | Accounting and regulatory applicability |
| 06 — Regulatory case studies | Point-in-time historical evaluation datasets |
| 07 — AI and RAG | Document processing, retrieval, architecture and deployment |
| 08 — Hybrid model validation | Comparative evaluation of quantitative, documentary and hybrid approaches |

Research findings must be verified and consolidated before implementation. Historical outcome labels will be isolated from investigation inputs to reduce look-ahead bias; pretrained model knowledge remains a separate evaluation limitation.

## Technology stack

| Layer | Technology |
|---|---|
| Frontend | Next.js, React, TypeScript, Tailwind CSS, Recharts |
| Backend | Python, FastAPI, Uvicorn |
| Financial processing | pandas, NumPy, SciPy, openpyxl, xlrd |
| PDF structure | pypdf in a bounded worker process |
| Persistence | SQLite |
| AI inference | Groq, server-side adapter; offline mock for isolated testing |
| Validation | Pydantic, pytest, generated OpenAPI/TypeScript contracts |
| Version control | Git, GitHub Actions |

## Getting started (Windows CMD)

For a local judging walkthrough, use the [synthetic competition release setup](docs/phase-3.1A-local-release.md). It builds and starts both services with its own disposable v8 workspace.

Prerequisites: Python 3.13, Node.js 22 or 24, Git.

```cmd
git clone https://github.com/Sabarnna1/FinForensics-AI.git
cd FinForensics-AI
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
npm ci
```

Start the backend in one CMD window:

```cmd
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log
```

Start the frontend in another CMD window, from the repository root:

```cmd
npm run dev
```

| Service | Local URL |
|---|---|
| Dashboard | http://127.0.0.1:3000 |
| API documentation | http://127.0.0.1:8000/docs |
| Health check | http://127.0.0.1:8000/api/health |

The repository is private and cloning requires authorised access. The supported release uses a single trusted local operator and loopback-only services. Hosted inference is off by default and source-only investigation needs no API key. See the [security, startup and recovery runbook](docs/phase-3.0-security-release-readiness.md) and the [synthetic demonstration](docs/phase-2.5-evaluation.md#start-the-disposable-demonstration). The [AI setup guide](docs/phase-2.0-llm.md) explains separate provider configuration and consent. Keep credentials local.

## Analysis workflow

1. Open **Add financials → Original workbooks** and upload one issuer's financial workbooks.
2. Review mappings, units, fiscal periods and reporting basis. Confirm the import within the staging window (15 minutes by default).
3. Select the reporting series, historical range and review year.
4. Inspect financial signals, mapping diagnostics and source provenance. Review blanks, invalid amounts and formulas without cached values separately from reported zero. Add exact fiscal dates or use **Optional documented inputs** for a verified disclosure.
5. For Altman, confirm issuer type and model, and provide separately identified retained earnings and market equity where required.
6. Review Benford descriptive results. Supply an independently reviewed suitable transaction sample for inferential testing.
7. Optionally generate an AI brief after reviewing the evidence-sharing consent.
8. Export results and inspect revision history as needed.

Workbook limits: 5 MB per file, 12 workbooks per batch, 25 MB combined. Original Moneycontrol XLSX workflows have been tested; native Screener downloads and binary XLS source files have not been independently validated against supplied originals. Currency conversion is not performed.

For the original PDF workflow, select **Documents** on a saved case. Confirm the legal issuer, stage the original and register the reviewed filing. Registry features require v3 or later. Select **Extract native text** on v4, then inspect physical pages and coverage before choosing whether to activate the generation. A page can contain visible content even when native text is unavailable. Existing databases require explicit owner-authorized migration. [Document walkthrough](docs/phase-2.1A-document-registry.md) · [Disposable owner acceptance](docs/phase-2.1B-native-extraction.md#owner-acceptance-on-a-disposable-database) · [V4 migration and restore](docs/phase-2.1B-native-extraction.md#explicit-migration-and-restore)

The saved database completed the v6 upgrade with independent restoration of the pre-v6 backup and parity across all four financial reporting series. Phase 2.2A automation exercised genuine Infosys narrative search and exact source citations on disposable databases. Only the reviewed eligible passages are searchable, so a no-match result cannot establish whether the original contains a disclosure. [Saved migration and recovery](docs/phase-2.2A-chunking.md#authorized-saved-v6-checkpoint) · [Browser acceptance and timings](docs/phase-2.2A-chunking.md#final-local-regression-and-browser-acceptance)

## Testing and reproducibility

```cmd
.venv\Scripts\python.exe -m pytest -q
npm run api:check
npm test
npm run build
npm run test:e2e
```

The initial repository audit reported 157 passing Python tests, dependency and contract checks, a successful production build, and isolated desktop/mobile browser tests. These are historical development results, not a guarantee of future runs or financial detection accuracy. Some tests require private coursework or original financial workbooks excluded from Git; the browser suite requires Chrome and original TCS workbooks under `references/sample_imports`.

After changing API schemas, run `npm run api:generate`. For existing databases, consult the migration guide before upgrading.

## Roadmap

- [x] Financial workbook ingestion and deterministic forensic screens
- [x] Historical analysis, provenance, revisions and exports
- [x] Database and performance optimisation
- [x] Opt-in AI interpretation and structured claim validation
- [x] Add local financial report history, exact reuse and explicit regeneration
- [x] Migrate the saved database to schema v2 and verify financial payload preservation
- [x] Migrate the saved database to schema v3 and verify the pre-migration backup and financial parity
- [x] Add the financial field and validation foundation
- [ ] Complete representative hosted AI acceptance
- [x] Add the approved receivables growth comparison and evidence-grounded lead
- [ ] Verify and consolidate research methodologies
- [x] Register original annual report and prospectus PDFs with version and publication history
- [x] Extract native PDF text with traceable physical page provenance
- [x] Migrate the saved database to schema v4 and verify restore and financial parity
- [x] Browse classified sections and table candidates, inspect exact source spans and verify synthetic numeric review in disposable v5 databases
- [x] Migrate the saved database to schema v5 and verify independent restore and financial parity
- [x] Add scoped lexical narrative search with exact citations and migrate the saved database to schema v6
- [ ] Validate genuine financial table reconstruction and numeric admission after the competition
- [x] Optional local document embeddings and exact source citations
- [x] Signed authoritative knowledge infrastructure and applicability-gated retrieval
- [ ] Independently approve and admit genuine D2 editions
- [ ] Evaluate optional hybrid retrieval
- [ ] Research-backed hybrid forensic investigations
- [ ] Point-in-time historical evaluation and comparative benchmarks
- [ ] Secure public beta with authentication, isolation and resource limits

## Documentation

- [Architecture](docs/architecture.md)
- [Financial methodology](docs/financial-methodology.md)
- [Financial foundation and current architecture walkthrough](docs/phase-2.0.3B.1-financial-foundation.md)
- [Receivables comparison, admission decisions and current walkthrough](docs/phase-2.0.3B.2-receivables-comparison.md)
- [Document registry, version history and v3 migration](docs/phase-2.1A-document-registry.md)
- [Native PDF extraction, review and explicit v4 migration](docs/phase-2.1B-native-extraction.md)
- [Source-located structure, table review and disposable v5 walkthrough](docs/phase-2.1C-document-structure.md)
- [Section-aware chunking, lexical retrieval, citations and saved v6 recovery](docs/phase-2.2A-chunking.md)
- [Local semantic retrieval, evaluation and disposable v7 migration](docs/phase-2.2B-semantic-retrieval.md)
- [Research context](docs/RESEARCH_CONTEXT.md)
- [Database migration and recovery](docs/phase-1.3A-database.md)
- [Caching and performance](docs/phase-1.3B-caching.md)
- [Workbook staging](docs/phase-1.3C-staging.md)
- [UI controls, source uploads and filing chronology](docs/phase-2.4D-ui-standardization.md)
- [API contracts and CI](docs/phase-1.3D-api-contracts.md)
- [Audit and performance](docs/phase-1.3E-audit-performance.md)
- [Real-company release validation](docs/phase-1.4-validation.md)
- [AI configuration and privacy](docs/phase-2.0-llm.md)

## Responsible use and privacy

FinForensics AI is a research and decision-support tool, not an audit opinion, fraud determination, investment recommendation or substitute for professional judgement. Warning signals indicate areas for further investigation; they do not establish intent or misconduct. Model applicability, missing evidence and legitimate alternative explanations matter.

The current application is intended for localhost. AI calls are opt-in and send scoped financial evidence to the configured provider. Raw workbooks, credentials, local databases and private research materials are excluded from the repository. Public hosting requires additional security, storage and privacy controls. Do not expose the current local API directly to the internet.

## Project author

**Sabarnna Sen** — data engineering and finance research.

The project is under active development. Public licensing and contribution terms will be decided before an open-source release.
