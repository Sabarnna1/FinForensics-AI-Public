# Phase 2.0.3B.1 financial engine foundation

This is the B.1 implementation supplement to the frozen Phase A.6 HLD, LLD and LLM/RAG walkthroughs. The approved walkthroughs and research contracts remain under the local `Final_Consolidation` and `Workstream_A` directories. The running application uses the original 37 calculation fields and seven existing derivations. Six additional canonical fields are available for source-backed manual entry. All six are evidence only. The other 28 candidates and all new indicators require later review.

The next supplement covers the approved use of the legacy receivables inputs and the dispositions of the remaining conditional methodologies. [B.2 receivables comparison](phase-2.0.3B.2-receivables-comparison.md)

## Current design walkthrough

```mermaid
flowchart LR
    XLS[Issuer spreadsheet or Moneycontrol export] --> P[Preview and review source scope]
    P --> M[Map recognized cells and normalize units]
    M --> S[(SQLite v2 statement and revision payloads)]
    F[Manual exact financial inputs and source references] --> S
    S --> D[Source figures, revision evidence and exports]
    S --> A[Comparable canonical operands]
    A --> R[FAL, Altman, review signals and history]
    R --> E[Existing evidence ledger and validated AI reports]
```

**HLD update.** Ingestion keeps the original statement scope and records which cell supplied each calculation field. The source figures, revision history and exports also display optional documented facts. Financial calculations still run in Python independently of the AI service.

**LLD update.** `backend/workbooks.py::detect_sheet` proposes layouts and mappings. `backend/moneycontrol.py::profile` matches verified statement signatures and exact labels. `backend/workbooks.py::mapped_case` validates selections. `backend/imports.py::mapped_source` normalizes numbers and records source availability for the direct and explicit mappings. `backend/models.py::Statement` validates the fiscal dates and optional evidence. `backend/store.py::merge_period` combines only compatible facts. A confirmed interval replacement archives the prior statement and saves the replacement without blending their amounts. Spreadsheet staging remains temporary and process-local. The database transaction still covers the statement, provenance and revision together.

**LLM guide update.** `backend/caching.py::calculation_content` projects the inputs that affect deterministic calculations. It excludes the optional documentary facts and marks explicit fiscal dates with `dated-period-1`. The saved report reuse key in `backend/report_service.py` uses the same projection and keeps the evidence, candidate IDs, existing methodology versions and comparable predecessor relevant to the selected range. The six new facts and their references stay in the local case, revision and export paths. They do not become brief evidence or prompt content. Report payloads, original citations and generation modes keep their existing persistence contract.

## Admitted canonical inputs

For all six fields, provide an exact observation for the selected company, standalone or consolidated series, currency and fiscal period. Enter the reported amount, original scale and an attributable page, note or cell reference. Record the source's scope in that reference when needed. Examples of disclosure wording below guide a manual search. No automatic alias, statutory inference or derived substitute is enabled. A blank means unavailable. Zero needs the same source evidence as a positive amount.

| ID | Definition and sign | Evidence to inspect | Future dependency |
| --- | --- | --- | --- |
| `cash_interest_paid_total` | Period flow of actual total cash interest paid. Enter a nonnegative payment magnitude. Verify the scope of expensed, capitalized and lease interest. | Cash-flow statement and notes explicitly identifying the total cash interest payment. | Classification-aware cash interest coverage and after-interest cash flow. |
| `cash_interest_paid_in_cfo` | Period flow of actual cash interest paid already included in reported operating cash flow. Enter a nonnegative payment magnitude. | Operating cash-flow reconciliation and interest classification. Enter zero only when the source establishes none was included. | The portion to add back to CFO. When both amounts are supplied, this figure cannot exceed total cash interest. |
| `cash_taxes_in_cfo` | Period flow of net cash income taxes already included in CFO. Use a positive outflow and a negative net refund. | Operating cash-flow tax disclosure. Verify that the figure covers the required period and is included in CFO. | Pre-tax cash-flow coverage. Accounting tax expense and total taxes paid outside CFO have different scopes. |
| `contract_assets` | Nonnegative closing balance of reported contract assets. Keep the disclosed current or noncurrent perimeter in the source reference. | Balance sheet, revenue note or reconciliation with an explicit contract asset classification. | Receivables and revenue quality. Verify an unbilled revenue label before treating it as a contract asset. |
| `trade_receivables_gross` | Nonnegative closing balance of gross trade receivables before allowances, at the scope of the relevant ageing disclosure. | Receivables or ageing note explicitly showing the gross balance and population. | Receivables ageing denominator. The existing `receivables` field cannot establish the gross amount. |
| `receivables_over_six_months` | Nonnegative closing gross trade receivables outstanding in the strictly over-six-month bucket. | Ageing table with verified date basis, gross presentation, bucket boundaries and population. | Receivables ageing numerator. The two ageing observations remain separately visible and require matching scopes before any calculation. |

