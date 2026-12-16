# Phase 2.0 architecture

## Data flow

```text
Next.js dashboard
  -> FastAPI import preview -> Pandas readers -> proposals and temporary parsed batch
  -> upload ID + reviewed mapping -> staged cell lookup -> scope, unit and date validation -> SQLite
  -> per-series financial history -> FAL rules and NumPy/SciPy digit analysis
  <- case evidence, chart observations, CSV and XLSX exports
  -> audit scope and cursor -> revision index -> archived versus current comparison
  <- revision page and CSV download
```

`app/workbook.tsx` handles multi-file proposals and analyst review. `app/entry.tsx` retains manual entry, CSV and explicit Excel mapping, and accepts independent Benford populations. `app/page.tsx`, `app/history.tsx`, and `app/evidence.tsx` render the historical filters, Recharts graphs, yearly flags, and source cells.

Phase B.1 adds optional documented financial inputs and exact fiscal dates to entry, source inspection, audit and exports. The versioned walkthrough describes current HLD, LLD and AI integration alongside the field definitions and admission decisions. [Financial foundation walkthrough](phase-2.0.3B.1-financial-foundation.md)

Phase B.2 projects the existing receivables growth difference as a separate descriptive observation in each detail period. The Python eligibility check uses the same canonical amounts and B.1 period comparator. It checks reporting scope, recorded vintage conflicts and source reconciliation before exposing a lead. The dashboard, trends and exports keep the original weighted rule visible independently. [Current B.2 HLD and LLD](phase-2.0.3B.2-receivables-comparison.md#current-hld-and-lld-supplement)

## API contracts and audit

`backend/main.py` binds Pydantic wire models from `backend/contracts.py` to the API operations. The offline exporter writes `docs/openapi.json`. The generator converts it to `app/api.generated.ts`, and `app/api.ts` adapts those generated types for components and handles fetch errors. CI checks both generated files against FastAPI. [Phase 1.3D contract workflow](phase-1.3D-api-contracts.md)

The Phase 2.5 runner exercises the same typed document, retrieval, investigation and PDF routes on a disposable v8 file. Synthetic source inputs and developer reviewer keys live in separate frozen files. Only source inputs enter repository and inference preparation. The independent Decimal reference and retrieval relevance judgments stay in the evaluation runner. [Phase 2.5 design and reproducible demo](phase-2.5-evaluation.md)

`app/revisions.tsx` owns audit filters and cursor navigation. The repository selects a bounded page of indexed revisions and the exact current statement for each archived scope in one read transaction. Audit comparisons use the stored amounts, provenance and reconciliation warnings, omitting digit arrays. Audit CSV is page-scoped. Financial XLSX generation skips in-memory blank cells while retaining the worksheet layout and contents. [Phase 1.3E audit and benchmark](phase-1.3E-audit-performance.md)

## Ingestion and mapping

- `backend/imports.py` owns CSV, standard and manual Excel imports, annual labels, and spreadsheet safety bounds. Pandas reads XLSX with openpyxl and binary XLS with xlrd. Formula values come from the file cache. The app does not execute or recalculate workbook formulas.
- `backend/workbooks.py` detects annual headers and statement boundaries. `backend/moneycontrol.py` applies verified statement signatures and exact source labels. Competing populated candidates stay unresolved pending review. Source evidence includes the workbook, sheet, cell, original label, unit, raw value and an availability reason when known. The staged and legacy confirmation routes use the same mapper.
- `backend/staging.py` holds parsed blocks in bounded process-local memory. The new preview returns an opaque upload ID. Confirmation claims it during mapping and persistence, releases it on failure within the original TTL, and consumes it after SQLite commits. Restart clears all pending previews. [Phase 1.3C staging design](phase-1.3C-staging.md)
- Source values are stored in crores of the declared currency after deterministic scaling. Source currency is never converted. Known sheet metadata is protected against a contradictory manual selection. Period or line annotations can carry units. Unresolved conflicting declarations require the user to select a different source block or use the explicit mapping flow.
- The mapper distinguishes a filing basis, a period key and an input scale. It can retain overlapping standalone and consolidated years without blending the numbers. Moneycontrol and Screener name recognition identifies layout conventions. It does not assert that downloaded figures are audited or that vendor exports contain every Beneish variable.

## Persistence and comparability

The SQLite schema separates `companies`, `financial_statements`, `digit_samples`, `period_revisions` and `schema_migrations`. Period identity is case, reporting basis, currency and fiscal ending year. Flexible amounts and provenance remain statement-level JSON. A migration reads legacy Pydantic models, creates a verified SQLite backup, and verifies reconstructed cases before committing. [Schema and migration guide](phase-1.3A-database.md)

Each repository operation uses a separate connection with foreign keys, a ten-second busy timeout, WAL and FULL synchronous mode. Reads that span queries use one snapshot. Imports and revisions use a single immediate transaction. The list query ranks reporting series in SQL and reads at most the current period and its immediate predecessor for each issuer. Annual digit history reads only matching sample rows within the requested series and years.

`backend/analysis.py` sorts the series and pairs only immediate predecessor years within each basis and currency. Changed fiscal months or a month known for only one period prevent comparison. When both exact periods are known, `comparison_problem()` also checks the disclosed intervals and allows ordinary leap-year duration variation. Month-only and unknown metadata retain the legacy policy. The first visible year can use a valid predecessor outside the displayed range. The default summary uses the most recent series, with consolidated preferred at a tied latest year.

Relative growth, cash conversion, and FAL ratios distinguish missing inputs from explicit zero and invalid denominators. Checks are provided for balance sheet totals, asset subtotals, cash movement and borrowings. Missing inputs for these checks are left unevaluated. The original five-rule weighting and Beneish coefficients are unchanged.

## Digit populations and exports

A company can store one independently submitted annual digit sample per reporting series and year, plus an unassigned sample for compatibility. Matching population identifiers, units and analyst attestations are required for inference on pooled transaction samples. Moneycontrol candidates are stored separately in each period payload as source observations. `GET /api/cases/{key}/statement-digits` returns a descriptive scope, source rows, exclusions and digit results for one statement type. An annual or compatible range preview never generates an inferential p-value or flag. Re-upload original files for observations omitted by older releases.

The case export endpoints return the selected date range or all series. The long-form CSV and XLSX include Altman variants and components, reported and derived values, original coordinates, validation warnings and explicitly submitted Benford sample results. Automatic statement observations are accessible through their dedicated preview and API route. Uploaded workbook binaries are read for the request. Case figures, mapped provenance, revision snapshots and digit observations are stored locally.

## Model diagnostics

`backend/analysis.py` exposes per-period derived amounts and status and attaches current/prior input evidence to Beneish components. The Altman variant is stored as a company field and dated market equity lives with the statement. The repository assembles the existing API models. `app/diagnostics.tsx` renders completeness, Altman and automatic statement samples. The financial tables share `app/input-evidence.tsx`.

## Runtime boundaries

The browser communicates with the FastAPI origin configured by `NEXT_PUBLIC_API_URL`. The quantitative platform runs locally. In the optional AI Financial Analyst flow, Python prepares scoped findings with exact evidence references before the consent-gated Groq request. Groq ranks candidate IDs, and Python validates them and assembles the cited report. The offline mock follows the same acceptance path. The panel can request a separate deterministic report after a hosted failure. Standard analysis and ingestion run independently of inference. The manual deployment workflow builds the static frontend. A shared deployment requires separate API hosting and access control for user cases. [Interpretation architecture and privacy](phase-2.0-llm.md)

The server's normal entry point applies a loopback HTTP Host allowlist, rejects cross-origin browser writes before import and persistence, and limits request bodies before parsing. CORS continues to govern which configured frontend origins can read responses. `npm run test:e2e` uses ephemeral ports and a separate database. [Phase 1.4 verification and security boundaries](phase-1.4-validation.md)

## Calculation reuse

`backend/caching.py` wraps the financial engine with bounded, process-local response, period, digit-result and simulation caches. A saved detail read takes a single SQLite snapshot and hashes the projected rows. A response hit can skip financial input hydration and serialization. A range miss can reuse previously calculated fiscal periods and eligible digit reports. The statistical null is shared by matching simulation configuration while observed digit calculations remain scoped to the case and sample. Financial tables and writes retain their Phase 1.3A behavior. [Phase 1.3B cache design](phase-1.3B-caching.md)

## Saved financial reports

`backend/report_service.py` derives the report identity from the selected series, fiscal range, comparable predecessor periods, evidence, candidate registry, method and validation versions, and generation settings. An exact accepted match opens from SQLite without provider contact. An explicit generation miss preserves the existing consent and quota gates. Changes to relevant inputs or methods make previous versions stale and preserve their original evidence.

`calculation_content()` includes `dated-period-1` for results based on explicit fiscal dates. The six optional documented fields stay in the case and audit views. They have no active calculation consumer and are excluded from calculation and report reuse identities. Existing reports with the same legacy inputs and evidence can reopen across B.1.

The calculation and response cache keys include `receivables-growth-gap-1`. The AI ledger annotates an existing REC fact only in qualified positive scopes, which updates exact report fingerprints without globally expiring older reports. Old payloads retain their original citations. No SQLite migration is needed.

Schema v2 introduced `ai_reports` and `ai_report_leases`. The service releases its transaction while a provider runs. The final short transaction verifies the lease, inserts the next immutable version and releases the lease. Report history uses a case and range index. Deletion clears the stored payload and preserves a minimal lineage record that blocks implicit reuse of that deleted version. Reports work on v2 and later. An existing v1 database requires the explicit report migration. [Report lifecycle and migration runbook](phase-2.0-llm.md#phase-202--saved-financial-reports)

## Issuer document registry

The saved database completed the explicit v3 migration with matching financial payloads and calculation results. Recovery uses a verified pre-v3 backup restored to a separate database. [Saved database acceptance and recovery](phase-2.1A-document-registry.md#saved-database-and-owner-acceptance)

The registry requires v3 or later. FastAPI stages one PDF per request under a confirmed legal issuer. Bounded pypdf inspection runs outside the API process. The registry stores SHA-256 content identity, scoped filing versions, reporting metadata reviews and publication events, with original bytes in a database-specific private sibling directory. Registration and deletion use separate SQLite and filesystem steps with recoverable stages and revocation. Document routes use loopback peer checks alongside existing Host and browser origin controls. The financial request paths retain their existing tables and caches. [Current HLD, LLD and recovery walkthrough](phase-2.1A-document-registry.md)

`document_timeline.py` resolves verified chronology before considering readiness. Unknown clocks or conflicting versions withhold selection. Source-dated reinstatement can reference the same immutable version and bytes. Version identities define the input boundary for native extraction.

Schema v4 adds a durable extraction queue and page store. The loopback API enqueues exactly scoped versions. One supervised pypdf subprocess verifies the original and processes it page by page. SQLite persists bounded page batches, progress, provenance and a generation manifest. The Documents tab lets an operator inspect coverage and activate an eligible generation. Activation reconciles the physical page sequence and preserves coverage limitations. Page inspection verifies the original bytes and current custody before releasing text. The saved database completed the explicit v4 migration and its pre-v4 backup restored independently. The owner confirmed persistence of an active 609-page extraction in a disposable database. Phase 2.1C can consume the exact reviewed generation and its page-level quality flags. [Phase 2.1B HLD and LLD supplement](phase-2.1B-native-extraction.md#hld-and-lld-supplement-v1)

Phase 2.1C adds a versioned, deterministic structure pass over reviewed native page text. The v5 tables store one current structure result per extraction generation and ordinal locations tied to exact page fingerprints. The review UI can confirm supported local locations, and the strict cutoff path resolves publication and custody before using that generation. An older v4 file continues to serve financial, registry and extraction paths. [Phase 2.1C HLD and LLD supplement](phase-2.1C-document-structure.md#hld-and-lld)

The approved competition scope covers documentary sections, physical-page provenance, and table previews with explicit withholding when associations are ambiguous. Genuine numeric admission is deferred. The owner-authorized saved database uses v7 with lexical search as the default. Phase 2.2A adds narrative chunks and isolated FTS5 search for one exact filing series, with reviewed operative selection at a supplied cutoff. Source bindings and exact page spans are revalidated before ranked results and citations are released. Table previews remain outside the searchable narrative corpus. [Lexical data flow and coverage](phase-2.2A-chunking.md) · [Saved v6 verification](phase-2.2A-chunking.md#authorized-saved-v6-checkpoint)

Fresh v7 databases allow the optional Phase 2.2B semantic path. A bounded CPU subprocess turns only verified narrative into 384-dimensional vectors. SQLite holds one atomically replaced matrix per chunk set. The semantic service resolves the same scope as the lexical service and scores only eligible vectors. Both paths revalidate source and generation identity before returning original links or page citations. Financial calculations and hosted AI remain independent of the model. [Local embeddings and lifecycle](phase-2.2B-semantic-retrieval.md)

Phase 2.2C adds a separate D2 release directory outside the saved database. The retrieval service verifies the release digest, independent curator and legal signatures, original and page identities and reviewed case applicability. It ranks only eligible authoritative excerpts in its own FTS5 corpus. Pending editions expose official links while the D3 evidence path remains independent. [Knowledge architecture and review gates](phase-2.2C-authoritative-knowledge.md)

Phase 2.3 builds opening-page audit readback from the verified D3 lexical snapshot with an explicit issuer, reporting basis and fiscal-end anchor. Phase 2.3A.2 adds separately gated Groq transport with an exact request preview, expiring single-use approval, a shared financial quota pool, and source checks before and after inference. Both mock and hosted selection can highlight eligible IDs while retaining all verified source passages. Authority interpretation and integrated financial conclusions remain withheld. [Documentary Groq boundaries](phase-2.3A.2-documentary-groq.md)

Phase 2.3B uses the same snapshot for separate issuer risk and highlight objectives. It routes already prepared narrative by section and attributable disclosure cues, retains whole native chunks and marks reported timing or uncertainty. Candidate priority and provider IDs order review while preserving the remaining packet and related context. The investigator writes no financial score or integrated report. [Business disclosure boundaries](phase-2.3B-business-disclosures.md)

Phase 2.4 binds the existing financial report fingerprint to one exact reviewed filing and shared lexical snapshot. Its source-only view distinguishes quantitative findings, auditor observations, business context and unresolved relationships. Integrated Groq synthesis uses a separate enablement and exact short-lived approval with the common provider quota. Typed leads cite eligible evidence and remain review required. Explicit v8 storage adds immutable integrated versions and local claim-review events. Reopen and offline PDF export revalidate the source bindings. [Integrated architecture and limits](phase-2.4-integrated-investigation.md)

Phase 2.4E adds deterministic reading of explicit workbook periods and bounded metadata suggestions from the existing active native PDF generation. Suggestions carry source locations, prioritize cover and audit pages, and leave uncertain or conflicting fields for operator review. The read-only reconciliation endpoint compares exact intervals, scope and source eligibility before integrated preparation. Verified metadata corrections use existing scope and financial revision operations, so stale report bindings continue to fail closed. Historical chronology uses the existing verified-public-availability path. [Metadata contracts and workflow](phase-2.4E-metadata-reconciliation.md)

Phase 2.4F adds a compact guide to included deterministic metrics and explicit claim-kind and relation rules. The provider rejected the controlled retest's strict union before generation. The corrected wire uses closed objects and enums, with dependent rules enforced locally. Saved-report validation retains its contract. The separately versioned request identity canonicalizes the timeout while preserving exact-body and evidence consent. [Synthesis hardening](phase-2.4F-synthesis-quality.md)

Phase 3.0 applies a single loopback operator boundary to the full API. Direct-peer and Host checks run before CORS and browser write-origin checks. The API applies no-store and redacts private validation inputs. The public Pages workflow is blocked. Protected hosted and public access require a separately tested gateway and release approval. Recovery takes a WAL-aware SQLite snapshot with the workspace's registered originals and verifies the manifest and custody hashes before independent restore. [Threat model and operational runbook](phase-3.0-security-release-readiness.md)
