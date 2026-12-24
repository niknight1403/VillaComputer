# VillaComputer ∞ — production acceptance roadmap

Base: `9a44b8b22e46b749170760e5c7dc6cd8301a2efb` (main, merge #86), audit 2026-12-24. The preceding 100-sprint programme remains separate; do not mark sprints complete from these changes. Production state is not inferred from a green CI result. Historical PROJECT_STATE.md and release gate remain historical evidence.

## Existing functionality and limits

- PHP/PDO SQLite stores actual authenticated worker jobs, lease/checkpoint events, resource audits, optimization review/policy and enrolled devices. The two backend source trees must remain identical. Projects CRUD is owner-scoped, but the build endpoint deliberately returns `BUILD_RUNNER_NOT_CONFIGURED`. No GitHub source-authorization mapping or production repository runner yet exists.
- Python supports file analysis, explicitly enabled external inference, resource audit, free-route manifest audit and fixed tool execution. Existing Experiential free and credit paths stay separate; the new local mesh cannot silently use credits. Provider/runtime availability remains account-specific.
- Compose Android plus Next.js Web. Existing mobile optimization and worker controls have genuine API paths. Most prior web inventory is local/static; empty topology/cost fields are not live cluster evidence.
- Previous release is `v1.0.1-beta.4`, prerelease/debug signing, not production signing. Earlier exact main CI passed PHP, Android and offline emulator (run 51252943934). The earlier live check explicitly did not prove the deployed revision; the web workflow was not triggered for that exact SHA. These are historical outcomes only.

## Ordered work items and acceptance gates

| Priority | Task | Acceptance | Candidate scope |
|---|---|---|---|
| P0 | Fix recovery, replay & pause boundaries | latest checkpoint, bounded expiry on fresh claim, stale result/replay rejected, admin revision-bound intake pause, site/work parity, PHP tests + packaged worker integration | implemented; new PHP/CI gates still required |
| P0 | Private durable MasterAgent | role registry distinguishes executable vs unavailable, bounded DAG, local SQLite leases, restart/stop/retry evidence, real audit actions | source CLI only; server integration and write-capable roles still open |
| P0 | Tool Forge | verify versions/fingerprints without repository scripts, classify absent/untrusted, worker result and API UI | read-only audit; actual installation/update/rollback deliberately not enabled |
| P1 | Strict-free mesh | numeric-loopback local model digest, explicit data and route opt-in, deadline/parallel slots/failover tests, real local inference | local HTTP fixture tests; actual Ollama inference and provider quotas not verified |
| P1 | Isolated fixed-profile runner | rootless namespaces and checked no network or credentials, bounded source/output/time; fail closed | implementation for Python syntax/unittest; host denies isolation preflight, actual build/test runner not accepted |
| P1 | Development Center | authorized API, genuine job state, control and tool report, responsive UI, no stored token in web | incremental tool intake/status; complete editor/terminal/PR/releases and live production acceptance open |
| P2 | Authorized repo checkout, manifests & deps | explicit repo allowlist; isolated pinned tools and artifact provenance; whitelist repository credentials only to GitHub | NOT STARTED; no arbitrary host command or automatic external data transfer |
| P2 | Plugin/MCP lifecycle | attest approved manifests, versions, capability allowlist, isolated health/rollback | NOT STARTED; external configuration needs operator review |
| P2 | Real build/repair pipeline | isolated actual tool install/build/test, trusted source edit plan, fault recovery, independent regression verification | BLOCKED pending authorized isolated execution, no fake success |
| P3 | Two independent complete repo E2E cycles | separately authorized test repo, real bug, patch, build/test, PR, CI on exact revision, artifacts and checksums | NOT STARTED for full pipeline; local read-only fixtures are not E2E |
| P3 | Release | above gates, exact green PHP/worker/web/Android CI, emulator UI, independent leak scan, live revision, authorized signing identity | BLOCKED; no main merge or release solely on local success |

## Controls and operations

The new `/api/v1/jobs/infinity-policy` endpoint (admin GET/POST) exposes durable revision-based new-job intake. POST `{ "paused": true, "expected_revision": <current> }` stops new Infinity submissions and claims (including direct lease events); it does not kill a running host process or alter legacy queues. The response explicitly says `running_jobs_stopped:false`. To resume, fetch the revision and post `paused:false`. New job kinds are `tool_forge_audit`, `mesh_inference`, `sandbox_run`. Single-attempt admission and explicit worker capability registration. Mesh only with verified local configuration and job-data permission; sandbox only with worker opt-in and successful preflight. Unknown or absent provider/runner access stays blocked. Local master plan has its own persistent stop/pause because it is an independent source-mode coordinator, not yet remotely controllable.

Do not equate role definitions with agents, audit jobs with builds, synthetic transport with actual model replies, offline emulator with actual device, or debug signing with production signing. No automatic credit route, cloud GPU activation, private code disclosure or destructive production operation. No test suppression. No new spend.

## Local candidate verification (2026-12-24)

- 156 Python worker tests plus 44 packaging/script tests executed successfully (200 total). This includes local loopback mesh transport faults, actual fixed tool probes, SQLite plan restart and sandbox refusal tests. Two separate CLI invocations against a private fresh fixture resumed the same persisted plan and completed its five actual read-only audit tasks. Eight role definitions map to five implemented audit capabilities; twelve remain unavailable. This is not the required two full repo-development E2E executions.
- PHP source parity, `git diff --check`, JavaScript browser-test syntax, isolated strict TypeScript for the new component, JVM-level Kotlin protocol and bounded-body checks passed. The full PHP/SQLite HTTP suite, exact Next production build and Android Gradle/emulator suite are **UNVERIFIED** locally (required runtimes/dependencies missing); CI must verify them on this exact revision.
- Rootless Bubblewrap preflight returned `SANDBOX_UNAVAILABLE` because network namespace initialization was refused by the host. No insecure fallback or repo code execution occurred. No local Ollama daemon/model was available. No additional cost or external provider usage was initiated.
- Focused diff scan found no matches for common private-key/API-token patterns; this is not a full secret-scanner/SCA pass. The local archive verifier proves bytes against a named revision, not deployment.

## Backend orchestration increment (candidate)
The exact preceding PR revision `3be01243ae0d07c59de1920def099cfbc65de5eb`
completed native sandbox, mobile production build/browser, PHP/worker, debug
Android build and offline emulator CI. Live jobs were skipped. The new
candidate adds an admin-only durable fixed two-step local audit DAG using real
Tool Forge and isolated Python syntax jobs, targeted to one individually
enrolled worker, with dependency admission and revision-based pause. Native
CI must test the actual API-to-worker-to-isolation sequence on this new commit.
This is not a full software development E2E, arbitrary tool installer, remote
code editing or release approval. See master-agent-infinity.md.

## Pinned local repository staging (candidate)
The next primitive is `worker/repository_checkout.py`, an explicitly authorized
local-mirror source stage. It is not a GitHub sync, remote download, code edit,
production job, or release approval. A private operator registry binds an exact
case-sensitive GitHub-style repository identifier to a local bare mirror and
immutable 40-character SHA-1 commit. The CLI rejects mutable refs, unauthorized
repositories, symlinks, submodules, alternate object stores, unsafe paths and
source-size limits. The commit, every traversed Git tree, and every copied blob
are checked against their object hashes. Each successful stage gets a separate
private non-executable workspace and inventory checksum; failure removes the
new workspace. It does not execute source, fetch credentials or use a network.

Example registry (operator-owned regular file mode 0600; both roots mode 0700):

```json
{"version":1,"repositories":{"owner/project":{"mirror":"project.git","commit":"0123456789abcdef0123456789abcdef01234567"}}}
```

```sh
python3 -B -m worker.repository_checkout --registry /authorized/registry.json --mirror-root /authorized/mirrors --workspace-root /authorized/stages owner/project
```

The example SHA is illustrative, not a verified repository. Mirrors must
already exist and be operator-owned; the registry should use a real verified
pin. This source-mode tool is not exposed as a network or worker API. CI runs
real disposable Git fixtures, exact pinned source despite newer HEAD, unsafe
symlink, authorization and size-limit cases. A networked clone/PR workflow and
write-capable sandbox remain separate, not accepted from these tests.

## Fixed audit plan controls (candidate)
The admin-only fixed two-action plan is exposed in the web development center
and the Android Autopilot screen. Both clients use the actual plan list/detail,
creation and revision-bound pause endpoints; permissions, dependency readiness
and result hashes come from the server. They reject contradictory evidence and
invalidate stale state rather than treating an uncertain mutation as successful.
The web UI supports a backend without the new endpoint; old Tool Forge controls
remain independent. This is a local audit only, not a development or release
workflow. Browser fixture and Android protocol/layout checks complement, rather
than substitute for, the earlier native PHP-to-worker audit integration.

## Pinned repository syntax proof (candidate)
The next source-mode workflow combines an operator-authorized bare Git mirror
and immutable commit pin with the existing isolated Python syntax profile. It
compares the expected filtered Git blob content to the copied sandbox bytes and
checks the fixed receipt produced by the isolated compiler. The Git tree hash,
inventory hash, filtered content hash, excluded-file count and isolation proof
are distinct evidence. Hidden, secret-shaped and build-cache files remain
excluded; this does not prove a full repository build or validate excluded files.
The stage is ephemeral. No remote Git fetch, arbitrary command, dependency
installation, code edit, repository-code execution or release is enabled by
this workflow. Requires an individually provisioned non-root Linux operator
runtime, trusted system binaries and explicit `VC_SANDBOX_ENABLE=1`.

## Explicitly approved public GitHub import (candidate)
The owner approved `niknight1403/VillaComputer` as the test repository on
2026-12-24, for isolated test branches and draft PRs only; no Main merge,
deployment or incremental cost. The source-mode import primitive
`worker/public_repository_import.py` accepts that exact repository and immutable
pin `eca928bd95521828ec1f46a1381d8b8c0869ffb4` only, with
`VC_PUBLIC_IMPORT_ENABLE=1`. It uses anonymous HTTPS without inherited credentials,
redirects, hooks or submodules, a private bounded temporary object store and the
existing verified commit/tree/blob staging routine. The receipt contains measured
metadata only; both mirror and stage are removed. A shallow acquisition does not
prove full history. Aggregate disk measurement is sampled, with per-file OS
resource limits; actual native public import must be verified by the mandatory
CI gate. This is not an editable workspace, a completed development cycle,
a private repository import, permission to mutate a remote, or release approval.

## Temporary hash-bound Python syntax repair (candidate)
`worker/repository_patch.py` is an operator-only, opt-in proof for replacing one
existing non-filtered Python file in a temporary pinned local mirror stage.
A private JSON manifest binds repository, commit, relative path, original SHA-256
and bounded replacement bytes. The fixed isolated syntax check must prove an
actual syntax error in the original filtered source, then prove successful
compilation of the changed filtered content. The stage is always removed or the
result is blocked. No model generated the supplied bytes, no repository code
executes, nothing is committed or persisted, and this is not a semantic unit-test
or complete GitHub development cycle. Mandatory native CI exercises real pinned
Git fixtures before/after, bad hash, invalid replacement and already-valid source.

## Real pinned Tool Forge semantic regression (candidate)
The authorized VillaComputer checkout exposed a concrete audit defect: 220 tracked
files, 48 directories and paths with 11 directory levels; the previous bounded
scanner stopped at eight levels and missed Kotlin. The candidate raises the
bounded depth to 12 while retaining time, entry, directory and no-follow limits.
A fixed, opt-in local source-mode proof accepts only the exact authorized prior
commit/tree and exact before/after file hashes for this one-line repair. The
isolated harness extracts the audited scan function and literal constants from
that exact file, without importing the rest of the repository module or probing
host tools. It requires the real truncated/no-Kotlin result before and complete
Kotlin/Android detection afterward, plus deep/wide/symlink negative controls and
a separate isolated syntax check. It deletes the temporary stage and never
writes Git refs, runs a generic external command or claims a full development
cycle. Native CI is required to verify this candidate.