`Statement.documented_inputs` is a sparse, typed map. `DocumentedAmount` retains amount, source unit and reference. The backend validates a finite within-range number and expresses normalized values in crores of the reported currency. `null` for an individual documented input on a manual amendment requests removal. Conflicts and removals require revision confirmation. Older statements with none of these inputs deserialize normally. The reference is user-entered and requires independent review before calculation or reliance.

## Deferred candidate register

Reviewed against the candidate field IDs in the consolidated contract and Workstream A. Every row below is deferred and absent from entry forms, automatic mappings and formulas. The source column describes what a future implementation would need. Within-currency normalization, compatible scope, authoritative provenance and an explicit distinction between missing and zero apply to every field. Flows cover the full stated period. Stocks refer to its closing balance.

| Candidate | Exact scope and likely source | Admission blocker or dependent method |
| --- | --- | --- |
| `cash_and_cash_equivalents` | Balance sheet stock of reported cash and equivalents with a reconciliation to the cash-flow statement. | Appears in the samples. Keep balance-sheet cash distinct from existing cash-flow close, restricted cash and cash used in published models. |
| `current_investments` | Balance sheet stock of investments classified as current and separate from cash equivalents. | Appears in the samples. Repeated subtotal/detail labels and classification require review before an accrual use. |
| `long_term_investments_and_advances` | Balance sheet stock in the published scope of long-term investments and advances. | Requires comparable note definitions and a bridge with the narrower existing `noncurrent_investments` field. |
| `preferred_stock` | Balance sheet stock of preference capital at the instrument scope the model requires. | Classification and published accrual operand approval. |
| `income_taxes_payable` | Balance sheet stock of income taxes payable included in current liabilities. | Verified tax note classification and published balance-sheet accrual operand approval. |
| `current_debt_in_current_liabilities` | Interest-bearing closing borrowings included in current liabilities in the chosen model's scope. | Separately establish short-term debt, maturities and leases. Current liabilities are broader. |
| `current_maturities_long_term_debt` | Closing part of long-term debt classified as current. | Borrowing notes and maturity scope. Short-term borrowings alone are insufficient. |
| `current_lease_liabilities` | Current closing component of lease liabilities. | Verified lease note and overlap with reported borrowings. |
| `noncurrent_lease_liabilities` | Noncurrent closing component of lease liabilities. | Verified lease note and overlap with long-term debt. |
| `gross_debt_issuance` | Gross period proceeds from qualifying new debt securities or borrowing instruments. | Instrument-level cash-flow evidence and approved model definition. Neither net financing cash flow nor changes in debt can establish issuance. |
| `gross_equity_issuance` | Gross period proceeds from qualifying issues of equity. | Actual cash proceeds and security scope. Equity stock changes and planned IPO proceeds are insufficient. |
| `gross_debt_repayments` | Gross period cash repayments of borrowing principal. | Cash-flow or note evidence with lease, refinancing and principal scope established. |
| `cash_taxes_paid_total` | Total net period cash income taxes paid across classifications. | Reconcile operating and nonoperating classifications and establish net refund treatment. |
| `actual_cash_capex` | Observed cash payments for qualifying asset additions during the period. | Investment cash flows and notes. Net asset movements and the existing coursework estimate have different definitions. |
| `gross_tangible_ppe` | Closing gross carrying amount of tangible PPE before accumulated depreciation. | Detailed PPE roll-forward with CWIP, leases and comparable perimeter explicit. |
| `accumulated_tangible_depreciation` | Closing accumulated depreciation attributed to the same tangible assets. | PPE note with basis matched to the corresponding gross stock. |
| `tangible_depreciation` | Period charge of depreciation on tangible assets. | Separate charge in PPE/expense notes. Combined D&A remains a coursework input. |
| `intangible_amortisation` | Period charge of amortization on intangible assets. | Separate expense or intangible-assets note. Do not infer it from changes in net intangibles. |
| `contract_liabilities` | Closing obligation to transfer goods or services for consideration already received or due. | Revenue/contract note with current and noncurrent scope explicit. Customer advances alone are insufficient. |
| `goodwill` | Closing goodwill carrying amount on the reporting perimeter. | Goodwill and CGU notes. Total intangibles are broader. |
| `other_nonoperating_income` | Signed period income or loss classified as nonoperating under a defined accounting scope. | Generic “Other Income” appears in the samples and requires reconciliation before it can serve this definition. |
| `earnings_before_extraordinary_items` | Signed period earnings before items excluded by the original model's earnings definition. | Comparable split by adjusted components and reporting framework. PAT or continuing profit alone is insufficient. |
| `unrestricted_liquid_cash` | Closing cash and near-cash amounts available for use after identified restrictions. | Restrictions and liquidity note. The samples' cash and equivalents label does not establish unrestricted availability. |
| `capitalised_borrowing_costs` | Period borrowing costs capitalized to qualifying assets. | Capitalization note and scope. An accrued capitalized cost does not establish cash paid. |
| `capitalised_development_expenditure` | Period qualifying internal development expenditures capitalized to intangibles. | Intangible-assets roll-forward and policy. Separate acquired intangibles and internally generated costs. |
| `supplier_finance_obligations` | Closing carrying amount of obligations within documented supplier-finance arrangements. | Arrangement scope and applicable disclosures. Total trade payables are broader. |
| `total_r_and_d_expenditure` | Period research and development spend across the specified expensed and capitalized components. | Reviewed component reconciliation and reporting perimeter to avoid double counting. |
| `inventory_nrv_writedown` | Period inventory write-down to net realizable value, with reversals distinguished. | Inventory/expense notes and treatment of reversals. Closing inventory movements alone cannot establish it. |

