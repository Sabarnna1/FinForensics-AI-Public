# Phase 1.3B financial and statistical caching

## Previous path

Phase 1.3A improved the SQLite access paths. A detail request still hydrated every statement and its submitted sample arrays, recalculated the selected financial periods, and serialized the complete response. Every eligible Benford sample generated a fresh 30,000-trial null distribution. A subsequent export generated those calculations again and rendered a separate file. The Phase 1.3A repository benchmark moved full detail hydration from 28.31 ms to 42.46 ms. Those figures measure storage and hydration only. They are a different workload from the request benchmark below. [Phase 1.3A measurements](phase-1.3A-database.md#performance-baseline)

## Cache design

`backend/caching.py` provides four process-local LRU caches. Think of the period cache as a reusable transform keyed by input rows and method revision. SQLite remains the system of record. Each process starts cold and holds its own cache.

| Cache tier | Content and identity | Limit per process |
| --- | --- | ---: |
| API response | Serialized summary, detail, scoped digit history or statement-digit response. The SHA-256 identity covers the route kind, synthetic/saved scope, case ID, actual snapshot content, selected inputs and parameter range, and methodology. | 96 entries and 24 MiB |
| Financial period | Deterministic model components, score, ratios, interpretations, diagnostics, warnings and reconciliation. Identity covers the case and its classification/configuration, current statement and eligible predecessor, and financial method. Reported amounts, provenance, year-end, market equity, reporting basis and currency are included. | 1,024 entries and 12 MiB |
| Digit result | Observed first-digit statistics, suitability, coursework comparator and inference. Annual keys include case/series scope and the canonical sample with metadata and observations. Pooled keys include the scope, contributing period names, population label, actual values and suitability inputs. Pool eligibility and independence are evaluated before this tier is used. | 256 entries and 2 MiB |
| Simulated KS null | Sorted immutable float64 statistic bytes and critical value. Keyed by observation count, exact expected digit probabilities, simulation count, seed, alpha, statistical version and NumPy/SciPy versions. | 12 entries and 2,880,000 bytes |

Count and payload bounds both apply. Entries exceeding their tier limit are computed and served without insertion. These limits track stored payload sizes. Python object overhead and temporary working allocations are additional. Cache lookups and inserts are thread-safe. A bounded set of lock stripes coalesces concurrent misses for the same key. Requests for different keys that map to the same stripe can wait for one another. Cache key, read or write failures fall back to computation.

Bounded memory was chosen for the single-analyst service. It removes persistent-cache writes, extra transaction coordination and cleanup work. A SQLite-backed cache could preserve work across restarts and share it across workers, but would add write contention and require versioned cleanup. The current design needs no schema migration or extra database backup. Phase 1.3A WAL, foreign keys and transactions are untouched.

## Freshness and request paths

A saved detail read assembles its raw projected rows from one SQLite read transaction. A response hit bypasses both Pydantic hydration and response serialization. A cold response or a different date range hydrates the data and looks up individual current/prior pairs. The same period result can be reused across overlapping windows. The scoped digit route hashes its range-selected sample rows before hydrating them. Exports reuse the period and digit results and still render each file.

Keys describe the data read for that request. A committed modification of amounts, techniques, provenance, scope, preceding year, issuer classification, dated equity or sample evidence yields a different key where the result depends on that input. A FY2025 correction changes both the FY2025 period key and FY2026 key when FY2025 is its comparable predecessor. Earlier history additions, selected bounds and changed series can also change response identity or diagnostics. A snapshot read already in progress returns the consistent result for that snapshot. A request starting after the commit sees the new contents. SQL writes through another process are also detected because identities use the actual snapshot. Older entries expire through LRU eviction.

`FINANCIAL_METHOD_VERSION` and `BENFORD_METHOD_VERSION` identify implementation changes. Individual financial thresholds and model rules are also part of financial identities. Statistical identities include effective simulation parameters and numeric runtime versions. Bump the corresponding version if semantics change. The engine calls supplied calculators and has independent defaults for uncached execution. Logging under `backend.caching` reports hit, miss calculation duration, committed-write invalidation, failure and eviction events. Service-local counters are available through `app.state.analysis_cache.stats()`. No financial values or uploaded rows are written to cache logs.

## Benford equivalence

The observed histogram and KS distance are computed from each sample's valid observations. The eligible null uses the original multinomial and discrete KS calculation, exactly 30,000 trials and seed 1729. A sorted representation supports a left binary search for the first simulated `D >= observed D − 1e−12`. The number at or above that rank is the original count used in `(1 + count) / 30001`. The critical value still uses the higher empirical 95th percentile. The significance threshold remains 0.05. Eligibility, independence checks and descriptive statement-sample behavior are unchanged. The FAL comparator remains distinct with its `1.36 / sqrt(n)` cutoff.

## Benchmark and verification

Run the reproducible local benchmark using a disposable SQLite database and synthetic data.

```cmd
.venv\Scripts\python.exe -m scripts.benchmark_caching
```

The fixture has eight cases with 48 statements across two series per case and four eligible samples of 2,501 observations. The benchmark compares disabled caching, a fresh cache per timed request, and repeated requests after an initial fill. It checks exact JSON and CSV response bytes and XLSX worksheet cells. It also compares complete financial analysis and inference and measures cross-company simulation reuse. Numbers below are medians from five observations. Each HTTP operation is exercised through FastAPI TestClient and includes repository work, analysis and response generation.

| Operation | Phase 1.3A pre-change capture | Phase 1.3B disabled | Phase 1.3B cold | Phase 1.3B warm |
| --- | ---: | ---: | ---: | ---: |
| Dashboard list | 22.75 ms | 55.09 ms | 60.22 ms | 39.21 ms |
| Full detail | 360.26 ms | 3,530.84 ms | 1,560.36 ms | 47.46 ms |
| Historical range | 422.73 ms | 1,522.68 ms | 1,195.96 ms | 64.27 ms |
| Annual Benford | 91.49 ms | 368.74 ms | 297.79 ms | 42.92 ms |
| Pooled Benford | 499.73 ms | 1,516.04 ms | 1,332.81 ms | 41.61 ms |
| CSV export | 701.72 ms | 1,162.22 ms | 943.59 ms | 437.44 ms |
| XLSX export | 3,612.99 ms | 9,835.80 ms | 7,469.98 ms | 13,712.64 ms |
| Repeated direct company analysis | — | 1,210.68 ms | 861.02 ms | 54.86 ms |

The pre-change column is a separate capture on the same fixture before editing. Absolute timings varied substantially between runs. Compare the three Phase 1.3B columns to evaluate cache reuse. The disabled path still includes Phase 1.3B's response serializer and sorted-null algorithm. Warm XLSX was slower in this run, even though the calculations were cache hits. Workbook rendering and compression still run on every export. No speedup is claimed for that format.

Across two companies with distinct observed amounts and the same valid sample size, digit analysis with a new null took **145.36 ms** and reused-null analysis took **66.78 ms**. The warm detail, range and digit-history cases recorded five response hits after one miss. The repeated analysis scenario recorded 120 financial period hits after 24 misses, 25 digit-report hits after five misses, and three null hits after two misses. After this scenario, retained payload bytes were 842,271 for periods, 8,119 for digit results and 480,000 for two null distributions. The fixture database was 3,317,760 bytes. Cache storage did not add SQLite rows or disk files.

- **74 Python tests passed**, including all 66 Phase 1.3A tests, the FAL coursework checks and eight cache regressions. The new cases cover range reuse, adjacent-period dependencies, case and scope isolation, classification, dated equity, method version changes, annual and pooled eligibility, exact Monte Carlo parity, bounded eviction, concurrent access, fallback, restart, and cached/uncached API and export equivalence.
- `npm test`, `npm run build`, `pip check` and the top-level npm dependency check completed successfully. The existing Starlette TestClient deprecation warning and two extraneous installed npm packages were reported.
- A silent Uvicorn HTTP test with temporary SQLite storage verified repeated case detail, changed sample suitability, scoped history, both export formats and database integrity. Browser and desktop checks were intentionally skipped at the user's request.

## Limitations

Warm saved-case requests still read SQLite and hash the projected bytes. Large responses may bypass the cache or evict previous entries. A cold miss can pay extra hashing and serialization costs. The cache is advisory and local to one API process. XLSX generation still performs formatting and compression, and the benchmarks do not establish production capacity.
