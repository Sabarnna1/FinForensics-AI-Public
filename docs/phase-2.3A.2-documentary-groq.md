# Phase 2.3A.2 consent-bound documentary Groq

## Status and scope

The implementation reuses the Phase 2.3 source-only audit readback and the Groq transport accepted for the two Phase 2.3A.1 financial scopes. The baseline is `b014e88942ae088c6f8990f9f09c1d0e954b9c78`, with both jobs passing on GitHub Actions run `49069048142`. The documentary transport is disabled by default. The owner accepted technical documentary G-PROVIDER results for the two tested FY2026 opening-page scopes and authorized the Stage C checkpoint. The competition fallback remains scoped lexical D3 and reviewed source text with regulatory context withheld. Independent material-claim review, G-KNOW and G-LEGAL remain open. Phase 2.4 requires separate authorization.

The frozen acceptance gates, architecture decisions, implementation roadmap, documentary rulebook, competition fallback and final specification establish three boundaries. G-PROVIDER requires the exact approved data and live provider response and usage in addition to offline fault rehearsal. G-CLAIMS requires independent material-assertion review and explicit withholding. G-ISOLATION preserves issuer, temporal, source and evidence-domain scope. Retrieval and selected IDs remain review aids.

## Local workflow

1. Prepare a source-only investigation and inspect all exact citations and qualifiers. Enable `DOCUMENTARY_HOSTED_ENABLED=true` for a controlled acceptance server. It also requires the existing enabled Groq configuration with valid credentials, `openai/gpt-oss-20b` and `strict_schema`.
2. Open **Hosted request preview** and prepare the exact outbound JSON. Confirm the issuer, basis, period, source report, packet and request IDs, SHA-256, token budget and timeout. The preview is served locally and includes complete eligible excerpts, including any retained qualifiers. Review the configured Groq organization and project limits, privacy controls, source-use rights and any cost before giving approval.
3. Explicitly confirm excerpt transmission permission, current account limits and costs, data-use and retention terms, and one exact send. Leave real transmission disabled until the packet-specific owner decision. The direct `generation=hosted` draft route remains blocked. The preview issues an ephemeral server approval ID, which expires within five minutes and shares the source draft's outer twenty-minute deadline.
4. The provider may select IDs or abstain with an empty list. Python renders all source observations and retains every passage. If the operator already reviewed the exact packet, the new draft retains those decisions and their linked qualifications and counterevidence. Invalid provider output or transport failure yields a labelled source-only fallback after source revalidation. Stale or revoked source yields an error and withholds the result. A new attempt needs a new preview and explicit consent.

The packet keeps the original source-draft request and lexical snapshot bindings. A separate request identity binds the exact UTF-8 JSON hash, packet, endpoint, budget, rolling allowance, timeout and one-attempt policy. Approval also binds the local draft and route scope, and the accepted or withheld result gets a separate draft ID. The server consumes the approval atomically, verifies the exact source and wire digest again after acquiring the shared provider admission lock and sends those bytes to the fixed endpoint. It verifies freshness after transport and on reopening and review. Restart and session eviction lose all approval and draft state. Permissions and account verification are operator attestations in the single-operator loopback workflow. No new persistence or authentication system is introduced.

The financial and documentary paths use one `BriefService` lock, rolling reservation queue, usage reconciliation and cooldown state per application process. A conflicting request is rejected while another is in progress. Unknown usage or uncertain cancellation retains the estimate. Documentary transport sends a byte body in one attempt. The financial transport retains its existing JSON serialization and retry policy. The application is designed for one backend process and does not coordinate limits across other clients or processes using the same provider account. Local limits use the configured account allowance, capped at a 7,000-token combined documentary request and 1,500 completion tokens. Provider results with the wrong model, multiple completions, malformed or oversized content, extra fields, duplicate or unknown IDs are withheld. The evidence JSON contains only observation IDs, kinds and complete eligible excerpts. Authority sources, unrelated D1 records, evaluation material, withheld tables, signatures and raw PDFs stay outside the payload.

## Private acceptance packets

