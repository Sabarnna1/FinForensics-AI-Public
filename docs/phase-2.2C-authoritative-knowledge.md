# Phase 2.2C — Authoritative knowledge and applicability

The owner accepted Phase 2.2C as complete for knowledge infrastructure within the reduced competition scope. The local application can verify and search an independently signed D2 release. Five priority ICAI source copies were acquired and checked against the official index and their covers. **Zero genuine editions are admitted. G-KNOW and G-LEGAL remain open.** Independent edition, rights and applicability approval is pending. Authority-guided documentary rules stay disabled. The competition path is scoped lexical D3 retrieval with legal context withheld. The existing optional single-series Windows CPU semantic mode remains separately available. Hybrid fusion, CARO and cash-flow authority acquisition are deferred. D4 remains excluded from production retrieval and prompts.

## Frozen scope and statutory source inventory

The implementation follows ADR-08, the consolidated specification and roadmap, the acquisition manifest, the D2 entries in the consolidated rulebook and reconciliation register, and G-KNOW, G-LEGAL and G-ISOLATION. The competition fallback, evaluation plan and XLRI backlog keep outcome labels and held-out evidence outside production. The frozen research helps select sources. The source documents and independent review govern regulatory interpretation.

The pinned allowlist contains only the exact ICAI publications prioritized for K-AUD-01 and K-AUD-02. The current official index links to each of the acquired PDF URLs. Copies were retrieved on 2026-12-12 over HTTPS. Dates below are the effective period starts printed in the acquired editions, not publication dates, first public availability, or conclusions about current applicability. [ICAI engagement and quality control standards index](https://www.icai.org/post/450)

| Source | Acquired bytes | Physical pages | Cover period start | SHA-256 | Admission |
| --- | ---: | ---: | --- | --- | --- |
| [M-SA700, revised](https://resource.cdn.icai.org/44094aasb33841-sa700.pdf) | 711652 | 67 | 2018-04-01 | 5ddc92e7fac6ebcd1fe56b6f80a2c7080fff3dd25e1a0263817eae00943437a2 | Pending review |
| [M-SA705, revised](https://resource.cdn.icai.org/44096aasb33841-sa705.pdf) | 475140 | 36 | 2018-04-01 | 6a71fdf0f7c4801cd6cf7ea8767d1b2e0b3fde1bb36846ee6475b2b5a7eddf20 | Pending review |
| [M-SA701](https://resource.cdn.icai.org/44095aasb33841-sa701.pdf) | 417259 | 25 | 2018-04-01 | efc8bd7c68ba066a25df3102619ec8e6b6f48620a0ea1eef600141ab2cda7174 | Pending review |
| [M-SA706, revised](https://resource.cdn.icai.org/44097aasb33841-sa706.pdf) | 400198 | 20 | 2018-04-01 | be06d7f51e4432035bd7b9bc1202e0c671cac1f13d9a33ba9fb42a604703c51c | Pending review |
| [M-SA570, revised](https://resource.cdn.icai.org/44099aasb33841-sa570.pdf) | 409253 | 33 | 2017-04-01 | c538ba69662a5e2f685fc04ab40fb2aa333f3f3012f431f9d1f4cdb6a6ab471f | Pending review |

All five downloads succeeded. Local custody and cover inspection took place under the owner's public-source acquisition authorization. Express permissions for text retention, indexing, excerpt display and redistribution were not independently established. The genuine copies are excluded from production indexes. The application publishes catalog metadata and official links only while admission is pending. No authority text is committed or sent to a hosted provider. Publication, exact availability, amendments or supersession, operative vintage, transition rules, excerpt scope and a case-specific applicability dossier require independent review.

Ind AS 7 and AS 3 are conditional under the manifest. Neither was acquired or admitted for this bounded audit slice. CARO remains disabled and was not in the prioritized acquisition manifest. The rulebook contains references to CARO for future review, which do not grant admission or imply universal applicability. No SEBI or other D2 corpus was acquired.

## Release, rights and recovery

D2 is a separate local content-addressed directory. There is no SQLite schema change. The saved and fresh schema remains v7, and reports and financial data do not participate in the D2 release. The signed release carries authority, exact official URL, edition, amendment and supersession links, retrieval, publication, availability and effective dates, scope and rights decisions. A signed applicability dossier binds verified source references, exact workspace, case, legal issuer, period, cutoff, jurisdiction, framework, entity type, listing status, reporting basis and audit context. Exemptions and unresolved facts are recorded in per-edition findings. Neither the browser nor a query can supply applicability facts or admit sources.

The local release files are `release.json` and `signatures.json`. The application pins the original release bytes via SHA-256 and validates detached Ed25519 signatures from two distinct configured public keys, a curator and an independent legal or accounting reviewer. Signers verify the entire content and case scope. Private signing keys stay outside the application and repository. The application checks exact allowlisted authority and URL and rejects invalid, repeated, or unapproved source identities. It reads no other directory documents. An edition can be pending, admitted, withdrawn or revoked. Per-edition local source storage, derived text storage, indexing and excerpt display must all be allowed to expose a quote. Redistribution has its own field. Hosted transmission is forbidden.

For approved local preparation rights, use `python -m scripts.prepare_knowledge_source --source <reviewed.pdf> --target <private-release-dir> --source-sha256 <digest> --page-count <total> --pages <physical-pages> --local-preparation-rights-reviewed`. The existing bounded structural and text workers verify input bytes and native page quality. The tool stages only selected pages and can repeat without duplicate files. It emits a pending receipt. Reviewers must mark exact clause strings and half-open Unicode code-point offsets in the staged pypdf 7.2.0, native line-endings representation. The release includes source, page and excerpt hashes. Important qualifications require linked locators included with the returned passage. If native reading order or the excerpt bound prevents keeping the qualification attached, withhold the provision.

Check the machine schema using `Release.model_json_schema()` in `backend/knowledge_contracts.py`. Reviewer tooling signs the exact release bytes with the two independent keys. Store 64-byte detached signatures as hex values with roles `curator` and `legal` in `signatures.json`. Set `FINFORENSICS_D2_ROOT`, `FINFORENSICS_D2_RELEASE_SHA256`, `FINFORENSICS_D2_CURATOR_PUBLIC` and `FINFORENSICS_D2_LEGAL_PUBLIC` before launch. Public keys are raw 32-byte hex values. The operator may leave these unset for issuer-only operation. No production signing keys or signed genuine release were generated in this phase. The committed tests generate ephemeral keys for synthetic fixtures.

Publish only a complete, verified release to a new private directory, then point the server at that directory and its approved SHA-256 pin. To revoke immediately, remove the active `release.json` from the serving directory. A later approved release retains revoked source status or omits that edition and uses a fresh pin. The server rechecks bytes and exact corpus identity before issuing results and citations. No stored search cache survives revocation. Previously delivered text remains subject to local custody. Recovery requires the last still-authorized signed bundle, its paired originals, reviewed page text and pin. Never restore revoked content into a live release. No database migration command is needed for 2.2C.

## Eligibility, retrieval and Phase 2.3 boundary

Effective intervals are inclusive-start and exclusive-end and are checked against the fiscal period start in the signed audit scope. Publication, availability and reviewed fact clocks stay separate. The cutoff bounds availability and verified facts. Explicit windows and source review govern transitions. Conflicting windows, absent clocks, unapproved scope and unknown exemptions abstain. The implementation has no automatic retroactivity rule. It excludes future revisions before selecting eligible passages and avoids substituting a newer edition for an unavailable historical one.

The read-only knowledge API uses the existing local-only document route security and no-store responses. The signed file and reviewed context are verified before building a private in-memory D2 FTS5 index over eligible excerpts only. The API bounds source files at 2 MiB each, release bytes at 512 KiB, editions at 16, locators at 24 per edition and concurrency at two. Scores and ties use the established in-scope BM25 implementation. Invalid, unlicensed and out-of-scope editions cannot contribute terms or scores. Each result links the exact official source and provides physical page, offsets, verified digests, edition, applicability rationale, and attached qualifiers. Search absence is not a compliance decision.

The typed handoff is `KnowledgePassage` with domain D2, authoritative-context-only claim scope and verified source and applicability with relevance unassessed. D3 has separate version-bound narrative citations and D1 keeps its pre-existing deterministic financial evidence. Phase 2.3 must independently label a candidate supporting, counterevidence, insufficient or coverage-limited after comparing the exact question, eligible issuer scope and primary passages. Bound a future context packet by case, filing, cutoff, reviewed authority and exact quote or calculation IDs. Exclude all private raw PDFs, secrets, untrusted instructions, D4 outcomes and unapproved authority. No prompts or verdicts are built by this phase.

| Frozen candidate | Required evidence and counterevidence before Phase 2.3 | Readiness |
| --- | --- | --- |
| K-AUD-01, GOV-AUD-03 opinion context | Operative SA 700 and 705 with signed same-basis audit opinion and basis passages. Read any scope limits and the actual opinion type and grounds. No D1 requirement for identifying report sections. | Disabled pending signed D2 and complete reviewed issuer evidence. |
| K-AUD-02, GOV-AUD-03 KAM, EOM, OM and going concern context | Operative SA 701, 706 and 570 as applicable, exact independent audit heading, opinion, relevant paragraph and disclosures. Read qualifications, cross-referenced disclosures and same-scope contrary language. KAM, EOM, OM and material uncertainty remain separate. | Disabled pending signed D2 and sufficient D3. Infosys contains limited attributable opinion and KAM material. |
| K-INDAS-02 cash-flow context | Notified applicable Ind AS 7 or AS 3, verified framework, actual separately classified cash flows and exact D3 definitions. Reconcile any D1 values only under their approved methodology and retain contradictory classifications. | Conditional and disabled. |
| K-CARO-06 and other regulatory scope | Exact notified operative instrument and issuer/entity exceptions, signed report and reviewed annexure for that same period and scope, including evidence of exemption or contrary operative coverage. | Deferred. No CARO interpretation. |

The independent genuine retrieval benchmark cannot run until the source rights and sign-off gates pass. The acquired editions and cover dates are development inspection evidence. Synthetic fixtures verify locator and quote reconciliation, temporal eligibility, rights, unknown scope, future-edition score invariance and revocation. G-KNOW and G-LEGAL stay pending. G-ISOLATION is supported by local tests for this D2 machinery and the existing D3 modes. Optional hybrid was not implemented or evaluated. Frozen evaluation and Phase 2.3 release acceptance remain separate.

The admission-readiness review reconciled nine Infosys auditor-report spans on physical pages 195 and 276. They cover separate standalone and consolidated headings, opinion, basis for opinion and KAM introductions. These passages support a reviewed source-only demonstration in filing-inspection mode. Verify linkage to the respective signature pages before relying on a complete signed report. The exact original's public availability remains unverified. The frozen roadmap and competition fallback limit this path to attributable observations with legal context withheld. Claim-level evidence sufficiency, counterevidence, automated findings, summaries and any hosted use have separate acceptance requirements.

## Preventive compatibility changes

The embedding migration now uses permanent `EMBEDDING_VERSION = 7`, including its schema check and semantic availability guard. The regression test upgrades v5 to v6 and then v7 with a simulated later global version. Production chunks and the CLI use the exact 1,200-code-point default. Custom splitter settings remain available for internal unit experiments only. No existing chunks were regenerated.

Lexical and semantic filing-inspection search now share the same explicit withdrawal check. Withdrawn files remain inspectable through authorized archival source views. Verified historical cutoff search may return the edition operative at that earlier date, while current search awaits reviewed reinstatement. Revocation blocks both. No fusion mode is exposed.

## Local verification and measurements

| Check | Result |
| --- | --- |
| Focused knowledge, semantic, lexical and chunk suite | 45 passed, 0 failures, skips or warnings |
| Full Python regression | 397 passed, 0 failures, skips or warnings |
| Isolated clean source | 388 passed, 9 expected private-fixture skips, 0 failures or warnings |
| Dependency compatibility, API generation and drift, TypeScript and production build | Passed |
| Production Chrome 158 desktop and 390 px | Passed with real local semantic inference, mock financial AI, pending real D2 catalog and separate signed synthetic D2 workflow |

The first frontend run found optional generated response arrays in the new panel. Typed rendering now handles absent arrays, and both production browser runs passed. The signed fixture verified applicable and unknown scopes, exact citation, escaped source text, an intercepted source-link navigation, restart and revocation. No genuine release was signed. The genuine Infosys disposable copy reconciled two lexical and three semantic hits and retained both chronology abstentions. All 164 table or grid pages stayed withheld, including physical pp. 207 and 209. The same request scope exposes no eligible D2 authority.

Eight protected fingerprints matched, including the actual database, WAL, SHM, untracked handover, prior genuine fixture and original bytes. All 22 saved v7 application tables matched the authorized checkpoint, and all four financial reporting-series analysis fingerprints matched on the populated disposable copy. Integrity returned `ok`, foreign-key violations were zero, and documentary readback left the disposable financial, report and retrieval tables unchanged. No saved migration or new migration ledger entry was needed. The prior v7 backup and restore procedure still applies.

The synthetic D2 fixture has one edition, two provision locators and a restricted test signer pair. It occupies 2,371 bytes including release, detached signatures and source files. Production contains zero admitted genuine passages and adds zero SQLite bytes. A separate one-page synthetic source preparation took 739 ms. D2 builds an in-memory index per search. Measurements are local Windows development observations.

| Operation | n | Median ms | p95 ms | Min–max ms |
| --- | ---: | ---: | ---: | ---: |
| Cold in-memory index, two synthetic passages | 20 | 0.14 | 0.21 | 0.13–0.53 |
| Synthetic D2 search with revalidation | 20 | 10.48 | 11.59 | 9.49–11.92 |
| Synthetic exact citation with revalidation | 20 | 9.42 | 10.98 | 8.49–11.35 |
| Case API idle | 20 | 5.54 | 7.15 | 4.63–104.28 |
| Case API while D2 searches overlap | 20 | 10.16 | 18.48 | 5.54–22.76 |

No SQLite lock error occurred. The numbers measure a small local fixture. No production-scale throughput or peak-memory measurement was made. Private acquisition receipts, candidate evaluation anchors, screenshots and measurements are ignored under `data/checkpoints/phase22c/`. The candidate anchor list contains five primary-source question groups and three abstention controls. Independent annotation and genuine evaluation remain blocked by admission.
