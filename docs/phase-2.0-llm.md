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

`backend/providers.py` defines the asynchronous `AnalystBriefProvider` protocol, settings, factory, Groq adapter and offline mock. The Groq adapter calls the fixed HTTPS Chat Completions endpoint from the backend with httpx. It disables redirects and ambient proxy configuration, sets a completion limit and requests strict JSON Schema output. The default is **`openai/gpt-oss-20b`**, a production-listed model that supports strict structured output and low reasoning effort. A custom Groq model must support strict output on the configured account. Check the account's limits before repeated use. The application performs no billing upgrade or provider fallback. [Groq models](https://console.groq.com/docs/models) · [Structured outputs](https://console.groq.com/docs/structured-outputs) · [Rate limits](https://console.groq.com/docs/rate-limits)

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

The dashboard requests generation only when the user presses **Generate AI Analysis**. A hosted request requires explicit consent in the panel and on the server. A process-local gate rejects simultaneous generation, and a rolling 60-second allowance reserves estimated input plus the effective completion budget. Resets and reservations affect this API process only. Other applications or users in the Groq organization can consume the same provider quota. The panel disables generation during a confirmed cooldown and lets the analyst narrow the starting year.

An upstream 429 returns `provider_rate_limit` and safe parsed quota metadata. A subsequent request that the app blocks returns `local_cooldown`. When Groq provides enough detail, the app distinguishes token and request limits by window. The Groq remaining-requests and reset-requests **headers refer to daily requests**, so an RPM limit requires explicit upstream evidence. On missing data the app describes an unknown upstream quota and enforces a fallback wait. The `Retry-After` countdown represents the enforced wait. Resets shown for token and request headers are relative to the captured provider response. The adapter does not retry HTTP 429, oversized requests, authentication failures, read timeouts or invalid outputs. Only connection failures can be retried with bounded backoff. Upstream bodies are omitted from API errors and logs. [Groq rate limit headers](https://console.groq.com/docs/rate-limits)

Briefs, budget estimates and token usage are returned with `Cache-Control: no-store`. The app holds them in the panel for its current scope. The output allowance becomes the actual `max_completion_tokens` sent to Groq. GPT-OSS counts use a locally cached `o200k_harmony` tokenizer for text, plus structured-schema tokens and a framing allowance. Groq's internal framing is unknown, so the input total remains an estimate. With an unavailable tokenizer or another model, the app uses a conservative UTF-8 byte bound that can reject requests fitting the provider tokenizer. The explicit tokenizer preparation command downloads only the public vocabulary. [OpenAI reference tokenizer](https://github.com/openai/gpt-oss/blob/main/gpt_oss/tokenizer.py)

The provider reports prompt, completion and total usage when available. Reasoning tokens are shown when returned, including on a truncated response. The diagnostics distinguish `finish_reason=length`, invalid structure, unsupported or omitted evidence references, refusals, authentication or model permission errors, upstream size failures, connection failures and timeouts. The model still uses strict JSON Schema with required fields and no extra object properties. Local Pydantic and citation validation remain authoritative.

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