Published Beneish, Dechow including gross issuance, accrual regressions, statutory triggers and new earnings-quality indicators remain inactive. Dated market equity and retained earnings already have existing explicit inputs. Total reserves are insufficient evidence of retained earnings. Neither the seven existing derivations nor the 40 original calculation records gain another active calculation through B.1.

## Workbook evidence and corrections

The local feasibility review covered 15 genuine Moneycontrol XLSX files with 30 annual blocks, split equally between balance sheet, profit and loss and cash flow. The reviewed blocks did not declare currency or scale. Confirm the proposed INR and crore settings against the source. The sample supports the existing operating-revenue, PAT, continuing-profit, trade-receivable, inventory, borrowings and CFO mappings. It does not provide exact values for any of the six documented fields. The Cash and Cash Equivalents, Current Investments and Other Income rows do not establish the stricter inputs in the deferred register. The ignored local receipt keeps individual worksheet, header, cell and coverage observations.

| Before | B.1 behavior and reason |
| --- | --- |
| Competing populated generic aliases could be resolved by alias order. The standalone `Total Shareholders Funds` source could also fill two equity keys. | Review competing rows and bind each selected line once. The exact Moneycontrol label fills `owners_equity`. Standalone `equity` derives from it without a second observation. A separately verified consolidated total remains distinct from equity attributable to owners. |
| Bare `Interest`, `Tax` and `Net Cash Flow` could be suggested as exact financial operands. | Require a specific finance-cost, tax-expense or net cash movement label, or reviewed manual mapping. The verified Moneycontrol `Other Expenses` coursework SG&A proxy stays available under its exact profile. |
| Invalid, missing and unavailable formula result cells could look alike. | Record genuine zero as `0`. Blank and explicit missing markers stay null. Preserve invalid source text and its cell with `invalid_input` or `non_finite`. OOXML metadata separates formulas with no cached result using `missing_formula_cache`. Use an existing reviewed cached value or provide an exact reviewed amount. Legacy binary XLS cannot attribute an empty cell to a missing formula cache. |
| A contradictory unit or currency inside one header could appear undeclared. Different exact closes within the same month could merge. | Reject unresolved contradictory units, currency and reporting bases or conflicting exact fiscal closes. Distinct confirmed series remain separate. Per-line source units can be normalized within the same currency. |
| Very small observations could be grouped with reported zero, and underflow could look like zero. | Source reconciliation uses relative `1e-12` with zero absolute tolerance. A true zero and small nonzero require revision review. The importer rejects nonzero amounts lost during conversion and arithmetic marks results lost to underflow. |
| Same fiscal closing month could admit a shortened or gapped disclosed period. | `comparison_problem()` uses the immediate preceding fiscal year and checks known exact closes. When both full intervals are disclosed, the comparison rejects a gap, overlap or unequal duration, allowing normal leap-day variation for recurring calendar dates. |

