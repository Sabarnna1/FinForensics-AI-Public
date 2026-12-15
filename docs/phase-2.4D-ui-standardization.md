# Phase 2.4D UI standardization

Starting checkpoint `05c7af8be2d295dc1206a5ba639b40cdae9d0a67`. This phase uses the existing navy, teal and neutral palette and the existing React and CSS stack.

## Audit and implementation

The workbook batch form already used a visible button and drop target. General Excel, CSV, digit samples and issuer PDFs used browser-native controls with little separation between the chooser and its surrounding label. Secondary actions looked different inside document panels and elsewhere. Integrated review and export controls had little visual hierarchy. Publication fields occupied the default filing registration view even when no chronology had been established. Nested document cards also consumed mobile reading space.

The shared `FilePicker` owns the keyboard-accessible native chooser, drop target, filename and size display, validation notice and remove/replace controls. The parent form still owns selected files and the existing preview, staging, confirmation or save operations. The picker clears the native input after reading it so a file can be selected again. For batch uploads it retains the original duplicate-file identity rule and the 12-file, 5 MB individual and 25 MB combined bounds. General financial and digit uploads use the existing 5 MB file bound. Document registration uses the current byte limit supplied by the server.

| Workflow | Selection | Next step |
| --- | --- | --- |
| Original financial workbooks | Multiple XLSX or XLS files | Preview and stage the selected batch, then review mapping and confirm save |
| General Excel | One XLSX or XLS file | Preview and review the mapping before importing |
| Financial CSV | One CSV file | Import after the user submits |
| Filing registration | One PDF | Select, stage and review the original, then register |
| Replacement filing | One PDF | Select and stage before confirming a new version |
| Digit samples | One CSV, XLSX or XLS file | Preview Excel where applicable. Run analysis after submission. Pasted amounts remain available without a file |

File selection, indeterminate processing, mapping or staging, confirmation and rejection remain distinct states. Expired PDF stages show how to stage the same selected file again. A fresh registration still needs a review. File drag-and-drop follows the same selection rules and action sequence as the chooser. Server validation remains authoritative.

## Shared presentation and access

- Primary, secondary, outline and destructive actions share clear borders and sizing. Disabled buttons use a neutral treatment. Picker actions have visible keyboard focus and full-width mobile controls. Labels, validation messages and the selected-file count carry text rather than relying on color.
- The dashboard keeps its existing navigation and adds a labelled, keyboard-focusable screening table and textual M-Score review flags. Financial entry, history, diagnostics, revisions and exports inherit the common form, focus and table styling. Wide evidence and financial tables keep contained horizontal scrolling.
- Documentary extraction, structure, search, authority and investigation use common action hierarchy and visually distinct source excerpts. The filing, source locations, evidence qualification and unavailable states remain visible. Narrow views use fewer nested card edges and more space for source text.
- The AI Financial Analyst identifies mock and hosted modes while retaining deterministic numeric rendering and interpretation. The integrated view separates investigation scope, evidence findings, review-required leads, operator review, report history and PDF export. The exact hosted preview, consent and review boundaries remain visible and unchanged.
- **Historical chronology (optional)** is collapsed for ordinary filing registration. Scope details remain optional for ordinary inspection, with explicit guidance on the exact scope needed for integrated evidence. An attributable publication channel requires a source receipt. Reviewed chronology requires an attributable source reference and availability and operative dates. Publication date remains optional. Selecting a historical cutoff uses the existing reviewed chronology contract. No new dates or verification attestations are inferred.

## Validation

Run `npm.cmd run api:check`, `npm.cmd test`, `npm.cmd run build`, and `npm.cmd run test:e2e` from the repository root. The headless workflow checks the visible native chooser, focus, invalid type and multi-file drops, filename wrapping, processing locks, reselection, workbook and CSV imports, digit sampling, PDF expiry and replacement, reviewed chronology, and existing financial, retrieval and report workflows. A separate ignored headless fixture checks injected synthesis and the exact outbound hash, consent, operator review, restart, PDF download, and revocation. All database writes in the browser checks target disposable copies. The Python suite is reused from the checkpoint because this phase has frontend and browser validation changes.

All four commands passed. The baseline headless workflow passed 22 checkpoints and the final run passed 24. Both used Chrome 158.0.8127.108. Layout checks covered 1440 × 900, 1366 × 768 and 390 px; the injected run also passed its exact-byte consent and revocation assertions. Visual review found that nested documentary cards squeezed the review rationale on mobile. Reducing their inline padding and borders restored room for the full selection label. Measured palette contrast for active chooser text was 5.55:1, disabled action text 5.08:1 and the focus outline against white 5.05:1.

The protected SQLite v7 database, WAL and SHM matched their previous hashes. Read-only integrity and foreign-key checks passed. All 22 application-table fingerprints, four deterministic financial-series fingerprints and 27 protected prior financial acceptance artifacts matched. The original Infosys PDF and the prepared synthetic outbound SHA-256 also matched. No genuine hosted requests were sent. Packet F remains withheld.

## Private screenshots and limits

Before and after screenshots are under the ignored local `data/checkpoints/phase24d/before/` and `data/checkpoints/phase24d/after/` directories. The matched prefixes are `financial-dashboard`, `financial-upload` and `pdf-upload`, each with `-1366.png`, `-1440.png` and `-390.png` suffixes. After captures also include `csv-upload-390.png`, `pdf-long-filename-390.png`, `documentary-review-390.png` and `integrated-390.png`. Screenshots use disposable cases and stay outside source control.

The final injected screenshots are in `data/checkpoints/phase24d/injected-browser-0Q8Bel/`. The `integrated-preview-390.png`, `integrated-injected-390.png` and `integrated-withheld-390.png` captures show consent, review and revocation states respectively. Terminal receipts are `data/checkpoints/phase24d/e2e.log`, `data/checkpoints/phase24d/injected.log` and `data/checkpoints/phase24d/integrity-receipt.json`.

The scoped Chrome and keyboard checks provide usability evidence. Other browsers and assistive technologies still need individual review. Upload progress is indeterminate where byte-level progress is unavailable. Phase 2.4E can use the clearer filing scope and chronology surfaces for bounded metadata extraction and reconciliation, with independent review before exact source bindings change.
