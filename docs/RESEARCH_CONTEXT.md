# FinForensics AI — Research Context

**Audience:** External academic research assistant working on financial-forensic methodology and a future retrieval-augmented generation (RAG) knowledge base.  
**Baseline:** Application version `0.3.0`, through Phase 2.0.1B and its Groq strict-schema compatibility hotfix. This document describes the repository as inspected on 4 December 2026. All examples below are synthetic and contain no saved-company or workbook data.

## 1. Objectives and intended use

FinForensics AI is a local research workspace for screening financial reporting patterns in Indian listed companies and IPO candidates. Its purpose is to identify periods, accounts and disclosures worth investigating, reproduce the underlying computations, and carry a traceable observation from the source cell to the analyst. It supports portfolio and capstone demonstrations, comparative research, early-stage due diligence, and design of a reproducible forensic investigation protocol. It does not establish fraud, give an audit opinion, recommend an investment, verify an issuer's disclosures, or produce a calibrated company-level probability.

Keep four outputs separate in any research design: **earnings-manipulation screening** (Beneish), **financial distress screening** (Altman), **digit distribution evidence** (Benford/KS), and **review priority** (a weighted project heuristic). None serves as ground truth for another. Narrative interpretation is an additional layer over these outputs.

### Evidence and methodology labels

| Label | Meaning in this document |
| --- | --- |
| **Implemented** | Exists in current application code. This label makes no claim about predictive validity. |
| **Coursework-derived** | Reproduces or adapts the FAL class notes, slides or assignment workbooks. Private course files are excluded. |
| **Published research** | Identifies an external method or starting reference. The app may use different mappings, cutoffs, applicability gates or numerical implementations. |
| **Project rule** | Engineering, eligibility or analyst-triage choice. Its use does not imply external validation. |
| **Proposed** | A research or development candidate. It is currently absent from the app. |
| **Unverified** | An empirical or operational assumption that needs independent evidence. |

## 2. Development baseline and roadmap

| Phase | Implemented outcome |
| --- | --- |
| 1.0–1.1 | Deterministic screening and evidence dashboard, workbook/CSV/manual entry, reviewable mappings, dynamic annual histories, reporting-series isolation, and CSV/XLSX exports. |
| 1.2 | Dedicated Moneycontrol mapping, provenance and completeness diagnostics, Altman variants, descriptive statement-digit extraction, independent transaction samples, numerical reason codes, contextual financial interpretations. |
| 1.3A–1.3C | Normalized SQLite with migration safeguards, bounded computation and Benford null caches, single-upload workbook staging. |
| 1.3D–1.3E | Generated TypeScript contracts from FastAPI OpenAPI, read-only statement revision comparisons and audit export, measured performance review. |
| 1.4 | Documented workbook and coursework reconciliation, isolated browser verification and local security review. This established calculation and workflow parity on selected test cases. It did not establish predictive accuracy across issuers. |
| 2.0–2.0.1B | Consent-gated Groq integration, offline mock, compact evidence, token budgeting, canonical citations, deterministic checks and rendering of financial claims, sanitized provider diagnostics, and restoration of the earlier strict wire schema. The last recorded release verification is 157 Python tests plus contract, TypeScript, build and isolated browser checks. Hosted acceptance after the latest hotfix was not verified by those tests. |

**Proposed sequence, without committed release dates**

1. Define target events, evidence rules, exclusion criteria, benchmark datasets and an analyst evaluation protocol. Compare the current classroom methods against published baselines without replacing the reproducible baseline.
2. Add read-only document registration and safe extraction for annual reports and offer documents. Capture original layout, tables, page coordinates, metadata, filing versions and extraction quality. Prototype OCR only for scans that need it.
3. Build separately managed academic and issuer-document corpora. Evaluate retrieval, citations, abstention, conflicting evidence, point-in-time filters and analyst usefulness before enabling generated documentary findings.
4. Consider local inference, analyst-reviewed evidence packages and controlled deployment after evaluating quality, permissions and reproducibility. No PDF ingestion, OCR, embeddings, vector index, document retrieval, report persistence, Ollama adapter or composite AI risk model is implemented at this baseline.

## 3. Financial inputs, lineage and comparability

The case identifier is `universe:symbol`, where `universe` is `Listed` or `IPO`. A statement is keyed by case, `basis` (`Standalone` or `Consolidated`), `currency` and ending `fiscal_year`. `end_month`, `source`, `restated`, `warnings`, `provenance`, and optional `market_equity` are retained. The year schema supports 1900–2199. A paired measure uses FY `t−1` only when present in the same reporting series with a matching closing month. If exactly one month is known, or both are known and differ, the pair is unavailable. Two unknown months are accepted for legacy compatibility. A visible range can still use a compatible comparison year outside the selected display window.