Restatement markers are retained. Differently marked source components trigger a review warning; a marker is insufficient to prove a filing vintage or point-in-time eligibility. Month-only and unknown date metadata preserve the legacy comparison policy. Periods with different known months, or a month known for only one, remain unavailable for year-over-year calculations. Date capture never invents an opening date from an annual label.

## Worked example

In the synthetic regression fixture, `Standalone!C2` reads `Net Trade Receivables (INR lakhs)` with raw `25,000`. The mapper records the workbook, sheet, cell, source label and lakhs unit, and binds canonical `receivables = 250` crore in the confirmed FY2026 standalone INR series. FY2025 has 200 crore of receivables and both years have operating revenue of 1,000 crore. The existing DSRI is `(250 / 1,000) / (200 / 1,000) = 1.25`. A blank prior cell yields unavailable DSRI. A reported zero prior receivables base yields an undefined ratio with its own reason. [Source-to-calculation regression](../tests/test_financial_foundation.py)

The FAL method remains `fal-1`, with intercept `−4.840`, TATA coefficient `4.697`, all eight components and strict M-Score `> −1.78`. Continuing operations profit and the original coursework proxies remain selected. Published `4.679` remains a separate inactive methodology. Actual cash interest, accounting finance cost, income taxes paid and accounting tax expense stay distinct. Existing `metrics()` derivations remain cost of sales, total borrowings, equity, total liabilities, working capital, computed PBT and computed EBIT. Reported values take precedence where the existing method permits. Missing required components prevent composite scores.

The engine evaluates thresholds on the available unrounded numeric result. Display formatting and the tolerance used to reconcile source amounts never define eligibility or change a threshold. Raw inputs and normalized workbook amounts must be finite and at most `10^15` in magnitude. Exactly zero, 0/0, negative denominators where a positive base is required, unavailable facts, and numerical overflow or underflow are distinct. A finite nonzero denominator still qualifies under the individual method's denominator rule. No fixed near-zero financial cutoff is used. [Financial formulas and existing thresholds](financial-methodology.md)

## API, storage and operational boundaries

- `GET /api/fields` includes `documented` separately from `financial`. The workbook preview adds explicit fiscal ends, scope conflict flags and competing row candidates. Case and revision responses expose optional `fiscal_start`, `fiscal_end` and source-backed `documented_inputs`. Manual case amendment can save the optional fields. The generated OpenAPI and TypeScript contracts describe these changes.
- The source, audit and export views show the optional evidence alongside source references. Validation distinguishes missing source, invalid amount, uncached formula and unavailable comparison. Existing financial imports remain compatible. Exact opening dates are entered manually or as optional tabular metadata when known. Standard uploaded workbook headers can supply an exact ending date.
- Schema v2 already stores amounts and provenance in JSON. No DDL or migration is required. Optional evidence changes the case response but does not invalidate an otherwise identical saved report. Changes to used amounts and predecessor eligibility invalidate relevant calculations and can stale the current report. Report reuse remains scoped by case, demo or saved mode, reporting series, fiscal range and generation mode.
- Review the still-unresolved Workstream A image/formula anchors, in particular `body/T002/R008/C02/P03 image54` and `body/T002/R011/C02/P03 image6`, before enabling any dependent formula. B.1 provides no document ingestion or legal applicability inference. Receipt evidence is local and Git-ignored.

