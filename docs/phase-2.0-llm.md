# Phase 2.0 AI financial interpretation and Phase 2.0.1 free-tier tuning

## Architecture

An LLM generates text and structured data from a sequence of tokens. A token is a fragment of text used by the model. The context window is the total sequence a model can work with, including instructions, evidence and its answer. A larger context window does not guarantee that an answer will be accurate. Think of this phase as a downstream interpretation step in an ETL job. Validated financial results stay in the upstream dataset, and the brief points back to rows in a selected evidence ledger.

```mermaid
flowchart LR
    U["Explicit generate action and hosted consent"] --> A["FastAPI brief endpoint"]
    D["Saved or synthetic statements"] --> F["Existing financial engine and caches"]
    F --> E["Scoped evidence ledger"]
    A --> E
    E --> P["Versioned prompts and input limit"]
    P --> G["Groq hosted adapter or offline mock"]
    G --> V["Pydantic and citation checks"]
    V --> U
```

`backend/providers.py` defines the asynchronous `AnalystBriefProvider` protocol, settings, factory, Groq adapter and offline mock. The Groq adapter calls the fixed HTTPS Chat Completions endpoint from the backend with httpx. It disables redirects and ambient proxy configuration and sets a completion limit. The default model is **`openai/gpt-oss-20b`**. Select compact strict JSON Schema or JSON Object Mode explicitly with `GROQ_RESPONSE_MODE`. Both feed the same local candidate-selection validator. The application performs no billing upgrade or automatic mode fallback. [Groq model card](https://console.groq.com/docs/model/openai/gpt-oss-20b) · [Structured outputs](https://console.groq.com/docs/structured-outputs) · [Rate limits](https://console.groq.com/docs/rate-limits)

Hosted inference sends the request to Groq infrastructure. The mock uses local deterministic fixtures and no network. A future local Ollama provider could implement the same asynchronous protocol and factory branch, translate the prompt and schema to a local server request, and return `ProviderResult`.

## Evidence and prompt design

`backend/brief_evidence.py` projects the existing case and scoped analysis into stable IDs such as `FY2026.BENEISH.DSRI`, `FY2026.CFO_LTB` and `KS.POOLED`. One ID points to a scoped observation with its value or null, unit, status, relevant reason code, a short explanation and available source coordinates. Financial flags, warnings, favourable context and unavailable data remain distinct. The ledger includes individual Beneish and Altman results, cash, accruals, growth, working capital, leverage, reviewed annual and pooled transaction tests and descriptive statement samples when present. The current periods use the existing comparable prior periods where applicable. The panel uses the selected ending FY and up to two preceding years within the dashboard range. The API accepts scopes spanning at most five fiscal years and reports the actual years used.

`backend/brief_service.py` combines the versioned system prompt with a separate JSON data message. The system message gives financial interpretation rules and a trust boundary. The new prompt asks for at most 12 short findings and one or two exact citations per item. Source labels, filenames, sheet names, individual transaction or statement digit observations, raw workbook values, filing notes and private coursework are omitted from hosted requests. The hosted payload contains company and sector fields, scope, deterministic figures and summaries, and at most eight unique cell hints. The full provenance is available locally. Company and sector remain untrusted data. Avoid embedding sensitive material in those fields.

Labels, units and repeated notes are shared across fiscal years in dictionaries. Every transmitted row retains its canonical ID, numerical value, status and applicable reason code. If the standard compact ledger exceeds the budget, a deterministic second pass removes cell hints. A third pass can omit historical unflagged CFO/debt, CFO/LTB and sales-growth supporting observations. The latest observations, Beneish and Altman components, principal cash and activity metrics, flags, warnings, unavailable results and favourable evidence remain eligible. Compaction never changes a financial value. Local citations are checked against the exact IDs sent, even when the local ledger contains additional records. The request is rejected if the required scope still exceeds the limits.

The response validator requires Pydantic structure and exact evidence references on each finding. Concern items need a flagged or warning reference, or an observation of negative reported CFO or PAT. A favourable item needs a favourable fact or a measured observation. Either type of finding can use other facts as supporting context. A mathematical null alone cannot support a concern or establish a favourable condition. Each generated section is kept distinct from the deterministic ledger. The UI marks the prose as AI-generated and states that no document-level evidence was reviewed. Structured output and valid IDs do not prove that every sentence accurately explains a cited result. Human verification remains necessary, and the application has no calibrated fraud probability.

## Endpoint and privacy behavior

| Endpoint | Behavior |
| --- | --- |
| `GET /api/ai/status` | Reports whether the feature is enabled and configured locally. It sends no request to Groq. |
| `POST /api/cases/{key}/ai-brief/budget` | Estimates and compacts the selected evidence locally. Returns the prompt, schema and completion allowances and whether the request fits. This action sends no provider request. |
| `POST /api/cases/{key}/ai-brief` | Accepts `synthetic`, `series`, `start`, `end` and a strict boolean `consent`. Returns the brief, local evidence, provider, model, prompt version, duration and usage when reported. |
| `POST /api/cases/{key}/ai-brief/fallback` | Builds a separately labelled deterministic report for the same scope with no hosted call. |

The dashboard requests generation only when the user presses **Generate AI Analysis**. A hosted request requires explicit consent in the panel and on the server. A process-local gate rejects simultaneous generation, and a rolling 60-second allowance reserves estimated input plus the effective completion budget. Resets and reservations affect this API process only. Other applications or users in the Groq organization can consume the same provider quota. The panel disables generation during a confirmed cooldown and lets the analyst narrow the starting year.

An upstream 429 returns `provider_rate_limit` and safe parsed quota metadata. A subsequent request that the app blocks returns `local_cooldown`. When Groq provides enough detail, the app distinguishes token and request limits by window. The Groq remaining-requests and reset-requests **headers refer to daily requests**, so an RPM limit requires explicit upstream evidence. On missing data the app describes an unknown upstream quota and enforces a fallback wait. The `Retry-After` countdown represents the enforced wait. Resets shown for token and request headers are relative to the captured provider response. The adapter does not retry HTTP 429, oversized requests, authentication failures, read timeouts or invalid outputs. Only connection failures can be retried with bounded backoff. Upstream bodies are omitted from API errors and logs. [Groq rate limit headers](https://console.groq.com/docs/rate-limits)

Briefs, budget estimates and token usage are returned with `Cache-Control: no-store`. SQLite v2 keeps accepted report versions on the server. The output allowance becomes the actual `max_completion_tokens` sent to Groq. GPT-OSS counts use a locally cached `o200k_harmony` tokenizer for text, plus structured-schema tokens and a framing allowance. Groq's internal framing is unknown, so the input total remains an estimate. With an unavailable tokenizer or another model, the app uses a conservative UTF-8 byte bound that can reject requests fitting the provider tokenizer. The explicit tokenizer preparation command downloads only the public vocabulary. [OpenAI reference tokenizer](https://github.com/openai/gpt-oss/blob/main/gpt_oss/tokenizer.py)

The provider reports prompt, completion and total usage when available. Reasoning tokens are shown when returned, including on a truncated response. Diagnostics distinguish `finish_reason=length`, invalid structure, rejected candidates, refusals, authentication or model permission errors, upstream size failures, connection failures and timeouts. The default wire mode sends a strict selection schema. Both modes use Pydantic and exact membership in the local, evidence-bound candidate registry.

## Measured Adani request

The saved Adani Enterprises FY2024–2026 consolidated INR statement scope was read locally without modifying the live database. The synthetic comparator used the existing synthetic case over the same fiscal years. The original request was reconstructed using the pre-change serializer and prompt. All counts below used `o200k_harmony`. The ledger is already included in the user message. Input estimates include an allowance of 128 tokens for framing. The original runtime byte guard allowed both reconstructed requests under its 24,000 input setting.

| Scope and payload | Records | System | User JSON | Ledger within user | Schema | Estimated input | User JSON bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Adani, original | 85 | 258 | 4,729 | 4,666 | 376 | 5,491 | 13,610 |
| Adani, optimized | 85 | 170 | 2,838 | 2,800 | 305 | 3,441 | 8,124 |
| Synthetic comparator, original | 81 | 258 | 3,484 | 3,422 | 376 | 4,246 | 11,470 |
| Synthetic comparator, optimized | 81 | 170 | 2,503 | 2,466 | 305 | 3,106 | 7,367 |

The original Adani combined estimate was **7,691** with the earlier 2,200 completion budget and **10,491** with the locally configured 5,000. The synthetic estimates were **6,446** and **9,246**, respectively. Under the new guard, the existing 5,000 configuration is capped at 2,333 effective completion tokens. Total estimates become **5,774** for Adani and **5,439** for the comparator. With the recommended 1,500-token completion allowance they are **4,941** and **4,606**. Both optimized requests retain every evidence record. No multi-stage request is needed for this tested scope.

Groq's published GPT-OSS 20B free-tier table lists 30 requests per minute, 1,000 requests per day, 8,000 tokens per minute and 200,000 tokens per day. These are published organization-level limits, not a reading of the user's Groq account. The old request construction left little token headroom at 2,200 and estimated above the published TPM at 5,000. This confirms a budgeting defect and makes token quota pressure plausible despite the small call count. The earlier app emitted the same message for an upstream 429 and a local cooldown, and the generic invalid-brief response discarded the finish reason and validation subtype. No earlier response diagnostics were available to establish which failure occurred or which quota was exhausted. [Published free-tier limits](https://console.groq.com/docs/rate-limits)

## Phase 2.0.1 citation reliability hotfix

The reported live Adani run finished normally and returned a brief that reached local citation validation. The earlier response contract used a string for each citation and did not constrain those values to the IDs in the request. Its generic error also grouped unknown IDs, duplicate IDs, blank findings and section-specific category failures. The rejected payload was not retained, so its exact failure rule cannot be recovered. A read-only database snapshot confirmed that all 58 canonical IDs in the FY2025–2026 request match the complete local ledger. The compact metric dictionary uses unqualified keys for label lookup. These keys were easy to confuse with the full citation IDs.

`financial-brief-v3` tells the model to copy the exact first column of the fact row and use the metric dictionary only for label and unit lookup. The strict wire schema enumerates the transmitted IDs once in the shared citation definition. If compaction omits a fact, its ID is absent from that enum and remains invalid locally. The request estimator counts the same schema the adapter sends. [Groq structured outputs](https://console.groq.com/docs/structured-outputs)

Local validation still rejects unknown, out-of-scope and duplicate IDs. It checks that each concern or favourable finding has a qualifying anchor, while permitting evidence of different categories to support the same finding. An observed negative CFO or PAT can support a qualitative concern even if the engine did not flag it. This does not change financial flags or model thresholds. A failed brief returns a local no-store diagnostic with the first failing section and finding number, the rule, the affected IDs where safe, and the eligible IDs and categories. Invented strings that do not resemble known ledger metrics are redacted. The diagnostic contains no brief text, source values or credentials. The app does not resubmit the failed brief or edit its citations. A new request requires explicit action and passes the existing budget and cooldown checks.

With 1,500 completion tokens, the rebuilt Adani FY2025–2026 request uses an estimated **3,318 input and 4,818 combined tokens**. The enum raises the schema estimate from 305 to 740 tokens. FY2024–2026 uses an estimated **4,158 input and 5,658 combined tokens**, with a 946-token schema. Both scopes retain every record and fit the unchanged 7,000-token target. These estimates came from local requests only.

All 133 Python tests passed, including nine new citation cases. The generated contract drift check, TypeScript, Python dependency check and production build passed. The isolated Chrome suite passed on desktop and mobile and exercised the citation failure panel without making a hosted request.

## Phase 2.0.1B financial semantic safeguards

In the reported Adani brief, the numerical values and screening flags were present before generation. The older hosted ledger expressed threshold directions in notes and omitted explicit trend direction and sign transitions. Valid citations established which records were referenced, while a free-text finding could still invert a trend, attach a comparison to the wrong value or interpret a screening indicator as proof. In the saved consolidated INR case, FY2025 to FY2026 CFO moved from 4,513.10 to 2,356.91 crore and working capital moved from −6,638.68 to 2,060.96 crore. FY2025 DSRI was about 0.968 against the >1.0 review rule. FY2025 and FY2026 CFO/PAT were about 0.602 and 0.243, both under 0.70. The TATA rule uses the engine cutoff of zero. Any comparison against a displayed rounded TATA value would use the wrong operand.

`backend/brief_evidence.py` projects the engine's values, review operators, thresholds, flags and availability reasons. `backend/brief_semantics.py` derives display-level trend facts for CFO, PAT, CFO/PAT and working capital using the engine's comparable previous-period link. Each trend refers to the original fact rows and carries direction, signed change, percentage change, endpoint signs and any limitation. Percent change requires a positive starting value and a nonnegative end value. A sign crossing remains visible through the signed endpoints and change. Direction is a description of the movement. Financial quality depends on the measure and context.

`financial-brief-v4` keeps the provider's `evidence_ids` enumeration and uses `text` for a short approved intent code. The model chooses observations and investigation leads. The API checks each intent against its cited evidence and generates the displayed sentence from the original financial values or an approved contextual template. For a trend it verifies the cited same-metric comparison and direction. For a threshold claim it verifies the single cited metric against its own cutoff. Display uses extra precision when rounding would obscure the comparison. The engine's flag is reported separately, including cases where its numerical tolerance differs from a literal number comparison.

SGI and receivables templates give investigation leads. Accruals and individual Beneish components remain screening signals. Altman context requires measured Altman evidence. Alternative explanations use explicit hypothesis templates. A bad claim rejects the complete brief with a no-store, section-level diagnostic and the relevant evidence IDs. No additional provider call validates or repairs it. This trades free-form narrative for stronger numerical control. The available intents are finite, so the model can still omit material findings, emphasize the wrong topic or select a hypothesis that merits little further work. Analysts still review the evidence and any source disclosures.

### Token measurements

One consented v3 run reported 3,750 provider input tokens against a 3,318 local estimate, a 432-token gap. For that 58-ID schema, the local tokenizer measured 740 tokens in compact JSON, 853 with standard JSON spacing and 1,042 with two-space indentation. This quantifies sensitivity to serialization. It does not establish Groq's internal schema representation or role and format overhead. The public Harmony documentation describes a conversation format applied by the inference provider. This release counts the actual compact request schema and adds a 448-token GPT-OSS Groq reserve on top of the existing 128-token framing allowance. The reserve reflects that single observed gap and is not a guarantee of future accounting. [Groq structured outputs](https://console.groq.com/docs/structured-outputs) · [Harmony response format](https://developers.openai.com/cookbook/articles/openai-harmony)

| Adani scope | Records | System | User JSON | Schema | Framing and reserve | Estimated input | Combined at 1,500 output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| FY2025–2026, v3 | 58 | 246 | 2,204 | 740 | 128 | 3,318 | 4,818 |
| FY2025–2026, v4 | 58 | 329 | 2,227 | 796 | 576 | 3,928 | 5,428 |
| FY2024–2026, v4 | 85 | 329 | 2,909 | 1,002 | 576 | 4,816 | 6,316 |

Both rebuilt scopes fit the unchanged 7,000-token target without additional evidence removal. The two-year semantic changes add 162 locally counted tokens plus 448 tokens of reserve. The saved case was read using a disposable SQLite snapshot and the full brief path was exercised using intercepted HTTP transport. No inference was sent to Groq.

All 146 Python tests passed, including 13 new semantic regressions. Contract generation and drift checks, TypeScript, the Python dependency check and the frontend production build passed. Chrome desktop and mobile workflows verified the financial claim diagnostic and the absence of automatic resubmission.

### Groq strict wire compatibility hotfix

The reported HTTP 400 followed a request that fit the local budget. Comparing the previous live-working v3 schema with the original v4 request showed one schema delta for the same evidence IDs. V4 added a second string enum for the 16 approved intent codes. Both schemas had closed objects, complete required lists and one shared local `$defs` reference. Neither used optional, nullable or union fields, or extra validation keywords. Groq documents enums and reusable definitions in strict mode. The HTTP status and quota header alone do not establish that the extra enum caused the failure. The application discarded the original provider error detail, so schema rejection and provider-side output generation failure cannot be distinguished for that run. [Groq schema requirements](https://console.groq.com/docs/structured-outputs) · [Groq API error codes](https://console.groq.com/docs/errors)

`backend/providers.py` now declares the known-working v3 wire shape explicitly. `strict: true`, the schema name, the model and the canonical citation enum remain in place. The `text` field has the original string shape on the wire. The v4 prompt still requests an approved intent code, and the mandatory local validator still rejects arbitrary text, unsupported intents and incompatible claims before displaying a brief. API response models and nullable financial data are separate from the hosted schema.

For HTTP 400, the adapter distinguishes schema, generation, parameter, size and unclassified failures where the response supplies evidence. The dashboard receives the upstream status, allowlisted code/type and parameter path, and a standardized message. Raw provider messages, failed-generation content, payloads and credentials never enter the diagnostic or logs. A recognized generation failure remains an error even if Groq includes partial output. The request is not retried automatically.

| Adani scope | Records | Wire schema tokens before → after | Revised estimated input | Revised combined at 1,500 output |
| --- | ---: | ---: | ---: | ---: |
| FY2025–2026 | 58/58 | 796 → 740 | 3,872 | 5,372 |
| FY2024–2026 | 85/85 | 1,002 → 946 | 4,760 | 6,260 |

These are local tokenizer estimates from an intercepted request using the saved case snapshot. The provider model, 7,000-token target, output allowance and framing reserve remain unchanged. The live result still needs confirmation from a consent-enabled dashboard run.

All 157 Python tests passed, including 11 new compatibility and diagnostics cases. API contract generation and drift checks, TypeScript, the Python dependency check and production build passed. The isolated Chrome desktop and mobile workflows verified the sanitized error panel and no automatic resubmission.

### Phase 2.0.1B.1 structured brief validation and diagnostic evidence

The manual FY2025–2026 run showed `stop` and quota headers with “Groq returned an invalid structured brief.” In the previous code, that combination could come from an absent or non-string `choices[0].message.content` or a failed `FinancialBrief.model_validate_json()` call. The latter grouped invalid JSON, wrong types, missing fields and locally invalid lengths. An unsupported intent in an otherwise well-formed finding reached the semantic validator and produced a different error. The original rejected content is unavailable, so its exact failure remains unverified. A normal finish and remaining quota establish neither the content shape nor financial validity.

An isolated copy of the saved consolidated INR case reproduced the reported 3,872 input estimate and 58 canonical citation IDs. Intercepted completions reproduced the identical old error with missing content, malformed finding JSON, missing required sections and too many findings. The revised path distinguished each case. It also rejected a reversed CFO direction and accepted a mocked brief with the correct CFO and working-capital directions, DSRI, TATA and CFO/PAT comparisons, and an unavailable observation. Each fixture made one intercepted request. Only aggregate measurements and sanitized diagnostics were recorded.

The strict provider schema still uses the compatibility hotfix's required, closed objects, one executive-summary object, arrays for all other sections and an enum of the exact transmitted citation IDs. The wire accepts any string for `text` and does not express the application's finding or citation counts. The `financial-brief-v4.1` prompt lists the same 16 intent codes the local validator uses, requires all sections, specifies empty arrays for unsupported sections and makes the local list limits explicit. The code still validates distinct visible citations, same-metric comparable trends, exact single-metric thresholds, and compatible evidence categories. Displayed sentences are deterministically rendered and checked against the API response contract after rendering. [Groq strict structured outputs](https://console.groq.com/docs/structured-outputs)

| Rejection | Diagnostic stage | Example rule or field |
| --- | --- | --- |
| HTTP error or connection failure | `provider_http` or `provider_transport` | HTTP status and allowlisted provider code, or `timeout` |
| Malformed outer response or missing content | `provider_envelope` | `missing_content` at `$.choices[0].message.content` |
| Truncation, refusal or unexpected finish | `completion` | `completion_limit` or `unexpected_finish_reason` |
| Invalid JSON inside the completed message | `json_decode` | `invalid_json` |
| Missing or extra field, null or wrong type | `wire_schema` | `missing_required_field` at `$.executive_summary.evidence_ids` |
| Findings or citation count outside the local contract | `local_constraints` | `too_many_items` |
| Unknown, omitted or duplicate citation | `evidence` | `unknown_id`, `id_not_transmitted` or `duplicate_id` |
| Intent or financial claim rejected | `financial_semantics` | `unsupported_intent`, `incompatible_evidence`, `trend_mismatch` or `threshold_mismatch` |
| Local rendering or response validation fails | `rendering` or `response_contract` | `rendering_failed` or `text_too_long` |

The API sends stage, rule and a field path containing only known field names and indices. It preserves available completion, budget, usage and quota metadata. Unknown properties are redacted. The panel displays the stage with the existing citation and financial-claim details. These diagnostics omit raw provider text and validation inputs. Rejected completions are withheld without automatic resubmission.

| Consolidated INR scope | Evidence retained | Schema tokens | Estimated input before → after | Combined after |
| --- | ---: | ---: | ---: | ---: |
| FY2025–2026 | 58/58 | 740 | 3,872 → 3,978 | 5,478 |
| FY2024–2026 | 85/85 | 946 | 4,760 → 4,866 | 6,366 |

The local GPT-OSS estimate adds 106 prompt tokens to both scopes. The 7,000-token request target, 1,500 completion allowance, schema overhead and evidence are unchanged. The production database and sidecar state matched the baseline. All transport requests in the replay were intercepted.

**Evidence Pack verification.** The focused response, compatibility and semantic suite passed 49 tests. The full `.venv\Scripts\python.exe -m pytest -q` run passed 182 tests, including 25 new cases, with one Starlette TestClient deprecation warning. `npm run api:generate`, `npm run api:check`, `npm test`, `npm run build` and `.venv\Scripts\python.exe -m pip check` passed. `npm run test:e2e` passed in headless Chrome using loopback services, a disposable database and the offline provider. The desktop test verified the new diagnostic, retained metadata and one request per attempt. The suite also covered workbook and revision flows and the 390px mobile layout. The saved-scope replay used a disposable copy and intercepted HTTPS transport. There was no live inference or deployed test. [Backend regressions](../tests/test_ai_response_validation.py) · [Browser workflow](../scripts/browser_workflows.mjs)

**Manual acceptance.** Restart both local services with the commands below. Choose the saved Adani case, Consolidated INR and AI evidence from FY2025 through FY2026. Check the local budget estimate. When the quota window allows and you consent to sending that scope, generate once. A pass requires a rendered brief, exact inspectable citations and agreement with the deterministic values for any financial claims displayed. Record usage, quota and a sanitized result for the Evidence Pack. If rejected, retain the stage, rule, field path and finish reason for investigation. Hosted release acceptance remains pending.

### Phase 2.0.1B.2 candidate selection and hosted diagnostics

- **Adani.** The reported HTTP 400 with `json_validate_failed` occurred upstream during response generation. The intercepted B.1 request used `openai/gpt-oss-20b`, `max_completion_tokens=1500`, `reasoning_effort=low` and `strict:true`. Both objects were closed with all fields required. The report schema had nine sections, eight arrays, one shared definition and 58 dynamic citation enum values. httpx sent one non-streaming JSON completion request. The code omitted tool, stream and reasoning-output fields. The recoverable earlier v3 strict schema has the same report layout and citation enum mechanism. V4 added semantic facts and more instructions. B.1 preserved the wire shape. Git contains the later compatibility hotfix and a README commit. The exact earlier hosted body is unavailable.
- **Infosys.** The 92-record response completed with `stop`, then application evidence validation rejected the first concern. The specific cited IDs or failing evidence rule are unavailable. Actual input exceeded the estimate by 264 tokens (5,335 versus 5,071). Actual total was 5,606 versus the 6,571 combined reservation. A second, shorter 4,762-token request exceeded both the remaining 2,509-token provider window and the 2,394-token maximum local headroom after reconciling usage. Provider reset and local cooldown diagnostics remain separate from evidence validation. One rejection and one blocked request cannot establish a failure rate.

Groq documents both output modes for GPT-OSS 20B, a strict schema subset supporting required closed objects and arrays, and low reasoning effort. GPT-OSS uses a separate reasoning field by default and does not support `reasoning_format`. The new modes leave the reasoning settings and completion allowance in place. A provider generation failure does not establish which schema feature, reasoning behavior or completion limit contributed. [Structured output requirements](https://console.groq.com/docs/structured-outputs) · [Chat API reference](https://console.groq.com/docs/api-reference) · [GPT-OSS 20B](https://console.groq.com/docs/model/openai/gpt-oss-20b) · [Reasoning reference](https://console.groq.com/docs/reasoning)

Python builds each candidate with its report section, intent and exact citations in the current evidence scope, applying the existing threshold and trend guards before rendering. The hosted reply has one field, `selected_ids`, with an ordered list of opaque request-scoped IDs. The strict schema has no per-company enums or nested report structure. JSON Object Mode uses the same local validation. Duplicate, unknown and out-of-scope choices withhold the entire hosted selection. Partial hosted acceptance remains disabled. The report puts valid selections first and retains the other prevalidated findings, marking sections with rule-based additions. The application supplies the summary, investigation questions, hypotheses and limitations from deterministic evidence. Analysts can explicitly request the deterministic report after a hosted failure. The provider diagnostic remains visible.

Local admission reserves the estimated input plus the completion allowance before dispatch. When trustworthy usage arrives, including on a rejected completion where reported, the local reservation is reconciled. Missing usage keeps the conservative estimate. Provider quota headers and reset times still govern independently. The longer active window controls a combined cooldown. There is no automatic resubmission or response-mode switch.

| Scope | Kept | Prior estimated input | Compact strict input / combined | JSON Object input / combined |
| --- | ---: | ---: | ---: | ---: |
| Adani FY2025–FY2026 | 58/58 | 3,978 | 3,337 / 4,837 | 3,305 / 4,805 |
| Infosys FY2024–FY2026 | 92/92 | 5,071 | 4,150 / 5,650 | 4,118 / 5,618 |
| Infosys FY2026 | 34/34 | 3,262 | 2,749 / 4,249 | 2,717 / 4,217 |

The strict schema contributes 32 tokens under the local tokenizer, down from 740 for the two-year Adani report. The JSON Object request sends no schema. These figures use disposable copies of the saved cases and intercepted transport, with no additional evidence compaction. Both modes also replayed successfully over one-, two- and three-year scopes for these cases. The smaller schema and selections are measurable. Their effect on hosted reliability remains open.

**Offline verification.** All 197 backend tests passed, including 101 focused AI tests. The 22 candidate and compatibility tests passed again after matching the legacy probe's serialization to the B.1 request. Dependency checks, OpenAPI generation and drift checks, TypeScript, the build and headless Chrome passed. The browser exercised withheld selections, the explicitly requested deterministic report and absence of automatic resubmission. The old schema replay reproduced both supplied estimates, 3,978 and 5,071. Production database and research fingerprints matched. Hosted probes were prepared and dry-run only. [Candidate tests](../tests/test_ai_candidates.py) · [Browser workflow](../scripts/browser_workflows.mjs)

**Controlled synthetic probes.** Run the command from the repository root after explicit authorization. A run without the flag prints the local plan. The hosted suite uses the configured model, built-in synthetic facts and at most four one-shot requests. It compares minimal strict, compact strict, the captured B.1 report contract and JSON Object Mode if compact strict fails. The synthetic completion cap is the lower of 768 and the configured limit. The suite stops on insufficient reported or locally reserved quota. Its JSON lines contain only format, token, timing and sanitized validation metadata. A provider's rejected fragment is inspected in memory for JSON shape and then discarded.

```cmd
.venv\Scripts\python.exe -m scripts.probe_groq --allow-hosted-synthetic
```

**Genuine acceptance.** Use `strict_schema` initially. If the authorized probe supports JSON Object Mode and compact strict still fails, set `GROQ_RESPONSE_MODE=json_object` explicitly and restart FastAPI. Open the AI panel for Adani Consolidated INR FY2025–FY2026, check the mode and budget, wait for token headroom, consent and generate once. Verify the ranking, original citations and signed trends and threshold comparisons. Repeat with the failing Infosys scope before closing hosted acceptance. A deterministic report or a successful synthetic probe alone cannot close this gate.

### Codex Evidence Pack checkpoint

The checkpoint diff from `9b2d6a5` includes compact candidate selection, strict schema and explicit JSON Object Mode, local evidence and claim checks, response-stage diagnostics, token reservation reconciliation, and a user-requested deterministic report. The synthetic probe distinguishes the legacy wire shape from the compact alternatives. The financial engine and storage schema retain their previous behavior. [Technical handover](../TECHNICAL_HANDOVER.md#12-ai-financial-interpretation)

The checkpoint rerun passed **197 Python tests** with one Starlette TestClient deprecation warning. `npm run api:check`, `npm test`, `npm run build`, the Python dependency check and `npm run test:e2e` passed. The browser suite used a disposable database and the offline provider. It verified that rejected selections are withheld, diagnostics remain visible and the deterministic report requires a separate action. The database and original local reference fingerprints matched the starting snapshot.

The project owner reported that the latest manual hosted Groq generation succeeded. The exact mode, scope and claim-by-claim review were not supplied for this checkpoint. Full hosted acceptance still requires recording the mode and tested scopes, verifying the displayed claims and their citations, and checking quota and failure behavior on representative cases, including the earlier Adani and Infosys scopes. The owner subsequently authorized offline Phase 2.0.2 implementation while keeping hosted acceptance as a release gate.

#### Phase 2.0.1B.3 clean-checkout CI fix

The backend job for `0b6eec1` failed two tests in `tests/test_ai_candidates.py`. A clean checkout lacks the ignored GPT-OSS tokenizer cache, so planning used the conservative UTF-8 byte bound. The mocked provider-error request was blocked at 7,236 estimated combined tokens against a 7,000-token request cap. The mocked probe sequence would have reserved 8,793 tokens by its third request against an 8,000-token window. Both failures reproduced with an empty cache on Windows. The frontend job passed. [Failed backend job (original private CI)](https://github.com/Sabarnna1/FinForensics-AI/actions/runs/47654606503/job/146098030423)

The two tests now configure enough synthetic headroom to reach the intended mock responses. Existing assertions and production admission limits remain in place. With no tokenizer cache, all 21 targeted tests passed. The full local suite passed 197 tests. A tracked-files-only snapshot passed 188 tests with nine expected private-fixture skips. `npm run api:check` and `npm test` passed. All provider requests in these checks used mocked transport.

## Phase 2.0.2 — Saved financial reports

Each report version belongs to a case, synthetic or saved case type, reporting series, requested FY interval and generation mode. `ai_reports` records the report ID, preceding version, financial and evidence fingerprints, methodology and contract versions, provider settings, creation time, analyst review status, validation status and the validated payload with its local citation provenance. Usage and duration are recorded when available. The provider's transient quota headers stay out of the record. Stored source filenames and cited locations are local financial data and carry the same privacy expectations as the database backup.

`report_service.py` checks for an exact match before requiring configured credentials, hosted consent or quota for a new inference. The identity covers selected statements, comparable predecessor statements, relevant digit inputs, the financial evidence snapshot, the actual candidate projection, method and prompt versions, validation and payload versions, and generation mode and settings. Hosted identity includes a hash of the canonical provider request. Reuse compares the persisted identity metadata and uses the exact case, reporting series, FY range and mode. Keep the contract version constants updated when their acceptance rules change. An input or method change makes affected reports stale and preserves the earlier payload. Changing provider generation settings prevents reuse of the previous generation identity. Reopening history remains available with the provider disabled. Explicit regeneration checks evidence freshness after local validation and commits a new version in one write transaction.

A SQLite lease serializes hosted generation across processes on the same file. The transaction that records a valid version also releases its lease. Cancellation during acquisition waits for the SQLite claim to finish and releases the request's lease if acquired. An interrupted worker's lease expires after five minutes. Existing provider timeouts and rate-limit accounting still apply, with quota tracking local to each API process. History and detail reads withhold incompatible or damaged payloads. Local deletion clears a version's payload, usage and generation settings, and retains a version record. The latest deletion for an identity blocks implicit reopening of that identity. The panel clears the displayed copy, and earlier versions remain separately available. Reports are retained until local deletion. Backups, SQLite journal files and copies already viewed or exported require their own retention controls.

All routes below use the existing case scope and local browser controls.

| Route | Behavior |
|---|---|
| `POST /api/cases/{key}/ai-brief` | Reuse an exact validated AI report or generate with existing consent and budget checks |
| `POST /api/cases/{key}/ai-brief/reuse` | Check exact reuse availability without inference or consent, optionally with `?deterministic=true` |
| `POST /api/cases/{key}/ai-brief/regenerate` | Explicitly generate the next AI version with consent for hosted inference |
| `POST /api/cases/{key}/ai-brief/fallback` | Reuse or generate a deterministic version, with `?regenerate=true` for an explicit new version |
| `GET /api/cases/{key}/ai-reports` | Cursor-based history for an exact case, series and FY range |
| `GET /api/cases/{key}/ai-reports/{report_id}` | Open the historical payload and inspect its freshness and validation status |
| `DELETE /api/cases/{key}/ai-reports/{report_id}` | Clear the specific version's stored content under the existing local write-origin controls |

### Migration and recovery

Fresh databases include the report schema. An existing v1 database continues serving financial data and transient reports until explicit migration. **Run the saved-database migration only after separate owner approval.** Stop Next.js and FastAPI with `Ctrl+C` in their launch windows. If CMD asks to terminate the batch job, enter `Y`. Confirm that both listener ports are free and that other tools have closed the SQLite file. Use the actual ports and database path if they differ from these defaults. The issuer document registry uses a separate schema v3 migration. [Document migration runbook](phase-2.1A-document-registry.md#future-owner-authorized-migration-and-rollback)

```cmd
cd /d E:\AI-Projects\FinForensics-AI
netstat -ano | findstr /I LISTENING | findstr /C:":3000 " /C:":8000 "
.venv\Scripts\python.exe -m scripts.migrate_ai_reports --database "data\finforensics.sqlite3"
```

Expect an empty port check and a successful migration message naming `data\finforensics.sqlite3.pre-v2-<UTC timestamp>.sqlite3`. The command takes the SQLite writer lock, copies a consistent backup including committed WAL data, verifies the backup, adds the tables and indexes transactionally, and checks foreign keys and integrity before commit. Running the command again verifies schema v2 without creating another backup. After restarting, `curl.exe -fsS http://127.0.0.1:8000/api/ai/status` should show `report_history` set to `true`.

A failed migration rolls back its database transaction. To recover after a successful migration, stop both services and copy the verified pre-v2 backup to a new file with the SQLite backup command. Select that restored file in the backend CMD window before restarting. Use the exact backup path printed during migration and an unused restore filename. Keep the pre-v2 backup and the v2 file with any sidecars together in their existing locations for investigation and recovery.

```cmd
set "FINFORENSICS_BACKUP=data\REPLACE-WITH-EXACT-PRE-V2-BACKUP-NAME.sqlite3"
.venv\Scripts\python.exe -m backend.database backup "%FINFORENSICS_BACKUP%" "data\phase202-restored-v1.sqlite3" && set "FINFORENSICS_DB=data\phase202-restored-v1.sqlite3"
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

The restored v1 file has the pre-upgrade financial data and transient AI workflow. `report_history` is `false`. Reports created after migration remain in the preserved v2 file.

The approved local saved database has completed this migration. Its exact backup path and verification fingerprints are recorded in the ignored checkpoint receipt. Use these commands for a separate v1 file or for recovery when needed. [Migration evidence](#authorized-saved-database-migration)

### Offline manual verification

Use a fresh disposable filename in the backend CMD window. These commands seed two synthetic fiscal years with a traceable cash-flow cell in each year.

```cmd
cd /d E:\AI-Projects\FinForensics-AI
set "FINFORENSICS_DB=data\phase202-review-%RANDOM%.sqlite3"
set "PYTHON_DOTENV_DISABLED=1"
set "LLM_ENABLED=true"
set "LLM_PROVIDER=mock"
.venv\Scripts\python.exe -c "import os; from pathlib import Path; from backend.models import CompanyCase; from backend.store import Repository; p=Path(os.environ['FINFORENSICS_DB']); assert not p.exists(), 'Choose a fresh disposable filename'; rows=[dict(fiscal_year=y,basis='Standalone',currency='INR',end_month=3,source='Synthetic acceptance fixture',amounts=dict(revenue=1000,profit=60,operating_cash_flow=cfo),provenance=dict(operating_cash_flow=dict(file='synthetic-review.xlsx',sheet='Cash Flow',cell=cell,label='Cash flow from operations',unit='crores',raw=cfo))) for y,cfo,cell in [(2025,45,'B8'),(2026,30,'C8')]]; Repository(p).store([CompanyCase(company='Synthetic Report Review',symbol='REPORT-REVIEW',universe='Listed',statements=rows)])"
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

In a second CMD window at the repository root, set `NEXT_PUBLIC_API_URL=http://127.0.0.1:8000` and run `npm.cmd run dev -- --hostname 127.0.0.1 --port 3000`. Visit `http://127.0.0.1:3000` and open **My cases → Synthetic Report Review**. The case contains generated data and lives in the disposable database. Keep the reporting series at **Standalone · INR**, the review year at **FY 2026** and **AI evidence from fiscal year** at **FY 2026** whenever returning to the AI panel.

| Step | Action | Expected result |
|---|---|---|
| 1 | Click **Generate AI Analysis** in **AI Financial Analyst**. | The panel shows **Newly generated and saved**, **Version 1**, **Offline mock** and **fresh**. The response has `delivery: "generated"`. |
| 2 | Click **Generate AI Analysis** again with the same scope, then use **Open version** in history. | The repeat POST returns `delivery: "reopened"` and the same report ID. Opening history uses `GET /ai-reports/{id}`. Both actions reuse Version 1. |
| 3 | Stop FastAPI with `Ctrl+C` and rerun the Uvicorn command in its original CMD window. Reload the dashboard, restore the scope and open Version 1. | Creation time, report ID, findings and citation details match the original. Opening history sends a GET. |
| 4 | Click **Regenerate AI report**. | A POST to `/ai-brief/regenerate` produces **Version 2** with a new ID and a `previous_report_id` pointing to Version 1. |
| 5 | Open Version 1 and expand **Inspect evidence** on a cash-flow finding. | The original findings and references remain available, including the FY2026 cash-flow fixture cell `Cash Flow!C8`. |
| 6 | Open **Altman distress → Edit model inputs**, choose **FY 2025 · Standalone · INR**, set **Cash flow from operations** to `28`, enable **Apply conflicting amounts as a revision**, and click **Save and analyze**. Return to the same FY2026 AI scope. | Versions 1 and 2 are **stale** because FY2025 was the comparable predecessor. Opening either still displays its historical evidence. Generate explicitly to obtain a fresh Version 3. |
| 7 | On Version 3, choose **Delete saved content → Confirm deletion**. | The panel clears that version. History shows **withheld** and **Saved report content deleted**. Network activity contains the DELETE and history refresh, with no generation POST. The scoped `POST /ai-brief/reuse` returns `{"report":null}`. Earlier versions can still be opened. |

Use the browser Network panel to inspect response metadata during the mock walkthrough. Hosted acceptance requires a separate consented session. Verify displayed claims, currency and period alignment, original citations, quota diagnostics, exact reuse without new inference, and explicit regeneration against representative Adani and Infosys scopes. The earlier owner-reported hosted success remains a partial acceptance result.

### Codex Evidence Pack verification

The offline implementation starts from `259eedc`. It uses the validated candidate-selection pipeline for each new AI report and keeps report storage separate from financial analysis. Exact reuse completed an initial generation, a repeated request and a reopened version after a restart with one mocked provider invocation. The disposable migration test wrote financial statements and a revision to WAL, verified the v2 migration and restored the verified pre-v2 backup. Canonical records, financial results, revisions, integrity checks and foreign keys matched the expected state. An injected migration error rolled back cleanly.

The targeted report suite passed 12 tests and the full local suite passed 209. A clean-source snapshot without private documents, a production database, credentials or tokenizer cache passed 200 with nine private-fixture skips. Both full Python runs reported the existing TestClient deprecation warning. OpenAPI generation and contract checks, TypeScript, the production build and `pip check` passed. Headless Chrome with the mock provider passed scope, generation, history, reopen, regeneration, deletion and diagnostic workflows. The first browser attempt exposed a test-selector issue that was corrected before the passing run. The production database and original reference fingerprints matched the starting snapshot. Hosted acceptance and production migration approval remain open. [Report regression tests](../tests/test_ai_reports.py) · [Browser workflows](../scripts/browser_workflows.mjs)

#### Final review and migration rehearsal

The review corrected history status for damaged reports, verified the stored scope and metadata on exact cache hits, protected cancellation during lease acquisition, and moved the final source read ahead of the write. Credential-shaped evidence is rejected before new inference. Regeneration failures preserve the previous report on screen and expose the new attempt's diagnostics. The migration command rechecks integrity on repeated runs.

The saved SQLite file was inspected read-only at schema v1. Both default listener ports were free, and an exclusive read-only file open succeeded. The database had two companies, 92 statements, 46 revisions and zero digit samples. The four company series cover FY2004 through FY2026 across Consolidated INR and Standalone INR. Integrity passed with zero foreign-key violations. The original file SHA-256, ordered table fingerprints and deterministic result fingerprint are recorded in a Git-ignored JSON receipt under `data/checkpoints/`.

On a disposable copy, a committed page change existed only in WAL before the migration command. Both the v2 file and verified pre-v2 backup contained that change. Full ordered payload fingerprints and deterministic results for all four series matched after migration and restoration. An idempotent rerun and two FastAPI startups left the migrated file byte-identical. An injected DDL failure rolled back to v1 while preserving a verified backup. The original database fingerprint and absence of sidecars matched the starting state.

Forty focused tests and 216 full local Python tests passed. The clean-source run passed 207 with nine private-fixture skips and the existing TestClient deprecation warning. OpenAPI generation and drift checks, TypeScript, the production build and dependency checks passed. The documented seven-step mock walkthrough passed using its exact synthetic seed. Headless Chrome passed the final suite, including failed regeneration, stale predecessor evidence and mobile layout. The first browser run needed a test setup correction to restore the Benford tab before its mobile assertions. At the rehearsal checkpoint, migration of the saved database and representative hosted acceptance were pending.

#### Authorized saved-database migration

On 7 December 2026 local time, both application ports were idle and an exclusive read-only open confirmed that SQLite had no open client. The approved command migrated the saved database from v1 to v2. The pre-v2 backup was independently read and restored into a separate disposable v1 file. Counts and ordered payload fingerprints matched the baseline across two companies, 92 statements, 46 revisions and zero digit samples. Fiscal coverage and deterministic results matched for all four Consolidated INR and Standalone INR series. Integrity checks returned `ok` and foreign-key checks returned zero violations. The backup and private verification receipts remain under the ignored `data/` directory.

FastAPI and the production Next.js dashboard started against the migrated database with inference disabled. A read-only Chrome check opened a saved company and verified the empty report history. API checks covered all four reporting series. Both report tables remained empty and the migrated file was byte-identical after those application checks.

The checkpoint rerun passed 216 local Python tests and 207 clean-source tests, with nine expected private-fixture skips and the existing TestClient deprecation warning. API contract drift checks, TypeScript, the production build, Python dependency checks and the headless Chrome workflows passed. The report-writing browser tests used a disposable database and the mock provider. The saved database, backup, private receipts and original financial source material were excluded from the checkpoint.

### Manual hosted acceptance on schema v2

Keep the server key and the chosen Groq model and response mode in the ignored `.env`. Start FastAPI from a CMD window at the project root with the saved v2 database and Groq enabled.

```cmd
cd /d E:\AI-Projects\FinForensics-AI
set "FINFORENSICS_DB=data\finforensics.sqlite3"
set "PYTHON_DOTENV_DISABLED="
set "LLM_ENABLED=true"
set "LLM_PROVIDER=groq"
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Start the dashboard in a second CMD window with `npm.cmd run dev -- --hostname 127.0.0.1 --port 3000` from the same project root.

1. Open **My cases**, choose Adani Enterprises, and select **Consolidated INR**, FY2026 and AI evidence starting FY2025. Check the configured model, response mode, request estimate and quota. Give consent and click **Generate AI Analysis** once. Expect **Newly generated and saved**, a **Hosted AI** version and inspectable source citations. Verify the displayed claims against the deterministic results.
2. Use **Open version** in **Saved report history** with consent unchecked. The browser sends a GET for that report ID. Compare the creation time, findings, citations and report version. Opening history requires no inference.
3. Stop FastAPI with `Ctrl+C` and rerun the same command. Reload the case in the same scope and open the saved version. Confirm its report ID, creation time and citations match. Use `/api/ai/status` to confirm `report_history` remains enabled.
4. When quota allows, give fresh consent and click **Regenerate AI report**. Expect a new report ID, an incremented version and `previous_report_id` referencing the prior version. Open the older entry and verify that its citations and content remain available.
5. Repeat for a representative Infosys scope. Record only sanitized mode, token usage, outcome and diagnostic fields in the Evidence Pack. Keep original financial evidence and provider credentials local. Hosted acceptance remains open until these checks pass.

## Codex Evidence Pack for Phase 2.0.3B.1

- **Understand and plan.** Reconciled schema v2 and the 37 existing calculation fields with the approved scope in Final Consolidation. Reviewed 34 candidate fields and checked 15 permissioned Moneycontrol exports. Landed on six optional exact inputs and retained the other 28 as deferred. The checkpoint and the comparable baseline run were recorded before implementation.
- **Build and review.** Codex implemented typed source-backed facts, explicit fiscal date eligibility, reviewed mapping choices and missing formula diagnostics. A standalone equity source now maps once. When a confirmed fiscal interval changes, the UI submits a complete reviewed replacement and the repository archives the former snapshot. Review also moved repeated source-scope parsing out of the cell loop. The original FAL, Altman, Benford and review formulas stay in place.
- **Test.** 237 Python tests passed. The clean-source run passed 228 with nine expected skips. The isolated prior-checkpoint report replay preserved all claims, citations and report identity, with zero calls to the injected provider. Chrome passed source-backed input persistence, explicit interval replacement, stale predecessor evidence and reopening a saved version. Matched synthetic workbook preview fell from 1,619 to 436 ms median after removing redundant row and scope parsing. [B.1 implementation and verification](phase-2.0.3B.1-financial-foundation.md)
- **Document, ship and automate.** Updated the implementation walkthrough and regenerated OpenAPI and TypeScript contracts. The targeted tests, clean-source check and repeatable mock-only benchmark are available for an owner-reviewed checkpoint. This phase made no commit or deployment. Representative hosted acceptance remains open. The execution receipts identify Codex-assisted work and the commands run. Exact model variant and reasoning effort are unavailable from those records.

## Codex Evidence Pack for Phase 2.0.3B.2

- **Understand and plan.** Reconciled `WS-RWQ-01`, `FIN-CASH-GUARD`, and the B.2 release gates. Selected the authorized descriptive comparison and retained the unapproved cash-interest and ageing methods as conditional or deferred. The B.1 checkpoint review corrected the HTTP 500 on conflicting manual additions. GitHub Actions passed for the private B.1 commit. [B.1 checkpoint CI (original private CI)](https://github.com/Sabarnna1/FinForensics-AI/actions/runs/47870047233)
- **Build and review.** Codex reused the Python REC difference and source bindings already available for DSRI. The existing REC ledger fact carries the versioned lead only when eligible. Bounded ranking replaces the generic receivables question in that scope. The numeric statement, citations and direction checks stay in Python. All six documented fields remain separate from prompt and calculation inputs.
- **Test.** Original workbook checks recalculated four operands across eight reporting scopes. Disposable reports exercised exact reuse, legacy history, stale predecessors, failed regeneration and deterministic fallback. On the same isolated planned request, strict schema moved from 3,735 to 3,736 estimated tokens with the cached tokenizer. The conservative fallback moved from 7,571 to 7,576 and correctly withheld both requests under the unchanged 7,000-token cap. JSON Object Mode retained the same decisions. These are offline estimates. [B.2 verification and benchmark](phase-2.0.3B.2-receivables-comparison.md)
- **Document, ship and automate.** Updated the walkthrough and generated contracts, added targeted tests and extended the B.1 benchmark runner for an eligible comparison and its exports. The matched run measured history at 3.80 → 3.97 ms and saved report retrieval at 10.65 → 11.47 ms median. B.2 remains uncommitted for owner review. Exact Codex model variant and reasoning effort are unavailable in the execution receipts. Representative hosted acceptance remains open.

## Windows CMD configuration

Create the ignored server environment file if absent. Revoke any credential previously pasted into a conversation and create its replacement in Groq's API Keys console. Put only the replacement in the local file using an editor so the key stays out of console history. [Groq setup guide](https://console.groq.com/docs/quickstart)

```cmd
cd /d E:\AI-Projects\FinForensics-AI
if not exist .env copy .env.example .env
notepad .env
```

Set these values for hosted use. Replace the blank value with the newly issued key in the local file.

```dotenv
LLM_ENABLED=true
LLM_PROVIDER=groq
GROQ_API_KEY=
GROQ_MODEL=openai/gpt-oss-20b
LLM_MAX_INPUT_TOKENS=5500
LLM_MAX_OUTPUT_TOKENS=1500
GROQ_MAX_REQUEST_TOKENS=7000
GROQ_TOKENS_PER_MINUTE=8000
```

| Setting | Default | Meaning |
| --- | --- | --- |
| `LLM_ENABLED` | `false` | Generation feature switch |
| `LLM_PROVIDER` | `groq` | `groq` or `mock` |
| `GROQ_MODEL` | `openai/gpt-oss-20b` | Blank uses the default |
| `LLM_MAX_INPUT_TOKENS` | `5500` in the example | Configured maximum input estimate. The Groq combined limit also applies if an older environment uses 24,000. |
| `GROQ_RESPONSE_MODE` | `strict_schema` | Compact strict schema. Set `json_object` for an explicit, validated alternative. |
| `LLM_MAX_OUTPUT_TOKENS` | `1500` | Requested completion ceiling. Groq uses at most one third of the effective request target, leaving room for evidence. |
| `GROQ_MAX_REQUEST_TOKENS` | `7000` | Combined estimate, including system prompt, evidence, schema, framing and completion |
| `GROQ_TOKENS_PER_MINUTE` | `8000` | Local rolling reservation allowance. Match this to the applicable Groq account limit. |
| `LLM_TIMEOUT_SECONDS` | `20` | Maximum time per attempt |
| `LLM_MAX_RETRIES` | `1` | Extra attempts in the range 0–2 |

Prepare the tokenizer once from the project root. The cache directory is Git-ignored. An absent or corrupt cache uses the conservative estimate until the vocabulary is prepared and the backend restarts.

```cmd
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m backend.brief_budget --prepare-tokenizer
```

Use `LLM_ENABLED=true` and `LLM_PROVIDER=mock` for offline evaluation. Restart FastAPI after changing settings. Never use a `NEXT_PUBLIC_` variable for credentials. The local application continues to calculate financial results when AI is disabled or unavailable.

## Testing and future grounding

Tests exercise mock briefs, injected Groq transport, quota errors, timeout behavior, invalid and unsupported citations, evidence redaction, consent, numerical result parity and the exported API schema. Browser testing uses a disposable database and the offline provider. Live Groq generation requires valid credentials and explicit authorization for the selected test evidence.

```cmd
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m pip check
npm run api:generate
npm run api:check
npm test
npm run build
npm run test:e2e
```

All 124 Python tests passed, including 12 new budget and provider regressions. The 28 AI tests also passed with the tokenizer cache absent. OpenAPI generation and drift checks, TypeScript, the production build and Python dependency checks passed. A disposable copy of the saved Adani case passed an HTTP integration test with intercepted Groq transport, valid citations and unchanged numerical results. The isolated Chrome workflow used the offline mock and verified explicit generation, the budget display, cited evidence and existing import and financial workflows. Live Groq responses and account limits remain unverified.

The future RAG extension point is the ledger builder. It can accept a separately permissioned document-evidence source with stable citations and trust metadata. A future service would need to verify source access, document identity and retrieval sufficiency before any evidence enters the prompt. The current release supports financial-statement interpretation using the existing numerical inputs.

## Phase 2.1A document boundary

Phase 2.1B adds local native page extraction and review. Document data currently stays separate from provider requests and deterministic financial calculations. [Native extraction and evidence boundaries](phase-2.1B-native-extraction.md)

**Phase 2.1B evidence.** Understand and Plan established exact-version input, local custody and operative-filing-first eligibility. Build introduced a durable queue, supervised parser, reproducible page digests and explicit activation. Review tightened page sequence and coverage validation and made page inspection deny access when the original is missing or changed. Test recorded 296 Python passes, 287 clean-source passes with nine expected skips and Chrome checks for escaped rendering, activation and revocation. The disposable v4 rehearsal preserved four financial series and separately exercised recovery of a populated report and filing fixture. Document captures the HLD, LLD, benchmark methodology and operator runbook. Automate uses the existing contract and regression commands. Ship records the saved v4 migration, independent v3 backup restoration, matching financial outputs and read-only application verification. Model and reasoning settings were unavailable from the session and retained receipts. Representative hosted acceptance remains open. [Executed checks and measured workloads](phase-2.1B-native-extraction.md#development-measurements)

**Phase 2.1B owner observation.** In a disposable database, the owner processed the 609-page, 17.3 MiB Adani Enterprises FY2025 annual report in about 62 seconds. The interface recorded 491 native-text pages and 118 requiring review. The owner confirmed original access after backend restart and persistence of the active generation after reopening. This observation is recorded separately from the controlled benchmarks and leaves table association and page interpretation subject to validation. [Owner observation](phase-2.1B-native-extraction.md#owner-observed-acceptance) · [Saved v4 migration](phase-2.1B-native-extraction.md#saved-v4-checkpoint)

The registry stores reviewed issuer links, immutable PDF versions, original content hashes and publication events. This is the current documentary HLD and LLD supplement. Every registered version starts extraction-pending. The financial ledger, report fingerprints and provider payloads consume the existing financial inputs. No document or document metadata enters the provider path. Later extraction must bind evidence to an authorized original and exact version. Retrieval must resolve the operative version and its evidence availability before any passage is projected into a brief. [Document architecture, lifecycle and migration](phase-2.1A-document-registry.md)

## Codex Evidence Pack for Phase 2.1A

- **Understand.** Reviewed the B.2 financial checkpoint and the approved document contracts. The intake requirement was to preserve original issuer bytes, version identity and first public availability while keeping existing financial analysis usable on the saved v2 database.
- **Plan.** Scoped the registry to one local workspace with explicit issuer links. Chose composite foreign keys, private SHA-256 storage, append-only publication and scope review, an isolated pypdf worker and a separately authorized v3 migration. Recorded why the operative filing is resolved before readiness and how filesystem and SQLite failures recover. [Design and recovery](phase-2.1A-document-registry.md)
- **Build.** Added the FastAPI registry and migration command, the saved-case Documents panel, generated contracts and disposable validation. Public examples use generated PDFs. Permissioned originals were opened locally for structural validation and timing.
- **Test.** The 26 focused checks, all 291 Python tests, the production build and the desktop and mobile Chrome workflows passed. The isolated clean-source run passed 282 with nine expected private-fixture skips. The disposable saved-data migration and independent backup restoration preserved financial and report behavior. The structural benchmark used a generated one-page PDF and three permissioned originals. The financial benchmark alternated matched synthetic requests on one logical CPU. Reported times include their measured workload and sample counts. [Validation and benchmark tables](phase-2.1A-document-registry.md#verification-and-phase-21b-handoff)
- **Review.** Fault injection exercised incomplete multipart requests, failed commits and physical cleanup pending after revocation. The contract check caught a bodyless discard response, so discard now returns typed JSON. Browser review caught a stale download link immediately after revocation, so the panel clears the old detail as soon as revocation commits. Cold timing exposed document route matching on existing financial requests, so the document router now follows the financial routes.
- **Document.** Synchronized the handover, architecture, API and database guides, and contributor instructions. The versioned phase guide is the current HLD and LLD supplement and contains the manual workflow and exact migration and recovery commands. [Phase guide](phase-2.1A-document-registry.md)
- **Ship.** Both jobs passed at the B.2 checkpoint `4a7179d8e7883d70798e1c3c17d3ebd7d806cdc3`. The owner approved the saved v3 migration and Phase 2.1A checkpoint. The migration preserved financial rows and calculation fingerprints, and both backups restored independently. Representative hosted acceptance remains open. [B.2 CI run (original private CI)](https://github.com/Sabarnna1/FinForensics-AI/actions/runs/47877218988) · [Migration evidence](phase-2.1A-document-registry.md#saved-database-and-owner-acceptance)
- **Automate.** The existing GitHub Actions workflow checks the Python suite, OpenAPI drift, TypeScript and the frontend build. The local Chrome workflow adds registry review and revocation to the financial regression using a disposable database and mock provider. [CI configuration](../.github/workflows/test.yml) · [Browser workflow](../scripts/browser_workflows.mjs)

**Owner-observed acceptance.** The owner used a genuine Adani Enterprises FY2025 annual report (17.3 MiB, 609 pages) and confirmed financial statement persistence, registration, inspection, original-file download and duplicate recognition. The owner exercised deletion and observed approximately one second for PDF registration. That time describes the manual run. The controlled structural benchmark remains separately documented. [Acceptance and benchmark evidence](phase-2.1A-document-registry.md#verification-and-phase-21b-handoff)

The owner observed **GPT-6.2-Sol with max reasoning** during the original Phase 2.1A session. The owner reported a Codex usage-limit interruption after implementation, performance measurement and targeted checks, while final validation was underway. The work resumed on 8 December 2026 local time. Exact model and reasoning settings for the resumed turn were unavailable in its execution receipts. Benchmark and migration receipts, original documents, financial records and private session material stay local.


### Phase 2.1C structure evidence checkpoint

- **Understand and plan.** Reviewed the G-DOC and G-CLAIMS requirements. Kept the existing extraction and custody boundary. Chose a page-text grammar and explicit abstention for ambiguous visual tables.
- **Build and review.** Added generation-scoped source locations, typed inspection and review, and an explicit v5 migration. Visual verification caught a wrapped reference on JD RHP physical page 154 that looked like a section heading. The regression fixture and corrected comparison both exclude it. Source reviews now retain the operator rationale, exact scope binding and original-page locator.
- **Test and automate.** Reused the disposable backup and parity procedure and the automated OpenAPI, browser and Python checks. Poppler renders and pre-parser annotations for the five genuine pages stay in ignored local receipts. See the phase guide for exact results and denominators.
- **Document and checkpoint.** The phase guide includes the v5 rehearsal, local acceptance walkthrough and residual release gates. The saved database stays at the same verified v4 checkpoint until separately authorized.
- **Session evidence.** The owner recorded the transition from Astra High to Sol High after a usage limit. The resumed runtime reported `gpt-6.2-sol`. The owner supplied the reasoning-effort labels.

[Phase 2.1C design and validation](phase-2.1C-document-structure.md)

### Phase 2.1C.1 focused association check

- **Understand and review.** Reopened the four original visual table anchors, added Ricoh p. 86 and JD p. 156 and retained the JD auditor narrative control. A bounded probe of pinned pypdf layout mode helped inspect column positions. The examined pages still lacked attributable reporting perimeter for numeric admission.
- **Build and test.** Added explicit adjacent financial-statement basis, inline unit recognition, dated note-column grids and source-to-row reassociation before readback or review. The focused suite passed 86 tests. Genuine primary association coverage remains 0 of 4. Two copied disposable v5 registries retained their prior financial rows, extraction manifests and original-byte identities.
- **Document.** Recorded the four distinct abstention reasons, measured parser overhead and the positive genuine acceptance gap. Full-suite, clean-source, frontend and browser results in the previous checkpoint are historical. Phase 2.1C.2 final validation and owner review remain open.
- **Session.** The runtime reports `gpt-6.2-sol`. The owner identifies this session's reasoning configuration as Sol High.

[Phase 2.1C.1 results and remaining acceptance](phase-2.1C-document-structure.md#phase-21c1-genuine-table-association-follow-up)

### Phase 2.1C.2A genuine fixture verification

- **Understand and review.** Screened 12 physical pages across the permissioned Ricoh annual report, JD RHP and JD final prospectus. Before invoking the current parser, recorded 11 visually checked controls. The examined statements lacked an explicit standalone or consolidated perimeter, so the eligible positive sample was empty.
- **Test.** On three disposable v5 databases, all eight inspected table review attempts were withheld and reopening preserved the same source binding. The RHP narrative and wrapped-footnote controls passed. The exact prospectus original completed native extraction with zero failed pages.
- **Document and checkpoint.** Kept the implementation unchanged and recorded the source criteria, observed timings and outstanding genuine-positive gate. Full regression and checkpoint validation belong to 2.1C.2B. The saved database remains on v4. The runtime reported `gpt-6.2-sol`, with High supplied by the owner.

[Phase 2.1C.2A fixture search and validation](phase-2.1C-document-structure.md#phase-21c2a-bounded-search-for-a-genuine-positive-fixture)

### Phase 2.1C.2B official Infosys fixture acquisition

The official Infosys PDF and its landing page returned HTTP 403 during the approved local acquisition attempts. The exchange notices establish dated submission and revision context while the exact local PDF identity remains open. The evidence stays at acquisition-blocked status. No visual gold, parser result, admitted cell or latency measurement was recorded for Infosys. The earlier test results remain historical. All 335 protected fingerprints matched and the saved database remains on v4. [Infosys acquisition checkpoint](phase-2.1C-document-structure.md#phase-21c2b-infosys-acquisition-checkpoint)

### Phase 2.1C.2B resumed with owner-supplied Infosys bytes

- **Understand and review.** Confirmed the original’s official issuer URL via Windows download metadata. Inspected printed folios 238 and 240 on physical pp. 207 and 209. Froze 12 visually checked gold cells before running the current parser.
- **Test.** Extracted and reviewed the 383-page original in a disposable v5 database. Both tables were detected and all 12 gold cells were withheld. A comparison of pinned pypdf modes verified the rupee-font decoding and layout limitations. Reopening preserved provenance, both ambiguous reviews were rejected and source-text tampering blocked readback and review. Eighteen focused synthetic and lifecycle checks passed.
- **Document and checkpoint.** Recorded the acquisition hash, observed timings and outstanding technical gate. All prior protected files and the new original matched. The implementation remains unchanged, and the saved database remains on v4.

[Local-original validation results](phase-2.1C-document-structure.md#resumed-with-the-owner-supplied-original)

### Phase 2.1C final bounded layout experiment

- **Plan, build and review.** Compared installed PDFium and pdfplumber character geometry against the frozen Infosys visual gold. Both reconstructed the row, column, period, raw amount and sign for all 12 cells. The embedded font maps the rupee glyph to a backtick in both adapters. Currency evidence remained incomplete, so all 12 cells were withheld and no adapter, dependency or schema change was made.
- **Test.** Reopened disposable v5 copies with original bytes, confirmed two withheld review attempts, rejected native-text tampering on inspection and review, and repeated the JD narrative, wrapped-footnote and table-withholding controls. The focused suite passed 86 tests with one existing warning. Dependency validation passed. All 366 protected fingerprints matched, including the saved v4 database. The guide records selected-page duration, geometry sizes and measured worker memory. Positive numeric readback was unavailable.
- **Document and checkpoint.** The reduced-scope option preserves section-aware narrative and explicit table abstention, subject to owner approval and final validation. Genuine numeric admission remains open. Runtime model `gpt-6.2-sol` was reported. High reasoning was owner-reported and was not independently verified.

[Adapter comparison, safeguards and release gates](phase-2.1C-document-structure.md#phase-21c-final-bounded-layout-experiment)

### Phase 2.1C owner-approved competition scope

- **Scope.** The owner approved section-aware narrative, physical-page provenance, table identification, raw previews and explicit numeric withholding for the competition. Genuine numeric admission remains unverified and is deferred to the post-competition academic backlog.
- **Evidence handoff.** The API and Documents panel expose withheld previews as raw source spans. Only supported cells have a typed amount candidate. Ambiguous items cannot be reviewed into evidence, and numeric candidates still require source reconciliation and explicit current-binding review. Future retrieval must carry provenance and withholding status and must exclude withheld observations from structured numeric claims. The competition scope defers genuine PDF table values even if a future experiment proposes an association.
- **Final validation.** Seven focused checks and 352 full Python tests passed. The final isolated clean-source run passed 343 tests with nine expected skips after the first copy captured a stale generated schema. Contract drift, dependency, TypeScript, production build and desktop and 390 px Chrome checks passed. The Infosys reread withheld all 12 gold cells, and a modified native source was rejected on both read and review. All 366 protected fingerprints matched.
- **Checkpoint.** The saved database remains on v4. Disposable v5 verification preserved all 17 existing tables and the four saved deterministic reporting series. Manual owner acceptance and separately authorized migration and Git checkpoint remain open.

[Approved scope, retrieval boundary and owner runbook](phase-2.1C-document-structure.md#competition-scope-decision-and-final-validation)

### Phase 2.1C automated Chrome acceptance

- **Workflow evidence.** Chrome on the production build exercised saved financial data, TCS workbook import, financial exports, mock report history and the complete Infosys original registration, extraction, activation and inspection flow. The 383-page genuine run kept both target tables and all 12 previously selected numeric cells withheld. A separate synthetic filing exercised signed-cell review, browser and server restart persistence and invalidation through scope, extraction and revocation changes.
- **Review and measurement.** A misleading preview label was corrected to describe raw, unverified text. The guide reports browser and API timings separately, along with the bounded financial overlap run and Windows process measurements. The underlying worker took 59.44 s, the browser observed completion at 60.28 s and the generated sections became usable in 626 ms. The focused tamper and revocation tests and API drift check passed.
- **Ship readiness.** This was automated acceptance on disposable databases. Six financial and report tables and all four analysis fingerprints matched. All 366 protected fingerprints matched. The saved database remains on v4, and migration and a Git checkpoint require separate authorization. Genuine numeric reconstruction and hosted acceptance remain outside the validated competition scope.

[Automated workflow and performance receipts](phase-2.1C-document-structure.md#automated-chrome-acceptance-and-performance)

### Phase 2.1C owner-authorized saved v5 migration

The owner accepted the automated Chrome workflow for the competition scope and authorized the saved-database migration and private Git checkpoint. The WAL-aware preflight backup restored independently to v4. The saved v5 migration and its additional backup preserved all 17 existing data tables and the four reporting-series results. Database integrity, foreign keys, repeat migration and offline FastAPI and read-only production Chrome smoke checks passed. The saved report, registry and extraction data remains empty. Genuine numeric admission stays deferred and representative hosted acceptance remains open. The exact model variant and reasoning effort were unavailable for this checkpoint. [Backup, recovery and saved database verification](phase-2.1C-document-structure.md#authorized-saved-v5-checkpoint)

### Phase 2.2A.1 D3 chunk preparation

- **Plan and build.** Bounded preparation reuses the exact reviewed extraction and structure contracts. SQLite v6 adds version-bound narrative sets and source-located chunks through an explicit migration. The actual saved database remains on v5. Table/grid pages stay outside the narrative corpus where the native extraction cannot establish safe boundaries.
- **Test and review.** A coordinated disposable copy of the genuine Infosys demo produced 20 narrative-only inspection chunks from 383 pages, with all 20 spans reconciled. Physical pages 207 and 209 contributed no chunks. First-public availability remains unverified and the as-of request was rejected. All 86 existing document tests and the eight final chunk tests passed across the focused runs. The guide records duration, storage, exclusions and limitations.
- **Next release gate.** FTS5 and ranking remain pending. A future index must use only the exact eligible corpus for scoring, and the release test must show that foreign or future filings cannot change an eligible score or tie order. Genuine numeric admission and representative hosted acceptance remain open.

[Chunking, source checks and lexical handoff](phase-2.2A-chunking.md)

### Phase 2.2A.2 lexical retrieval and provenance

- **Plan and build.** Applied the G-LEX scope contract before calculating BM25. Each request indexes only the eligible, verified narrative of one authorized filing version in a private in-memory SQLite FTS5 index. The API checks current bindings again before releasing a result or citation. The Documents panel separates filing inspection from verified as-of retrieval and reuses registered-original and native-page inspection.
- **Test and review.** Adversarial fixtures verified score and order invariance across foreign workspaces, issuers and ineligible filings. On the 383-page Infosys development fixture, 20 chunks covered six section types. Seven of seven predefined positive queries reached an anchor at rank one, all nine predefined anchors appeared in the top ten and all 12 returned citations reconciled. Withheld table content remained excluded and first public availability remained unverified. This small sample measures selected narrative coverage.
- **Automate.** The focused suite passed 23 tests. Full Python passed 375 and final isolated clean source passed 366 with nine expected private-fixture skips. Dependency compatibility, generated contracts, TypeScript, production build and desktop and 390 px Chrome workflows passed. Chrome validation caught stale readiness after structure completion and an unnecessary provenance reset after download. Both fixes were retested. Headed Chrome separately confirmed a genuine Infosys citation and as-of abstention.
- **Measure and preserve.** Across 20 observations each, genuine end-to-end search took 51.73 ms median and 55.14 ms p95. Citation plus native-page verification took 64.47 ms median. A 1,200-passage synthetic FTS5 build took 4.30 ms median. The disposable WAL-aware v6 rehearsal preserved 19 existing tables and all four deterministic reporting-series fingerprints, including after independent v5 restoration. The saved database and prior artifacts retained their fingerprints. Peak memory and production scalability were outside the measurement.
- **Ship.** The owner accepted local G-LEX and Chrome validation for the single-series competition scope. The authorized saved v6 migration verified preflight backup, independent v5 restoration, preservation of 19 existing data tables and four financial reporting-series fingerprints, and idempotency. Offline FastAPI and read-only production Chrome smoke checks passed. Broad disclosure coverage, genuine PDF numeric reconstruction and representative hosted LLM acceptance remain open. The exact model variant and reasoning effort were unavailable for this checkpoint.

[Phase 2.2A design, validation and migration runbook](phase-2.2A-chunking.md)

### Phase 2.2B optional local semantic retrieval

- **Plan and build.** Applied the frozen G-DENSE and G-ISOLATION contracts with the official, pinned MIT BGE-small English ONNX export. The optional CPU worker uses verified local files. SQLite v7 adds an atomically published, source-bound matrix, and dense ranking uses only the reviewed eligible corpus. Financial and lexical workflows continue on the saved database after the authorized v7 migration.
- **Test and review.** Froze 16 genuine Infosys questions before inference. On the common positive subset accepted by both APIs, semantic search found 12 of 12 annotated anchors within three results and lexical search found three of 12. This is a query-level result, with every returned unique passage reconciled to exact native provenance. Dense similarity still returned neighbors for the no-evidence controls, so search displays candidates for review. Genuine numeric admission and exact-source Infosys public chronology remain open.
- **Measure.** On Windows CPU, the genuine 20-passage preparation took 2.05 s. Warm end-to-end semantic search took 65.48 ms median across 20 requests. A single independent 1,200-passage synthetic inference run took 41.45 s. The final, independently observed inference process peaked at 436 MiB working set during an eight-input long-token stress batch. These results do not establish Linux or ARM64 hosting capacity.
- **Automate and preserve.** Focused Python passed 32 tests, full local Python passed 384 and clean source passed 375 with nine expected skips. Optional dependency compatibility, generated contracts, TypeScript, production build and desktop and 390 px Chrome passed. Fixed a restart-time search method reset and verified the owned worker process tree is used for Windows shutdown. The disposable v7 backup and independent v6 restore preserved 21 existing application tables and four reporting-series fingerprints. Nine protected fingerprints, including the saved file and owner handover, matched.
- **Release boundary.** Local single-series G-DENSE and G-ISOLATION checks passed for optional Windows CPU operation. The owner accepted this scope. The authorized saved v7 migration passed independent v6 restoration, integrity, all 21 existing table fingerprints, four financial series and offline read-only smoke checks. Lexical stays the default and the fallback. The owner requested Sol High. The exact runtime model variant and reasoning effort were not exposed.

[Phase 2.2B model, benchmark and local setup](phase-2.2B-semantic-retrieval.md)

### Phase 2.2C authoritative knowledge

- **Plan and build.** Implemented the frozen ADR-08 admission boundary with a separate content-addressed D2 release, distinct curator and legal signatures, reviewed applicability, in-scope FTS5 and exact citations. Permanent v7 identity, default chunk limits and the common D3 withdrawal decision preserve the accepted retrieval baseline.
- **Acquire and review.** Acquired all five priority ICAI PDF originals from the frozen official manifest, confirmed digests and inspected cover effective dates. Genuine admission remains at zero pending independent edition, rights and case review. G-KNOW and G-LEGAL remain open. The competition fallback is lexical D3 with legal context withheld. Optional fusion was deferred.
- **Validate and measure.** Focused Python passed 45, full local Python passed 397, and clean source passed 388 with nine expected private-fixture skips. Contracts, dependency check, TypeScript, build and both Chrome workflows passed. Synthetic D2 search measured 10.48 ms median over 20 calls. Saved v7 fingerprints and all four financial series matched. Genuine Infosys remained source-verified and historically unverified. Exact model and effort settings were unavailable.
- **Authorized infrastructure checkpoint.** The owner accepted infrastructure only. G-ISOLATION passed locally within its scoped checks. G-KNOW and G-LEGAL remain open. Signed synthetic fixtures demonstrate the controls and zero genuine editions have been admitted. Scoped lexical D3 remains the competition fallback. Optional local semantic retrieval remains available separately. Authority-guided rules, CARO and cash-flow authority acquisition, and fusion are deferred. D4 remains outside production retrieval and prompts. The checkpoint required no database migration.

[Phase 2.2C admission, recovery and results](phase-2.2C-authoritative-knowledge.md)

### Phase 2.3 documentary investigation

- The competition path adds exact source-only readback for the opening page of a reviewed issuer audit report. Python binds the packet to the original, filing, extraction, structure, chunk set, reporting basis and cutoff. Explicit operator review is bounded to the server session.
- The offline mock selects candidate IDs. Source qualifiers remain in the packet, generated prose is excluded and hosted documentary inference remains disabled. The existing financial provider behavior and saved v7 database stay unchanged.
- The genuine Infosys development check uses a frozen nine-span anchor set and keeps standalone and consolidated scope separate. Synthetic controls exercise raw quotation, counterevidence, draft review, invalid output and stale-source prevention. Neither fixture supplies independent documentary or legal approval. [Phase 2.3 implementation and acceptance](phase-2.3-documentary-investigation.md)
- Final local validation passed 19 focused tests, 416 full Python tests and 407 clean-source tests with nine expected private-fixture skips. Production desktop and 390 px Chrome passed the synthetic workflow and separate genuine filing-inspection run. All 9 genuine spans reconciled, and no genuine observed finding was approved. The saved v7 file and sidecars, 22 application-table fingerprints and four financial-series fingerprints matched.
- **Authorized checkpoint scope.** The owner provisionally accepted source-only documentary investigation and expiring local review. Scoped G-ISOLATION passed locally. G-CLAIMS, G-KNOW, G-LEGAL and documentary G-PROVIDER remain open. The next representative financial Groq acceptance requires separate consent. The documentary preview remains local and a live test also requires a consent-bound transport path. The exact Codex runtime variant and reasoning effort were unavailable.

### Phase 2.3A.1 financial Groq acceptance

- Verified the Groq Free account limits and retention settings, rebuilt the Adani and Infosys request bodies through the existing strict-schema path, and pinned exact SHA-256 identities in private receipts. The owner cleared and approved Packet A. Phase 2.3A.1 recorded one genuine Groq response for Adani Consolidated INR FY2025–FY2026 with HTTP 200, 12 validated candidate IDs and 2,991 total tokens. A fresh deterministic run reconciled 23 report entries and 32 evidence references. Report 1, version 1, reopened after restart and was exactly reused with zero additional provider calls. Separately authorized Packet B covered Infosys Consolidated INR FY2024–FY2026 and returned HTTP 200, 12 validated IDs and 3,813 total tokens. Reconciliation covered 25 report entries and 46 evidence references. Report 2, version 1, reopened after restart and in production Chrome at desktop and 390 px without further provider calls. Both reports stayed isolated. Scoped financial G-PROVIDER technical evidence is satisfied, with independent G-CLAIMS and database/privacy review open. Previous offline, mock and failure simulations remain separate evidence.
- Verified SQLite v7 and all 22 application tables and four financial analysis series on a disposable copy. The saved database, WAL, SHM and existing recovery files matched their protected fingerprints. The focused financial AI suites passed 120 tests. Dependency and API drift checks passed. No application code or financial methodology changed. [Phase 2.3A.1 acceptance record](phase-2.3A.1-financial-groq-acceptance.md)

### Phase 2.3A.2 documentary hosted transport

- Documentary Groq transport is off by default. Local validation exercises one exact, expiring single-use approval, shared financial provider admission, source checks around dispatch, response ID validation and explicit source-only fallback. The two genuine Infosys previews reconcile all nine frozen source spans. The transport rehearsal used injected responses. Documentary transmission still requires rights, retention and packet-specific owner approval. [Implementation and acceptance boundaries](phase-2.3A.2-documentary-groq.md)
- The owner separately approved one exact request for each of Packets D and E. Groq returned HTTP 200 and valid strict-schema selections on both with zero retries. Total usage was 1,112 tokens for D and 1,235 for E. Genuine API readback retained and reconciled all nine FY2026 passages, including both KAM qualifiers. Standalone page 195 and consolidated page 276 readbacks remained isolated. Replay was rejected, restart expired both drafts and historical eligibility abstained. Protected v7 and financial fingerprints matched. Documentary G-PROVIDER technical acceptance covers the two tested scopes. Independent G-CLAIMS remains open. [Genuine acceptance and comparison](phase-2.3A.2-documentary-groq.md#genuine-hosted-packet-e-and-comparison)

### Phase 2.3B source-bound business disclosure readback

- The investigator separates auditor readback, issuer-disclosed business risks and management-reported highlights. It retains exact verified native chunks and context and uses scoped disclosure labels for review. The frozen synthetic controls include ambiguity, competing materiality, mitigation and source injection. One genuine Infosys governance highlight reconciled and the risk objective abstained on that prepared corpus. No live calls were made for either business objective. [Implementation and evaluation](phase-2.3B-business-disclosures.md)
- **Competition scope freeze.** The owner accepted the bounded Phase 2.3B implementation. Final verification recorded 435 local Python passes, 426 clean-source passes with nine expected skips, passing dependency and frontend checks, and headless desktop and 390 px Chrome acceptance. The saved SQLite v7 file, its sidecars, 22 table fingerprints and four financial-series fingerprints matched. JD Cables RHP remains withheld. The Codex model variant and reasoning effort were unlogged for this checkpoint.
- **Competition priorities.** Phase 2.4 focuses on integrated evidence, review-required synthesis, durable reports and export. Prioritize authorized genuine evaluation, a reproducible demo and a secure runnable release. Broad IPO coverage, D2 admission, OCR, hybrid retrieval, new financial models and infrastructure changes remain deferred.

### Phase 2.4 integrated investigations

- Implemented source-only D1/D3 evidence and bounded prose with exact request approval and shared provider admission. Verified the genuinely available Infosys financial-only fallback when matching financial dates were unavailable. Controlled synthesis uses injected transport. Previous scoped hosted acceptances cover their four authorized requests. [Phase 2.4 validation and limits](phase-2.4-integrated-investigation.md)
- Rehearsed additive SQLite v8 integrated report storage on disposable databases. Report histories validate current source availability before returning material. PDF export is offline and withholds generated prose and documentary excerpt text. The primary database remains on SQLite v7. [Migration and release gates](phase-2.4-integrated-investigation.md#explicit-migration-and-recovery)
- Phase 2.4 starts at `97a51c13a957b1ca0a189fc37f33d51efefea0af`. The checkpoint is pending. The agent model variant and reasoning effort were unlogged. [Lifecycle evidence](../CODEX_EVIDENCE_PACK.md)