Amounts are normalized to crores of the declared currency. Factors for `units`, `thousands`, `lakhs`, `millions`, `crores`, and `billions` are respectively `10⁻⁷`, `10⁻⁴`, `0.01`, `0.1`, `1`, and `100`. No FX conversion is performed. Analysts review inferred labels, units, currencies and reporting bases. Moneycontrol profiles map populated annual source rows from original P&L, balance sheet and cash-flow workbooks. Manual, standardized and generic formats are available. Other layout coverage is bounded by tested labels and reviewable mappings. Workbook formulas use cached results. The app does not recalculate Excel formulas.

| Group | Canonical field definitions |
| --- | --- |
| Revenue, income and cash flow | `revenue`: net revenue from operations excluding other income. `profit`: reported PAT for the period. `continuing_profit`: profit from continuing operations. `operating_cash_flow`: net cash from operating activities. `reported_pbt`, `tax_expense` and `reported_ebit` are distinct inputs. |
| Expenses | `cost_of_sales`: comparable COGS including D&A, reported or derived. `total_expenses`, `finance_cost`, `depreciation` (D&A) and `sga` are separate. FAL Assignment 3 uses Other Expenses as a proxy for `sga`. |
| Operating assets | `receivables`: net trade receivables. `inventory`, `current_assets`, `noncurrent_assets`, `total_assets`, `ppe` (net tangible PPE), `intangibles`, `cwip` (capital work in progress), and `noncurrent_investments` are distinct. |
| Obligations | `current_liabilities`, `noncurrent_liabilities`, `total_liabilities` (excludes equity), `trade_payables`, `short_term_debt`, `long_term_debt`, `debt` (interest-bearing), and `total_liabilities_equity` serve different formulas. |
| Equity | `equity` includes non-controlling interest where applicable. `owners_equity` and `minority_interest` are separately mapped. `retained_earnings` is identified on its own. `reserves_and_surplus` is disclosure only. `market_equity` is a positive value in scope currency and crore with a source and an `as_of` date in the confirmed fiscal closing month. The app checks year and month, and does not verify a trading calendar. |
| Cash checks | `opening_cash`, `cash_change`, `closing_cash` reconcile the movement separately from CFO. |

**Implemented derivations.** When a direct field is absent, compatible complete inputs can establish `cost_of_sales = total_expenses − finance_cost − sga`, `debt = short_term_debt + long_term_debt`, `total_liabilities = current_liabilities + noncurrent_liabilities`, and `equity = owners_equity` for standalone or `owners_equity + minority_interest` for consolidated. A negative derived COGS is invalid. `working_capital = current_assets − current_liabilities`. Coursework `pbt = revenue − total_expenses` and `ebit = pbt + finance_cost` are computed values, separate from reported PBT and EBIT. Continuing profit and reported PAT may share a source only where the disclosure establishes equivalence. Missing inputs never imply a reported zero.

**Lineage.** Mapped source fields preserve workbook, sheet, cell, label, original unit, parsed number and original cell representation where available. Results can expose dependencies and derivations. An approved conflicting import archives the previous saved statement transactionally. A revision in this audit history records an application change. An issuer restatement needs its own supporting filing and date. The `restated` marker can coexist with calculated figures and raises a vintage-comparability warning.

## 4. Earnings screening — eight-variable FAL Beneish model

The engine (`backend/analysis.py`, financial method version `fal-1`) implements the FAL Assignment 3 specimen, supported by the class notes Sessions 1–7, Sessions 6–7 slides and midterm formula sheet. The implementation requires all eight components and a comparable predecessor for the composite. Current-only ratios such as TATA can still be displayed separately.

```text
M = −4.840 + 0.920 DSRI + 0.528 GMI + 0.404 AQI + 0.892 SGI
           + 0.115 DEPI − 0.172 SGAI − 0.327 LVGI + 4.697 TATA
Composite review rule: M > −1.78
```

| Index | Implemented formula | Coursework component screen and review context |
| --- | --- | --- |
| DSRI | `(receivables / revenue)t ÷ (receivables / revenue)t−1` | `> 1`. Check credit terms, collections, receivables ageing and business mix. |
| GMI | `gross_margin(t−1) / gross_margin(t)`, where `gross_margin = (revenue − cost_of_sales) / revenue` | `> 1`. Uses COGS including D&A. Both margins must be positive. Check margin compression and cost classification. |
| AQI | `residual_share(t) / residual_share(t−1)`, where `residual_share = 1 − (current_assets + ppe + cwip + noncurrent_investments) / total_assets` | `> 1`. Parts must not exceed total assets. Review capitalisation and the composition of residual assets. |
| SGI | `revenue(t) / revenue(t−1)` | `> 1`. Measures revenue growth. Check volume, pricing, acquisition and perimeter effects. Growth alone supplies no evidence of aggressive accounting. |
| DEPI | `dep_rate(t−1) / dep_rate(t)`, where `dep_rate = depreciation / (ppe + intangibles + depreciation)` | `> 1`. CWIP excluded. Review depreciation policy, useful lives and asset mix. |
| SGAI | `(sga / revenue)t ÷ (sga / revenue)t−1` | `< 1` under classroom direction. Inspect operating leverage, expense reclassification and the proxy. |
| LVGI | `[(current_liabilities + long_term_debt) / total_assets]t ÷ [(current_liabilities + long_term_debt) / total_assets]t−1` | `< 1` under classroom direction. Do not add short-term debt again to current liabilities. Review liability classification and funding. |
| TATA | `(continuing_profit − operating_cash_flow) / closing total_assets` | `> 0`. Check non-cash income and accrual timing. Its configured cutoff is zero. |

