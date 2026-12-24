# Villa Tool Forge: read-only local toolchain audit

The worker function `tool_forge.audit_toolchain(project=".", base=None)`
implements the first tool lifecycle stage: discover the toolchain required by
an authorized local checkout, identify its installed tools and probe a small
read-only allowlist of version commands. This complements the existing
vendored `tool_runtime` (inventory, JSON check and Git check). It neither
replaces nor automatically executes those tools.

## Worker contract

The job input is the local relative project path (`project`, default `.`).
Only paths within the worker's authorized workspace are accepted; absolute
paths, `..` and escaping symbolic links are rejected. Directory traversal
is anchored to directory descriptors on POSIX, avoids symlinks, never reads
project file contents, and is limited to 4,000 entries, 160 directories and
eight levels. `scan_truncated=true` means the stack inventory may be incomplete;
this is not a full monorepo build plan. No absolute host paths, filenames,
raw command output, environment secrets or project metadata leave the worker.

A successful **audit** returns `status=OK`, `project_stacks`,
`scan_truncated`, `install_performed=false` and a list of fixed tool rows:

| Row field | Meaning |
| --- | --- |
| `id` | Fixed catalog ID |
| `required` | Recommended candidate given the detected manifest/stack, not a proved build dependency |
| `status` | Local check status; READY only means a recognized version command succeeded |
| `version` | Parsed numeric version token, or `null` |
| `provenance_sha256` | SHA-256 of the selected executable file (not all transitive libraries, vendor attestations, or an installation lockfile) |
| `health_check` | NOT_RUN, VERSION_OK, VERSION_UNPARSED, FAILED, TIMEOUT, BUDGET_EXHAUSTED |
| `capabilities` | Declared category from the local allowlist; not live inference or plugin capability evidence |
| `install_status` | NOT_REQUIRED, BLOCKED_APPROVAL, BLOCKED_TRUST, BLOCKED_VERSION, UNVERIFIED |

A missing executable is MISSING, an untrusted executable is QUARANTINED, and
an unchecked or unrecognized version is UNVERIFIED. FAILED and TIMEOUT are
retained. A returned audit status of OK does not make these tools ready.

## Trust and lifecycle limits

- DISCOVER and local version HEALTH-CHECK are implemented. The bounded
  SHA-256 fingerprint is local provenance evidence only; it is **not** a
  signed supplier statement or a pin approved for future installs.
- Executable selection uses only the worker's local PATH and a fixed tool
  table. Relative, mutable/unprotected or non-root-owned paths (unless mounted
  read-only) are quarantined. No tool command, repository path, executable
  path, installer URL, or user-supplied arguments are passed to a subprocess
  from the job input.
- Probes use a private temporary CWD and HOME, a protected search path, a
  minimal environment, a 3-second timeout per process, a 16 KiB output cap,
  a 128 MiB executable digest cap and a shared 20-second audit budget. No
  installation, command shell, downloader or network endpoint is invoked by
  the audit itself. This is not a kernel sandbox or OS-enforced network deny:
  the trusted installed binaries/libraries and host policy remain part of
  the worker trust boundary. Version probes do not prove build execution,
  container capacity, device connectivity, or a functioning service.
- Tools with potentially initializing or downloading version commands are
  intentionally never run by this revision. A discovered Gradle, SDK
  manager, emulator, pnpm shim, Rust toolchain, package installer, security
  scanner or coding agent can remain UNVERIFIED despite being installed.
- INSTALL, TEST of a complete toolchain, approved persistent registry,
  provisioning, MONITOR over time, UPDATE and ROLLBACK remain **not
  implemented**. They require a trusted exact version/source/hash policy,
  isolated execution, explicit install permission and independent functional
  checks. There are no automatic network installs, no paid calls, no runtime
  credentials and no false green installation statuses.

## Verification

```sh
python3 -B -m unittest worker.test_tool_forge -v
```

The suite covers bounded scanning, path confinement, quarantine, no raw output
or secret forwarding, actual local Git version and executable fingerprint
(where a protected Git installation exists), timeout, oversize output,
nonzero exit, malformed version and budget exhaustion. Tests of synthetic
failures are not claims of live plugin or provider integration.
