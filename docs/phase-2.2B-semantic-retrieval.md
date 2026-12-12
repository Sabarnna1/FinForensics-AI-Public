# Phase 2.2B — Local semantic retrieval

Phase 2.2B adds optional semantic ranking to the single-series D3 retrieval scope. Phase 2.2A lexical search remains the default. Both modes work on eligible narrative only. The genuine table reconstruction gate, broader annual-report coverage and representative hosted financial LLM acceptance remain open. The owner-authorized saved database and fresh databases use SQLite v7.

## Model and runtime

The frozen ADR-07 design calls for one pinned compact English model, bounded float32 storage and exact eligible-first ranking. The experiment uses the official BAAI English BGE-small v1.5 ONNX export at revision **5c38ec7c405ec4b44b94cc5a9bb96e735b38267a**. It runs with ONNX Runtime **1.32.0** and Tokenizers **0.23.3**. The model publisher labels the weights MIT. This project distributes no weights. Preserve the applicable MIT copyright and permission notices if redistributing the artifacts separately. [Model card and license](https://huggingface.co/BAAI/bge-small-en-v1.5) · [Pinned official model tree](https://huggingface.co/BAAI/bge-small-en-v1.5/tree/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a)

| Required local artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| `model.onnx` | 133,093,490 | `828e1496d7fabb79cfa4dcd84fa38625c0d3d21da474a00f08db0f559940cf35` |
| `tokenizer.json` | 711,396 | `d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66` |

The pinned tokenizer supplies WordPiece normalization, token IDs and special tokens. Source passages use the exact reviewed chunk text. Search questions have outer whitespace stripped and receive the model's recommended retrieval instruction, “Represent this sentence for searching relevant passages: ”. The worker adds no instruction to source passages. The input limit is 512 tokens including instructions, padding and special tokens. Any over-budget input fails the operation explicitly and prevents partial publication. The pre-existing narrative corpus remains unchanged.

The worker reads the first hidden token as the document or query vector, normalizes with a float64 norm, then persists exactly 384 little-endian IEEE float32 components. The service validates payload length, configuration identity, digest, finite values and unit norm within 0.00002. Ranking uses independent float64 dot products over normalized vectors and ascending source ordinal for exact ties. A score measures similarity. It establishes neither factual confidence nor support for a financial assertion. The project uses no automatic relevance cutoff or answer generator.

## Installation and offline operation

Run these commands explicitly from CMD in the project root. Save model artifacts under the ignored model tree. Use the published hashes above to verify the download. The local worker also checks file sizes and hashes before creating its session.

~~~cmd
.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-semantic.txt
if not exist "models\bge-small-en-v1.5" mkdir "models\bge-small-en-v1.5"
curl.exe --fail --location --output "models\bge-small-en-v1.5\model.onnx" "https://huggingface.co/BAAI/bge-small-en-v1.5/resolve/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a/onnx/model.onnx"
curl.exe --fail --location --output "models\bge-small-en-v1.5\tokenizer.json" "https://huggingface.co/BAAI/bge-small-en-v1.5/resolve/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a/tokenizer.json"
certutil -hashfile "models\bge-small-en-v1.5\model.onnx" SHA256
certutil -hashfile "models\bge-small-en-v1.5\tokenizer.json" SHA256
~~~

An offline installation may use pre-acquired wheels with `pip install --no-index --find-links <local-wheel-directory> -r requirements-semantic.txt`. ONNX and Tokenizers publish Windows x86-64, Linux x86-64 and Linux ARM64 wheels compatible with Python 3.13. ONNX Runtime's Linux wheels require glibc 2.28 or newer. Local inference was exercised on Windows x86-64. Linux and ARM64 execution and the full application stack on free-tier hosting remain unverified. [Pinned ONNX Runtime wheels](https://pypi.org/project/onnxruntime/1.32.0/#files) · [Pinned Tokenizers wheels](https://pypi.org/project/tokenizers/0.23.3/#files)

Normal startup reads no weights and downloads no artifacts. Unset `FINFORENSICS_SEMANTIC` or set it to `0` for the lexical-only fallback. To test a verified local model and disposable v7 database, opt in with `FINFORENSICS_SEMANTIC=1`. The default artifact directory is `models/bge-small-en-v1.5`. Override it with `FINFORENSICS_EMBEDDING_MODEL_DIR` if needed. The subprocess uses local tokenizer and ONNX files, with offline environment flags and no provider credentials.

## Scope, persistence and lifecycle

The semantic service uses the same verified lexical snapshot machinery. It requires the exact workspace, issuer, filing series and version, current reviewed extraction, original digest, structure binding, chunk configuration and consistent native spans. At a cutoff, reviewed availability and operative selection precede all readiness checks. An unready newer filing blocks past-version substitution. Explicit filing inspection supports a source with unknown publication chronology. A recorded withdrawal blocks semantic inspection until reviewed chronology establishes reinstatement. Revocation blocks access regardless of historical date.

SQLite v7 adds `document_embedding_sets`, with one matrix row per reviewed chunk set and cascading deletion. Its source ID binds the full verified filing identity and ordered chunk IDs and content digests. Its configuration ID binds the model, artifacts, tokenizer, preprocessing, runtime, execution mode, limits and vector encoding. The integrity digest covers the ordered vector bytes and both identities. A maximum of 1,200 rows gives at most 1,843,200 bytes of vector data per chunk set. An explicit section filter restricts the matrix rows passed to scoring. Only the selected authorized version contributes any scores.

Preparation obtains the current verified chunks, runs the CPU worker outside the SQLite writer transaction, then verifies custody, scope, structure and chunk identity again before one atomic publish. Repeating identical preparation reuses the validated matrix. A new extraction, structure or chunk binding makes old vectors inaccessible. Rebuilding replaces the stored set. Revocation cascades through the source tables and rejects in-flight results. Metadata correction, stale or corrupt vectors, interruptions and source tampering fail closed. Search and citation recalculate and compare current source and vector bindings before returning. The browser also revalidates displayed results and checks Unicode offsets against the exact native pages before displaying provenance or downloading the original.

The worker runs at most eight items per batch with a 48 KiB IPC frame limit, two ONNX CPU threads and sequential graph execution. One local semantic operation can use inference at a time. Preparation allows up to 180 seconds and query operations up to 15 seconds. The worker is restarted after failures and closed on application shutdown. The existing resource guard limits the process to 1.5 GiB and 600 CPU seconds over its lifetime, with per-operation wall deadlines in the API. Kernel accounting differs between Linux address space and Windows process memory. Requests can retry a failed preparation. Downloaded files and previously copied excerpts remain subject to normal local custody.

## API and ownership

The existing local-only origin, Host, request-body and no-store policies apply. The optional typed routes are under `/api/cases/{case_id}/documents/{series_id}/semantic/` with operations `status`, `prepare`, `search` and `citation`. They reuse the lexical selection, passage and custody contracts. Readiness reports model identity and the disabled, unavailable, migration-required, source-not-ready, unverified-chronology, empty, preparing, ready, stale or failed state as applicable. Source-page and original-file routes remain unchanged.

On a reviewed filing, first select **Lexical** and **Prepare search passages**. Switch **Search method** to **Semantic (local model)** and select **Prepare local embeddings**. Search a question, inspect exact provenance and try the same query in lexical mode if the wording is precise. With a missing model or disabled capability, the panel gives an explicit fallback message. An empty selection returns no candidates. Every hit is clipped to reviewed narrative with explicit withholding and coverage flags. A semantic neighbor from an unrelated topic can still appear on an unsupported question. Review citation text and use a no-evidence judgment when it does not support the question.

## Migration and recovery

To rehearse on another v6 file, use a stopped disposable v6 database and unique destination paths. Pair its matching original-file tree with the copy and verify its file digests before starting. Verify the independent v6 restore and before-and-after logical records.

~~~cmd
.venv\Scripts\python.exe -m backend.database backup "data\checkpoints\source-v6.sqlite3" "data\checkpoints\semantic-acceptance.sqlite3"
.venv\Scripts\python.exe -m scripts.migrate_document_embeddings --database "data\checkpoints\semantic-acceptance.sqlite3"
set "FINFORENSICS_DB=%CD%\data\checkpoints\semantic-acceptance.sqlite3"
set "FINFORENSICS_SEMANTIC=1"
set "PYTHON_DOTENV_DISABLED=1"
set "LLM_ENABLED=false"
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
~~~

In a second CMD window use `npm.cmd run dev`. To roll back, stop the services, restore the independent pre-v7 backup to a new filename with `backend.database backup`, restore its paired originals and point `FINFORENSICS_DB` to the restored v6 file. Confirm integrity and foreign keys and set `FINFORENSICS_SEMANTIC=0`. Retain all originals and backups. Apply this procedure to other saved files only with explicit authorization.

## Frozen genuine development comparison

Before inference, 16 questions were annotated against the 20 previously source-verified Infosys narrative chunks. The set covers eight paraphrases, three exact-term controls, two counterevidence questions, two questions with no supported evidence in the eligible corpus and one withheld numeric control. Both modes receive the same questions and eligible corpus. Lexical mode rejected two queries over its 12-term limit, one counterevidence question and the withheld numeric control. The common accepted positive subset still yielded 12/12 dense hits and 3/12 lexical hits.

| Query slice | Questions with anchors | Lexical hit@3 | Semantic hit@3 | Lexical MRR | Semantic MRR |
| --- | ---: | ---: | ---: | ---: | ---: |
| Paraphrase | 8 | 0 | 8 | 0.000 | 1.000 |
| Exact controls | 3 | 3 | 3 | 1.000 | 0.778 |
| Counterevidence | 2 | 0 | 2 | 0.000 | 0.750 |
| All positive | 13 | 3 | 13 | 0.231 | 0.910 |

For the 13 positive questions, lexical versus semantic binary anchor nDCG@3 was 0.231 versus 0.915, mean annotated-anchor recall@3 was 0.231 versus 0.974, and anchor precision@3 was 0.077 versus 0.410. The annotations identify reference passages and do not exhaustively label the full collection. Added neighbors can be irrelevant, including all three negative or withheld-control searches where no relevant anchor was expected. No similarity threshold was tuned. The mode returns candidates for readback and emits no conclusions. Exact wording ranked higher under lexical search for some controls.

Infosys produced 20 vectors at 384 dimensions with 30,720 bytes of raw vector payload. Preparing again retained the corpus ID, and the reopened database reproduced the citations. Every one of the 20 unique returned passages was reconciled to exact page text and source offsets. The registered original matched the permissioned PDF's SHA-256. The 164 table/grid pages stayed withheld, including pp. 207 and 209. Verified historical retrieval remained unavailable for this exact original. The 20-chunk collection covers six sections of a 383-page report. It cannot establish the presence or absence of disclosures across the full report.

The populated disposable v7 rehearsal preserved 21 existing application tables, including a mock report and its citation payload, along with the separately committed WAL probe, matching original PDF digests and all four saved financial analysis fingerprints. The independent v6 restore matched, including the WAL marker. SQLite integrity and foreign-key checks passed for both. Rollback and an idempotent repeat were exercised on disposable databases. The real v6 database, its sidecars, the owner handover and prior genuine artifacts were fingerprinted and excluded from writes during development validation.

## Local performance and deployment

The Windows 12th-generation Intel Core i5-12450H workstation used Python 3.13.9, NumPy 2.5.5 and ONNX Runtime's CPU provider. Model and tokenizer total 133,804,886 bytes of downloaded artifacts. The two primary Windows wheels are approximately 16.7 MB and 2.9 MB. The complete optional install, including resolved dependencies that were absent from the base environment, added 90,747,299 installed bytes. Runtime loads directly from the pinned files. The transitive Hub package does not perform acquisition during normal execution.

| Workload | n | Median ms | p95 ms | Min–max ms |
| --- | ---: | ---: | ---: | ---: |
| Warm runtime availability check | 20 | 1.15 | 1.40 | 1.08–1.91 |
| Warm query embedding including IPC | 20 | 10.17 | 10.84 | 9.85–10.89 |
| Warm batch of eight synthetic passages | 20 | 263.45 | 267.25 | 257.99–267.68 |
| Exact score and rank of 1,200 vectors | 20 | 0.87 | 1.00 | 0.84–1.39 |
| Genuine semantic search API and custody rechecks | 20 | 65.48 | 67.37 | 64.03–68.71 |
| Genuine lexical search API, same query | 20 | 49.40 | 60.63 | 46.82–109.62 |
| Genuine semantic citation API and custody rechecks | 20 | 61.88 | 69.29 | 54.20–70.98 |
| Financial case API, idle | 20 | 5.60 | 6.09 | 5.16–6.29 |
| Financial case API, during synthetic inference | 20 | 6.86 | 8.30 | 6.17–8.49 |

Twenty genuine embeddings took 2.05 s end to end on one local preparation and added 32,768 bytes to SQLite. The independent 1,200-passage synthetic run processed 922,890 bytes in 41.45 s, about 29 passages/s, with 1,843,200 bytes of vector output. The financial overlap read sample had no lock or HTTP errors. A repeated query and one document compared across solo and batched execution had zero observed vector difference. A standalone final process sample measured 666 ms startup, 239 MiB peak worker working set after load and 436 MiB after an eight-input long-token stress batch. Windows venv launches an interpreter child, so the worker handshake supplies the actual inference PID. These memory measurements apply to the small worker sample, not the entire synthetic scale run or a deployed service.

These measurements justify optional local Windows CPU operation. A modest Linux host has a tighter combined frontend, API and model memory budget. The documented wheels support a deployment feasibility check. Linux x86-64 and ARM64 performance, OS resource behavior and the complete free-tier service budget require separate measurement. Keep the lexical-only configuration as the release fallback where those checks are unavailable.

## Final local validation

| Check | Final result |
| --- | --- |
| Focused semantic, lexical and chunk Python tests | 32 passed, 0 failures, 0 skips, 0 warnings |
| Full local Python suite | 384 passed, 0 failures, 0 skips, 0 warnings |
| Isolated clean-source Python suite | 375 passed, 0 failures, 9 expected private-fixture skips, 0 warnings |
| Dependency compatibility, API generation and drift, TypeScript and production build | Passed |
| Production Chrome 158, desktop and 390 px | Passed with local ONNX inference and mock financial AI |
| Saved database and source protection | 9 protected fingerprints matched. All 21 existing saved tables and four financial series matched. SQLite integrity returned `ok` and there were zero foreign-key violations. |

The test set covers vector corruption, invalid dimensions and norms, missing packages, worker deadline, duplicate preparation, interrupted publication, source replacement, metadata correction, withdrawn and reinstated versions, unknown availability, tampering and revoked citations. Injected cross-workspace, foreign issuer, future and D4 artifacts left eligible scores and order unchanged. The operative version with missing vectors withheld historical search rather than falling back. The contract check preserved all 50 existing API paths and 115 component schemas. The isolated clean-source copy contained the final OpenAPI and TypeScript bytes and no model weights or private inputs.

Production Chrome exercised missing-model fallback, preparation with the actual model, exact source page and original download, restart and revocation. An initial restart sequence reset the search method when the extraction state mounted. The method preference now lives in the stable filing panel while the result panel still remounts to clear stale evidence. The final run passed both workflows with no unexpected network or console errors. Windows process measurement also identified a venv launcher that could obscure the inference worker. The final worker handshake supplies the real PID and the deadline stop path targets the owned process tree. Screenshots, frozen labels and detailed receipts are ignored under `data/checkpoints/phase22b/`.

To repeat the semantic browser check with the pinned model available, set `FINFORENSICS_E2E_SEMANTIC=1` and run `npm.cmd run test:e2e`. The default browser command covers disabled semantic mode without model files. The browser workflow uses its own loopback ports, isolated database and mock provider.

## Phase 2.2C entry boundary

The single-series local experiment supports the optional dense path after owner review. Broader retrieval effectiveness, independent held-out academic evaluation and hosted readiness remain open. Phase 2.2C requires separate approval, verified D2 authority and edition/release identities, G-KNOW and G-LEGAL review, and G-ISOLATION throughout. Keep D4 outcomes out of retrieval and prompts. Any later optional rank fusion requires evidence against the accepted lexical baseline and the frozen G-DENSE gates. This phase adds no fusion, legal interpretation, hosted inference or financial scoring changes.


## Authorized saved v7 checkpoint

The WAL-aware preflight backup independently restored to v6 with all 21 existing tables and four deterministic financial series intact. The migration-created backup matched the same baseline. The saved v7 database passed integrity, foreign-key and repeat-migration checks. It retains two companies, 92 statements, 46 revisions and one workspace. The saved workspace had no registered originals, report history, extraction, structure or chunk records. The populated rehearsal covers those records. The offline startup and read-only smoke checks verified the semantic and lexical contracts and disabled-mode fallback. The on-disk database and WAL did not change during smoke checks, and the embedding table remains empty. Local recovery files and verification receipts are under `data/checkpoints/phase22b-v7-authorized-20261212/`.