Ratio bases and any intermediate denominator must meet the engine's positive-base rules. The composite uses strict `>` on the computed score. Generic component and ratio flags use strict directions with an absolute `1e−10` cushion at the boundary. An index flag, including high DSRI, supplies an investigation lead and cannot establish overstatement or manipulation. The engine withholds the composite for issuers it identifies as financial. Sector-based classification is imperfect and should be researched separately.

**Methodological distinction.** The published 1999 unweighted probit specification reports TATA coefficient **4.679**. The FAL implementation uses **4.697**, different accrual and accounting mappings, and a coursework cutoff. The FAL midterm sheet's reported-period-profit label for TATA conflicts with the Assignment 3 cell mapping to continuing operations. The app follows the assignment. Reconciliation validates software parity with the chosen specimen. It does not establish India-specific discrimination, calibration or transportability. [Beneish, *The Detection of Earnings Manipulation* (1999)](https://rpc.cfainstitute.org/research/financial-analysts-journal/1999/the-detection-of-earnings-manipulation)

## 5. Financial distress — Altman variants

| Variable | Implemented definition |
| --- | --- |
| `X1` | `(current_assets − current_liabilities) / total_assets` |
| `X2` | `retained_earnings / total_assets` |
| `X3` | `EBIT / total_assets`. FAL uses computed EBIT. The two other variants use `reported_ebit` when available, with `reported_pbt + finance_cost` as the implemented fallback when reported EBIT is absent. |
| `X4` | FAL: `market_equity / debt`. Original Z: `market_equity / total_liabilities`. Z″: `equity / total_liabilities`. |
| `X5` | `revenue / total_assets`, omitted from Z″. |

| Variant | Exact implemented coefficients and zones | Eligibility and source |
| --- | --- | --- |
| `fal` | `Z = 1.2 X1 + 1.4 X2 + 3.3 X3 + 0.6 X4 + 0.999 X5`. Distress `< 1.81`, safe `> 2.91`, grey otherwise. | Confirmed listed public manufacturer. Coursework Session 3 slides 30 and 37–38, Session 4 slides 12–30 and class notes pp. 13–14, 30. |
| `original` | Same coefficients with the original-variant input definitions above. Distress `< 1.81`, safe `> 2.99`, grey otherwise. | Confirmed listed public manufacturer. Published original model lineage, with software-specific field mappings. |
| `nonmanufacturing` | `Z″ = 6.56 X1 + 3.26 X2 + 6.72 X3 + 1.05 X4`. Distress `< 1.10`, otherwise above distress cutoff. | Confirmed nonfinancial non-manufacturer. The app uses no upper safe-zone threshold and adds no emerging-market constant. |