Both previews were prepared from a verified disposable copy of the existing Infosys document. All nine native spans reconciled with the frozen anchors. Both KAM excerpts retain the separate-opinion qualifier. The signature blocks on physical pages 200 and 282 remain local context. First public availability of the exact original, signer authentication and complete signed-report coverage remain unverified. Both packets use filing inspection only.

| Packet | Scope | Observations | Estimated input | Completion cap | Combined |
| --- | --- | ---: | ---: | ---: | ---: |
| D | Standalone FY2026, physical page 195 | 4 | 936 | 1,500 | 2,436 |
| E | Consolidated FY2026, physical page 276 | 5 | 1,025 | 1,500 | 2,525 |

The exact JSON, SHA-256, request and evidence IDs, and source locators stay under the ignored Phase 2.3A.2 checkpoint. Use the preview's exact UTF-8 bytes without a trailing newline. The approved target configuration is one request, low reasoning, 60-second timeout and no automatic retry. Before D, confirm exact source-use permission, approval to transmit those bytes to Groq for audit readback, actual organization/project limits and cost, and account-specific retention controls. Groq publishes strict-mode support and an 8,000 TPM Free-plan limit for this model. Actual account limits and privacy settings still require confirmation before a live call. E requires a separate approval after D passes. Financial consent does not cover either packet. [Structured outputs](https://console.groq.com/docs/structured-outputs) · [Groq limits](https://console.groq.com/docs/rate-limits) · [Data controls](https://console.groq.com/docs/your-data)

