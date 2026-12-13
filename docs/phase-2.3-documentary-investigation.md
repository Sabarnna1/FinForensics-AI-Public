# Phase 2.3 — Documentary investigation

## Competition scope

The owner authorized the private Git checkpoint for the source-only investigation and review scope. Scoped G-ISOLATION passed locally. G-CLAIMS, G-KNOW, G-LEGAL and documentary G-PROVIDER remain open, and genuine D2 admission remains zero. Optional semantic retrieval retains its separately accepted scope. Hybrid fusion and genuine PDF numeric reconstruction remain deferred. D4 remains outside production retrieval and prompts.

This implementation follows ADR-05, ADR-08, ADR-09 and ADR-11, the Phase 2.3 frozen roadmap, G-CLAIMS, G-ISOLATION, the competition fallback and the consolidated documentary and regulatory rulebook. The fallback allows attributable reviewed D3 evidence and source-only drafts with legal context withheld. The new annual-report objective is **Auditor report readback**. Signed genuine authority, authority-guided rules, automatic opinion classification, forensic conclusions, risk scores, and cross-domain synthesis remain disabled. Existing financial analysis, financial AI, optional local semantic search, and signed D2 infrastructure keep their existing contracts.

The supported opening-page families are the explicitly attributed audit scope heading, opinion text, basis for opinion, and KAM section excerpt. The implementation abstains on other audit headings, missing required context, incompatible or unknown periods and perimeters, and excessive evidence packets. All K-AUD, K-CARO and K-INDAS rule families stay disabled. The WS-RWQ-01 → QL-APD-02 lead, QL-DID-01, authenticated-notice GOV-AUD-01 and the automated branches of GOV-AUD-03 require their respective prerequisites and independent claim review. A KAM excerpt, opinion excerpt or absent retrieval result provides no adjudication of audit quality, disclosure completeness, fraud, or distress.

## Request, evidence and source validation

1. The operator chooses a reporting basis and one of exact filing inspection, current operative resolution, or a verified historical date. The existing lexical service selects the operative version before checking readiness. A future cutoff is rejected. Withdrawn archives stay available only through the existing authorized source inspection controls. Revocation, wrong issuer/workspace, absent evidence and unavailable operative versions fail closed.
2. The service reuses the verified lexical snapshot and its custody checks. A bounded lexical lookup selects a unique, explicit report-scope heading addressed to the reviewed legal issuer under the selected reporting basis. The fiscal period is bound to the reviewed filing scope, and the first opinion passage must identify the reporting perimeter and contain the fiscal-end date in an audit context. The competition matcher uses supported English headings and date forms and abstains on other layouts. It requires all selected passages to belong to the same opening physical page and exact parent heading. A conflicting or unclean sibling withholds that bundle.
3. The report renders fixed labels and whole native D3 passages in source order. Each observation binds the exact case, workspace, legal issuer, source version, scope, original digest, reviewed extraction configuration and manifest, structure, chunk set, content digest and exact page spans. The packet also binds the chronology, request and lexical configuration. The report includes coverage, table withholding and attribution limitations. No passage is automatically assigned support or counterevidence for a material conclusion. Related passages stay together, and a reviewer can link exact counterevidence or qualification IDs with a reason. There is no cross-page opinion classification or signed-report inference.
4. Human review requires an explicit operator confirmation and one of reviewed, rejected or insufficient. The server validates the exact packet and related IDs. A reviewed source observation remains attributable source text. Review does not independently pass G-CLAIMS or G-LEGAL. No outputs or quotes are automatically approved in genuine acceptance tests.
5. At most two investigations execute at once, with a 20-second packet budget, no more than ten observations, and a three-second local mock deadline. The existing lexical and chunk limits continue to apply. D3 document content and retrieved instructions remain inert and render as escaped text.

## Provider boundary

Offline source-only generation is the default. The documentary mock implements the existing provider result interface but is local and deterministic. The only output shape is a unique bounded list of immutable observation IDs. Invalid JSON, additional properties, duplicates, unknown IDs, provider refusal, excessive size, local timeout or budget failure leave an explicit source-only fallback. Model selections only highlight passages and never remove qualifications or introduce free text. The complete source packet is rechecked after the mock returns before publication. Python supplies all displayed source text and labels. The existing financial Groq transport and financial candidate validation are unchanged.