Analysts explicitly select an applicable variant and confirm issuer type. Manufacturing variants require dated market equity. A missing component, zero required denominator or inapplicable issuer blocks the composite. Banks, NBFCs, insurers and financial institutions are excluded by issuer classification and sector terms. Separately reported retained earnings are required even though a classroom example used reserves and surplus as a proxy. A score cannot indicate that the issuer manipulated earnings. [Altman, original 1968 paper](https://onlinelibrary.wiley.com/doi/10.1111/j.1540-6261.1968.tb00843.x) · [Altman, 2002 NYU working paper](https://w4.stern.nyu.edu/finance/docs/WP/2002/pdf/wpa02041.pdf)

## 6. Cash, working capital and review priority

Let `growth(x) = x(t)/x(t−1) − 1`. The following weighted thresholds are legacy **project rules**, distinct from any coursework or published model threshold.

| Rule | Formula | Flag | Weight |
| --- | --- | --- | ---: |
| `CASH` | `operating_cash_flow / profit`, with positive reported PAT required | `< 0.70×` | 3 |
| `REC` | `growth(receivables) − growth(revenue)` | `> 15` percentage points | 3 |
| `INV` | `growth(inventory) − growth(cost_of_sales)` | `> 15` percentage points | 2 |
| `ACC` | `(profit − operating_cash_flow) / [(total_assets(t) + total_assets(t−1))/2]` | `> 8%` | 3 |
| `LEV` | `debt / closing total_assets` | `> 55%` | 1 |

At least three of the five must be evaluable. `review_score = floor(100 × flagged_weight / evaluable_weight + 0.5)`. High priority starts at `60`, moderate at `30`, and low is below `30`. Fewer than three available rules gives **Insufficient data**. Missingness changes the weight denominator, so two equal scores can represent different evidence and coverage. CASH and ACC share inputs, and the thresholds and weights are uncalibrated. Beneish, Altman, Benford, contextual observations and LLM output do not contribute points. Research should retain coverage and flagged-rule composition alongside any comparison.

| Additional implemented screen | Formula or distinction |
| --- | --- |
| `FAL_CFO` and `A2_CFO` | Coursework reported CFO/PAT has a separate `< 1.00×` screen. `A2_CFO = CFO / [computed PBT × (1 − tax_expense / reported_pbt)]`, following Assignment 2. |
| `WC`, `DR`, `DI`, `DP`, `CCC` | `WC = current_assets − current_liabilities`. Days ratios use 365 times closing receivables/revenue, inventory/COGS, and trade payables/COGS, respectively. `CCC = DR + DI − DP`. Closing balances and 365 days are conventions. |
| `CFO_DEBT`, `CFO_LTB`, `CFO_CL`, `CFO_CAPEX` | CFO divided by interest-bearing debt, long-term borrowings, current liabilities, or estimated gross capex. The last proxy is `Δ(ppe + intangibles + cwip) + current depreciation`, which can reflect acquisitions and disposals. No weighted threshold applies. |
| `SALES_GROWTH`, `REC_GROWTH`, `INV_GROWTH`, `COGS_GROWTH` | `growth(x)` applied to net operating revenue, trade receivables, inventories and comparable cost of sales. |
| `GPBDA`, `DE` | Assignment 1 gross margin before D&A is `(revenue − [cost_of_sales − depreciation])/revenue`. Debt/equity is `debt/equity`, with positive equity required. |
| `DOL`, `DFL`, `DCL` | `growth(computed EBIT)/growth(revenue)`, `growth(computed PBT)/growth(computed EBIT)`, and `growth(computed PBT)/growth(revenue)`, respectively. The coursework permits signed EBIT/PBT growth bases and signed growth denominators in these leverage ratios. Zero bases remain invalid. |

## 7. Missing inputs, reconciliation and interpretation

Unavailable numerical values are JSON `null`, with reason codes and explanations. Charts show gaps and exports leave those numeric cells blank. `missing_inputs`, `zero_denominator`, `indeterminate` (0/0), `negative_denominator`, `non_finite` (including NaN, infinity and overflow), `invalid_input`, `incompatible_periods`, `incomplete_components`, `not_applicable`, and `model_not_configured` are distinct. Digit output adds `unsuitable_sample` and `no_observations`. Genuine zeros and permitted negative values remain visible. Independent valid metrics still run when another calculation fails. The engine does not cap extreme finite ratios.

Reconciliation checks reported assets against liabilities plus equity, closing assets against current plus non-current assets, calculated liabilities plus equity against assets, cash movement, and borrowing components against reported debt. Where inputs exist, the tolerance is `max(0.03 crore, 0.001 × max(abs(expected), abs(reported)))`. A warning requests source review and supplies no replacement. It is separate from a review-rule flag.

| Deterministic observation | Interpretation rule |
| --- | --- |
| Reported zero long-term borrowings or confirmed zero total debt | CFO coverage shows undefined or indeterminate. Reduced borrowing exposure can be potentially favourable. Short-term borrowing, conflicting debt lines, leases, finance costs, negative liquidity measures and sector context can qualify the observation. |
| Zero finance costs | Check classification, lease/interest treatment and capitalised interest, especially when borrowing is positive. |
| Zero inventory | Evaluate stock dependence and any comparable positive prior balance. Low inventory can be normal in services. A positive amount after a zero base has no growth percentage. |
| Zero operating revenue | Review business continuity and the coverage of the mapped line in context. An increase after zero has no growth percentage. |
| Zero reported PAT | CFO/PAT is unavailable, and the direction of CFO is reported separately. Positive CFO, cash outflow, zero CFO and missing CFO lead to different explanations. |
| Negative book equity | Debt/equity is unavailable. The book deficit and concurrent liquidity pressure merit context. Signed equity is still a valid numerator where a selected Altman formula permits it. |

Interpretation tones are `potentially_favourable`, `context` and `review`. They guide review without providing additional weights or independent evidence of an event. A label such as “working capital increased” reports signed numerical direction. It does not establish improved financial condition.

## 8. Benford and discrete KS

**Published foundation and implemented test.** For first digit `d = 1,…,9`, `p(d) = log10(1 + 1/d)`. Compute `q(d) = observed_count(d)/n` and `D = max_k |Σ[d=1..k](q(d) − p(d))|`. `D` is a two-sided maximum cumulative distance on nine bins. Use the first non-zero digit of the original represented absolute amount. Exclude zeros, blanks and unusable values. Equal monetary values can both count if they represent distinct observations.

The inference engine (`discrete-ks-1`) draws **30,000** multinomial vectors with fixed seed **1729**, each of size `n` with the exact expected Benford probabilities. It computes a KS distance for each vector. The p-value is `(1 + number of simulated D ≥ D_observed − 10⁻¹²) / 30,001`. Reject the specified digit null for review at `p ≤ 0.05`. The displayed critical distance uses the higher empirical 95th percentile. Simulation is reproducible and bounded. Its null assumes a suitable observation population. [Barabesi, Cerioli and Di Marzio, *Statistical models and the Benford hypothesis: a unified framework* (2023)](https://link.springer.com/article/10.1007/s11749-023-00881-y)

**Eligibility.** The analyst confirms a comparable, naturally occurring transaction population. The app requires at least **41 nonzero observations**, a largest-to-smallest magnitude ratio of at least **100** and no retained evidence of non-finite input contamination. The sample-size gate is coursework-derived and the span gate is a project choice. Neither verifies independence, absence of selection effects, or statistical power. Unsuitable samples can show descriptive counts and distance, with inference withheld. Pooling requires at least two annual samples of the same basis, currency, population identifier and unit, with separate eligibility and cross-year independence/non-overlap attestations. Exact duplicate ordered vectors block pooling. The processing limit is 20,000 observations. An older unassigned sample remains separate from annual comparisons and pools.

**Automatic statement samples.** Moneycontrol candidates are extracted from approved monetary detail lines of one family at a time. Repeated source evidence, overlapping aggregates, subtotals, zeros and nonmonetary items are excluded. Compatible annual samples can be shown over a range, subject to declared unit and closing-month checks. Every automatic statement sample remains descriptive, even at large `n`. It provides neither an inferential p-value nor an inferential flag.

**Coursework comparison.** Assignment 3 extracts digits after rounding the scientific representation to three significant figures, compares against percentages `[30.1, 17.6, 12.5, 9.7, 7.9, 6.7, 5.8, 5.1, 4.6]` and displays `1.36/√n`. This comparison reproduces the classroom convention. The inferential engine uses original leading digits and the simulated discrete null. The notes' preference for investigating the more conservative signal when tests disagree is a review convention worthy of evaluation, especially under repeated tests. Neither digit deviation nor agreement establishes financial misconduct or integrity.

## 9. Financial evidence ledger and AI interpretation

### Implemented evidence path

`backend/brief_evidence.py` projects quantitative results for one case, series and fiscal-year scope into a ledger with `company`, `sector`, `synthetic`, `basis`, `currency`, `years`, `facts` and `trends`. Each fact has a case-and-scope-local ID, label, fiscal year or null, numeric `value` or null, `unit`, `status`, `reason_code`, `note`, optional `review_operator` and `review_threshold`, and a list of local source references. The current statuses are `observation`, `flagged`, `unavailable`, `context`, `favourable`, and `warning`. IDs such as `FY2026.BENEISH.DSRI`, `FY2026.CASH`, `FY2026.CONTEXT.zero_long_term_borrowings`, `KS.POOLED` and `SCOPE.1` distinguish metrics, interpretation, statistical evidence and scope warnings. They are not global immutable document or dataset identifiers. A revision can change the facts associated with the same ID.

The ledger includes scoped scores and components, selected historical indicators, contextual observations, missing inputs, reconciliation checks and digit summaries. Trend records reference previous and current fact IDs for CFO, PAT, CFO/PAT and working capital when both readings occur within the selected scope and the engine supplies a comparable period. They encode `direction`, signed `change`, `change_pct`, endpoint `signs` and `limitation`. Percent change requires a positive starting value and nonnegative end value. A crossing from a negative base can show a signed change and sign transition with `change_pct: null`.

**Synthetic excerpt** showing the local shape, omitting unrelated ledger rows and fields:

```json
{
  "company": "Synthetic Research Issuer",
  "sector": "Services",
  "synthetic": true,
  "basis": "Consolidated",
  "currency": "INR",
  "years": [2025, 2026],
  "facts": [
    {"id": "FY2025.WC", "year": 2025, "label": "Working capital", "value": -20, "unit": "crores", "status": "observation", "sources": []},
    {"id": "FY2026.WC", "year": 2026, "label": "Working capital", "value": 10, "unit": "crores", "status": "observation", "sources": []},
    {"id": "FY2026.CASH", "year": 2026, "label": "CFO / PAT", "value": 0.6, "unit": "multiple", "status": "flagged", "review_operator": "<", "review_threshold": 0.7, "sources": []}
  ],
  "trends": [
    {"previous_id": "FY2025.WC", "current_id": "FY2026.WC", "direction": "up", "change": 30, "change_pct": null, "signs": "-+", "limitation": "percentage_requires_positive_base_and_nonnegative_end"}
  ]
}
```

The hosted projection dictionary-encodes metric labels and notes, uses compact fact arrays, and references trend endpoints by row number. It sends company/sector, the selected scope and structured financial summaries, and can include up to eight limited cell hints. It excludes direct source labels, files and sheet names, raw workbook or transaction values, and private coursework. Under budget pressure it first drops cell hints, then can omit selected unflagged historical supporting `CFO_DEBT`, `CFO_LTB` and `SALES_GROWTH` observations. Core material facts and unavailable/flagged evidence remain protected. A request that still cannot fit is rejected. Source provenance remains available to the analyst locally. Hosted processing requires affirmative consent because even the narrowed ledger contains issuer financial information.

### Provider, validation and token boundaries

- **Transport.** FastAPI calls an asynchronous interchangeable provider through `backend/providers.py`. An offline mock runs without network access. The Groq Chat Completions adapter uses server-side configuration and defaults to `openai/gpt-oss-20b` with low reasoning effort. The app can run with hosted interpretation disabled. `GET /api/ai/status` and the per-case budget preview are local. The per-case generation endpoint requires explicit action and hosted consent. No ingestion or ordinary dashboard calculation triggers inference.
- **Strict wire contract.** The named `financial_brief` schema uses `strict: true`, closed objects and a shared finding definition. Every section is required. An executive finding is an object and the other sections are arrays, which may be empty. The evidence ID enum contains exactly the transmitted IDs. The restored wire shape treats `text` as a string and the model is instructed to return an approved intent code rather than a paragraph. The separate local validator determines whether that text is a valid intent. Groq's support for documented schema features does not prove a particular hosted request succeeds. [Groq structured-output schema](https://console.groq.com/docs/structured-outputs)
- **Citations and semantics.** `backend/brief_service.py` validates the response structure, exact IDs and section support, and rejects citations to absent or omitted facts, duplicates and blank findings. `backend/brief_semantics.py` enforces the intent set and checks evidence compatibility, actual direction for a comparable cited pair, and the comparison of a single measured fact to its own unrounded cutoff. For example, a hosted finding `{"text":"up","evidence_ids":["FY2025.WC","FY2026.WC"]}` passes for the synthetic pair above. `down` would reject the brief. A validated intent renders with deterministic wording and original values. Hypothesis templates are explicitly conditional. Unavailable inputs alone do not support an adverse claim. Distress requires appropriate Altman evidence, and a concern needs a flag, warning, or measured negative CFO or PAT as an anchor. Section rules and templates limit what can be asserted. They do not ensure that the model selected the most material issue, weighed contradictory evidence fairly or covered every available fact.
- **Budget and quota.** The evidence scope is capped at a five-fiscal-year span for brief generation, separate from the dynamic quantitative history. The example configuration uses a 5,500 estimated input cap, 1,500 completion allowance, 7,000 combined request target and 8,000 local rolling tokens-per-minute allowance. The code's fallback input limit is 24,000 if no setting is supplied, subject to the hosted combined target. Groq uses at most one third of the effective request target for completion. The local estimate sums system text, compact user JSON, strict response schema and framing. GPT-OSS estimates use a locally prepared `o200k_harmony` tokenizer. Other models or a missing vocabulary use a conservative UTF-8 size fallback. The framing allowance is 128 with a further 448-token reserve for tokenized semantic Groq requests, based on one observed undercount. This is a buffer and not an exact account of provider-side framing, caching, or schema compilation.
- **Failure and privacy boundaries.** A process-local gate holds one generation at a time and reserves combined estimated tokens. HTTP 429 handling respects safe quota and reset metadata. HTTP 400 diagnostics distinguish schema rejection, generation failure, parameter or size issues where possible. Only known error codes/parameters and standardized messages are exposed. Connection failures have bounded retries. Validation and quota failures have no automatic regeneration, hosted repair or second validation call. Briefs are transient, with no report persistence or document citations. Provider quotas can vary by model, organization and account. The local budget settings are a starting configuration rather than a quota entitlement. [Groq rate-limit guidance](https://console.groq.com/docs/rate-limits)

## 10. Technology, persistence and limitations

| Layer | Implemented components |
| --- | --- |
| Frontend and contract | Next.js, React, TypeScript, Tailwind CSS and Recharts. FastAPI exports OpenAPI and `openapi-typescript` generates the client contract. Browser views expose mapping, per-year diagnostics, history, audit and exports. |
| API and numerical engine | Python, FastAPI, Uvicorn, Pydantic, pandas, NumPy and SciPy. Excel readers use openpyxl for XLSX and xlrd for XLS. Hosted transport uses `httpx`. The financial and statistical engines are deterministic and independent of the provider. |
| Storage | SQLite schema v1 through `pysqlite3`. `companies` stores issuer scope and model selection. `financial_statements` stores period metadata and statement-level JSON for amounts and provenance, with separate observation arrays. `digit_samples` holds annual and unassigned sample metadata and amounts. `period_revisions` holds archived snapshots with scoped indexes and archive times. `schema_migrations` records releases. WAL, foreign keys, FULL synchronous mode and a 10-second busy timeout are enabled. Separate connections and transactions preserve snapshot reads and atomic revision writes. WAL still admits one writer at a time. |
| Working memory | Bounded content- and methodology-keyed result and simulation caches are process-local. Workbook preview stages parsed content under an opaque ID. Defaults are 15 minutes, eight batches and 64 MiB. Confirming a batch consumes it after successful commit, and restart clears pending previews. The cache can reuse the simulated null for matching configuration without sharing issuer observations. |

**Known financial limitations.** Annual data is heterogeneous and may lack line detail, confirmed reporting vintage, comparable year-end metadata, retained earnings, or reliable dated market equity. Vendor label matching and statement reconciliation cannot establish recognition policy, management intent, disclosure completeness or issuer-level ground truth. Assignments and selected workbook tests establish arithmetic/mapping parity only. The current cohort is unsuitable for estimating real-world sensitivity, specificity, base rates or prospective performance. Fixed rules and qualitative guidance can vary in relevance by sector and business model.

**Known technical limitations.** The platform is a local, single-user workspace. It has no public multi-tenant authorization or document-level access model. Local Host/origin guards, file and request limits, and spreadsheet-safe exports are part of the baseline. Public deployment would require a separate security design, including authentication, per-user case permissions, tenant separation, network security, safe file workflows and operational controls. Process-local staging, cache and quota reservations do not coordinate across workers. A local budget forecast does not guarantee provider acceptance. No production-scale capacity or live hotfix acceptance should be inferred from local regression and browser tests.

## 11. Proposed annual report, DRHP and RHP investigation

**Scope.** Start with audited annual financial statements and notes, the audit report, key audit matters where available, management commentary and relevant exchange releases. For IPO research capture the Draft Red Herring Prospectus (DRHP), Red Herring Prospectus (RHP), any updated drafts and corrigenda, and the final prospectus when relevant. Use official issuer, exchange or regulator copies and store the source's document stage and filing date. A stage or version difference is an item for comparison. An audit qualification, restatement, later regulatory finding or allegation has its own evidentiary status and chronology. [SEBI filings catalogue](https://www.sebi.gov.in/filings.html)

**Candidate investigation units.** Where available, compare restated financial information and reconciliation notes, recognition policies, receivable ageing and post-close collections, customer concentration, related-party transactions, expense capitalisation, inventory provisioning, commitments, contingent liabilities, borrowings and covenants, audit qualifications or emphasis, changes in accounting policy, use of proceeds, and working-capital assumptions. Record whether a topic appears as a number, an issuer explanation, an auditor statement, a risk-factor disclosure, or an externally corroborated outcome. Similar wording in different documents does not establish independence.

**Proposed workflow.** Register file identity and version, securely parse text and tables, OCR only as needed, verify layout and page coordinates, retrieve within a confirmed issuer and date scope, and present the passages for analyst review. Preserve distinctions between issuer, subsidiary and group perimeter, standalone and consolidated series, period, currency and units. Track differences across sources and across revisions without overwriting earlier evidence. Quote sparingly under the relevant rights and retain source page, section, table row/column, printed and PDF page numbers, and a confidence or review state. Missing retrieval should produce an explicit coverage or abstention result. The deterministic financial engine and its source cells remain independent of the extraction and retrieval pipeline.

## 12. Proposed separation of research and issuer evidence

| Domain | Sources and keys | Allowed use |
| --- | --- | --- |
| **Academic and regulatory knowledge** | Peer-reviewed literature, primary papers, official accounting/auditing standards, regulatory publications and licensed materials. Record work ID, authorship, publication version, effective dates, jurisdiction, method, study population, limitations, license and citation locator. | Explain a method, suggest investigation questions, identify relevant disclosures and compare prescriptions by date or jurisdiction. General knowledge does not prove a fact about a specific issuer. |
| **Company documentary evidence** | Official filings and permissioned documents for a verified issuer. Record `issuer_id`, filing type, document version and content hash, publication date, covered periods, reporting scope, locator, original text/table, extraction method and review state. | Substantiate or challenge company-specific claims within the permitted scope and as-of date. Issuer disclosures, auditor text and regulator findings retain distinct authorship and authority. |
| **Deterministic financial evidence** | Model and method version, inputs, period selection, statement vintage or content identity, metric ID and source provenance. | Establish the calculated observation and its scope. It cannot establish what a filing says unless the relevant source is separately verified. |

Different namespaces, filtering, provenance and access policies should keep the three domains separate even if a future interface joins them. A relationship table can link a metric to an investigative question, a method reference, a source passage and an analyst decision. Store retrieved evidence and analyst decisions as separate concepts. Prevent an issuer quote from becoming a general rule or a research rule from being cited as issuer-specific proof. Consider adversarial embedded instructions, table/text extraction errors, date leakage, contradictory filings, licensing and document retention. No indexing or RAG access path is currently implemented.

Example of a **proposed** cross-domain record without source data:

```json
{
  "claim_type": "issuer_observation",
  "issuer_id": "SYNTHETIC-RESEARCH",
  "as_of": "2026-09-30",
  "financial_refs": ["FY2026.BENEISH.DSRI"],
  "method_refs": ["method:beneish-1999"],
  "document_refs": [{"id": "filing:synthetic-rhp-v1", "pdf_page": 99, "section": "Trade receivables"}],
  "review_state": "unverified"
}
```

## 13. Research questions and decisions to challenge

| Question | Existing choice or assumption to evaluate | Suggested evidence or evaluation |
| --- | --- | --- |
| What outcome is being detected? | Earnings manipulation screens, distress, document disclosures, regulatory actions and fraud are separate labels. | Define events, decision dates, prediction horizons, adjudication rules and cases where outcomes are unknown. Avoid treating absence of enforcement as a verified negative. |
| Do existing Beneish mappings transfer? | FAL coefficient, cutoff, continuing-profit TATA, Other Expenses proxy, AQI assets, D&A and LVGI direction are accepted for coursework reproduction. | Build a crosswalk to original peer-reviewed variants and Ind AS line items. Compare variants with locked test sets, consistent reporting vintages and coverage by sector. |
| When should Altman be applied? | Uses issuer classification, specific debt/equity definitions, closing-month date checks and no upper Z″ zone. | Compare distress definitions, proxy EBIT, verified market equity date, retained-earnings availability, IPO lookback and industry-specific calibration. Test applicability gates and missingness. |
| Is weighted priority useful? | Five fixed weights, three-rule availability gate and 30/60 priority breaks. CASH and ACC are correlated. | Measure precision at a realistic analyst review budget. Test sensitivity to missing inputs and duplicated signals, threshold and weight stability, and whether coverage-aware or simpler baselines outperform it. |
| When is digit inference defensible? | Minimum 41, magnitude span of 100, user suitability confirmation, exact duplicate-vector guard, fixed Monte Carlo design and per-test alpha .05. | Study power, clustered and repeated records, multiplicity across issuers/years/accounts, scale/rounding, and alternative discrete tests. Compare controlled transaction sampling with descriptive statement evidence. |
| Can periods be compared without leaking hindsight? | Annual keys can pair two unknown closing months and use a prior year outside the visible range. Application archives record local revisions, not filing availability. | Build point-in-time panels keyed by original publication, amendments, restatements and group changes. Use issuer- and time-blocked splits to control leakage and survivorship bias. |
| What documentary evidence supports a claim? | Current workbook provenance proves the origin of an input line only. A numerical flag opens a question. | Set evidentiary standards for audited figures, auditor text, official findings, company statements and allegations. Evaluate contradictions, document maturity, independence and time validity with domain experts. |
| How should retrieval be evaluated? | A separate research and company evidence design is proposed. Its effectiveness is unverified. | Create an adjudicated benchmark with exact spans/table cells, version and page labels, misleading near matches, unanswerable queries and conflicting sources. Measure retrieval recall, citation correctness, claim support, numerical and scope accuracy, abstention, latency and analyst time. |
| What should the model be allowed to say? | The current closed intent set rejects free-form hosted assertions and permits only checked claims and templated hypotheses. | Compare analyst utility, omitted material evidence, hypothesis relevance and false assurance against a deterministic non-LLM baseline. Measure grounded narrative separately from completeness. |
| Which corpus materials may be indexed or transmitted? | Current consent covers only scoped financial evidence. It does not grant permission to ingest or host a document. | Establish licensing, permissions, source attribution, redaction, access and retention for each corpus. Include retrieval tests for cross-issuer or cross-user leakage and prompt injection. |

Research deliverables should preserve the implemented baseline, report counterevidence and failure cases, and propose alternatives with explicit validation criteria. Keep distinct reports for formula/mapping parity, statistical performance, document retrieval, and analyst decision support. An improvement in one layer does not establish an improvement in the others.
