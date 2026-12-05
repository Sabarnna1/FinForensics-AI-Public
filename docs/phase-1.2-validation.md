# Phase 1.2 financial validation

The supplied evidence comprises 15 unmodified Moneycontrol XLSX files covering TCS, ITC, Colgate and Meesho. Three are duplicate Colgate downloads. The workbooks omit currency and scale, so the regression and browser import explicitly use INR crore. The original files remain local. For each validation pair, the independent calculation reads the original worksheet cells with openpyxl and compares them with the values retrieved through FastAPI after SQLite persistence. Scope identifies the supplied filing series.

## Root causes and corrections

| Finding | Resolution |
| --- | --- |
| Moneycontrol uses the same label for the numeric `Non-Current Investments` balance-sheet row and an empty supplemental heading. The generic mapper tied the two. AQI stayed unavailable and prevented a complete M-Score. | The dedicated vendor profile requires supported signatures and ranks only populated annual rows. The FY2026 TCS consolidated mapping resolves to `Consolidated!B29`. The quoted market value and unquoted book value disclosures remain supplemental. |
| Certain historical signals were genuinely undefined. The Meesho pair has explicitly reported zero inventory in both years. The standalone pair has zero prior receivables. The consolidated latest year has negative PAT. | Keep numeric zeros, distinguish missing inputs from invalid denominators, and suppress only the affected measures. Inventory days can still be zero when that calculation has a positive cost-of-sales denominator. |
| Some financial concepts require line-specific evidence or a defensible derivation. The original diagnostic surface exposed less field-level context than necessary. | Store the reported figures and exact source cell separately. Show required inputs by period, raw source values, derivation formulas and missing dependencies in the UI and API. |
| The selected Moneycontrol exhibits did not establish separately identified retained earnings or historical market equity. Some issuers have different supplied filing coverage by basis. | Keep each reporting series separate and leave missing data unavailable. Colgate's latest supplied consolidated FY is 2010. Company type and Altman variant require explicit analyst selection. |
| Benford previously required an independently supplied sample. The original Moneycontrol statements contain potentially useful descriptive detail alongside interdependent accounting totals. | Add a separate automatic statement population that includes defensible source lines and stays descriptive. The existing transaction workflow controls eligibility for inference. |

## Source labels and derived inputs

| Statement | Original labels used in the supplied files |
| --- | --- |
| Balance sheet | `Tangible Assets`, `Intangible Assets`, `Capital Work-In-Progress`, `Non-Current Investments`, `Inventories`, `Trade Receivables`, `Total Current Assets`, `Total Non-Current Assets`, `Total Assets` |
| Balance sheet | `Total Current Liabilities`, `Total Non-Current Liabilities`, `Long Term Borrowings`, `Short Term Borrowings`, `Total Capital And Liabilities`, `Total Shareholders Funds`, `Minority Interest`, `Total Reserves and Surplus` |
| Profit and loss | `Revenue From Operations [Net]`, `Other Expenses` (coursework SG&A proxy), `Finance Costs`, `Depreciation And Amortisation Expenses`, `Total Expenses`, `Profit/Loss Before Tax`, `Profit/Loss From Continuing Operations`, `Profit/Loss For The Period` |
| Cash flow | `Net CashFlow From Operating Activities`, with separate opening, closing and movement fields where present |

The FAL fallback for cost of sales is total expenses less finance costs and coursework SG&A, so this cost measure includes D&A. Interest-bearing debt sums long- and short-term borrowings. Total liabilities sum current and non-current liabilities. Standalone equity uses owners' equity. Consolidated equity can sum owners' equity and reported non-controlling interest. Working capital is current assets less current liabilities. Either Altman published variant uses reported EBIT when mapped, or reported PBT plus finance costs. The classroom variant retains the coursework EBIT formula. Calculations requiring a sum or difference need each term. Total reserves remain distinct from retained earnings.

The original 4.697 TATA coefficient, −4.840 intercept, −1.78 FAL threshold and historical review thresholds were preserved. The coursework uses continuing operations for TATA and Moneycontrol `Other Expenses` for the SG&A proxy. [Full financial methodology](financial-methodology.md)

## Company-level validation

