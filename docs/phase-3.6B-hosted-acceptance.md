# Phase 3.6B restricted Railway release

The hosted competition branch supports a private, invitation-only workspace with CSV imports, deterministic screening, and financial-only investigation reports. The local runnable release remains the complete competition artifact. Hosted financial methods and source validation are unchanged.

## Operating boundary

- One deployment, one private loopback Python gateway, and one Nginx edge behind Railway HTTPS. The edge recalculates internal headers from its socket and strips browser-supplied forwarding headers. A stable per-browser identity across Railway ingress was not established, so this deployment uses single-use invitations and global limits.
- Railway's private runtime directory `/dev/shm/finforensics` holds the workspace database, document directory, request spool and edge temporary files. The underlying 64,000,000-byte Linux tmpfs has `nodev,nosuid,noexec`. Upload startup still requires the real mount to pass the existing hard storage gate. The 16 MiB per-workspace reservation ceiling and 64 MiB configured global admission ceiling are application limits. The mount itself provides the lower hard capacity, including edge temporary files.
- Bound the deployment to two workspaces, two concurrent request slots, and 512 KiB per CSV multipart request. Sessions expire after 20 idle minutes or one hour total. Delete workspace revokes the session and removes its workspace after active work has finished. Download reports before expiry or redeployment. Closing the browser leaves the workspace active until deletion or expiry.
- Public Excel, PDF uploads, extraction, and hosted AI remain disabled. Hosted lexical retrieval cannot be exercised on user-uploaded documents until PDF ingestion is enabled. Semantic assets are not deployed. The restart-safe provider ledger needs independently retained state and an operator-approved key. The local release supports the existing workbook, PDF, and optional semantic workflows.

## Redeploy the restricted service

In Railway, open the existing service and its Deployments tab. Select the verified deployment from `feature/competition-hosted-mvp` and use Redeploy. Confirm the source SHA and green regular and container CI first. Retain a single replica, Railway HTTPS, the existing generated domain, port 8080, and readiness path `/readyz`. Wait for readiness before issuing invitations. Redeployment discards temporary user workspaces.

Keep the following nonsecret service variables:

```text
FINFORENSICS_RELEASE_MODE=competition-hosted
FINFORENSICS_HOSTED_ACCESS=invitation
FINFORENSICS_HOSTED_UPLOADS=1
FINFORENSICS_HOSTED_INFERENCE=0
FINFORENSICS_RUNTIME_DIR=/dev/shm/finforensics
FINFORENSICS_HOSTED_MAX_WORKSPACES=2
FINFORENSICS_HOSTED_WORKSPACE_BYTES=16777216
FINFORENSICS_HOSTED_GLOBAL_BYTES=67108864
```

Keep `FINFORENSICS_HOSTED_ORIGIN` set to the exact generated HTTPS origin. Verify `/readyz` returns 200 and unauthenticated `/api/cases` returns 401. If the hard mount check fails or Railway changes the runtime boundary, restore uploads to `0` and use the local ZIP for file-driven judging. Keep inference disabled.

From the Railway console, issue an individual short-lived invitation as the application user. A root-owned invitation file with mode 0600 reproduced the earlier denial. The invitation command now rejects a mismatched issuer UID.

```sh
runuser -u competition -- python -m scripts.competition_hosted invite /dev/shm/finforensics/sessions --ttl 300
```

Send each code privately to its intended tester. Enter it in the access form, start the investigation, choose **Add financials**, upload the template CSV, and view deterministic screening. Use **Integrated Investigation** to choose the reporting scope, prepare evidence, save and download a financial-only PDF, then delete the workspace.

Railway trial capacity and dates are account-specific. Check the dashboard credit and usage view before using the service and before judging. Keep the verified local ZIP available if credits or the trial expire. The service has no billing upgrade or paid resource requirement in this configuration.