A verified Free account is expected to incur no charge within its allowance. At published paid-model prices, the estimates including the full completion cap illustrate about $0.00070 for D and $0.00071 for E before taxes. Configuring the acceptance server with `LLM_TIMEOUT_SECONDS=60`, `LLM_MAX_INPUT_TOKENS=5500`, `LLM_MAX_OUTPUT_TOKENS=1500`, `GROQ_MAX_REQUEST_TOKENS=7000` and `GROQ_TOKENS_PER_MINUTE=8000` reproduces the local preparation settings. Check the request ID, body hash and account headroom against the approved preview at send time. A changed configuration requires a fresh preview and approval. [Published model pricing](https://console.groq.com/docs/model/openai/gpt-oss-20b)

## Measurements

On the private genuine corpus with injected HTTP transport, exact preview took 99.05 ms median (18 samples, 26.23–107.74 ms). Source revalidation took 94.82 ms median (16 samples, 72.20–105.45 ms). The hosted route with a local response took 188.32 ms median (16 samples, 147.00–207.10 ms), including consent consumption, shared admission, source snapshots and selection validation. These are local request measurements. The shared resource regression exercised simultaneous financial and documentary admission, cooldown and cancellation with no external requests.

Local microbenchmarks used 20 samples each. Median consent contract validation was 0.0144 ms, response selection validation 0.0405 ms, shared admission with a local provider 0.0422 ms, and rejection of an overlapping financial request 0.0208 ms. These do not include network or source verification.

## Local acceptance evidence

Stage A passed 154 focused financial and documentary tests, including 15 hosted cases with injected transport. The full local suite passed 431 tests. The isolated clean-source suite passed 422 tests with nine expected private-fixture skips. Both runs reported zero failures or warnings. The clean-source copy contained the final generated API contract bytes. Dependency compatibility, contract generation and drift, TypeScript and production build passed. The established headless desktop and 390 px Chrome workflows passed. The final headless production Chrome acceptance exercised exact approval, unselected consent controls, hosted-state display, retained observations, usage and reopening with injected transport at both widths. No browser errors or external requests were observed.

Independent code inspection found that creating a hosted draft dropped previously recorded operator review and its counterevidence links. A focused regression now checks that those decisions round-trip when the source packet is unchanged. Existing operator decisions are retained without granting independent material-claim approval. Regenerating the two private previews after this correction reproduced their exact body and request hashes.

The protected v7 database, WAL and SHM remained byte-identical. Integrity was `ok` with zero foreign-key violations. All 22 application table fingerprints and all four deterministic series matched, along with the 2 companies, 92 statements and 46 revisions. The two earlier financial hosted reports remain in their disposable acceptance copy. No financial formulas, report identities or schema changed.

## Genuine hosted Packet D

The owner confirmed source-use clearance, independent pre-send review, current Free-account limits and retention terms, and approved one exact request. The server rebuilt the reviewed filing-inspection packet, matched the exact outbound SHA-256, consumed the fresh approval and admitted the request to the shared quota pool. One request reached Groq with zero retries. The same approval was rejected on replay.

Groq returned HTTP 200, finish reason `stop`, model `openai/gpt-oss-20b`, and validated `strict_schema` output. Actual usage was 899 prompt tokens and 213 completion tokens, including 43 reasoning tokens, for 1,112 total. Local dispatch-to-verified-response time was 1,278.2 ms. The returned quota headers reported 8,000 tokens and 1,000 requests as window limits, with 6,921 tokens and 999 requests remaining at response.

All four selected IDs were unique members of the exact approved packet. Genuine hosted API readback retained all four passages and the separate-opinion KAM qualifier. Each excerpt independently reconciled by digest and native offsets to physical page 195 after inference. The exact-source historical cutoff still abstains. There were no recorded operator review decisions in this fresh session. Retention of existing reviews and counterevidence links is covered by the Stage A regression. Hosted state expired on restart as designed. Independent review must assess source support, scope, qualifications and contrary evidence before any material claim is accepted. The private hosted receipt and readback stay outside Git. No new browser run was needed for this API-only acceptance, and the Stage A headless browser results remain the UI evidence.

After execution, the primary saved database and protected hashes matched again. The disposable Packet D database matched its input fixture across all 22 application tables and the migration ledger. All four financial reporting-series results and the 27 previous financial acceptance artifacts matched.

## Genuine hosted Packet E and comparison

The owner separately confirmed source-use clearance and independent pre-send review for the five consolidated excerpts, confirmed the current Free-account limits and retention conditions, and approved the exact Packet E request. The dispatch revalidated the body digest, filing-inspection scope and fresh single-use approval, checked that Packet D's reported quota window had elapsed, and admitted the request through the shared quota pool. Groq received one request and there were zero retries. Consumed-approval replay was rejected without another dispatch. The HTTP response reported limits of 8,000 tokens and 1,000 requests, with 6,799 tokens and 999 requests remaining at response.

| Measure | D standalone | E consolidated |
| --- | ---: | ---: |
| Physical page | 195 | 276 |
| HTTP status / finish reason | 200 / `stop` | 200 / `stop` |
| Estimated input / combined ceiling | 936 / 2,436 | 1,025 / 2,525 |
| Actual prompt / completion / total tokens | 899 / 213 / 1,112 | 988 / 247 / 1,235 |
| Reasoning tokens included in completion | 43 | 39 |
| Local dispatch-to-verified-response time | 1,278.2 ms | 1,291.8 ms |
| Valid selected IDs / retained and reconciled passages | 4 / 4 | 5 / 5 |

Both genuine completions used `openai/gpt-oss-20b`, `strict_schema` and low reasoning. Every selected ID was unique and in scope. Genuine hosted API readback retained all nine of nine passages and both KAM qualifiers, with source hashes and native offsets verified again offline. Standalone and consolidated packet, chunk and observation identities remained distinct. A consolidated packet binding used on a standalone review was rejected. Both historical requests abstained because exact-source public availability remains unverified. Restart expired both session-bound drafts as designed. No new browser run was required for the API-only live acceptance. Stage A headless Chrome results remain the UI evidence. The fact that both completions selected every eligible observation does not establish prioritization quality or forensic significance.

The separate Phase 2.3B business objectives reuse this transport with their own objective and exact-packet digest. Documentary audit acceptance and consent apply only to the tested audit packets. [Business disclosure safeguards](phase-2.3B-business-disclosures.md)

The primary v7 database, sidecars, all 22 application tables, four deterministic financial series, PDF original and 27 existing financial acceptance artifacts matched. Both disposable copies retained all 22 application tables and the migration ledger. The two owner approvals covered pre-send clearance. No independent post-response material-claim reviews were recorded. G-CLAIMS, G-KNOW and G-LEGAL remain open, along with broader release acceptance. The proposed Stage C commit is `Add consent-bound documentary Groq and shared provider budgeting`. The business-risk and key-highlight extension follows as a separate phase after that checkpoint is approved and verified.
