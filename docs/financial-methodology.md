# Financial methodology

FinForensics AI uses fiscal years named by the ending year and expects all statement amounts at a consistent ₹ crore scale. Year-over-year calculations use the immediately preceding reported fiscal year on the same basis. Consolidated and standalone figures are never paired. A missing field, a non-finite input or an invalid denominator yields an unavailable ratio. In particular, an omitted component is never treated as zero. Use explicit zero only when the source reports zero.

## Numerical results and diagnostics

The analysis API uses JSON `null` for unavailable numeric results. Ratios carry `reason_code` and `unavailable_reason`. Model summaries carry `reason_code` and `reason`. CSV and Excel leave the numeric result blank and include the reason code and explanation. Historical charts leave gaps. Valid zeros and signed values remain numeric. A non-finite input affects its dependent calculations, while the other indicators can still run.

| Code | Meaning |
| --- | --- |
| `zero_denominator` | The numerator is known and nonzero, and the required denominator equals zero. |
| `indeterminate` | Both numerator and denominator equal zero. |
| `negative_denominator` | The denominator is negative and this ratio requires a positive base. The coursework operating, financial, and combined leverage measures allow signed growth bases where specified. |
| `missing_inputs` | At least one required input is unavailable. |
| `non_finite` | An input or an arithmetic result is NaN or infinite, including overflow. Finite extreme ratios remain available and use the rule's existing review threshold, where defined. |
| `numerical_underflow` | Division or multiplication produced a rounded zero from a nonzero magnitude below the representable range. |
| `missing_formula_cache` | A mapped Excel formula is present, but the workbook has no cached amount for that cell. |
| `invalid_input` | An amount or intermediate value falls outside the model's rules. |
| `incompatible_periods` | A preceding comparable fiscal year is missing or incompatible. |
| `incomplete_components` | At least one mandatory component prevents a composite score. Available individual components remain visible. |
| `not_applicable`, `model_not_configured` | The issuer is outside a model's scope or an analyst has yet to confirm a model. |
| `unsuitable_sample`, `no_observations` | A digit population cannot support inference or has no usable nonzero values. |

Benford and KS distinguish an unavailable descriptive statistic from withheld inference. A contaminated transaction sample can show the distribution and distance computed from its usable observations. Confirm and correct any non-finite values before re-submitting for inference. Monetary zero and blanks continue to be excluded from digit counts.

When exact dates are available on both periods, the annual comparison checks fiscal closes or complete disclosed intervals and permits ordinary leap-day variation. The model uses its existing immediate-year, closing-month, reporting-basis and currency rules for legacy records. Figures are normalized to crores in the confirmed source currency. Thresholds use unrounded calculation values. Source unit reconciliation uses a relative tolerance with zero absolute tolerance, so a very small reported value cannot silently become zero.

The optional B.1 exact cash-interest, tax, contract-asset and receivables observations are available as manual evidence. They do not enter FAL, Altman, Benford, legacy review scoring or the saved brief. The data dictionary records the source scope, future dependencies and remaining unapproved fields. [B.1 financial foundation](phase-2.0.3B.1-financial-foundation.md)

The B.2 `WS-RWQ-01` descriptive view reuses `(net trade receivables[t] / net trade receivables[t−1] − 1) − (net operating revenue[t] / net operating revenue[t−1] − 1)`. It requires positive prior values, consecutive same-series statements and confirmed fiscal closing months. Exact dates, when disclosed, and explicit source and vintage conflicts receive additional checks. A qualified positive difference adds a question about terms, billing, ageing and collections. The legacy `REC > 15 pp` rule and its weight remain separate. [B.2 exact inputs and examples](phase-2.0.3B.2-receivables-comparison.md)

## Context for zero balances and negative equity

The financial-ratios view displays **Financial interpretation** separately from the mathematical result, reason code and threshold assessment. The API returns these deterministic observations in `period.interpretations`. CSV and Excel write them as separate `Financial interpretation` records. The three labels are **Potentially favourable**, **Context** and **Needs review**. They contribute no weights or flags to the review score.

