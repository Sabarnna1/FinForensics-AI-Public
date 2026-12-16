# Phase 2.4F integrated synthesis quality

The first genuine integrated trial used authored synthetic evidence. Groq returned HTTP 200 with five leads. The application withheld every lead. Live transport and safe rejection were demonstrated. Analytical acceptance remained open. The original outbound SHA-256, private response and reviewer key are preserved. [First trial](phase-2.4-integrated-investigation.md#first-genuine-integrated-provider-trial)

## Root causes

The original provider schema admitted generic citation arrays and treated claim-kind and relation values independently. The short prompt did not specify the citation cap, relation matrix, accepted opening forms or important metric semantics. All five leads also had substantive problems that structural decoding alone cannot resolve.

| Lead | Format or citation problem | Analytical problem |
| --- | --- | --- |
| One | Fiscal-year digits and restricted misconduct language | Recognized declining cash conversion, then introduced an unsupported allegation premise. |
| Two | Five references, incompatible relation, and no documentary anchor | Conflated invoice and collection timing. The suggested direct cash-flow direction was unsupported. |
| Three | Restricted wording, numeric prose, non-tentative opening, and incompatible relation | Speculated about accounting adjustments missing from the packet. |
| Four | Numeric prose, non-tentative opening, and unlisted trend pair | Interpreted the application score as evidence about issuer internal review activity. |
| Five | Non-tentative opening and no financial reference in a cross-source relationship | Weakened the conditional liquidity framing, missed the separate-opinion limitation, and did not identify a financial linkage. |

The response did not substantively address the receivables warning, the full profit and cash-flow divergence, mitigation, or the unavailable aging and settlement details. These coverage and reasoning limits require a controlled live check and separate human review. Local authored examples demonstrate the contract.

## Provider contract and reasoning guidance

The authorized trial used `integrated_investigation_leads_v2`, with documented `anyOf` branches for the combinations of kind and relation. Groq returned HTTP 400 because the nested union presented two candidate discriminator properties. The corrected `integrated_investigation_leads_v3` uses closed objects, required fields and enums derived from the existing contract. Field descriptions and the system prompt state the kind/relation matrix, at most five distinct claims, one to four unique citations, a 12–480 character text span, tentative openings and exact ordered trend pairs. Local validation enforces the dependent rules. The documentation does not establish support for the application's length and cardinality keywords. The corrected wire uses the same flat object structure accepted by the first live request, with descriptions and revised instructions. Its exact bytes have only been checked offline. Backend validation still checks membership, uniqueness, length, cardinality, supported comparisons, cross-domain references, restricted terms, numeric prose, duplicate fields, source freshness and privacy. An invalid lead withholds the full response. [Groq strict schema subset](https://console.groq.com/docs/structured-outputs#schema-requirements)

The prompt distinguishes dated recognition, invoice and collection events, and explains that a later receipt cannot enter earlier operating cash flow. It asks for actionable records and competing explanations, keeps missing information unresolved, and distinguishes reported mitigation from tested effectiveness. Management statements remain attributed. Auditor scope, KAM language, conditional and forward-looking qualifiers, negation and financial periods remain in view. Generic examples use isolated IDs and show questions, relationships, ordered trends, alternatives and empty-list abstention. The production prompt contains no expected answers from the frozen reviewer key.

The packet keeps the same evidence IDs, financial values, periods, listed trends and exact documentary excerpts. Its `metric_guide` includes only definitions for metric families already present. It uses existing signal definitions and the financial brief ledger. CFO and PAT are reported operating cash flow and reported profit after tax. Cash conversion divides the former by the latter. Receivables and inventory compare growth with net operating revenue and cost of sales respectively. The accrual measure uses reported PAT less CFO over average assets. Working capital is closing current assets less current liabilities. Leverage uses interest-bearing debt over closing total assets. Beneish uses the implemented FAL mapping, Altman uses the eligible issuer variant and measures distress, and KS uses the maximum absolute cumulative first-digit gap. Statement digits remain descriptive and reviewed transaction inference requires the discrete test. The review score is the application’s weighted flagged share among evaluable signals. It provides no company review, controls, intent, or probability measurement. Unavailable values remain excluded. [Financial methodology](financial-methodology.md)

## Request identity and persistence

`integrated-synthesis-request-2` hashes the evidence fingerprint, exact request bytes, endpoint, canonical numeric timeout, configured quota, attempt count and estimated budget. Equal integer and floating-point timeout settings generate one identity. A different timeout or budget generates a different identity. Approval stays single-use and expires after five minutes or restart. The saved-report validation contract and financial/source fingerprints remain at their existing versions. Earlier reports retain their stored IDs and digests. New wire identities require fresh approval. Source-only reopening and exact historical source checks use their existing rules.

## Controlled retest boundary

The same authored synthetic sources and frozen reviewer key were used. Both hosted attempts used Groq `openai/gpt-oss-20b` in strict-schema mode with low reasoning, a 60-second timeout, one attempt and zero retries. The source records were complete in both packets. Prompt and schema changed together in a controlled development retest. Meaningful acceptance still requires valid and useful cross-source leads, correct timing and direction, treatment of competing explanations and missing evidence, and no unsupported allegations. Independent acceptance remains separate. Genuine Infosys Packet F stays withheld pending its existing review. Phase 2.5 empirical work has not started.

| Observable | Original trial | Authorized retest |
| --- | --- | --- |
| Wire | Original prompt and flat schema | Revised prompt and union schema v2 |
| Estimated input + completion cap | 1,979 + 1,500 = 3,479 | 2,789 + 1,500 = 4,289 |
| Actual usage | 1,946 prompt + 424 completion = 2,370. Completion includes 26 reasoning tokens. | Provider did not report usage. |
| Provider result | HTTP 200, finish `stop`, 1,674 ms | HTTP 400, no finish reason, 385 ms |
| Leads | Five generated. Zero locally valid or accepted. | None generated. Analytical quality could not be evaluated. |
| Safe application result | Source-only fallback after claim validation | Source-only fallback after schema rejection |

The one Free-only retest was authorized for SHA-256 `ae06489e311a855b37ab5cc92922d66217d9e745b90951a6fbb8f0bf566d9634`. Groq rejected the `anyOf` schema during compilation at `claims.items.anyOf` with `discriminator_multiple_candidates` for `kind` and `relation`. No automatic retry occurred. Headed Chrome showed the rejection and retained deterministic evidence. The existing source-only report was reused and reopened after restarting with hosting disabled. Revocation on a separate copy withheld source access and blocked PDF export. The offline PDF reconciled 20 financial rows and seven source locators, with excerpts withheld. No generated lead was shown or saved.

The corrected v3 preview was frozen offline at SHA-256 `314756c27dd130e2a4fcc75f4fb729540a3203f544f4e28ec7266ca6bce6cc34`. Its estimated budget was 2,737 input plus a 1,500 completion cap, totaling 4,237. It has a new request identity, with the same revised system instructions, evidence fingerprint and reviewer key. The v2 body and provider failure were preserved. V3 required separate exact-payload authorization. The subsequent check retained GPT-OSS 20B and low reasoning.

## Offline regression and integrity

The corrected implementation passed 63 focused tests, all 499 local Python tests, dependency and API drift checks, TypeScript, a production build and all 25 headless Chrome checkpoints. Injected responses covered contract violations and safe fallback without provider traffic. The protected database and sidecars matched their snapshots. SQLite v7 returned `ok` with zero foreign-key violations. The 22 table fingerprints, four financial-series fingerprints, 27 protected acceptance artifacts and original Infosys PDF all matched. The validation implementation remains unstaged for review.

## Authorized v3 hosted result

The owner separately cleared the exact v3 synthetic payload for one Free-only Groq dispatch with current quota and unchanged retention. GPT-OSS 20B with low reasoning returned HTTP 200 and finish `stop` with zero retries in 1,042.33 ms. The provider reported 2,705 prompt and 330 completion tokens, including 33 reasoning tokens, for 3,035 total. All four returned leads passed the existing application validator. The v3 schema is live-verified for this configuration and packet. Both earlier responses are preserved.

The unchanged reviewer key supports the receivables and billing question. The cash conversion trend had the right direction but restated the metric as its own explanation. The invoicing and CFO question was tentatively plausible and needs clearer attribution and cutoff verification. The proposed connection from reported customer diversification to inventory lacked source support. The leads omitted explicit subsequent-collections treatment, the KAM separate-opinion qualification and missing aging and settlement records. They excluded the distractor and avoided unsupported allegations. The trial therefore demonstrated partial analytical value and successful technical acceptance. Full analytical acceptance and independent material-claim review remain open.

Headed Chrome displayed the review-required draft and citations. Report `16217415ec04430aacbeb041c10c6c66` v1 reopened after an offline restart. A revoked copy correctly withheld evidence and denied export. The five-page offline PDF verified 20 financial rows and seven source locators while withholding generated prose and raw excerpts. No further provider requests occurred. Existing regression receipts were reused. Primary v7 and protected fingerprints were verified again. This was a controlled synthetic development trial. Genuine Infosys Packet F stays withheld and Phase 2.5 has not started.
