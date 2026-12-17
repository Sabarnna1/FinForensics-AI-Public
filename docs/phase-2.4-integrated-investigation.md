# Phase 2.4 integrated investigation

## A. Evidence preparation

Open a company and choose a financial series and fiscal end year. Select **Integrated Investigation**. Select a reviewed filing with active native extraction or leave the filing selector on **Financial evidence only**. Prepare evidence to inspect D1 financial facts, exact D3 auditor excerpts and the separate issuer risk and management highlight sections. An eligible filing must also have ready, verified lexical source bindings.

The server uses the existing financial report contract to include selected period inputs and required prior-year operands. It reconstructs the latest exact version of the selected reviewed filing in its linked legal issuer and workspace. The ending statement and filing must carry matching exact fiscal dates, currency and compatible reporting basis. The UI presents issuer-level business excerpts as issuer context. Built-in synthetic financial cases support financial-only preparation. Imported case classification still depends on the reviewed local provenance of the supplied source.

Financial-method and evidence fingerprints, filing identity and digest, active extraction, reviewed structure, chunk configuration and objective-level observation IDs form the integrated identity. Replacing a bound input, withdrawing or revoking the source, or registering a superseding version can make the report stale. A request for verified historical integration is withheld until there is independent availability evidence for the financial inputs as well as the filing. Reports have no inference of absence from sparse source coverage. Guidance from D2 is withheld and evaluation outcomes remain outside production.

Topic overlap stays unresolved. Source-only preparation presents attributable evidence and financial follow-up questions. In hosted drafts, potential support, contrast and mitigation are typed leads with both D1 and D3 references. Operator review can attach a justification and separate supporting and contrary references. Source review makes no automated claim of corroboration, manipulation or independent approval.

## B. Bounded synthesis

