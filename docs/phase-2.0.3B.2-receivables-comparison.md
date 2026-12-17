# Phase 2.0.3B.2 forensic financial observations

B.1 established which amounts the application can store, how each amount is sourced, and when two statements can be compared. B.2 uses that foundation to show whether net trade receivables and net operating revenue moved at different rates. The difference provides a specific question to investigate while leaving the legacy review score intact.

B.1 was checkpointed at `c5539505931954d82f2c4cc344ccedf672131c1d` on private `origin/main`. At checkpoint review, invalid incremental cash interest data correctly rolled back but returned HTTP 500. The route now returns a validation message and HTTP 422, with the saved amounts and revision history preserved. The review passed 47 targeted tests, 238 full Python tests, and API drift checks. Both GitHub Actions jobs passed. [B.1 checkpoint CI (original private CI)](https://github.com/Sabarnna1/FinForensics-AI/actions/runs/47870047233)

## Methodology admission

The authority is the final consolidated `WS-RWQ-01` record under `prior_rule_references` in `CONSOLIDATED_FINANCIAL_IMPLEMENTATION_CONTRACTS.json`. The selected delivery is `2.0.3B.2` in `IMPLEMENTATION_DEPENDENCY_ROADMAP.md` and `CONSOLIDATED_ACCEPTANCE_AND_RELEASE_GATES.json`, with `G-FIN` and `G-CLAIMS`. The underlying Workstream A rule is `EARNINGS_QUALITY_RULEBOOK.json#/rules/4`. The frozen originals remain in the ignored local research directory.

| Candidate | B.2 disposition | Reason |
| --- | --- | --- |
| Net receivables relative to net operating revenue growth | Active descriptive `receivables-growth-gap-1` | Reuses the exact existing `REC` difference. A positive difference can seed an investigation question. Legacy `REC > 15 pp`, weight 3, and DSRI retain their existing independent definitions. |
| CFO/PAT, accrual signals, DSO proxy and cash conversion context | Existing measures reused in their original views and reports | No duplicate measure or new threshold. The historical CapEx denominator remains the coursework estimate and has no role in actual cash CapEx measures. |
| Cash generation before interest, after interest, post-tax cash-interest coverage and pre-tax cash-interest coverage | Conditional and disabled | `FIN-CASH-GUARD` is `disabled_for_review`. An adopted framework and attributable evidence for the full same-scope cash payment, the portion within CFO and the lease and capitalized interest policy are required. Pre-tax coverage also requires cash taxes included in CFO. |
| Gross receivables ageing and contract assets | Evidence only. Ratios deferred | `WS-RWQ-02` and `WS-RWQ-05` remain disabled. Gross balances and aged balances require a verified common population, gross basis, bucket boundaries and due-date versus invoice-date policy. Contract assets require independent classification and a reconciled perimeter before combining them with receivables. |
| New composites, thresholds and unresolved formulas | Deferred | Published Beneish, Dechow, experimental F-Score, accrual regressions, legal conclusions and new risk scores remain gated. Unresolved anchors `body/T002/R008/C02/P03 image54` and `body/T002/R011/C02/P03 image6` still need verified transcription for dependent methodology. |

All six B.1 note fields remain evidence only. The cash-interest proposals distinguish `CFO + Iop` before interest, `CFO − (Iall − Iop)` after all interest, `(CFO + Iop) / Iall` for post-tax coverage and `(CFO + Iop + Top) / Iall` for pre-tax coverage. `Iall` is actual total cash interest paid, `Iop` is actual interest already included in CFO, and `Top` is signed net cash taxes included in CFO. These are deferred analytical formulas. Accounting finance costs, tax expense and estimated CapEx can't establish actual cash payments. Ageing of outstanding balances and overdue amounts use distinct definitions.

## Active calculation and guardrails

For the same issuer, reporting basis and currency, use the immediate preceding fiscal year. `receivables` is closing net trade receivables and `revenue` is net operating revenue over the year. Both are direct canonical inputs from a reviewed mapping or an attributable manual statement. Four observations are required. Existing Moneycontrol profiles provide these operands when their net definitions are established. Filed amounts have original worksheet, cell, label and scale. Cash interest, cash taxes, gross receivables, aged amounts and contract assets are outside this formula.

```text
Receivables growth = net trade receivables[t] / net trade receivables[t−1] − 1
Revenue growth     = net operating revenue[t] / net operating revenue[t−1] − 1
Growth gap         = receivables growth − revenue growth
```

The API and export retain the growth gap as a decimal fraction with unit `percentage_points`. A gap of `0.08` displays as `8 pp`. Comparisons use unrounded values. A positive gap describes the direction of the spread, including cases where both growth rates are negative and receivables fell more slowly. A zero or negative gap remains descriptive. Neither result makes an independent credit-quality determination.

- Positive prior-year amounts are mandatory. Missing values, true zero bases, 0/0, overflow, uncached formulas and invalid data produce explicit reasons. A valid current zero is retained. There is no new near-zero cutoff.
- The B.1 comparator checks immediate year, basis, currency and closing month. Disclosed exact closes and intervals are checked when supplied, including normal leap-day variation. B.2 requires confirmed closing months for both years. When full dates are unavailable, the result displays the comparison's limited date precision. An omitted closing month does not change the historical legacy result.
- Known mixed or differing restatement markers withhold the B.2 comparison. Comparable markers alone do not establish the issuer's filing vintage. Financial issuers identified by the existing issuer classification or sector check are outside the descriptive contract. An issuer with neither a confirmed nonfinancial classification nor an identified operating sector receives a scope diagnostic.
- Explicit source labels for gross, aged, overdue, unbilled or contract balances cannot supply the net operands. A retained raw cell must reconcile to the canonical amount at its stated unit. An attributable manual amount uses its filing reference and has no workbook cell to cite. The user must review canonical scope where source definitions are incomplete.

In a synthetic worked example, net trade receivables move from **100 to 118 crore INR** and net operating revenue moves from **1,000 to 1,100 crore INR** in comparable years. Receivables rise **18%** and revenue **10%**, so the comparison shows **8 pp**. The score's existing 15 pp review rule is untriggered. The investigation question checks billing and collection timing, credit terms, ageing, and subsequent collections for evidence that could explain or challenge the observation. The comparison can't establish overstated revenue or a collectability problem by itself.

## Current HLD and LLD supplement

```mermaid
flowchart LR
    S[Workbook cell or reviewed manual amount] --> C[Canonical statement and B.1 period checks]
    C --> G[Python growth rates and existing REC difference]
    G --> R[Existing REC threshold and review score]
    G --> Q[WS-RWQ-01 source and scope checks]
    Q --> D[Financial ratios, trend and exports]
    Q -->|Qualified positive gap| E[Scoped REC evidence with comparison version]
    E --> A[Validated question and alternative-explanation candidates]
    A --> P[Bounded ranking and versioned financial brief]
```

`backend/analysis.py::analyze_period` computes growth rates once. `receivables_comparison()` reuses the values and the net operands already traced for DSRI. The legacy REC score and threshold logic continues independently. `backend/contracts.py::ReceivablesComparison` adds this result to the existing case detail period with its formula, operands, availability and method. `app/evidence.tsx` displays the selected period and a descriptive trend alongside the separate legacy REC trend. CSV and XLSX include the observation, underlying growth rates and operands, including a valid prior period outside the export selection.

`backend/brief_evidence.py::prepare_evidence` attaches a compact versioned `ReceivablesLead` to the existing `FY….REC` evidence fact only for a qualified positive gap. The source ledger retains four source cells when available. `backend/brief_candidates.py` replaces the generic receivables question with the scoped question where eligible and uses the same citation for a billing or timing hypothesis. `backend/brief_semantics.py` checks the method, signed difference, section and prior-year relationship before composing text. The provider ranks existing candidate IDs with the existing completion contract. The supporting raw cells, documents and manual source text stay local.

`backend/caching.py::AnalysisCache` includes the comparison version in calculation and response keys and already includes amounts, provenance, fiscal metadata and the immediate prior period. Report freshness uses the existing evidence and candidate fingerprints. Eligible evidence contains the new method version and causes a relevant older report to become stale, with its historical payload still readable. Scopes without an eligible lead retain the previous evidence and candidate contracts. The six unused documented inputs remain excluded from calculation and report identities. The SQLite v2 schema and immutable report storage remain unchanged.

## Manual verification on Windows CMD

Run the backend against a disposable database with the offline mock enabled.

```cmd
cd /d E:\AI-Projects\FinForensics-AI
set "FINFORENSICS_DB=data\phase203b2-review-%RANDOM%-%RANDOM%.sqlite3"
set "PYTHON_DOTENV_DISABLED=1"
set "LLM_ENABLED=true"
set "LLM_PROVIDER=mock"
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8001
```

Start the dashboard in a second CMD window.

```cmd
cd /d E:\AI-Projects\FinForensics-AI
set "NEXT_PUBLIC_API_URL=http://127.0.0.1:8001"
npm.cmd run dev -- --hostname 127.0.0.1 --port 3000
```

1. Open `http://127.0.0.1:3000`. In **Manual entry**, create a synthetic manufacturing case with the two rows in the worked example and March closing months. Enter `Manufacturing` as the sector and supply an attributable synthetic filing reference per year. A permissioned workbook with comparable years can also be used on this disposable case.
2. Under **Financial ratios**, locate **Receivables versus revenue growth**. Check the 18%, 10% and 8 pp values. Expand **Formula and source inputs**, then select the corresponding historical trend. The legacy review table still shows its independent threshold.
3. Select FY2026 in **AI Financial Analyst**, generate a mock brief, open the investigation question and inspect its `FY2026.REC` citation. Reopen the saved report version. Change a prior operand only on the disposable case and verify the previous version becomes historical and retains its original evidence.
4. Download a scoped CSV or Excel export and locate `receivables-growth-gap-1`. Supply a zero prior-year receivables amount on a separate synthetic case to see the denominator diagnostic.

## Verification and integrity

| Check | Actual result |
| --- | --- |
| Targeted Python and coursework checks | 59 passed, including 28 B.2 cases and checks of existing workbook, score and report behavior. |
| Complete Python suite | 266 passed. |
| Clean-source Python | 257 passed with nine expected private-fixture skips. The isolated snapshot had no original workbooks, saved database, credentials or tokenizer cache. The first run exposed a test that assumed the cached tokenizer. Both B.1 and B.2 correctly withhold the same synthetic fixture under the conservative estimate without tokenizer assets. The corrected test checks both configurations without changing production budgets. |
| API and frontend | OpenAPI and TypeScript were regenerated. API contract drift, `npm test`, and the production build passed. [OpenAPI contract](openapi.json) |
| Browser and exports | Chrome 158 covered the desktop and 390 px workflows using the genuine workbook fixtures and a disposable database. It verified the comparison, source details, trend, mock investigation lead, stale prior-period reports and explicit revision replacement. Independent CSV and XLSX tests matched the four source operands and the unrounded result. |
| Genuine source reconciliation | Eight original workbook reporting scopes reconciled against independently read cells. The check covers source labels and normalizations as well as the exact legacy REC difference. Workbooks and detailed source data stay local. |
| Legacy results | A read-only snapshot of the saved database was replayed with B.1 and B.2. All original outputs matched across four reporting series after excluding the additive descriptive field. FAL Beneish retains `−4.840`, TATA `4.697`, and strict `> −1.78`. The existing Altman, Benford, KS and weighted review calculations passed their regressions. |
| Report compatibility | Discardable reports were created by the actual B.1 code. An eligible B.1 report became stale and remained readable, and an unaffected B.1 report reopened fresh. Both retained the original brief and citations. Zero provider calls were recorded during history and reuse checks. Targeted tests also covered failed regeneration, deterministic fallback and changes to evidence-only inputs. |
| Dependencies | `pip check` and `npm ls --depth=0` exited successfully. The existing TestClient deprecation and two optional extraneous npm entries remain. |

All 311 protected fingerprints matched. The saved database remains schema v2 with two companies, 92 statements and 46 revisions. SQLite integrity passed and foreign-key checks found zero violations. No live hosted request, migration, B.2 commit or deployment was performed. B.2 is ready for owner review before Phase 2.1A. Representative hosted acceptance remains a separate release gate.

## Matched local performance

The B.1 checkpoint and B.2 used the same benchmark runner, Windows environment, logical CPU affinity, Python 3.13.9, SQLite 3.54.1 and cached `o200k_harmony` tokenizer. The workload had six synthetic companies and 43 starting statements, with a qualified two-year receivables comparison on the selected case. Both runs shared the exact generated workbook files with six statement blocks. An earlier run generated separate XLSX files with slightly different compressed metadata. The table uses the shared-file rerun. All routes used disposable databases and offline mocks.

| Operation | Samples per version | Median B.1 → B.2 (ms) | p95 B.1 → B.2 (ms) |
| --- | ---: | ---: | ---: |
| Warm company list | 24 | 5.108 → 4.897 | 7.168 → 5.255 |
| Warm case detail | 24 | 3.787 → 3.717 | 4.593 → 4.798 |
| Warm historical range | 24 | 3.797 → 3.968 | 4.558 → 4.757 |
| Warm audit page | 24 | 4.316 → 4.505 | 5.479 → 5.126 |
| Warm saved AI report | 24 | 10.651 → 11.469 | 12.180 → 13.179 |
| Warm AI budget and candidates | 24 | 10.925 → 11.022 | 13.752 → 13.100 |
| Workbook preview | 10 | 343.948 → 342.396 | Unreported |
| Workbook confirmation | 10 | 27.737 → 26.396 | Unreported |
| Financial CSV export | 24 | 10.217 → 10.523 | 12.023 → 12.390 |
| Financial XLSX export | 24 | 73.477 → 69.438 | 78.047 → 76.416 |
| Direct financial history without cache | 24 | 2.818 → 2.867 | 3.222 → 3.193 |
| Direct evidence projection | 24 | 0.406 → 0.424 | 0.436 → 0.550 |
| Direct candidate construction and budget planning | 24 | 3.044 → 3.100 | 5.016 → 4.117 |

Five fresh-cache runs gave median B.1 → B.2 history of 110.716 → 108.243 ms and saved report retrieval of 111.992 → 109.936 ms. Response and period cache hit and miss counts matched. B.2 carries extra comparison data and source bindings. Warm report median increased about 0.82 ms in this sample. Token estimates for the selected benchmark changed from 4,153 to 4,154, with 57 evidence facts and 20 candidates in both versions. These measurements cover the matched synthetic workload. Hosted latency, provider capacity and throughput on genuine workbooks remain outside these results.

The repeatable local runner accepts `--receivables-scope` to exercise a qualified comparison and both export formats. Use the same workbook bytes, runtime and tokenizer cache for an archived baseline comparison. Full timing receipts remain under the ignored `data/checkpoints/phase203b2/` directory. [Benchmark runner](../scripts/benchmark_financial_foundation.py)

```cmd
set "PYTHON_DOTENV_DISABLED=1"
set "LLM_ENABLED=false"
.venv\Scripts\python.exe -m scripts.benchmark_financial_foundation --iterations 24 --receivables-scope
```
