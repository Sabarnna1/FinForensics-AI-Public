# Anonymous competition access

Open the [Railway demonstration](https://adventurous-endurance-production-933ea08b.up.railway.app) and choose **Start investigation**. A temporary workspace opens directly in the dashboard. Import a financial CSV or enter financial figures manually, inspect the deterministic screening, and save and download a financial-only report. Use synthetic or non-confidential information. The runnable release provides workbook imports, annual reports and documentary investigations. Hosted inference is disabled.

## Boundaries

- One replica has two workspace slots, two processing slots, one processing lane per workspace and a single active request-body reader. The gateway admits up to four successful workspace creations per minute globally. Each authenticated workspace has separate rolling budgets for reads and writes. The standard configuration allows 24 of each per minute.
- Nginx enforces aggregate request limits and transport-peer limits. Railway may share transport peers across visitors. A workspace cookie authorizes one workspace. It does not identify a person. The edge strips caller-supplied forwarding headers. The gateway checks the exact Host and write Origin and authenticates the loopback hop.
- An open workspace uses a Secure, HttpOnly, SameSite=Strict cookie. Refreshing or visiting the access route reuses that workspace. The 20-minute inactivity limit and 60-minute absolute lifetime still apply. Download reports before closing or deleting the workspace. Closing a tab leaves the workspace active until it expires. Deletion revokes access and waits for in-flight work before removing the files.
- When both slots are occupied, the access page returns 503 with a retry action and no waiting queue. Excess requests return 429. Visitors can occupy either slot until they leave or time out. The demonstration can be temporarily unavailable under sustained traffic; this is not a production DDoS defense.
- The packaged mount check, filesystem isolation, body deadlines and storage reservations remain in force. The 512 KiB multipart limit covers the entire request. The Linux kernel caps the shared workspace and spool mount at 64,000,000 bytes on the current Railway runtime. The 16 MiB per-workspace threshold and 64 MiB global admission threshold are application checks. XLS/XLSX imports, annual-report uploads and extraction, hosted documentary investigation from uploads, embeddings and provider calls stay disabled.

## Owner-operated Railway redeployment

1. Open the existing `humble-adventure` project, `adventurous-endurance` service, and its Deployments tab. Select the verified deployment from `feature/competition-hosted-mvp`. Confirm both CI workflows passed for its commit.
2. Keep one replica, the existing generated HTTPS domain, port 8080 and health check `/readyz`. Keep the exact existing HTTPS origin in `FINFORENSICS_HOSTED_ORIGIN`.
3. In Variables, verify the values below. Apply changes and verify the resulting deployment uses the green checkpoint. Redeploying a deployment reuses that deployment's configuration. Existing workspaces expire when the service redeploys.
4. Verify that `/readyz` returns 200 and that a fresh browser opens a dashboard by clicking **Start investigation**. Verify that `/api/cases` returns 401 without a session. If required, the operator can switch `FINFORENSICS_HOSTED_ACCESS` to `invitation` and redeploy the same verified checkpoint. See the [invitation operating procedure](phase-3.6B-hosted-acceptance.md) to issue codes privately.

```text
FINFORENSICS_RELEASE_MODE=competition-hosted
FINFORENSICS_HOSTED_ACCESS=anonymous
FINFORENSICS_HOSTED_UPLOADS=1
FINFORENSICS_HOSTED_INFERENCE=0
FINFORENSICS_RUNTIME_DIR=/dev/shm/finforensics
FINFORENSICS_HOSTED_MAX_WORKSPACES=2
FINFORENSICS_HOSTED_CONCURRENCY=2
FINFORENSICS_HOSTED_CREATIONS_PER_MINUTE=4
FINFORENSICS_HOSTED_IDLE=1200
FINFORENSICS_HOSTED_LIFETIME=3600
FINFORENSICS_HOSTED_WORKSPACE_BYTES=16777216
FINFORENSICS_HOSTED_GLOBAL_BYTES=67108864
```

Use the Railway console to pause workspace activity in an emergency. The health endpoint remains available while activity is paused. From the running container, use `runuser -u competition -- python -m scripts.competition_hosted pause /dev/shm/finforensics/sessions` and substitute `resume` when service can continue. Keep the verified runnable ZIP available if Railway reaches capacity or the trial ends.
