# Phase 2.4E — Source metadata and fiscal-period reconciliation

Start with **Original workbooks** for annual sheets that contain financial labels and years. The preview retains the detected statement family, issuer label where available, reporting basis, currency, source unit, and each selected fiscal label with its worksheet cell. Confirm the selected issuer, scopes, units and mappings before saving. The CSV and row-mapped Excel import paths use the same fiscal-label parser. Manual line-item mappings still require the user to choose the source columns.

| Source label | Supported metadata |
| --- | --- |
| `Mar 26`, `March 2026`, `Mar-2026` | Ending year and closing month. Exact dates remain unknown. |
| `FY2025–26` | Ending year. Closing month and exact dates remain unknown. |
| `Year ended 31 March 2026`, `For the financial year ended March 31, 2026` | Exact closing date. The opening date remains unknown. |
| `For the financial year from 1 April 2025 to 31 March 2026` | Exact opening and closing dates. Non-March closings, leap days, and explicitly dated short or extended periods retain the stated interval. Calculation eligibility follows the existing method. |
| `Mar 25 (comparative)` or a `restated` or `revised` marker | The selected label remains visible for review. Competing periods for the same year require a choice. |

Recognized interim labels and invalid dates cannot be imported as annual periods through these parsers. Explicit mapped dates that contradict the source label fail validation. Workbook amount provenance and normalization retain their existing contracts. The issuer, source vintage, and any unsupported basis, currency, or unit still require confirmation. Conventional defaults in older import workflows retain their prior meanings.

## Reviewed PDF suggestions

Register the annual report under the confirmed issuer, review the existing native extraction and activate the reviewed generation. In **Correct reporting metadata**, select **Find metadata in reviewed PDF**. The preview reads stored text from up to 48 eligible candidate pages, prioritizing cover and audit pages. It bounds the candidate text, verifies manifest and source hashes, and excludes non-native pages, grids, contents and known tabular sections. It uses no additional PDF parser, OCR, model call or background job.

Review the declared issuer, document type, reporting basis, currency, fiscal year and exact interval where supported. The preview also reports explicit units, filing references, publication labels and signing labels when available. Multiple attributable headings can indicate that a filing contains both reporting bases. Competing values remain visible with their original snippets and physical pages. Each anchor carries exact native-text offsets and a page digest. The response binds the original, active generation, manifest and registered scope review. Missing values remain unknown. Blank eligible scope fields can be filled for operator review. The current values remain in place when an entered field disagrees with a proposed value. Confirm the editable form to record the existing operator scope review. The server rejects expired source generations and changed scope reviews during a suggestion-based save. The application records operator review and makes no independent identity or approval claim.

Filing inspection works with unknown publication dates. Historical research keeps its separate reviewed publication, first-public availability, and operative chronology gates. A matching metadata label, a signing date or an upload timestamp does not establish historical availability. Review publication evidence in the optional chronology controls when the research question requires a cutoff.

## Integrated investigation

Select the reporting series, year range and filing in **Integrated Investigation**. The preparation action compares the saved financial period with the current filing and checks the linked issuer, active source, reporting basis, currency and exact interval. It explains whether dates or filing scope are missing, the periods conflict or the reporting scope differs. The read-only proposal includes the financial binding, filing version, reviewed dates and source reference. It does not update statement data. Financial-only investigation remains available and uses the usual deterministic evidence.

When exact financial dates are missing, check the workbook labels, annual or interim status, audited source and comparatives, and current revision. Use **Edit financial period after review** to open the existing editor after satisfying applicable review requirements. Enter the verified dates, add their source locator to Filing reference and confirm the revision. This archives the previous saved version through the existing repository operation. The financial and integrated report bindings refresh through the existing freshness checks. Known conflicting fiscal intervals continue to require a reviewed full period replacement. The API and UI distinguish operator confirmation from separate independent approval.

## Genuine and synthetic acceptance

