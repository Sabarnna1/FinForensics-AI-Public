# Phase 3.0 security and recovery

## Release boundary

The candidate is a **local, single-operator application**. Both servers bind to IPv4 loopback. Every API request requires a local peer and a valid Host, including reads, original downloads, financial exports, report history, consent and mutations. The API rejects forwarded metadata, applies an explicit loopback browser origin allowlist and rejects cross-site writes. Shell tools without an Origin can operate as the trusted user. An untrusted process on the same machine is outside this boundary. Case and issuer binding enforce evidence scope. The local operator can access every case in their own workspace.

| Mode | Status | Boundary |
| --- | --- | --- |
| A. Local operator | Implementation candidate | Private Windows account and storage, direct loopback, no proxy, one trusted operator. Run the synthetic demo with hosted inference off. |
| B. Protected hosted operator | Blocked | Both UI and API need an authenticated HTTPS gateway. The backend must be private and directly unreachable. The gateway must enforce authenticated scope, write-origin/CSRF protection, trusted headers, rate limits and restricted logs. Verify end-to-end access, restart and restore before requesting release approval. |
| C. Public synthetic demo | Blocked | Requires independently verified, read-only synthetic hosting with no upload, mutation, provider or private-storage path. The former public Pages deployment workflow fails closed. |