The hosting preview identifies the proposed Groq model, exact packet identity, observation IDs, evidence bytes and local token estimate. It is a preview of the candidate payload used by the mock. No runtime setting or browser flag enables hosted documentary requests. The hosted branch returns a typed denial, including on an enabled financial provider. The phase adds no credential access or network call from documentary code.

### Future hosted acceptance

1. Obtain explicit separate owner authorization, documented source-use permissions for exact excerpt transmission, and G-PROVIDER approval for documentary use. Confirm provider retention and applicable privacy constraints independently. Financial hosted acceptance stays separate.
2. Freeze two minimal opening-page packets for the existing Infosys development source, separately for standalone and consolidated, if transmission is authorized. Verify every excerpt and compare original pages 195 and 276. Freeze private synthetic positive, ambiguous and injection cases independently. Keep PDFs, D1 financial data, D2, D4, local paths, credentials and table previews outside the provider request.
3. Show the exact proposed system version, approved model and transport, packet of unchanged excerpts with IDs, source digest, purpose, timeout and budgets, and collect packet-specific consent. A future implementation must bind model and configuration to that approval and check it before transport. Invalidate approval on source, scope, prompt, model or packet changes. Reuse the transport's reservations and rate-limit handling. Do not truncate qualifications.
4. Run an owner-approved bounded sample with the configured Groq model, structured selection schema, one call per preapproved packet and no automatic budget expansion. The current preview uses the shared default ceiling of 7,000 combined tokens and up to 1,500 completion tokens, also constrained by the configured per-minute budget. Freeze the actual limits and model at approval. Gather actual usage and failures privately. Expected output is only selected IDs or an empty list. Reconcile every selected passage to the native source and confirm retained qualifications with an independent source reviewer. Exercise refusal, timeout, cancellation and stale-source controls offline or with an explicitly approved representative provider test.
5. Record results against G-PROVIDER and G-CLAIMS. Refresh verifies the current source. Restart intentionally expires the draft and requires rerunning approved preparation. No previous mock run qualifies as genuine provider acceptance.

The proposed standalone packet uses four frozen spans on physical page 195, and the consolidated packet uses five on page 276. Both retain the KAM qualifier. Signature pages stay local. Phase 2.3A.2 adds a separate exact-preview and single-use consent route. The original draft endpoint remains source-only or mock. Genuine documentary inference requires separate source-use permission and packet-specific approval. [Hosted transport and packet preparation](phase-2.3A.2-documentary-groq.md)

The prior financial acceptance used two separately authorized company scopes. [Financial hosted acceptance record](phase-2.3A.1-financial-groq-acceptance.md)

For issuer-level business risks and management highlights, use the distinct objectives introduced in Phase 2.3B. The auditor report objective continues to bind the reviewed standalone or consolidated basis. [Issuer business disclosure workflow](phase-2.3B-business-disclosures.md)

## API, frontend and storage

The loopback-only Documents API adds three endpoints below each filing series.

- `POST /investigations` builds a draft or returns insufficient evidence or a scoped readiness error.
- `GET /investigations/{report_id}` reconstructs text from verified source and rechecks its original packet binding.
- `POST /investigations/{report_id}/observations/{observation_id}/review` records an explicit decision for that exact packet and returns a revalidated draft.

The existing Documents panel exposes search preparation, the supported investigation scope and readback, source warnings, exact native-page round trips, original download, and related passages. The browser saves only an opaque session ID in tab session storage. It periodically revalidates a displayed draft and clears an invalidated one. The server retains at most 32 draft references and reviews for 20 minutes each, with no stored excerpt or provider conversation. Reload can reopen an unexpired draft in the same server process. Restart expires the draft and review records. There is no immutable release or documentary report export. Durable review history and any integrated D1 and D3 report belong to a separately authorized later phase with G-REPORT and G-FIN review. SQLite v7 remains unchanged and requires no migration or new backup.

The retention window begins when the draft is created and is capped by session eviction, restart and source eligibility. Reading or reviewing does not extend it. Phase 2.4 needs immutable versioned report identities and exact financial, documentary and source-generation bindings, append-only review decisions, freshness checks and revocation-safe reopening and export. Explicit regeneration should preserve lineage. Keep D1 calculations and D3 observations distinguishable and ensure any future downloadable report enforces the same evidence and withholding rules.