For example, the following statement goes within `statements` on `POST /api/cases?replace=false`. The financial field is supplied in crores. The documented interest uses the scale on the cited note.

```json
{
  "fiscal_year": 2026,
  "basis": "Standalone",
  "currency": "INR",
  "fiscal_start": "2025-04-01",
  "fiscal_end": "2026-03-31",
  "source": "Synthetic annual statement",
  "amounts": {"operating_cash_flow": 50},
  "documented_inputs": {
    "cash_interest_paid_total": {"raw": "1200", "unit": "lakhs", "reference": "Synthetic financial note 8"}
  }
}
```

## Verify on Windows CMD

Start the backend with a new disposable database. Both terminals run from the repository root. The second terminal starts the frontend against that backend.

```cmd
set "FINFORENSICS_DB=data\phase203b1-review-%RANDOM%-%RANDOM%.sqlite3"
set "PYTHON_DOTENV_DISABLED=1"
set "LLM_ENABLED=true"
set "LLM_PROVIDER=mock"
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8001
```

```cmd
set "NEXT_PUBLIC_API_URL=http://127.0.0.1:8001"
npm.cmd run dev -- --hostname 127.0.0.1 --port 3000
```

In the browser at `http://127.0.0.1:3000`, open **Add financials → Original workbooks**. Upload a permissioned sample, review its period, source rows, units and reporting basis, and confirm. Inspect a mapped source cell under **Source figures**. Open **Edit model inputs → Optional documented inputs**, enter `1,200` lakhs for **Total cash interest paid** and a synthetic note reference on a disposable case, then save and inspect it under **Documented inputs** and in an export. Revise a used financial value with explicit confirmation to inspect the earlier snapshot. A mock report can be reopened without a generation call, and a relevant predecessor revision can mark that report stale.

## Verification and integrity

The starting branch was `main` at `d57c18a3563514661533694b8dd6f3ba1e9ea05b`, synchronized with `origin/main`, with a clean working tree. The baseline suite passed 216 tests. The prior backend and frontend GitHub Actions had passed. This uncommitted phase was tested locally on Windows, Python 3.13.9, SQLite 3.54.1 and Node 24.14.1.

| Check | Result |
| --- | --- |
| Targeted foundation tests | 21 passed. The fixtures cover exact source mappings, cached and uncached formulas, numerical boundaries, same-scope comparisons, audited replacement and report reuse. |
| Full Python suite | 237 passed, including local coursework and workbook reconciliation tests. The existing TestClient deprecation warning is still emitted. |
| Clean-source Python | 228 passed, nine expected private-fixture skips. The snapshot had no original workbooks, database, secrets or tokenizer cache. A concurrent full-suite attempt discovered the snapshot's duplicate test modules. The serial rerun on the main checkout passed. |
| API and frontend | Regenerated OpenAPI and TypeScript. Drift check, `npm test` and `npm run build` passed. [`openapi.json`](openapi.json) |
| Browser | Headless Chrome 158 passed the staged workbook flow, source inspection, CSV/XLSX exports, dates, revisions, optional notes, report reuse and desktop/mobile checks with a disposable database and mock provider. |
| Dependencies | `pip check` and `npm ls --depth=0` exited successfully. npm listed two preexisting extraneous optional runtime packages in the local installation. Neither dependency manifest changed. |
| Protected assets | Verified 311 SHA-256 fingerprints, including the original financial workbooks, research and saved database. The saved v2 database still contains two companies, 92 statements, 46 revisions and zero digit samples. Both report tables are empty, `integrity_check` returned `ok` and no foreign-key violations were found. |
| Saved data parity | An isolated copy of the real saved data gave identical deterministic results from the prior and current code for all four reporting series. A separate pre-change mock report reopened with the same identity, brief, coverage and citations. The injected provider recorded zero calls. |

