# Relay reliability increment design

> **Historical artifact.** This records the design or implementation reasoning at the time it was written. For supported behavior, start with the public README and current guides.

> Historical design: workout marker and execution behavior is superseded by
> [`../plans/2026-09-09-workout-refresh-increment.md`](../plans/2026-09-09-workout-refresh-increment.md). Only
> `[skip-igp]` is now a control marker and upstream owns workout writes.

**Historical status:** Implemented. Private deployment acceptance evidence is
not part of the public artifact.

The original review passed 35 offline tests and Bash syntax checks and
reproduced the failures below with synthetic data.

## Objective and approach

Make startup failures, lifecycle evidence, and deployment results trustworthy while preserving the relay as a thin wrapper around upstream `intervalssync`.

Three approaches were considered:

1. Patch each script independently. This is the smallest initial change, but retains duplicate schemas and inconsistent command handling.
2. Fix the reproduced failures, extract small shared modules, and add integration and release checks. **Recommended:** it addresses the failure causes without replacing upstream behavior.
3. Replace the Bash loop with a Python service and execute the lifecycle queue. This expands scope and changes the write path before the planner is trustworthy; defer it.

## Global constraints

- Keep the relay a thin upstream wrapper; retain upstream `intervalssync v0.9.3` in this increment.
- Preserve default FIT behavior when `ACTIVITY_TYPE` is absent or empty.
- Preserve `RELAY_MODE=sync-activities` as the default mode and its 600-second default interval.
- Workout production cadence is 30 minutes (`SYNC_INTERVAL_SECONDS=1800`) with a 7-day window (`WORKOUT_DAYS_AHEAD=7`).
- Zone sync is a separate explicit operation.
- Lifecycle actions remain advisory. This increment does not filter upstream uploads, remove upstream mappings, or delete remote workouts.
- Verify live remote absence before proposing `forget_mapping`; unknown or invalid observations are not absence.
- Never print or commit `relay.env`, credentials, upstream config, raw API payloads, or generated state. Persist only selected sanitized fields.
- Use one Git environment consistently for a checkout and keep deployment
  authentication outside the repository.
- Run offline pytest tests and Bash syntax checks for code changes. Deploy with
  `./deploy.sh` from the deployment checkout after pushing authorized changes.
  Verify container health and a completed sync cycle, not only a successful image build.
- Keep documentation aligned with implemented behavior; distinguish planned features from supported options.

## Evidence and required behavior

| Reproduced or observed problem | Required outcome |
| --- | --- |
| Upstream check exits 7 but the wrapper reports exit 0 and continues | Preserve the upstream failure inside `run_upstream_check`; startup exits 2 and never starts a sync |
| Two missed 30-minute scans are compared with a two-hour threshold | Count successful, applicable calendar scans; default grace is exactly two scans |
| Calendar fetch failure leaves old events eligible for deletion advice | No new lifecycle decisions without a valid current calendar snapshot and a valid current remote snapshot |
| Events outside the moving window become deletion candidates | Out-of-window events receive `hold`; window expiry is not deletion evidence |
| Malformed live-ID JSON becomes an empty set | Invalid input fails validation and cannot authorize reconciliation |
| Equal workout-step hashes mask a date-only edit | Compare a versioned fingerprint including name, activity type, local start date, and workout document |
| Completed unmapped events receive `upload` | Completed, ignored, or unstructured events receive advisory `hold` |
| Raw malformed stdout, stderr, and upstream error text are logged | Emit typed summary fields and fixed diagnostic codes only |
| Schemas are duplicated, tests require a named WSL distro, deployment only runs `ps` | Shared migrations, portable offline integration tests, and bounded release verification |

## Observation and state model

Keep the existing SQLite tables and entry-point scripts. Add a small shared schema module with numbered, transactional, additive migrations. Do not infer upload success when migrating existing mappings.

Add `workout_scans(scan_id TEXT PRIMARY KEY, observed_at TEXT NOT NULL, oldest TEXT NOT NULL, newest TEXT NOT NULL)`. Only a fully validated calendar snapshot creates a scan row. Add these columns to `intervals_workout_events`:

- `last_observed_scan_id TEXT`: latest successful scan that included this event; initially null.
- `missing_scan_count INTEGER NOT NULL DEFAULT 0`: successive applicable successful scans that did not include this event.
- `export_fingerprint TEXT`: the current canonical, versioned fingerprint; initially null.

Add `export_fingerprint TEXT` to `workout_sync_state` for the last confirmed upload. Retain legacy `content_hash` and `workout_doc_hash` as historical fields; do not equate them with the new fingerprint.

Each workout cycle generates one opaque scan ID and one UTC window and passes them to collection, snapshotting, and reconciliation. Both collection calls must use these supplied bounds instead of independently calculating today's date. Remote ID collection validates each upstream list page, including API status and every record, and requires a verified empty final page. It does not use upstream's permissive bulk ID helper. Valid observations use an internal envelope containing `scan_id`, `oldest`, `newest`, `observed_at`, and `items`. Reject mismatched IDs or bounds. Validate the complete collection before any database mutation; reject malformed records instead of quietly dropping them.