## Evaluation and integrity

The genuine opening-page development set was frozen from directly inspected prior native anchors before running the implementation. The offline run returned four of four standalone and five of five consolidated source observations, with nine of nine exact native-page and lexical-citation round trips. Both KAM introductions retained their no-separate-opinion qualifier. The selected pages were visually checked against the original. The standalone opening is physical page 195, printed 226, and its closing signature block appears on physical 200, printed 231. The consolidated opening is physical 276, printed 307, and its closing block appears on physical 282, printed 313. The intervening native pages support those report-local links. Both blocks are dated April 23, 2026. The review does not authenticate the signers or establish a full signed-report acceptance. The application withholds full-report certification.

The underlying curated corpus covers 20 chunks across six sections of a 383-page document, with 164 table or grid pages withheld. The exact original has unknown public availability, so the genuine as-of control was denied. The synthetic cases exercise benign opinion, qualification, adverse wording, disclaimer, historical and conditional language, negation, competing or incomplete evidence, wrong basis and dates, bad IDs and citations, provider failures and invalidation. Six opinion-language fixtures establish literal readback without automatic classification. No genuine adverse sample was accepted during this phase. These development results establish exact source readback on the selected evidence. Provider effectiveness and broader investigation coverage remain open.

### Local measurements and regression

These are disposable Windows development measurements. Each stage was instrumented within the request, so rows with overlapping scope should not be summed.

| Operation | n | Median ms | p95 ms | Range ms |
| --- | ---: | ---: | ---: | ---: |
| Verified source scan and reconciliation | 40 | 35.52 | 46.23 | 32.08–55.80 |
| Anchor lexical rank | 40 | 0.64 | 0.90 | 0.59–1.12 |
| Local token budget | 20 | 1.15 | 1.67 | 1.07–1.92 |
| Mock ID selection | 20 | 0.05 | 0.08 | 0.04–0.08 |
| Mock output validation | 20 | 0.04 | 0.07 | 0.04–0.12 |
| Full mock draft | 20 | 94.26 | 125.10 | 86.27–189.36 |
| Financial detail with no concurrent investigation | 20 | 13.60 | 15.17 | 11.33–18.31 |
| Financial detail with one submitted concurrent investigation | 20 | 16.29 | 37.26 | 13.01–42.19 |

The separate acceptance run measured medians of 173.09 ms for a full source-only draft, 101.24 ms for draft revalidation and 153.34 ms for lexical citation round trip, each over 20 requests during concurrent development validation. No request or SQLite lock error occurred in the stage or concurrency run. There is no documentary report database write. The saved SQLite v7, WAL, SHM, all 22 application data tables and all four financial analysis fingerprints matched. The Infosys original and prior validation database were preserved.

Focused Python passed 19. The full local Python suite passed 416 with zero skips. The isolated clean-source suite passed 407 with nine expected private-fixture skips. Neither run reported failures or warnings. Both copies used the final Python sources and matching generated contract bytes. Dependency check, contract drift, TypeScript and production build passed. Subsequent frontend and browser-test adjustments do not affect Python code or generated schemas.

Production Chrome 158 passed the desktop and 390 px regression with the local semantic worker and mock financial provider. The new synthetic documentary controls exercised insufficient evidence, a qualified passage with its qualification intact, mock selection, native citation, escaped HTML, explicit review, linked counterevidence, and report denial after revocation. The separate genuine browser run verified four standalone and five consolidated excerpts, citation inspection, refresh, restart expiry, unverified chronology, and withheld authority and hosting. The final runs recorded no unexpected browser errors. Browser testing found a shared React key and ambiguous form labels, which were corrected and retested. These automated results do not record a genuine human review decision.

The detailed private source anchors, disposable database copies and receipts stay under the Git-ignored Phase 2.3 checkpoint. Dated measurements are local development measurements only. G-CLAIMS and documentary hosted G-PROVIDER release acceptance remain open without approved independent review. G-KNOW and G-LEGAL remain open. The 2.4 entry requires separately authorized D1/D3 integration, coverage-aware counterevidence and claim adjudication, immutable identity and revocation-safe persistence, approved evaluation, and independent gate sign-off.