| Observation | How the application interprets it |
| --- | --- |
| Zero long-term borrowings | The supplementary CFO/LTB ratio divides operating cash flow by closing long-term borrowings and has no review threshold. Positive or negative CFO over zero is undefined. Zero CFO over zero is indeterminate. A confirmed zero can be favourable for long-term borrowing exposure. Positive short-term borrowings, finance costs, liquidity pressure or financial-sector classification warrant contextual review. |
| Zero interest-bearing debt | A directly reported total or a sum of two reported zero borrowing components can establish zero. One missing component cannot establish it. A positive borrowing component alongside a reported zero total generates a reconciliation observation. Lease liabilities and commitments can remain relevant. [Ind AS 116, paragraphs 47–50](https://www.mca.gov.in/bin/ebook/dms/getdocument?doc=MTk1MDM2ODIw&docCategory=Accounting+Standards&type=open#page=13) |
| Zero interest expense or finance costs | The observation describes the mapped finance-cost disclosure. It looks for positive borrowings and asks for reconciliation where applicable. The amount alone cannot establish the period's funding costs or obligations. |
| Zero inventory | Uses the entered sector, confirmed manufacturing classification and comparable prior inventory when available. Zero stock is a review item for a stock-dependent issuer or after a positive prior balance. A service business can report little inventory, depending on its activities. Positive inventory after a zero base is described without a growth percentage. [ICAI guidance on Ind AS 2](https://publication.icai.org/publication/1121) |
| Zero net operating revenue | Uses comparable prior revenue if available. The observation highlights a drop from positive revenue, checks the coverage of the mapped income line for financial-sector issuers, or raises the question of when operations began. Positive revenue after a zero base is described without a growth percentage. |
| Zero PAT | CFO/PAT remains unavailable. The narrative distinguishes negative, positive, zero and unavailable operating cash flow. A cash outflow warrants further review. |
| Negative book equity | Debt/equity remains unavailable because its denominator must be positive. The context is a book deficit, with additional liquidity context when CFO or working capital is negative. Altman components that permit signed equity as a numerator keep their existing calculation. |

Interpretations use the amounts in the selected reporting series and only use a prior period when it is comparable. A blank, invalid or non-finite amount does not trigger a reported-zero interpretation. Sector labels guide the wording and do not establish an issuer's actual business mix, financial health or regulatory position.

## Coursework reviewed

| Local source | Relevant material |
| --- | --- |
| FAL Class Notes, Sessions 1–7, 30 pages | Working capital pp. 11–13, cash quality and leverage pp. 14–18, M-Score pp. 20–27, Benford and decision rules pp. 27–30 |
| Sessions 1–2 slides | Financial statement analysis and modified DuPont foundations |
| Session 3 slides | Net operating revenue, inventory and receivables conventions, and the cash conversion cycle |
| Session 4 slides | Cash-flow coverage, debt definitions and operating, financial and combined leverage |
| Session 5 slides | Cross-company comparison and submetric ranking |
| Session 6 slides | Earnings-quality discussion and the first Beneish variables, particularly slides 89–98 |
| Session 7 slides | Eight Beneish ratios, slides 5–68, and Benford worked examples, slides 69–79 |
| FAL Assignment 1 workbook | Cost of sales before D&A and Eicher’s working gross margin cross-check |
| FAL Assignment 2 workbook | Days ratios, CFO ratios and computed leverage formulas on the Financial Statement Analysis sheet |
| FAL Assignment 3 workbook | Exact Eicher model specimen, cash-flow and statement mappings, and digit-frequency comparison |
| FAL Midterm Formula Sheet | Confirms coefficients, ratio directions, cutoff and working-capital conventions. The TATA profit label and Benford sampling advice differ from Phase 1.1's validated implementation as described below. |

Coursework financial analysis also includes DuPont profitability, Piotroski F-Score, Altman Z-Score, peer rankings and valuation. The Phase 1 implementation covers the forensic, cash quality, working-capital and leverage measures specified for this release.

## Accounting mapping

The cell references below are row numbers in the Assignment 3 Eicher exhibits. Columns B, C and D represent fiscal years ending March 2026, 2025 and 2024. Use corresponding filing lines for a different issuer. Amounts may be entered directly or mapped to those lines.

| App field | Source mapping |
| --- | --- |
| Net operating revenue | P&L row 5, Revenue From Operations [Net]. Excludes other income. |
| PAT | P&L row 30, Profit/Loss For The Period. Keep reported PBT and expense separately. |
| Continuing profit | P&L row 29, Profit/Loss From Continuing Operations. Map the same source line as PAT only if the filing confirms equivalence. |
| CFO | Cash flow row 3, Net CashFlow From Operating Activities. Cash generated from operating activities may be negative. |
| Total expenses, finance costs, D&A and SG&A | P&L rows 18, 15, 16 and 17. Assignment 3 uses Other Expenses as its SG&A proxy. |
| Cost of sales used by GMI, days and growth | Use comparable direct cost of sales including D&A, or calculate Total Expenses − Finance Costs − SG&A. Assignment 1’s pre-D&A measure subtracts D&A again. |
| Reported PBT and tax expense | P&L rows 21 and 27. Used for the Assignment 2 computed-PAT comparison. |
| Short- and long-term borrowings | Balance sheet rows 17 and 11. Total interest-bearing debt can be entered directly or computed from both rows. |
| Current liabilities and trade payables | Balance sheet rows 21 and 18. |
| Tangible PPE, intangibles, CWIP, non-current investments | Balance sheet rows 25, 26, 27 and 29. Use net tangible assets for PPE. |
| Inventory, receivables, total current assets and total assets | Balance sheet rows 36, 37, 41 and 42, respectively. Use net trade receivables. |
| Total equity | Owners’ equity including non-controlling interest for debt/equity. |

## Beneish eight-variable model

The implemented FAL specification is the exact one stored in Assignment 3:

```text
M = -4.840 + .920 DSRI + .528 GMI + .404 AQI + .892 SGI
           + .115 DEPI - .172 SGAI - .327 LVGI + 4.697 TATA
```

The coursework reviews **M > −1.78**. Its TATA coefficient of 4.697 differs from 4.679 in the published unweighted probit table. The paper also defines accruals and certain accounting mappings differently. The app exposes the FAL specification and does not label these scores as a separately calibrated published model. The published estimation sample and the classroom cutoff provide no India-specific calibration. [Beneish paper and published model](https://rpc.cfainstitute.org/research/financial-analysts-journal/1999/the-detection-of-earnings-manipulation).

| Index | Exact FAL observation | Coursework review direction |
| --- | --- | --- |
| DSRI | (Net trade receivables / net operating revenue) t ÷ t−1 | > 1 |
| GMI | Gross margin t−1 ÷ t. Gross margin = (net operating revenue − COGS including D&A) / net operating revenue. | > 1 |
| AQI | Residual asset share t ÷ t−1. Share = 1 − (current assets + net tangible PPE + CWIP + non-current investments) / total assets. | > 1 |
| SGI | Net operating revenue t ÷ t−1 | > 1 |
| DEPI | Depreciation rate t−1 ÷ t. Rate = D&A / (net tangible PPE + intangibles + D&A). CWIP is excluded. | > 1 |
| SGAI | (SG&A / net operating revenue) t ÷ t−1 | < 1 |
| LVGI | [(Total current liabilities + long-term borrowings) / total assets] t ÷ t−1. Current liabilities already capture short-term liabilities. | < 1 under the worksheet’s directional reading |
| TATA | (Continuing profit − operating cash flow) / closing total assets | > 0 |

An index flag highlights the direction taught in the coursework. The model uses each signed coefficient times its observation, then adds the intercept. M stays unavailable until all eight components are present. A complete consecutive series of N years produces N−1 scores. The oldest year and the first year after a break can still show TATA and other current-only ratios. Fiscal periods with different reporting bases, currencies, known year-end months, or a mix of known and unknown year-end months cannot be paired. A range can display a score whose earlier comparison year lies outside the visible range.

The midterm cheat sheet labels TATA’s profit input as reported period profit. Assignment 3 directly references P&L row 29, continuing operations, which can differ from reported period PAT in row 30. The verified implementation preserves the Assignment 3 mapping. The Eicher workbook shows equal values on those two lines for the reference periods, so the score tests alone would not distinguish the two inputs.

## Cash quality, working capital and leverage

| Ratio | Formula and screen |
| --- | --- |
| CFO / PAT | CFO ÷ reported period PAT. The coursework marks < 1.00×. The legacy weighted screen uses < 0.70×. Positive PAT is required for interpretation. |
| Accruals | (PAT − CFO) ÷ average of the current and prior closing assets. Legacy review > 8%. Beneish TATA uses closing assets and continuing profit. |
| Receivables growth gap | (Receivables t ÷ t−1 − 1) − (net revenue t ÷ t−1 − 1). Legacy review > 15 percentage points. |
| Inventory growth gap | (Inventory t ÷ t−1 − 1) − (cost of sales t ÷ t−1 − 1). Legacy review > 15 percentage points. |
| Debt / assets | Interest-bearing debt ÷ closing assets. Legacy review > 55%. |
| Days receivables | 365 × closing receivables ÷ net operating revenue. |
| Days inventory and payables | 365 × closing inventory or trade payables ÷ COGS including D&A. |
| Cash conversion cycle | Days receivables + days inventory − days payables. |
| CFO / debt, current liabilities, or estimated gross CapEx | CFO ÷ each denominator. Estimated gross CapEx = change in (tangible PPE + intangibles + CWIP) + current D&A. |
| Assignment 2 CFO / computed PAT | CFO ÷ [computed PBT × (1 − reported tax expense / reported PBT)]. The coursework ratio used in the notes uses reported PAT. |
| Debt / equity | Interest-bearing debt ÷ total equity including non-controlling interest. |
| DOL / DFL / DCL | DOL is %Δ computed EBIT ÷ %Δ net revenue. DFL is %Δ computed PBT ÷ %Δ computed EBIT. DCL is %Δ computed PBT ÷ %Δ net revenue. Computed PBT = net revenue − total expenses. Computed EBIT = computed PBT + finance costs. Zero comparison bases or zero growth denominators produce unavailable ratios. |

The original review weights are CFO/PAT 3, receivables gap 3, inventory gap 2, accruals 3, debt/assets 1. At least three rules must be evaluable. Divide flagged weight by evaluable weight, multiply by 100 and round to the nearest integer. High starts at 60, moderate at 30, and lower results are low priority. Cash conversion and accruals share inputs. Independent judgment and sector context remain important.

### Reporting and reconciliation

Amounts are converted to crores of their declared currency using a fixed scale factor. The app performs no foreign exchange conversion. Mapping trace records the raw value, source scale, original label, workbook, worksheet and cell. A source conflict requires revision approval and archives the earlier version. Comparable restated periods remain calculable but carry a warning to review the reporting vintage.

When inputs are available, the app checks assets against liabilities and equity, current plus non-current assets against total assets, opening cash plus reported change against closing cash, and short- plus long-term borrowings against total debt. A gap must exceed the larger of 0.03 crore or 0.1% of the larger absolute value to raise a reconciliation warning. Incomplete statements and missing or unusable inputs are visible at the period or ratio level. Reconciliation warnings call for source review and do not supply replacement figures.

## Benford and discrete Kolmogorov–Smirnov

Use a defined population of comparable naturally occurring amounts, such as transaction values from a specific ledger and period. Exclude assigned identifiers, truncated price schedules, repeated records, and duplicated totals before ingestion. Repeated amounts can be valid when they represent distinct events. The software cannot infer sampling independence from a column of numbers. The user attests to suitability. Blanks and zeros are excluded, sign is ignored and the first non-zero digit is extracted from the original represented amount. No financial amounts are imputed.

For digits `d = 1..9`, `p(d) = log10(1 + 1/d)`. Observed shares use the count of eligible nonzero amounts. The two-sided KS statistic is the maximum absolute difference between observed and expected cumulative probabilities across the nine digit bins. Discreteness and ties change the null distribution. The app uses 30,000 independent multinomial draws from the exact probabilities for the observed sample size, with a fixed seed. The p-value is `(1 + count(simulated D >= observed D)) / 30,001`. Inference uses `p <= .05`. See the first-digit KS and simulated null discussion in [Statistical models and the Benford hypothesis](https://link.springer.com/article/10.1007/s11749-023-00881-y).

The app requires more than 40 non-zero observations, a largest-to-smallest ratio of at least 100, and the analyst’s suitability confirmation. The sample size comes from the notes. The range requirement is a conservative project criterion. Failing any gate suppresses inferential p-values and flags. The design allows a descriptive chart and source review with a small or unsuitable sample.

Assignment 3 calculates digits using three significant figures in scientific notation, and uses rounded expected percentages `30.1, 17.6, 12.5, 9.7, 7.9, 6.7, 5.8, 5.1, 4.6` and a continuous comparison cutoff of `1.36 / sqrt(n)`. The optional coursework figures reproduce that convention. The production screen uses raw leading digits and the discrete test. The notes favor investigating the conservative signal when the M-Score and Benford disagree. The dashboard prompts that review while keeping both results and their assumptions visible.

The cheat sheet describes gathering statement aggregates across three or more years and using the continuous cutoff. The application presents automatic Moneycontrol statement observations as descriptive evidence and tests suitable annual transaction samples or a suitable pool of annual samples. Transaction pooling requires a common reporting basis, currency, amount unit and population identifier, plus analyst confirmation of independently collected, non-overlapping records. Identical annual observation vectors and unsuitable pools cannot support inference. The case can retain an older unassigned sample, which is excluded from yearly comparisons and pools.

One automatic population contains one statement family within one reporting series. Balance-sheet detail and income, expense and tax components come from approved source labels. The supplied cash-flow files mostly contain section totals, so the cash-flow detail population can be empty. The app excludes subtotals, overlap, nonmonetary values, blanks, zero and repeated evidence for the same line in the same year. Equal amounts on different source lines remain separate. It withholds pooling if contributing years have incompatible source units or closing months. The preview shows the original cells and exclusions. For a non-empty population the app displays first-digit frequency and the discrete maximum cumulative distance D, with no inferential p-value or flag. The coursework comparison remains separately labelled as a numerical comparison.

## Altman financial distress

For a company with a verified type, annual scores use the selected formula below. The X variables are ratios, with total assets as the denominator for X1, X2, X3 and X5. Working capital is current assets less current liabilities. Use retained earnings separately identified in the statements or notes. The FAL lecture's HUL example used total reserves and surplus as a proxy, which the application excludes without explicit retained-earnings evidence.

| Variable | Numerator and denominator |
| --- | --- |
| X1 | Working capital / total assets |
| X2 | Retained earnings / total assets |
| X3 | FAL classroom computed EBIT / total assets. The published variants use reported EBIT or explicitly derive it from reported PBT plus finance costs. |
| X4 | FAL uses market equity / book interest-bearing debt. Original Z uses market equity / total book liabilities. Z″ uses book equity / total book liabilities. |
| X5 | Net operating revenue / total assets. Z″ omits the sales term. |

| Model | Formula | Applicability | Classification |
| --- | --- | --- | --- |
| FAL classroom | 1.2X1 + 1.4X2 + 3.3X3 + 0.6X4 + 0.999X5 | Confirmed listed manufacturer | Distress below 1.81, safe above 2.91, grey otherwise |
| Altman original Z | 1.2X1 + 1.4X2 + 3.3X3 + 0.6X4 + 0.999X5 | Confirmed listed manufacturer | Distress below 1.81, safe above 2.99, grey otherwise |
| Altman Z″ | 6.56X1 + 3.26X2 + 6.72X3 + 1.05X4 | Confirmed nonfinancial non-manufacturer | Distress below 1.10, above distress cutoff otherwise. No separate upper zone is assigned in this implementation. |

Both manufacturing variants require manual market equity in crore of the series currency, a source and a date in the confirmed fiscal closing month. Use the value at or nearest to fiscal close with evidence. The app checks year and month, and cannot verify the date against a trading calendar. A zero obligation denominator is unavailable. The variants exclude banks, NBFCs, insurers and other financial institutions. Altman measures distress independently of the Beneish earnings review. Methodology sources include FAL Session 3 slides 30 and 37–38, Session 4 slides 12–30 and class notes pp. 13–14 and 30. [Altman 1968 paper](https://onlinelibrary.wiley.com/doi/10.1111/j.1540-6261.1968.tb00843.x) [Altman 2002 NYU working paper](https://w4.stern.nyu.edu/finance/docs/WP/2002/pdf/wpa02041.pdf)

## Validated workbook reconciliation

Phase 1.4 reran the FAL assignment tests and reconciled eight selected standalone and consolidated Moneycontrol scopes, including staged confirmation. The workbook constraints remain visible in the result, including Meesho standalone's zero prior receivables and missing real-company Altman inputs. [Phase 1.4 financial verification](phase-1.4-validation.md#original-financial-data)

| Verification | Result |
| --- | --- |
| Assignment 1 Eicher FY2024–2026 | Cost of sales before D&A and gross margin reconcile to rows 5 and 7. |
| Assignment 2 Eicher FY2026 | Days ratios, cash coverage and operating and financial leverage reconcile to nine cached results. Reported CFO/PAT and the assignment’s computed-PAT version are both shown. |
| Assignment 3 Eicher FY2026 vs FY2025 | Eight indices and weighted terms reconcile. M-Score is −2.6248402491. |
| Assignment 3 Eicher FY2025 vs FY2024 | Eight indices and weighted terms reconcile. M-Score is −2.1113111704. |

| Assignment 3 Benford series | N | Workbook D | Workbook cutoff | Observations |
| --- | ---: | ---: | ---: | --- |
| Balance sheet | 94 | 19.3213% | 14.0273% | Excel rounds 1,999.26 to 2.00E+03. The production digit is 1. The worksheet’s rounded counts are reproduced in the coursework comparison. |
| Income statement | 64 | 13.6500% | 17.0000% | The workbook’s text label conflicts with its numerical cutoff. The computed value is below that cutoff. |
| Cash flow | 24 | 6.4667% | 27.7609% | Below the minimum for app inference. |

Comparisons validate calculation parity, not issuer integrity. The workbook series were used for descriptive reconciliation. Their totals and related lines are not independently sampled ledger data. Both forensic models call for review of filings and accounting policies before any conclusion.