Snapshot application is one transaction: insert the scan, upsert present events and reset their count, then increment counts only for absent events whose last-known date falls inside this scan's window. Reapplying a scan ID makes no changes. A failed scan neither increments nor resets counts. An event outside the window has its count reset on a successful scan, so evidence from disjoint periods does not accumulate. Existing events begin at zero after migration.

Calendar snapshots may be committed even if the subsequent remote fetch fails. They remain valid calendar observations, but reconciliation requires both successful snapshots from the same cycle. A failed observation leaves the prior advisory queue unchanged and marks the cycle degraded; consumers must check cycle health before acting on an old queue.

## Advisory decision order

After validating current-cycle evidence, evaluate each known event in this order:

1. `[skip-igp]` or `[ignore-igp]`: `hold`.
2. `[delete-igp]`: with a mapping and verified remote presence, `manual_delete_needed`; with a mapping and verified remote absence, `forget_mapping`; without a mapping, `hold`. Never label an unmapped event `delete_confirmed`.
3. Outside the current window, or status `completed`, `ignored`, or `no_steps`: `hold`.
4. Absent from the current successful calendar scan: `hold` until `missing_scan_count >= WORKOUT_DELETE_GRACE_CYCLES`; after grace, a mapped event receives `manual_delete_needed` if remote-present or `forget_mapping` if remote-absent. An unmapped absent event stays `hold`.
5. Present eligible event without a mapping, or with a verified missing remote ID: `upload`.
6. Present eligible mapped event with a remote ID: `update` if its current fingerprint differs from a confirmed fingerprint, otherwise `none`.

For legacy mappings without a confirmed fingerprint, preserve the timestamp-based change fallback (`last_changed_at > last_synced_at`) only when both timestamps exist. Otherwise use `none`; config backfill is not confirmation. A later confirmed upload establishes the new comparison baseline.

Set `WORKOUT_DELETE_GRACE_CYCLES` minimum to 1; reject zero explicitly. Keep interval zero available to bounded test runs. Normalize all observation timestamps to aware UTC. Existing explicit delete markers retain precedence over completed/out-of-window holds.

## Shared execution and diagnostics

Keep mode-specific command arrays and lifecycle orchestration in Bash. Extract only common command capture, status preservation, typed summary reporting, run recording, timing, and temporary-file cleanup. Avoid a new scheduling framework or upstream fork.

Use one private temporary directory per process and traps for exit and termination. Forward termination to the active child and wait for it before removing captures. Sanitize calendar events before writing temporary envelopes: derive marker, status, and fingerprint in memory; keep only event ID, bounded name, activity type, date, hashes, and those derived fields. Do not write full descriptions or raw workout documents to temporary files.

Allowlist boolean `ok`, integer counters (excluding booleans), and known `source` values. Never echo arbitrary `error`, stderr, malformed stdout, or exception text. Report fixed codes such as `upstream_failed`, `invalid_summary`, `calendar_fetch_failed`, `remote_fetch_failed`, and `state_write_failed`, plus numeric exit codes. Validation failures must not include input values.

Preserve `sync_runs.status` as upstream command status. Publish overall cycle health separately, so a successful upload with a failed lifecycle stage is visibly degraded. `RUN_ONCE` returns the upstream nonzero status if present, otherwise 1 for degraded processing, otherwise 0. Recurring execution retries on its existing cadence.

## Health and deployment

Write an atomic, sanitized health document at `/tmp/relay-health.json`, reset at every process start. It contains process session ID, mode, latest cycle number, cycle start/finish times, interval, current stage, and `starting|running|success|degraded|failure` status. It contains no payloads, names, workout IDs, config, or exception text.

A read-only checker reports healthy only after a successful full cycle from this process session. During the normal wait or next running cycle, keep the last successful completion valid for `SYNC_INTERVAL_SECONDS + 600` seconds; an explicit subsequent failure/degraded completion makes health fail immediately. A hung cycle eventually exceeds this bound. Docker health checks run every 30 seconds with a 5-second timeout and three retries; the checker never calls an upstream API.

Deployment records the existing container's health session ID if available, starts the image through the existing Compose command, and polls the checker for at most 600 seconds, every 5 seconds. Success requires a different session ID and one completed successful full cycle. A stopped/restarting container or timeout fails deployment. Force recreation for a requested deployment so repeated deployment of the same image still yields a verifiable new process. Do not start a separate sync that could race the scheduled process. Print only selected container state and sanitized health fields.

## Delivery boundaries

Deliver the implementation in reviewable commits: startup correctness; shared migrations; validated observations; scan-based decisions; fingerprint/status policy; shared execution; portable integration coverage; release verification and documentation.

Planner enforcement, automatic mapping cleanup, automatic remote deletion, dependency upgrades, a Python scheduler rewrite, and new connectors are outside this increment. These remain future work, with planner enforcement considered only after this increment's failure matrix passes.
