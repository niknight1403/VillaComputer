# Hosting: verified options and the decision

Checked on 2026-12-18 against the providers' own documentation. Every number
below is quoted from the source named next to it; nothing here is an estimate.

## What the stack actually needs

| Requirement | Why |
| --- | --- |
| PHP 8.2+ with `pdo_sqlite` | The whole API is `villacomputer/backend/{site,work}` |
| A writable, persistent directory | `VC_DATA_DIR` holds `app.db` in WAL mode |
| A long-running Python 3.10+ process | `worker/worker.py` polls for jobs and must not be killed mid-job |
| Outbound HTTPS | Worker to API, and the free-route gateway to its providers |
| Node.js (optional) | Only for the `tool_run` kind (vendored tool smithy) |
| HTTPS in front | The Android client refuses anything else |

That rules out shared PHP hosting before any price is compared: those plans give
PHP and MySQL, but no shell and no long-running process, so the worker and the
gateway cannot run there.

## Verified options

**Oracle Cloud Always Free — `VM.Standard.A1.Flex`, Arm.**
OCI's own Always Free page: *"All tenancies get the first 1,500 OCPU hours and
9,000 GB hours per month … For Always Free tenancies, this is equivalent to 2
OCPUs and 12 GB of memory"*, plus *"200 GB of Always Free block volume storage"*
and a 47 GB minimum boot volume per instance. The Arm allowance was halved from
4 OCPU / 24 GB in June 2026, so older guides are wrong.
Source: <https://docs.oracle.com/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm>

The same page documents a real risk: *"Idle Always Free compute instances may be
reclaimed by Oracle"* when, over a 7-day window, the 95th percentile of CPU,
network and (for A1) memory utilisation is each below 20 %.

**Google Cloud Free Tier — `e2-micro`.**
*"30 GB-months standard persistent disk"* and one non-preemptible `e2-micro`
per month (2 shared vCPU, 1 GB RAM) in `us-west1`, `us-central1`, `us-east1`.
Source: <https://docs.cloud.google.com/free/docs/free-cloud-features>

1 GB RAM is enough for PHP-FPM and SQLite but tight with a Python worker and the
gateway on the same box.

**Railway.** Not a permanent free host. The Free plan is *"$5 of resource usage
each month … New accounts start with a 30-day trial"*, and the plan sleeps idle
services. Source: <https://docs.railway.com/pricing/free-plan>

**Koyeb.** The Free Instance is one web service at 512 MB with worker features
restricted. Source: <https://www.koyeb.com/docs/reference/instances>

## Decision

**Oracle Cloud Always Free `VM.Standard.A1.Flex`, 2 OCPU / 12 GB, 47 GB boot
volume**, as a single host running nginx, PHP-FPM and the worker under systemd.
It is the only verified option that is genuinely free forever *and* can run every
component of this stack. Google Cloud `e2-micro` is the fallback if the Arm shape
is unavailable in the home region ("out of host capacity" is a documented state).

Railway and Koyeb are rejected on evidence, not preference: neither stays free
for an always-on worker.

## What is still missing, and why it is not done

Creating the account needs the owner's identity and, in practice, card
verification. That is the one step this project cannot take on its own, and it is
the only reason `production-hosting-verification` is still `BLOCKED` in
`RELEASE_GATE.json`.

Two further honest limits:

- **The container image is built in CI, not here.** This environment has no
  Docker daemon, so `ci/container-workflow.yml` builds the image on a
  GitHub runner instead: it starts the container on a throwaway volume, waits for
  the API to answer, verifies the health contract and the `401` on a protected
  route, restarts the container and confirms the SQLite file survived on the
  mounted volume, then exports the image as an artifact on `main`. That proves
  the image runs; it still proves nothing about a host, which is why the gate
  below stays `BLOCKED`. The workflow is staged at `ci/container-workflow.yml`
  and has to be copied to `.github/workflows/container.yml` to activate, because
  the token used for this work has no `workflow` scope.
- **The idle-reclamation rule above is a real risk** for a low-traffic instance.
  It is documented rather than worked around: generating artificial load to keep
  a free instance alive would be gaming the provider's terms.

## Provisioning steps

1. Create the instance with Ubuntu 24.04 on `VM.Standard.A1.Flex`, 2 OCPU,
   12 GB, 47 GB boot volume, and open ports 80 and 443 only.
2. `apt install nginx php8.3-fpm php8.3-sqlite3 python3 nodejs git`
3. `git clone https://github.com/niknight1403/VillaComputer /opt/villacomputer`
4. Point the nginx `root` at `/opt/villacomputer/villacomputer/backend/site`
   and pass `PHP` requests to the PHP-FPM socket, with `/site` as the shared
   path for both `site` and `work`.
5. `install -d -o www-data -g www-data -m 0700 /var/lib/villacomputer` and set
   `VC_DATA_DIR=/var/lib/villacomputer` in the PHP-FPM pool.
6. Run the worker as a `systemd` unit with `VC_BASE_URL`, `VC_WORKER_ID`,
   `VC_KEY_FILE`, `VC_WORKSPACE`, `VC_KINDS`, and optionally
   `FREE_ROUTE_HUNTER_BASE_URL` / `FREE_ROUTE_HUNTER_API_KEY`. Restart policy
   `on-failure`, never auto-start a stopped worker without an operator decision.
7. Obtain a TLS certificate and confirm the Android client can reach
   `/api/v1/health` before anything else.
8. Verify with `python3 scripts/check_deployed_backend.py <origin>`.