`INTEGRATED_HOSTED_ENABLED` defaults to false. Enabling it also requires the existing configured Groq provider with `openai/gpt-oss-20b` and `strict_schema`. The dedicated host operation uses `INTEGRATED_REASONING_EFFORT`, which defaults to `low` and also accepts `medium` and `high`. An unsupported value disables integrated hosting. Restart the backend after changing the setting and preview a fresh request for consent. New report metadata records the effort from the consent-bound request. Earlier reports remain readable with no recorded effort field. The operation uses a 7,000-token application ceiling and up to 1,500 completion tokens, including any reasoning tokens, subject to account ceilings. It shares the financial and documentary reservation and cooldown, uses the fixed Groq endpoint and has one attempt per approval. Financial briefs and documentary investigations continue to use their existing provider defaults. [Groq reasoning options](https://console.groq.com/docs/reasoning) · [Groq structured outputs](https://console.groq.com/docs/structured-outputs)

Preview builds the exact UTF-8 request on the server and presents its JSON, SHA-256 digest, token estimate and completion budget. Consent includes an owner attestation of source-use permission, retention and applicable account limits. The approval binds the evidence fingerprint, complete request bytes and transport parameters, lasts five minutes and is atomically consumed before admission. Restart invalidates approvals. Source and request bindings are rebuilt immediately before budget admission and after the provider responds. The UI can optionally authorize local retention of the generated draft.

The model emits up to five cited analytical leads or abstains with an empty list. The server permits bounded questions, conditional hypotheses, alternative explanations, potential relationships and directions backed by a specific ordered pair of deterministic financial facts. Free prose contains no numerical assertions. Exact values, units, signs, source locators and periods remain available in the fact ledger. Structural validation checks the response, membership, distinctness, metric-direction bindings and restricted content before display. A prose question can still contain a misleading premise. All emitted prose remains review required and is withheld from PDF export. The application neither authenticates independent reviewers nor advances G-CLAIMS. Invalid output or provider failure retains source-only evidence and identifies the fallback.

D1 outbound projection uses selected metric IDs, labels, periods, values, units and statuses. D3 projection uses authorized bounded excerpts, framing, observation IDs and page references from the returned packet. It omits workbook paths, source files, withheld tables and custody metadata. Qualifiers stay in the complete excerpts. Source content is delimited as untrusted JSON data and rendered as escaped text. There is no tool calling.

### Genuine preflight

The known permissioned Infosys source has twenty reviewed narrative chunks over 383 pages and 164 withheld table or grid pages. The audit excerpts have opening-page coverage and retain the KAM qualifier, with signature authentication outstanding. The previously accepted governance highlight is narrow context. Genuine risk retrieval abstained and JD Cables RHP is withheld. The saved consolidated FY2026 financial record lacks exact fiscal start and end dates. The exact integrated join abstains, including on the disposable copy. A financial-only PDF is available locally. There is no genuine integrated payload or SHA-256 to approve from this data.

An authorized data reviewer must first independently verify a genuinely compatible D1 fiscal interval through the existing dated-period replacement process on a disposable copy. Then prepare and inspect an exact fresh payload with adequate evidence, reconfirm actual Groq account, cost and retention constraints, and obtain specific owner and authorized data-controller consent. A–E approvals cover their original requests. G-PROVIDER for integrated synthesis and independent claim review remain open.

## C. Durable reports, review and PDF

`integrated_reports` stores source and contract identity, bounded consented draft claims, generation metadata and usage, with immutable version, predecessor and payload digest. It keeps raw provider responses, approval tokens, raw PDF content and source excerpt copies out of the database. A second table stores append-only attributable operator review decisions. Source-only and synthesis streams and exact request reuse are distinct. Reopening has no inference, and explicit regeneration runs only under a fresh approval. Failed or stale generation preserves earlier versions. A rejected or insufficient lead stays withheld for that version. New versions have separate review history. Phase 2.3 session reviews remain attached to their own drafts. Integrated review records belong to the bound integrated report version and claim identity.

Opening content rebuilds and verifies the exact source identity. History can list safe metadata for stale, revoked or erased records. Confirmed erasure removes accessible payload and review content and leaves only a minimal lineage tombstone. Database, WAL, backup media, remote retention and prior download handling require a separate privacy review. A file already downloaded is beyond the application's revocation boundary.

### Explicit migration and recovery

Existing applications and fresh initialization retain SQLite v7 unless an operator explicitly upgrades the database. Source-only preparation remains available on v7. Storage, review and export require v8. The migration is additive and transactional, and the ledger continues to recognize permanent versions through v8.

Rehearse using a writable disposable database with its exact original files before any approval:

```powershell
.venv\Scripts\python.exe -m scripts.migrate_integrated_reports --database "data\checkpoints\phase24\<verified-copy>.sqlite3"
```

Primary migration requires separate owner approval and database/privacy review. Stop writers, verify the chosen path and v7 fingerprints, make a coordinated WAL-aware backup and custody copy, independently restore them at a new path, then run the same command with the specifically authorized path. Verify v8, integrity, FK checks, the migration ledger and unchanged v1–v7 table fingerprints and financial series on the approved target. Keep the migration-generated pre-v8 backup. If verification fails, stop use and reopen a verified independently restored copy with its paired originals. Preserve existing backup and recovery artifacts.

### Professional export

From a current saved version, confirm export rights and download the PDF. The server checks freshness before and after rendering. ReportLab 4.4.9 adds an offline A4 layout with an investigation cover, deterministic executive summary, numeric evidence tables, document and business source locators, methodology, coverage, review status and a responsible-use notice. Repeated headers, page numbers and selectable text support review. PDF generation calls no provider. The report excludes unapproved D3 excerpts and review-required generated prose. The bundled or system font is selected locally and unavailable glyphs get an explicit code-point marker.

## Validation

The pre-phase SHA `97a51c13a957b1ca0a189fc37f33d51efefea0af` matched local and remote main. Both baseline CI jobs succeeded. [Baseline CI (original private CI)](https://github.com/Sabarnna1/FinForensics-AI/actions/runs/49101401961)

- All 18 new cases passed within the full local run. Full Python finished with 453 passed, zero failures, skips or warnings. Isolated clean source reported 444 passed, nine expected private-fixture skips, zero failures or warnings. Both generated contract files matched the clean-source copy. The OpenAPI change adds nine routes, leaving the prior schemas and path contracts intact.
- `pip check`, API generation and drift, TypeScript and production build passed. The existing headless Chrome workflow passed with the offline financial-only and PDF path. An additional injected-provider workflow verified exact preview hashing, explicit consent, review-required output, operator review, PDF download and reopening after a confirmed backend restart. Both covered desktop and 390 px Chrome 158.0.8127.108.
- A separate injected check held an integrated request while the financial path attempted admission. Financial generation received the shared in-progress error and there was exactly one injected dispatch. The valid empty result was accepted as abstention, replay was rejected and a pending approval failed after restart.
- The disposable v8 migration preserved the 22 pre-existing application tables and the v1–v7 ledger entries. Independent v7 SQLite and paired original-file restore, recovery of a committed WAL record, idempotence and injected rollback passed. The primary database, WAL and SHM retained their hashes. Primary integrity returned `ok`, with zero FK violations, 22 unchanged table fingerprints, four matching deterministic financial-series fingerprints and all 27 protected financial acceptance artifacts preserved.
- Extracted text from an 11-page genuine financial-only PDF and a seven-page synthetic integrated PDF. All 60 measured financial rows in the genuine PDF reconciled to the saved evidence, with headings, worksheet locators, withheld documentary excerpts and the responsible-use notice verified. A synthetic accented issuer name survived rendering and text extraction. Render inspection found a percentage-formatting defect. The integrated UI and PDF now reuse the existing financial display conventions for fractions, percentage points and currency. The wire explicitly declares the fractional scale. [ReportLab 4.4.9](https://pypi.org/project/reportlab/4.4.9/)

Local timings in milliseconds include the application request round trip during concurrent validation. The first sample can include cold initialization. Injected timings include zero external network latency.

| Path | Samples | Median | p95 | Min | Max |
| --- | ---: | ---: | ---: | ---: | ---: |
| Genuine financial-only preparation | 12 | 57.89 | 163.46 | 47.54 | 163.46 |
| Genuine financial-only save | 1 | 134.27 | 134.27 | 134.27 | 134.27 |
| Genuine exact reuse | 12 | 177.54 | 339.42 | 113.70 | 339.42 |
| Genuine reopening and source check | 12 | 83.35 | 231.18 | 58.63 | 231.18 |
| Genuine PDF rendering and two freshness checks | 12 | 1764.93 | 2343.47 | 565.16 | 2343.47 |
| Synthetic integrated preparation | 12 | 70.28 | 1074.83 | 55.42 | 1074.83 |
| Synthetic exact preview | 12 | 75.01 | 99.34 | 60.02 | 99.34 |
| Synthetic injected completion and validation | 12 | 149.26 | 165.36 | 119.76 | 165.36 |

The synthetic request estimate was 2,941 tokens. Its reported usage was fixture metadata. There were zero genuine integrated provider calls. No genuine combined-source end-to-end result or independent approval was recorded.

## Release gates

G-FIN requires independent worksheet/methodology reconciliation in addition to matching deterministic outputs. G-ISOLATION requires independently scoped issuer, period, revision, evidence exclusion and data-access controls. G-CLAIMS requires independent support, counterevidence, uncertainty and exact render review for material assertions. G-REPORT and G-RESTORE require database/privacy approval and retention-aware backup and recovery. Genuine integrated G-PROVIDER requires approved exact transmission and observed live behavior. G-KNOW and G-LEGAL remain open. Phase 2.5 requires separately organized independent evaluation and release evidence.

## Post-checkpoint preflight

The exact Phase 2.4 checkpoint is `05c7af8be2d295dc1206a5ba639b40cdae9d0a67`. Backend CI passed 444 tests with nine expected skips and two warnings. The frontend API, type and build steps passed. [Checkpoint CI (original private CI)](https://github.com/Sabarnna1/FinForensics-AI/actions/runs/49331820688)

The private Infosys balance sheet, cash-flow and profit-and-loss workbooks use month/year annual headers. The mapper preserves month and year while leaving both exact fiscal dates empty. The retained records matched 93 workbook cells over FY2024–FY2026, and all eight comparative annual-report anchors matched. Keep the original input vintage and separately reviewed exact-period evidence explicit. A genuine integrated report and Packet F await independent approval and controlled disposable metadata enrichment. The synthetic exact preview is a separate provider test candidate with 20 financial facts, seven documentary observations and explicit review criteria. Source-use clearance, current provider limits and retention, exact preview approval, and material-claim review remain distinct.

### First genuine integrated provider trial

One owner- and controller-authorized Groq request used the frozen authored synthetic packet at SHA-256 `b23f01d70dec67178f7864587e1444574568cb23872bf332acf96af53edf1bd7`. The headed browser confirmed the exact bytes and evidence identity before fresh, five-minute, single-use consent. The isolated harness used the original integer representation of the 60-second timeout after an offline mismatch at `60.0` changed only the request identity. Zero retries occurred. Groq returned HTTP 200 and finish reason `stop` from `openai/gpt-oss-20b` in strict-schema mode with low reasoning. Latency was 1,673.90 ms through complete response readback. Actual usage was 1,946 prompt plus 424 completion tokens, totaling 2,370. The 26 reasoning tokens are included in completion usage. Charges were unverified.

The response contained five leads and all cited IDs belonged to the packet. Application validation rejected the full response at its first local contract failure, a lead with five citations where the cap is four. Isolated replay also found restricted numerical or manipulation wording, incompatible relation types, a trend outside the permitted pairs, and a supposed financial/documentary relationship backed solely by documentary IDs. The preliminary analytical review found weak cash conversion was recognized. It found no defensible explanation of the cash decline or useful reconciliation across the two evidence types. The response did not meaningfully handle the receivables warning, mitigation, the auditor qualification or the missing information. Independent material-claim review remains pending.

Chrome visibly displayed a source-only fallback with the real provider usage and withheld the entire generated response. No hosted report version was created. The existing source-only report reopened by the same identity after a restart with hosting disabled. In a separate disposable copy, revocation withheld the evidence and blocked PDF export. The offline source-only PDF contained all 20 checked financial rows and seven documentary locators. It excluded all generated prose and source excerpts. The saved-case PDF cover uses the generic registered-data label for this synthetic fixture. The synthetic issuer name and actual period appear in the report, while the fixture filing selector retains an older human-readable test label. The bound filing scope and locators were checked separately.

Genuine integrated transport and fail-closed response handling were demonstrated on synthetic evidence. Accepted hosted analytical output, a persisted hosted version, and independent material-claim and real-company acceptance remain open. A retest requires a separately authorized send. Packet F remains withheld. Phase 2.5 empirical evaluation has not started.

Phase 2.4F documents the original failure, the revised provider contract and instructions, and the separately versioned request identity. Saved reports retain their existing consent-independent readback and source checks. [Synthesis quality hardening](phase-2.4F-synthesis-quality.md)