| Issuer and selected series | FY pair | Independent M-Score | API M-Score | Absolute difference | Historical results |
| --- | --- | ---: | ---: | ---: | --- |
| TCS, consolidated | 2026 / 2025 | −2.3418641783 | −2.3418641783 | < 1e−14 | CFO/PAT 1.0534×, inventory gap +36.70 percentage points |
| ITC, consolidated | 2026 / 2025 | −2.6182311871 | −2.6182311871 | < 1e−14 | CFO/PAT 0.8945×, inventory gap +16.05 percentage points |
| Colgate, standalone | 2026 / 2025 | −3.3296804030 | −3.3296804030 | < 1e−14 | CFO/PAT 1.3629×, inventory gap −1.50 percentage points |
| Colgate, consolidated | 2010 / 2009 | −2.4029646485 | −2.4029646485 | < 1e−14 | CFO/PAT 0.9274×, inventory gap +13.33 percentage points |
| Meesho, consolidated | 2026 / 2025 | 9.5921759461 | 9.5921759461 | < 1e−14 | Prior inventory is zero. PAT is negative. DSRI is about 9.91× and AQI about 5.72×. Review the source movements and the model's applicability to this issuer. |
| Meesho, standalone | 2026 / 2025 | Unavailable | Unavailable | — | Prior trade receivables and inventory are reported zero, so DSRI and both growth measures are unavailable. |

The test checks the available components separately, reconciles accruals, receivables growth gap, leverage and working capital, and asserts that incomplete sets yield a null M-Score. The figures describe the supplied statements and model behavior.

### Altman

The original public manufacturing, FAL classroom and nonfinancial non-manufacturing Z″ variants are available. The latest test pairs used original Z for ITC and Colgate and Z″ for TCS and Meesho. The available component ratios reconcile. All six real-case final scores remain unavailable because separately identified retained earnings were absent. ITC and Colgate also lack dated market equity. Synthetic fixtures verify full arithmetic for all three variants, explicit issuer applicability, missing market equity, reserve handling and manual market-equity revisions. [Formulas and applicability](financial-methodology.md#altman-financial-distress)

### Benford and KS

| Latest selected balance-sheet population | Annual sample | Annual D | Two-year descriptive sample |
| --- | ---: | ---: | ---: |
| TCS consolidated | 21 | 0.18955 | 42 |
| ITC consolidated | 24 | 0.10212 | 47 |
| Colgate standalone | 17 | 0.10382 | 34 |
| Colgate consolidated | 16 | 0.11353 | 33 |
| Meesho consolidated | 16 | 0.09240 | 31 |
| Meesho standalone | 16 | 0.22712 | 31 |

The preview includes or excludes original rows within one statement family and reporting series. Recognized details can contribute, while subtotals, overlapping evidence, nonmonetary fields, blanks and zero are excluded. Distinct labels can legitimately report equal amounts. Pooled previews require comparable source units and fiscal closes. Financial statement amounts have accounting dependencies and constraints, so none of these samples has an inferential p-value or flag. The supplied cash-flow files have little eligible detail. The independent transaction workflow still requires more than 40 nonzero amounts, a magnitude ratio of at least 100 and analyst confirmation. It uses the validated discrete Monte Carlo test and presents the coursework comparison separately.

## Verification and reproducibility

- Python verification passed **41 tests**, including the original 35. The run emitted one Starlette TestClient dependency deprecation warning. Both `npm test` for TypeScript and `npm run build` passed. Separate balance-sheet, P&L and cash-flow requests merge into one issuer and a subsequent combined upload reconciles to the same case.
- Live localhost HTTP checked the Next.js production server, FastAPI, CORS, all six company/basis combinations, statement-digit routes, and CSV/XLSX exports with temporary SQLite storage. A native Chrome session also uploaded the three TCS originals and displayed the FY2026 score, both detected bases, mapping diagnostics, the automatic statement-digit sample and the Altman setup state. The browser walkthrough covered TCS. The other companies were checked through their API responses.
- The private [cell-by-cell reconciliation](moneycontrol-validation.local.md) includes source figures, original labels and coordinates, expected and actual outputs, differences, exclusions and local workbook fingerprints. The file is Git-ignored. Generate it in Windows CMD with the original files in place.

```cmd
cd /d E:\AI-Projects\FinForensics-AI
set FINFORENSICS_WRITE_LOCAL_VALIDATION=1
.venv\Scripts\python.exe -m pytest -q
set FINFORENSICS_WRITE_LOCAL_VALIDATION=
npm test
npm run build
```

## Remaining limitations

- Cases saved before Phase 1.2 may need their original workbooks re-uploaded under the same universe and symbol. SQLite cannot reconstruct unrecorded source lines from stored amounts.
- Automatic statement samples are available only for recognized Moneycontrol exhibits. The workbook metadata and manual model inputs still require review. The app cannot verify market-source authenticity or whether the submitted as-of date is the closing trading day.
- The non-manufacturing implementation uses the cited 1.10 distress cutoff and withholds a separate safe-zone boundary. Private-manufacturing and financial-institution models have no configured variant.
- The Moneycontrol originals were XLSX. Existing generic XLS support remains available for applicable layouts. Other vendor exports did not receive a new real-file validation in this phase.
