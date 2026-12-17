# FinForensics AI local competition release

The demonstration runs on Windows with one trusted operator and five clearly labelled synthetic cases. Both services bind to IPv4 loopback. Source-only operation needs neither a Groq key nor model downloads. Use a clean source directory with authorised access and keep the primary workspace separate.

## Setup and launch

Install Python 3.13 and Node.js 20.9 or newer. The tested toolchain is Python 3.13.9 and Node 24.14.1. Run from the source directory.

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd ci
.venv\Scripts\python.exe -m scripts.local_release
```

Open **http://127.0.0.1:3000** after the ready message. The API health check is **http://127.0.0.1:8000/api/health**. Ports 3000 and 8000 must be free. First launch initializes `data/checkpoints/local-competition/` from the frozen synthetic fixtures and explicitly migrates that copy to SQLite v8. The launcher checks the workspace, builds the production frontend and waits for both services. Press Enter or Ctrl+C to stop them. Rerun the same command to reopen saved reports. Use another clean source directory for fresh data. The launcher stops if the seeded case inventory changes. Hosted functionality remains optional through the separately governed local operator workflow.

## Five-minute walkthrough

1. In **My cases** inspect **Synthetic Eval Fenwick Components**. Review FY2025–26, Beneish screening, working capital and leverage.
2. Open **Documents**, inspect **Synthetic FY2026 annual report**, and search `refinancing debt repayment`. Open the exact native passage source.
3. In **Integrated Investigation**, select the reviewed FY2026 filing and prepare evidence. Inspect the cited observations, uncertainty and coverage. Open version 1 in the report history, confirm synthetic export permission and download its PDF.
4. Inspect **Synthetic Eval Briar Tools** and choose its older filing. Review the period mismatch and continue with financial evidence only.
5. Stop and relaunch to reopen the same report with hosting disabled.

Phase 2.5 reconciled **86/86 eligible financial values**. Documentary coverage was **5/7** and integrated coverage **4/6**. Semantic retrieval returned unrelated candidates on **all five negative queries**. The two later hosted responses delivered **zero grounded and useful leads across nine generated leads**. Both drafts were withheld. The walkthrough uses verifiable source evidence and retains the measured limits of experimental interpretation. The evaluation establishes no measured fraud-detection accuracy. [Evaluation design and outcomes](phase-2.5-evaluation.md)

## Verified release candidate

Phase 3.0 checkpoint `9703f3912d24761c0c37a30971f15db3916ca105` passed both private CI jobs. Backend reported 517 passed, nine expected skips and two warnings. The local prerequisite install receipts were reused. A fresh disposable v8 workspace initialized all five synthetic cases and five original PDFs, whose digests were checked against the frozen fixtures. Headless Chrome passed eight focused checks, including native source retrieval, fallback at 390 px, PDF download, reopening the identical report after restart and verifying both loopback listeners stopped. No hosted call was made. The test source directory was nested under the original checkout and Next.js emitted a workspace-root inference warning. Both builds and readbacks passed. [Phase 3.0 private CI (original private CI)](https://github.com/Sabarnna1/FinForensics-AI/actions/runs/49869029372)

## Submission status

The final local implementation checkpoint is `fd040260374bf1536b746333e099d687299ae02a`. Both private CI jobs passed. A versioned private source archive contains its exact Git blobs. The historical Windows-checkout archive is preserved separately. [Final private CI (original private CI)](https://github.com/Sabarnna1/FinForensics-AI/actions/runs/49871568028)

| Item | Status |
| --- | --- |
| Local runnable project or live application | The official page accepts a runnable release or a live URL. |
| Repository | The organizer lists a public GitHub repository with commit history and `AGENTS.md`. This repository stays private. Get organizer confirmation for a private or separately shared alternative before relying on it. |
| Recording | May supplement the walkthrough. Acceptance as a substitute for the runnable link is unverified. |
| Evidence Pack | Required, including stages and models used. Verify the current form's upload formats and the working assumption of one file up to 10 MB. |
| Eligibility and deadline | Solo project, deadline one month from the entrant's workshop date. Confirm actual attendance, the exact cutoff and time zone, and whether the earlier baseline qualifies under the form's new-project rule. December 19 is the project target. |

The official rules page was rechecked. Its linked form was inaccessible for fresh verification. The earlier saved official review recorded tests, a new solo project, the attendance date and links for the repository, Evidence Pack and runnable or live result. It also recorded exclusion of confidential material and credentials. Reconfirm current form fields, permissions, recording treatment and upload constraints. [Organizer rules](https://www.geeksforgeeks.org/build-with-codex-access-code) · [Linked submission form](https://docs.google.com/forms/d/e/1FAIpQLScmhNGybHj5MBDIqfYy_u_bZWBR7xec9_VbiInaSVVjg/viewform)

### Candidate release and approval

The candidate includes source, the launcher, pinned requirements and lockfile, generated API contract, repository instructions, tests, synthetic fixture sources, and sanitized setup and evaluation guides. Demo SQLite, PDF originals and reports are generated locally. Exclude secrets, primary data, restricted research and originals, model caches, raw provider receipts, internal backups, local handover, transcripts, dependencies and build outputs.

Review the exact inventory, checksums, reachable history and final redacted Evidence Pack before distribution. The tracked tree has no repository licence file. Obtain separate code, source and asset redistribution clearance from the owner and independent publication reviewer. Resolve G-COMP-ELIGIBILITY, G-PUBLIC, G-BASE and G-SHIP and test the final links before submission. [Security gates](phase-3.0-security-release-readiness.md)

## Phase 3.1B decision

| Option | Scope and prerequisites |
| --- | --- |
| A. Local application | Recommended. Tested Windows workflow, single trusted operator, disposable v8 and verified synthetic originals. Keep hosted egress off for the demo. |
| B. Protected cloud operator | Separate approved implementation. Authenticated HTTPS for UI and API, one private instance, backend unreachable directly. Test same-origin routes, identity, CSRF, Host and trusted proxy settings. Keep SQLite WAL and originals on private persistent storage, use coordinated off-instance backup and rehearse restore. Disable provider egress by default. Test dependencies, browser, capacity and rollback on the target. |
| C. Public synthetic demo | Separate approved implementation. Serve an immutable, rights-cleared synthetic snapshot through read-only HTTPS with no writes, private storage, provider secrets or egress. Verify actual route restrictions and snapshot regeneration. |

Oracle Cloud is an option for B after validation. Oracle lists AMD x86 Micro and Arm Ampere A1 shapes with home-region and capacity constraints. Validate Python 3.13 and SQLite wheels, pinned Node dependencies, build, browser and extraction footprint on the exact Linux image and CPU. Verify tenancy quota, idle-instance policy, persistent storage, backups and charge controls before authorizing any resource. The current loopback API requires a separately tested hosted boundary. This phase provisioned no target. [Oracle Free Tier resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) · [Oracle Free Tier FAQ](https://www.oracle.com/cloud/free/faq/)