`FINFORENSICS_RELEASE_MODE` defaults to `local`. Backend and frontend fail to start on other values. Static export through the former deployment setting is disabled. The backend refuses workspace paths inside frontend static directories. UI and API responses set frame denial, MIME sniffing protection and a no-referrer policy. The API sets no-store and a deny-by-default policy for API resources. Keep the frontend on loopback. A hosted frontend CSP, HTTPS/HSTS, authentication, lifecycle retention and gateway settings require testing in the actual hosted configuration. [Starlette middleware](https://starlette.dev/middleware/) · [Uvicorn deployment](https://uvicorn.dev/deployment/) · [OWASP FastAPI guidance](https://cheatsheetseries.owasp.org/cheatsheets/FastAPI_Security_Cheat_Sheet.html)

## Threat model and verification

Severity describes exposure before the local corrections or if the blocked mode is enabled without its boundary.

| Threat | Severity and mode | Control and correction | Verification or remaining action |
| --- | --- | --- | --- |
| Unauthorized UI/API, direct API, proxy or public access | High, A/B/C | API loopback now covers financial and integrated routes as well as documentary routes. Forwarded headers and ambiguous Host/Origin headers are denied. Disable public Pages deployment. | Test direct financial reads, writes and exports, document routes, malformed or foreign Host, proxy headers and fail-closed configuration. B/C remain blocked. |
| Cross-case, issuer, basis, edition, revision or forged ID | High, all | Repository and route scope checks bind financial revisions, filings, native pages, citations, reports and consent. Financial staging is short-lived and process-local; documented filing identity is checked independently. | Synthetic mismatches and stale cases in document, retrieval, integrated, migration and report regressions. Production D4 separation and independently authenticated workspace isolation remain open. |
| Browser cross-origin write or CSRF | High, A/B | Explicit loopback origins, Trusted Host, write-origin and Fetch Metadata checks. Browser origin checks supplement the OS/loopback boundary. | Check direct cross-site writes and no side effects. Authenticated B must implement and test session/CSRF controls. |
| Sensitive validation errors, caching and logs | Medium, A/B | Suppress raw request inputs and error contexts in validation responses, preserve safe field locations and avoid logging database exception text. API response caching is disabled. | Test synthetic markers and 503 failures. Keep debug mode off and disable access logging for normal operations. Operator responses intentionally include authorized source data. |
| Malformed uploads, archive expansion, traversal and resource exhaustion | High, A/B | Validated format and workbook archive expansion before parsing, filename normalization, bounded bodies and short-lived staging. Immutable digest-named PDF originals, composite registry keys and a subprocess with timeout and resource limits for untrusted PDF processing. | Existing malformed, oversized, invalid source, cancellation and cleanup fixtures plus synthetic archive and request bounds tests. Pilot only under single-operator load. |
| SQL, stored script or spreadsheet formula injection | High, A/B | Parameterized SQLite values and fixed schema identifiers, React text rendering and string sanitization on CSV/XLSX export. Signed numeric values and stored provenance are preserved. | API and export tests cover hostile-looking literal strings, control characters and invalid numerics. Formal independent security testing remains open. |
| Unauthorized inference, consent reuse, stale or revoked material | High, all | Disabled hosted defaults, single-use consent and exact bytes, fingerprint, scope and material settings. Freshness and output checks before persistence or export; bounded attempts and shared quotas. | Injected transports and frozen flow tests cover invalid approval, replay, timeout, scope, refusal, stale/revoked state and file/PDF withholding. |
| Inconsistent or incomplete recovery, erased-content resurrection | High, A/B | Stop workspace writers and backup the DB through SQLite, then verify and copy registered originals. Hash manifest seals the complete bundle. | Restore independently and verify document, extraction, financial and report parity. Retain backups privately and reconcile any revocations or deletions made after the snapshot before reopening the service. |
| Dependency advisory or accidental publication | High, all | Pinned direct Python dependencies, NPM lock, isolated advisory scans, Git ignore for private source, secrets and data. Frozen evaluation keys are test inputs outside production imports and bundle access. | Review reachable history, exact candidate and any release artifacts. Advisory scans provide a registry snapshot. Code, fixtures, licences and external assets still require independent publication clearance. |

### Operator data and resource envelope

Keep financial uploads, case revisions, original files, extraction generations, quote locators, retrieval indexes, reports and reviews private. Approved synthetic fixtures are the demonstration data. Keep evaluator keys and raw provider envelopes out of production packaging and keep credentials out of browser configuration, commands and backups. No remote upload or public endpoint is approved. The smallest default workflow uses lexical retrieval and source-only analysis. The existing evaluation had unrelated semantic candidates for all five negative queries, even though the positive top-three result was 10/10. A semantic match alone has no evidentiary status.

The API body limit is 26 MB. Workbook and CSV uploads use the 5 MB individual limit, and workbook batches are limited to 25 MB. PDF defaults are 24 MiB and 1,000 physical pages, with two concurrent PDF staging operations. Financial staging defaults to eight uploads, 64 MiB and 15 minutes. File-level/parser bounds and subprocess timeouts remain in their established modules. Use one worker and one operator, monitor available disk for originals, SQLite WAL, snapshots and extracted data, and retain only authorized files. This is a bounded local workflow without a measured multi-user or cloud capacity.

Financial, documentary and integrated hosted generation remain disabled by default. Keep GPT-OSS 20B and Low with strict schema v3 when integrated generation is separately approved. Review consent, source clearance, account/retention terms and the payload digest before transmitting. Financial scores do not establish fraud. Citation membership does not establish support. Hosted analytical prose requires human review. The frozen evaluation reconciled 86/86 applicable calculations, with nine expected unavailable. Documentary coverage was 5/7 and integrated 4/6. The two Phase 2.5 hosted responses gave 0/9 grounded and useful leads and 2/18 semantically supportive reference occurrences. Both drafts were withheld. The retrievable cash-case maintenance disclosure was also absent from the curated observations sent for synthesis. This trial did not demonstrate useful hosted analytical gain.

## Windows startup and shutdown

Install with Python 3.13 and Node 20.9 or newer. The [disposable synthetic guide](phase-2.5-evaluation.md#start-the-disposable-demonstration) creates a separate workspace and explicitly migrates only that copy. Keep the primary v7 folder offline and separate. Use private storage and a private Windows user. Verify the pinned tokenizer before optionally enabling hosted preview. An absent tokenizer retains conservative byte budgeting. Use the [pinned embedding instructions](phase-2.2B-semantic-retrieval.md#installation-and-offline-operation) only if semantic search is needed. Neither asset is fetched during ordinary analysis.

```powershell
$env:PYTHON_DOTENV_DISABLED='1'
$env:FINFORENSICS_RELEASE_MODE='local'
$env:FINFORENSICS_DB='data/checkpoints/phase30-demo/evaluation.sqlite3'
$env:FINFORENSICS_CORS_ORIGINS='http://127.0.0.1:3000'
$env:LLM_ENABLED='false'
$env:DOCUMENTARY_HOSTED_ENABLED='false'
$env:INTEGRATED_HOSTED_ENABLED='false'
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log --no-server-header
```

Check `http://127.0.0.1:8000/api/health` on the same machine. In another terminal set `NEXT_PUBLIC_API_URL=http://127.0.0.1:8000` in the environment before build. After `npm.cmd ci` and `npm.cmd run build`, run `node node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port 3000`. For development use `npm.cmd run dev`. Shut down both with Ctrl+C and confirm the worker processes stopped before copying or migrating workspaces. Keep local log and recovery folders private. Do not enable proxy headers or bind either server to a non-loopback address.

## Backup, restore and migration

Stop both servers, PDF workers and other SQLite writers first. Run from the repository root. Use a new, private directory for each bundle and restore. These examples target a disposable workspace. The DB owner must approve any use on primary data.

```powershell
.venv\Scripts\python.exe -m scripts.workspace_recovery backup --database data\demo-v7.sqlite3 --bundle data\demo-v7-bundle --writers-stopped
.venv\Scripts\python.exe -m scripts.workspace_recovery verify --bundle data\demo-v7-bundle
.venv\Scripts\python.exe -m scripts.workspace_recovery restore --bundle data\demo-v7-bundle --destination data\demo-v7-restored
.venv\Scripts\python.exe -m scripts.migrate_integrated_reports --database data\demo-v7-restored\workspace.sqlite3
```

The snapshot includes committed WAL state through the SQLite backup API and is finalized as a standalone file. It preserves revisions, registry and extraction rows, reviewed evidence, indexes, reports, reviews and revocations present at snapshot time. Registered originals are copied from database-specific storage and verified by hash and byte count. Temporary upload bytes, logs, provider credentials and runtime assets are excluded. Cancel or re-upload staged work after restore. The completion manifest is written last. An incomplete bundle has no valid manifest. Store bundles with controlled access and encryption at rest supplied by the operating environment. Retain the deployed application Git SHA, schema, tokenizer/embedding pins and any separately approved knowledge-release identity alongside the bundle. The integrity manifest detects corruption and incomplete copies. Store it under the same access controls as the backup.

Restore to a new path, compare fingerprints, exercise evidence locators and verify reports before switching any services. Keep the original quarantined and intact. Reconcile any post-backup revocations and erasures before enabling user access. A snapshot copy can retain historical data until authorized retention or deletion procedures address it. The tool does not merge a later revocation log into earlier state. The supported rehearsal covers v7→v8 and no primary migration. A separate migration decision requires verified backup, independently restored data, parity and rollback receipts, agreed downtime and restore targets, low-disk and interruption handling, and database-owner approval.

## Frozen release gates

The [technical handover](../TECHNICAL_HANDOVER.md) records the candidate. The underlying authority is the private frozen acceptance and release specification. The matrix records observed developer scope and pending review. A network or public option stays closed until its own gate is satisfied.

| Gate | Scope | Required evidence and observed state | Reviewer and next action |
| --- | --- | --- | --- |
| G-BASE | Local L1/L2 | Complete regression, contract/build, Windows workflow, import, revision/export and provider-disabled behavior. See verification receipts. | Application/finance reviewers accept the candidate. |
| G-FIN | Financial outputs | Independent values, variants, ratios, chronology and provenance. Existing deterministic methodology and 86/86 synthetic reconciliation retained. | Accounting reviewer verifies independent workbooks. |
| G-RESTORE | Migration | Verified backup, independently restored record set, rollback/idempotence and failures. Disposable tests only. | Database owner reviews downtime, low-disk and active-writer procedures before any primary change. |
| G-DOC, G-PARSER | Document paths | Verified original SHA, scope, extraction, locators and invalid versions. Limited coverage and existing reviewed-source restrictions. | Developer and source/evidence reviewer verify applicable parser and original evidence scope. |
| G-ISOLATION | Retrieval, report, release | Wrong-scope, future, stale and D4 suppression test evidence in the bounded workspace. B/C and production D4 OS/principal separation unverified. | Security reviewer and data steward verify distribution and deployed boundaries. |
| G-LEX, G-DENSE | Retrieval and optional assets | Scoped lexical and pinned optional semantic tests. Preserve actual coverage and false candidates. Rank fusion stays disabled. | Retrieval developer and reviewer confirm eligible corpus and feature scope. |
| G-LEGAL, G-KNOW | Authority features | No admission of unreviewed D2 or statutory interpretation. Authority release stays withheld. | Independent regulatory reviewer and authorized curator before any enablement. |
| G-CLAIMS | Automated claims and export | Support/counterevidence, correct values and exact rendering. Generated drafts remain review-required and restricted prose is withheld. | Independent finance/source review remains open. |
| G-PROVIDER | External processing | Exact consent, real previous usage/failures and injected regression. No new transmission in this phase. | Owner/controller approve exact evidence and current terms before each dispatch. |
| G-REPORT | Retention and reports | Versioning, stale/revoked withholding, report access and independent restore tested locally. | Database/privacy reviewers approve retention, erasure and restore policy. |
| G-EVAL, G-XLRI | Measured evidence and academic study | Reproducible synthetic pilot and observed limits. Genuine independent three-arm cohort and authenticated adjudication remain pending. | Technical reviewer, separate custodian and adjudicators. |
| G-PUBLIC | External repository or artifacts | Reachable-ref candidate scan and publication checklist. Private repository retained. | Owner and publication reviewer clear distribution, licences and actual release artifacts. |
| G-HOST | Optional remote demo | Authenticated access, TLS, private storage, budgets and rollback unverified. B and C blocked. | Security reviewer and owner approve target and tested architecture. |
| G-SHIP, G-COMP-ELIGIBILITY | Any submission | Requires G-BASE/G-PUBLIC, actual eligibility, clean artifact and verified eight-stage Evidence Pack. | Entrant, release reviewer and organizer where ambiguous. |
| G-SCOPE-APPROVAL, G-OUTPUTS | Programme governance | Owner authorized Phase 3.0 implementation. A.5 research consolidation gate is outside this change. | Keep the frozen contract and approval boundaries. |

## Candidate verification and publication checklist

- Verified baseline `d285f932005c5f2aef7c45fa0a13fabad071c613` locally and on private `origin/main`. Both Phase 2.5 CI jobs passed, with 499 backend tests passed, nine skipped and two warnings. This Phase 3.0 diff is unstaged and has no new remote CI run. [Phase 2.5 CI (original private CI)](https://github.com/Sabarnna1/FinForensics-AI/actions/runs/49831040766)
- Passed dependency consistency and advisory checks. `pip-audit -r requirements.txt` checked 45 resolved Python packages with zero known advisories or skips. `npm audit` reported zero across the lockfile audit. Versions are unchanged. The audit scope is the two registries and package sets. Chrome and OS updates are handled separately.
- The complete local Python regression passed all 526 tests. API schema drift, TypeScript, production build and 26 headless Windows Chrome checkpoints passed. Tested 1440, 1366 and 390 px views, security headers on both services, workbook and CSV input, PDFs, exact locators, scoped retrieval, revocation, disabled hosted state, report reopening and offline export. An earlier browser run restarted the API during edits and stopped. The final run used completed source and stopped both servers.
- Final checkpoint review corrected the Host guard to reject ports above 65535. The 22 local access tests passed with explicit assertions for the valid upper bound, malformed ports and unsupported bracketed IPv6 Host values. Both shipped service commands use IPv4 loopback.
- Passed the three focused recovery controls. The v7 fixture demonstrated committed WAL capture, exact table parity through v8, idempotence, verified original, unchanged evidence fingerprint, v8 report reopening and PDF, and persistent revocation after a second restore. Changed or missing originals, incomplete manifests and unsupported schemas failed safely. An injected schema migration failure rolled back and independently restored v7. A separate CLI rehearsal verified a synthetic v8 workspace with five originals.
- Reinstalled pinned Python requirements and the NPM lock into a disposable Windows source directory without private inputs. It built successfully. Prepared the local tokenizer asset and confirmed the pinned SHA-256. The clean source-only demonstration created the five frozen cases in its own migrated v8 workspace, with zero hosted requests. Linux deployment, ARM and an actual gateway remain untested.
- Primary v7, database and sidecar fingerprints, 22 application-table fingerprints, four financial series, 27 protected artifacts and the original Infosys PDF matched. Verified two companies, 92 statements, 46 revisions, SQLite integrity `ok` and zero foreign-key violations. Packet F stays withheld pending independent period and vintage review.
- The reachable Git history and candidate scan checked common credential signatures and restricted paths without echoing contents. No matches were found. Keep the repository private and review newly reachable refs, release archives and attachments before publication. Exclude local handover, provider receipts, local environments, primary data, private originals, screenshots, model caches and transcripts. Keep evaluation labels outside the runtime and bundles. Obtain licence and owner clearance for the exact distributed artifact independently of the secret scan.

## Before Phase 3.1

Review and explicitly authorize the sanitized Phase 3.0 checkpoint. Verify its private-remote CI and approve the exact local synthetic artifact, licences, organizer requirements and evidence trace. If actual hosting is requested, authorize infrastructure separately and prove the authenticated gateway, HTTPS, private storage, backup retention, rate limits and direct-access denial on the intended platform. Leave the primary migration and Packet F under separate owner and independent review decisions. Competition demonstration can be local and source-only. No remote hosting is required for that architecture.
