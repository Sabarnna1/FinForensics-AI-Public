# Phase 3.5A competition workspaces

## Decision

Keep the existing local operator mode as the default. The hosted preview serves a static Next.js production export and the API from one Starlette gateway behind a TLS reverse proxy. The dashboard uses same-origin API URLs. Each authorized workspace has its own FastAPI application, file storage, SQLite v8 repository, analysis cache, staging and report services. The gateway owns each application's lifespan. No per-request environment or database-path changes are needed.

The gateway owns the API socket. It requires a direct loopback peer and one exact public Host and rejects Forwarded and X-Forwarded-* headers. The proxy must preserve the configured Host, strip client forwarding headers, terminate HTTPS and connect privately to 127.0.0.1:8000. Disable proxy and gateway access logs for state-changing requests and query strings. Block external access to the gateway port at the network boundary. Do not expose a separate FastAPI server. Each inner application also requires an in-process capability supplied by the gateway. The application API contract is unchanged.

## Access and storage

Set the server-side FINFORENSICS_RELEASE_MODE to competition-hosted explicitly. FINFORENSICS_HOSTED_ORIGIN is one canonical HTTPS origin including its port if nondefault. FINFORENSICS_HOSTED_ROOT points to an absolute dedicated directory outside Git worktrees and the local operator's data. Initialize it offline and restrict its ACL to the service account. On Linux the root and its storage subdirectories must be accessible only by the service account. FINFORENSICS_HOSTED_FRONTEND points to the absolute Next.js hosted export directory, separate from storage. The gateway verifies the hosted build marker before starting. The hosted entrypoint does not load the local dotenv file, D2 sources, embedding models or provider credentials.

Send each judge the HTTPS URL. Starting an investigation creates a random session and server-selected workspace without an account or invitation. The cookie is Secure, HttpOnly, SameSite=Strict and bound to the exact host. Writes require the exact HTTPS Origin. Delete workspace revokes access immediately and removes the data after active operations finish. Closing the browser leaves the workspace until its normal expiry. The operator can revoke one workspace by removing its private access marker. No judge needs a provider key.

FINFORENSICS_HOSTED_ACCESS=invitation enables the optional invitation-only mode. Issue one expiring, single-use code per judge offline and transmit it privately. The store retains only its digest and expiry.

The default lifetime is one hour and the inactivity timeout is 20 minutes. FINFORENSICS_HOSTED_MAX_WORKSPACES, FINFORENSICS_HOSTED_LIFETIME and FINFORENSICS_HOSTED_IDLE set these limits. FINFORENSICS_HOSTED_CONCURRENCY defaults to two API operations globally with one per workspace. FINFORENSICS_HOSTED_CREATIONS_PER_MINUTE defaults to four creations in a sliding minute. This is service-wide and avoids trusting client-supplied IP headers. Add per-client throttling at the HTTPS edge before opening anonymous access on the internet. External source-only JSON writes are allowlisted and capped at 128,000 bytes. FINFORENSICS_HOSTED_WORKSPACE_BYTES defaults to 64 MiB and blocks further report and evidence writes when measured storage reaches that threshold. Require a hard filesystem quota and reservation policy before authorizing file uploads. A background task closes expired idle app lifespans before deleting workspace data. A running operation retains its workspace until its response finishes. A second process using the same root cannot acquire its lock. Sessions and workspaces are temporary and reports must be downloaded before expiry or shutdown. After an unclean stop, take the service offline and recover or replace the dedicated root before restarting. Unused invitation files in an existing root remain valid until their recorded expiry.

## Launch in an isolated environment

Use Python 3.13, Node.js 24 and the pinned Python requirements and npm lockfile. On Windows without the py launcher, use the installed Python 3.13 executable with -m venv. PowerShell example in a clean candidate checkout after dependency installation:

    $env:FINFORENSICS_RELEASE_MODE = "competition-hosted"
    npm.cmd run build
    $env:FINFORENSICS_HOSTED_FRONTEND = (Resolve-Path out).Path
    $env:FINFORENSICS_HOSTED_ORIGIN = "https://judge.example"
    $env:FINFORENSICS_HOSTED_ROOT = "D:\private\competition-workspaces"
    .\.venv\Scripts\python.exe -m scripts.competition_hosted initialize $env:FINFORENSICS_HOSTED_ROOT
    .\.venv\Scripts\python.exe -m scripts.competition_hosted serve

Replace the sample origin and private root with operator-approved values. Do not set NEXT_PUBLIC_API_URL or NEXT_PUBLIC_BASE_PATH for this build. The gateway's launcher uses one loopback Uvicorn worker with forwarded-header handling and access logging disabled. The TLS edge should apply header and request deadlines, bound connection counts and request bodies, and rate-limit the access form. The public access page can serve as a readiness check through the configured Host. The local release continues to use its independent loopback launcher. The offline pause and resume commands accept the workspace root. Pause rejects new access and API calls while allowing deletion. Calls already in progress can finish.

## Phase 3.5B gates

External file uploads, extraction jobs and hosted inference remain disabled. A local synthetic harness exercises uploads and document jobs without enabling them in the launcher. Before activation, enforce hard per-workspace and global disk and worker limits, validate workbook and PDF parsing with target-platform resource controls, test edge request deadlines and access throttling, and enforce provider egress, consent and per-workspace request and token budgets. Review temporary-storage disclosure, retention and operational incident handling before allowing genuine documents.

Use a single Linux host or container with its own unprivileged service account and a loopback HTTPS edge if the target supports it. Serve the static export from the gateway so only the Python service must run continuously. Verify the pinned SQLite package, PDF subprocess resource limits, filesystem ACLs and shutdown on the actual target. Semantic embedding is disabled in the preview and requires separate asset, memory and licensing verification before activation. Container compatibility and free-tier capacity are deployment gates. No public deployment or hosted model calls were performed for this checkpoint.

## Verification

The Windows HTTPS Chrome smoke test exercised anonymous access, Secure HttpOnly SameSite cookies, same-origin requests, dashboard screening, provider-disabled status and deletion. The focused API tests also exercised invitation fallback, session expiry and revocation, source-specific resource authorization, concurrent workspaces, isolated workbook and PDF workflow paths, source-only report reopening and export. The Windows account could not create symbolic links for the filesystem test. The feature branch runs the existing GitHub Actions workflow, including the full backend suite and frontend contract, TypeScript and production build checks.
