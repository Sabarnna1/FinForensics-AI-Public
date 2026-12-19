# FinForensics AI

### Read Between the Balance Sheets.

A research-driven financial forensic intelligence workspace for Indian listed companies and IPO candidates. FinForensics AI combines deterministic financial analysis with evidence-constrained AI interpretation to identify reporting concerns, explain their context and guide further investigation.

> **Competition MVP.** The local release runs the production application on synthetic inputs with a dedicated SQLite v8 workspace. Hosted inference is disabled and no Groq API key is required. The competition build is feature-frozen while the XLRI PGDM Finance capstone continues.

[Live anonymous demo](https://adventurous-endurance-production-933ea08b.up.railway.app) · [Published GitHub Release](https://github.com/Sabarnna1/FinForensics-AI-Public/releases/tag/v1.0.0-competition) · [Download runnable ZIP](https://github.com/Sabarnna1/FinForensics-AI-Public/releases/download/v1.0.0-competition/FinForensics-AI-v1.0.0-competition-source.zip) · [SHA-256 checksum](https://github.com/Sabarnna1/FinForensics-AI-Public/releases/download/v1.0.0-competition/FinForensics-AI-v1.0.0-competition-source.sha256)

**Public CI** · [Permanent release](https://github.com/Sabarnna1/FinForensics-AI-Public/actions/runs/50110401835) · [Hosted backend and frontend](https://github.com/Sabarnna1/FinForensics-AI-Public/actions/runs/50487669573) · [Hosted Docker build and acceptance](https://github.com/Sabarnna1/FinForensics-AI-Public/actions/runs/50487669563)

[Competition repository and historical verification](docs/publication-provenance.md)

## Choose a competition walkthrough

| Capability | Permanent Windows release | Anonymous Railway demonstration |
|---|---|---|
| Access and storage | Localhost with a dedicated SQLite v8 workspace and five synthetic cases | Start without an account or invitation. Workspaces are isolated and temporary. |
| Financial inputs | Supported Excel workbooks, CSV and manual entry | CSV and manual entry |
| Financial screening | Deterministic screening | Deterministic screening |
| Documentary evidence | Reviewed annual-report PDFs, bounded native extraction, lexical retrieval and optional local semantic retrieval | Documentary upload, extraction and retrieval are disabled |
| Reports | Financial-only and integrated investigations with offline PDF export | Financial-only investigations with PDF download |
| AI | Source-only by default. Optional Groq calls require configuration and consent. | Groq inference is disabled |

### Using the Railway demonstration

Click **Start investigation**. Use synthetic or non-confidential inputs only. The demo has **two workspace slots**. If both are occupied, retry after one closes or expires. Sessions expire after **20 minutes of inactivity** or **60 minutes total**. Download reports before expiry and use **Delete workspace** when finished. Closing the tab leaves the workspace active until it expires. Hosted Excel imports, annual-report PDF uploads and Groq inference are disabled. The permanent ZIP contains the complete judging walkthrough and is the fallback when trial hosting is unavailable.

## Run the competition demo on Windows

Install Python 3.13 and Node.js 20.9 or newer. Node.js 24 was used for release verification. Extract the source ZIP to a clean directory and run these commands from that directory.

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd ci
.venv\Scripts\python.exe -m scripts.local_release
```

If the Windows `py` launcher is unavailable, use `python -m venv .venv` after confirming that `python --version` reports Python 3.13. If Python 3.13 is outside your PATH, invoke its installed `python.exe` by its full path with `-m venv .venv`. Then run the remaining commands above.

Open [the local dashboard](http://127.0.0.1:3000) after both services are ready. Ports 3000 and 8000 must be free. The launcher builds the production frontend and initializes the synthetic v8 workspace on first launch. Keep its terminal open. Press Enter or Ctrl+C there to stop both services. Relaunch from the same directory to reopen saved reports.

The five **My cases** entries are synthetic. Financial calculations, original PDF storage, native extraction, retrieval, report generation and persistence run in the actual application.

| Synthetic case | What to inspect |
|---|---|
| Kestrel Fabrication | Profit and cash-flow divergence |
| Serein Assembly | Inventory growth and competing explanations |
| Fenwick Components | Leverage and a conditional refinancing disclosure |
| Lark Office Systems | An audit qualification and its evidence scope |
| Briar Tools | Incompatible filing period and financial-only fallback |

1. Open **My cases → Synthetic Eval Fenwick Components** and compare FY2025 with FY2026.
2. In **Documents**, open the synthetic FY2026 report and search for `refinancing debt repayment`. Open the passage to inspect its source.
3. In **Integrated Investigation**, select the reviewed FY2026 filing and prepare the evidence. Open saved report version 1, confirm synthetic export permission and select **Download report PDF**.
4. Open **Synthetic Eval Briar Tools** and select the older filing to see why the application withholds incompatible documentary evidence.

[Release setup and walkthrough](docs/phase-3.1A-local-release.md) · [Security and recovery runbook](docs/phase-3.0-security-release-readiness.md)

## Why FinForensics AI?

Financial ratios alone cannot establish misconduct. Annual reports and prospectuses contain accounting policies, audit observations, related-party disclosures and explanations that may contextualise financial abnormalities. This project aims to connect those sources while preserving numerical accuracy, provenance and uncertainty.

## Local application capabilities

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
    X --> R[Scoped lexical and optional semantic retrieval]
    R --> E
    E --> T[Versioned integrated report and offline PDF]
```

Python owns financial calculations. Local retrieval surfaces eligible passages with page provenance and coverage limitations. The competition launcher uses lexical retrieval and source-only interpretation. Optional hosted synthesis requires consent, validation and review. The authoritative knowledge infrastructure admits independently signed material. No genuine editions are admitted. [Search and migration guide](docs/phase-2.2A-chunking.md)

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

## Local analysis workflow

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

The frozen runnable release at `b87d19bdc5280de282b7741b566d643e4724568b` passed **517 backend CI tests**, with 9 skipped and 2 warnings. Its frontend checks and eight separate headless release checks passed. The deployed hosted checkpoint at `3b34d59f8b3123b48348aa38638b1929f7be1fdf` passed **531 backend CI tests**, with 9 skipped and 2 warnings. Frontend and Docker acceptance passed for that checkpoint. The original private CI remains historical evidence. The public runs above verify the privacy-normalized release and hosted checkpoints.

Some development tests use private coursework or workbooks excluded from Git. The five-case release demonstration is self-contained after installation.

In the [bounded synthetic evaluation](docs/phase-2.5-evaluation.md), **86/86 eligible synthetic financial calculations reconciled**, documentary coverage was 5/7, and integrated coverage was 4/6. Semantic retrieval returned unrelated candidates on all five negative queries. Application validation withheld both hosted drafts, and preliminary review found zero grounded and useful leads across nine generated leads. The evaluation establishes no fraud-detection accuracy or independently validated analytical superiority.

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
- [x] Publish the permanent runnable ZIP and checksum at the frozen competition tag
- [x] Validate the Docker build and deploy the bounded Railway demonstration
- [x] Isolate temporary workspaces with expiry and deletion
- [x] Verify anonymous CSV-to-report access and graceful handling when both slots are in use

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

**Local release.** The competition launcher binds to localhost and runs in source-only mode. Optional AI calls send scoped financial evidence to the configured provider after explicit consent. Keep credentials outside Git and the local API on loopback. Raw workbooks, local databases and private research materials are excluded from this repository.

**Public Railway demo.** Upload only synthetic or non-confidential data. The demo stores workspace data temporarily on Railway, isolates workspaces and disables hosted inference. Download any needed reports before workspace expiry or deletion. The public demo is capacity-limited and designed for the competition walkthrough.

## Project author

**Sabarnna Sen** — data engineering and finance research.

The published competition release is an engineering milestone for the continuing academic capstone. Publication and software licensing are separate decisions.