Private receipts and the backup stay under the ignored local data directory. Application artifacts were checked for credential patterns and kept unstaged. This phase made zero hosted Groq requests. Hosted acceptance and owner approval of Phase B.2 remain open.

The checkpoint review found that a partial manual update could pass request validation and contradict the saved total cash interest when the two records were merged. The merge already rolled back. The API now returns HTTP 422 with the validation reason and preserves the saved statement and revision history. The review ran 47 targeted tests, 238 full Python tests and the API drift check successfully. The ageing inputs still require proof of a common gross population and ageing date basis before use in a calculation.

## Controlled local performance

The same benchmark script ran against an archive of the starting commit and the final working implementation. Both child processes used the same logical CPU, Windows runtime, `o200k_harmony` cache and synthetic workload. The benchmark used six cases and 43 starting statements plus six workbook blocks totaling 127,575 uploaded bytes. It exercised the FastAPI test client and disposable SQLite databases. One workbook iteration was a warmup. Neither genuine workbooks nor provider inference were used to time these operations. The genuine workbooks support the separate feasibility and correctness checks.

| Operation | Runs per version | Median before → after (ms) | p95 before → after (ms) |
| --- | ---: | ---: | ---: |
| Warm company list | 24 | 5.733 → 5.888 | 7.019 → 7.456 |
| Warm company details | 24 | 4.526 → 4.785 | 6.047 → 5.747 |
| Warm historical range | 24 | 4.631 → 4.860 | 5.387 → 6.527 |
| Warm revision audit | 24 | 5.224 → 5.464 | 5.911 → 6.066 |
| Warm annual Benford | 24 | 4.485 → 4.612 | 5.801 → 5.251 |
| Warm pooled Benford | 24 | 4.524 → 4.641 | 6.015 → 5.283 |
| Warm saved report read | 24 | 13.014 → 13.612 | 14.166 → 14.755 |
| Warm AI budget and candidate preparation | 24 | 16.053 → 13.190 | 23.942 → 15.137 |
| Workbook preview and staged mapping | 10 | 1,618.761 → 435.805 | Unreported |
| Workbook confirmation and save | 10 | 23.764 → 21.830 | Unreported |
| Direct history without cache | 24 | 3.294 → 3.386 | 4.047 → 4.525 |
| Direct brief evidence projection | 24 | 0.480 → 0.474 | 0.700 → 0.569 |
| Direct candidate plan | 24 | 4.318 → 4.129 | 5.202 → 5.104 |

Fresh application cache measurements used five runs per endpoint. Median cold list was 10.591 → 11.928 ms, detail 134.667 → 139.078 ms, history 124.777 → 129.705 ms, audit 5.427 → 5.397 ms and saved report read 127.462 → 128.819 ms. Warm cache counts and payload sizes matched exactly. Both runs recorded 240 response hits and 10 misses, and 62 financial-period hits and 20 misses.

Early comparisons varied substantially with runtime conditions. One archived run used a different tokenizer mode and was excluded. Review found avoidable work in workbook preview. The final mapper inspects header metadata only for candidate headers, skips trying to parse ordinary numeric amounts as dates, and resolves each line's source scope once before its periods are processed. Preview took about 73% less time on this synthetic workload. Warm historical p95 increased by 1.14 ms. Saved report median increased by 0.60 ms. These local samples establish observed timings for the stated workload. They do not establish genuine workbook throughput or Groq response time.

Run the benchmark from either source tree with the same Python environment and offline tokenizer path. The full matched-run receipts are under the ignored `data/checkpoints/phase203b1/` directory. [Reproducible benchmark](../scripts/benchmark_financial_foundation.py)

```cmd
set "PYTHON_DOTENV_DISABLED=1"
set "LLM_ENABLED=false"
.venv\Scripts\python.exe -m scripts.benchmark_financial_foundation --iterations 24
```