The genuine Infosys case remains pending independent review. The three pinned workbook headers provide March 2026 and the saved statement still has unknown exact dates. The reviewed filing scope identifies April 1, 2025 through March 31, 2026 in consolidated INR. The checked native subset corroborates the issuer, annual-report type and the presence of both audit bases. It does not supply an exact standalone native period label for automatic interval enrichment. Primary report tables can be consulted separately in independent source review, with existing tabular withholding preserved in application evidence. The reviewed corpus is still 20 narrative chunks across 383 physical pages, with 164 table or grid pages withheld. The historic availability check still abstains.

The private prior review package at `data/checkpoints/phase24/acceptance-prep/REVIEW.md` records 93 reconciled workbook traces and eight checked audited comparisons. The workbook and original PDF hashes were rechecked. The independent reviewer must record an accept, reject or insufficient-evidence decision per approved period, covering legal issuer, annual period dates, consolidated INR scope, worksheet and primary-source locators, comparative corroboration and current versus archived source vintage. The decision needs reviewer attribution and timestamp. FY2025 requires its own determination. No genuine financial metadata was enriched. Packet F remains withheld. After clearance, verify the revised exact scope on a disposable v8 copy and obtain separate source-use and exact-payload consent before any genuine dispatch.

The synthetic fixture exercised conflict display, missing financial dates, operator-confirmed exact filing metadata, an archived financial date revision, report invalidation, compatible integrated preparation and financial-only availability. The earlier frozen 20-fact and seven-observation synthetic provider preview reproduced byte for byte with the same evidence and request identities. Its frozen reviewer key is unchanged. Phase 2.4E validation made zero hosted calls. The later separately approved synthetic trial received a genuine Groq response and withheld all leads through the existing validation gate. The source-only investigation remained available. The Infosys period-review requirement is unchanged. [Integrated trial results](phase-2.4-integrated-investigation.md#first-genuine-integrated-provider-trial)

## Implementation and validation

The phase adds `GET /api/cases/{case_id}/documents/{series_id}/versions/{version}/metadata-suggestions` and `POST /api/cases/{case_id}/documents/integrated/reconcile`. Workbook-preview metadata and stale-review guards are additive. The phase uses the existing schema, deterministic financial models, source custody, consent and report versioning. There is no new schema version and the primary database remains v7. Application records, raw source excerpts, packets, screenshots and receipts remain outside Git.

The focused metadata, financial foundation and integrated regression passed 66 tests. The synthetic revision retained all amounts and their workbook provenance, archived the previous period and invalidated the earlier integrated report. The existing dated-period comparison stayed unavailable for disclosed closing days that disagreed.

| Check | Final result |
| --- | --- |
| `python -m pytest -q` | 479 passed locally with zero failures or warnings. |
| Isolated clean-source Python with exact generated contracts | 470 passed and nine expected private-fixture skips. Zero failures or warnings. |
| `python -m pip check` | No broken requirements. |
| `npm run api:generate` and `npm run api:check` | OpenAPI and TypeScript matched. Their bytes matched the isolated copy. |
| `npm test` and `npm run build` | TypeScript and production build passed. |
| `npm run test:e2e` | 25 production Chrome checkpoints passed in headless mode, including 1440 × 900, 1366 × 768 and 390 px views. The browser exercised source conflict review, financial-only fallback, reviewed date revision, integrated preparation, restart and PDF download. |
| Protected data parity | Primary v7 integrity returned `ok` with zero foreign-key violations. All 22 table fingerprints, four deterministic financial-series fingerprints, database sidecars, 27 prior acceptance artifacts and the Infosys original matched. |

Private screenshots are in `data/checkpoints/phase24e/browser-release/`. The `metadata-suggestions`, `fiscal-reconciliation` and `reconciled-investigation` screenshots cover the new screens at each tested width. Use `data/checkpoints/phase24e/CONTINUE.md` for the exact private receipts.

Twenty in-process HTTP readings against the genuine disposable fixture measured the following local paths while other validation was running. PDF suggestions reused the stored native extraction. The allocation check observed approximately 681 KiB peak traced Python memory during one metadata response. It does not measure whole-process memory.

| Path | Median | p95 | Minimum | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Source verification and metadata response | 207 ms | 334 ms | 171 ms | 358 ms |
| Fiscal reconciliation response | 187 ms | 349 ms | 152 ms | 411 ms |
