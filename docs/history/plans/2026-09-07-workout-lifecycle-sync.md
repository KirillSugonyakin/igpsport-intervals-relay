# Workout lifecycle sync implementation plan

> **Historical artifact.** This records the design or implementation reasoning at the time it was written. For supported behavior, start with the public README and current guides.

> Historical plan: supported workout identity, refresh, deletion-window, and
> marker behavior is documented in `2026-09-09-workout-refresh-increment.md`.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Track Intervals.icu planned workout lifecycle state so moved, edited, completed, ignored, deleted, and manually deleted iGPSPORT workouts are handled predictably.

**Architecture:** Keep the relay as a thin wrapper around upstream `intervalssync`, but add a small local planner/state layer before and after `upload-workouts`. The planner snapshots Intervals calendar events into SQLite, derives desired actions from event date/status/hash/markers, and only prunes mappings after remote iGPSPORT state proves it is safe. Automatic iGPSPORT deletion remains disabled until a real delete endpoint is discovered.

**Tech Stack:** Bash wrapper, Python standard library, SQLite, pytest with fake Intervals/iGPSPORT state, upstream `intervalssync v0.9.3`.

**Spec:** Derived from the 2026-09-07 deletion/status spike and current production behavior. If this plan is approved, promote this file to the executable increment plan for the next dev cycle.

## Release Status (2026-09-08)

The state observation and advisory planner are deployed. The intended policy below is not fully enforced: the upstream upload command does not consume desired actions, markers do not suppress exports, and mappings are not automatically pruned. Task checkboxes describe the implemented components, not completion of that end-to-end policy. `WORKOUT_COMPLETED_RETENTION_DAYS` remains unimplemented and is not a supported environment option.

Private deployment acceptance evidence is intentionally excluded from this
public artifact. The reusable lesson is to verify a complete new-process cycle,
the sanitized calendar row count, advisory actions, and remote presence before
claiming lifecycle acceptance.

Remaining next-increment acceptance:

- [ ] Make marker/hold decisions control upstream upload selection.
- [ ] Execute mapping cleanup only after verified remote absence.
- [ ] Verify moved/completed/deleted decisions affect actual export behavior.
- [ ] Confirm a synthetic out-of-window workout re-exports when it becomes eligible.

## Global Constraints

- Default production loop remains `RELAY_MODE=upload-workouts`, `SYNC_INTERVAL_SECONDS=1800`, `WORKOUT_DAYS_AHEAD=7`.
- Missing or empty `ACTIVITY_TYPE` must continue preserving current FIT import behavior.
- Do not store secrets, raw command logs, bearer tokens, signed URLs, FIT contents, or full workout descriptions in SQLite.
- Do not delete iGPSPORT custom workouts automatically in this increment; mark delete intent and require manual deletion confirmation until a safe endpoint is known.
- Do not remove a local mapping while the remote iGPSPORT workout still exists; this prevents duplicate uploads.
- If a mapped iGPSPORT workout no longer exists remotely and the Intervals event is still inside the upload window, the next upload cycle should re-upload/update and replace the stale mapping.
- Explicit Intervals markers are supported in name or description: `[skip-igp]`, `[delete-igp]`, `[ignore-igp]`.
- `[delete-igp]` means “mark for deletion / stop re-uploading”; without an iGPSPORT delete endpoint it should not claim remote deletion.
- Intervals events outside the upload window are tracked as last-known state, but should not trigger upload.
- Tests stay offline and use fake upstream command output, fake upstream config, and temporary SQLite databases.

---

## Current Production Observation

- Manual deletion of test iGPSPORT workout `289504` was confirmed: `remote_has_289504=False`.
- A synthetic example uses event-to-workout mapping `900000001 -> 800000001`.
- Current upstream behavior should re-upload the 2030-01-15 Intervals event when it enters the 7-day window, because the stored iGPSPORT id will not be present in the live custom-workout list.
- Current relay recorder has a weakness: it imports all `uploaded_workouts` from upstream config on every cycle and updates `last_synced_at`, even for stale mappings not listed/uploaded in that cycle. This plan fixes that by separating event observation from upload confirmation.

## File Structure

- `scripts/sync-loop.sh`: call lifecycle snapshot before workout upload and state reconciliation after upload.
- `scripts/record-sync-state.py`: stop treating every upstream config mapping as newly synced; record upload confirmations only.
- `scripts/snapshot-workout-events.py`: fetch/summarize Intervals calendar events into SQLite without writing secrets or full workout text.
- `scripts/reconcile-workout-state.py`: compare observed events, uploaded mappings, and live remote ids to derive statuses.
- `tests/test_workout_lifecycle_state.py`: SQLite schema, marker parsing, date/hash/status transitions.
- `tests/test_sync_loop.py`: wrapper integration for snapshot/reconcile calls.
- `README.md`: lifecycle behavior, supported markers, manual deletion workflow, and current no-auto-delete limitation.

---

### Task 1: Add Lifecycle Schema

**Files:**
- Modify: `scripts/record-sync-state.py`
- Create: `tests/test_workout_lifecycle_state.py`

**Interfaces:**
- Produces table `intervals_workout_events(intervals_event_id text primary key, name text, activity_type text, start_date_local text, workout_doc_hash text, marker text, observed_status text, first_seen_at text, last_seen_at text, last_changed_at text)`
- Produces table `workout_remote_state(intervals_event_id text primary key, igpsport_workout_id text, remote_status text, desired_action text, last_remote_seen_at text, last_upload_attempt_at text, last_upload_success_at text, last_error text)`

- [x] **Step 1: Write failing schema test**

Create `tests/test_workout_lifecycle_state.py` with a test that runs `scripts/record-sync-state.py` against an empty temp DB and asserts existing tables plus the two new lifecycle tables exist.

- [x] **Step 2: Run the schema test and verify it fails**

Run:

```bash
pytest tests/test_workout_lifecycle_state.py::test_creates_lifecycle_tables -q
```

Expected: fail because lifecycle tables do not exist.

- [x] **Step 3: Extend `init_db()`**

Add the two lifecycle tables in `scripts/record-sync-state.py`. Keep existing `sync_runs` and `workout_sync_state` for backward compatibility.

- [x] **Step 4: Run the schema test and verify it passes**

Run:

```bash
pytest tests/test_workout_lifecycle_state.py::test_creates_lifecycle_tables -q
```

Expected: pass.

### Task 2: Snapshot Intervals Calendar Events

**Files:**
- Create: `scripts/snapshot-workout-events.py`
- Modify: `tests/test_workout_lifecycle_state.py`

**Interfaces:**
- Consumes `--db PATH --events-json PATH --observed-at ISO_TIME`
- Produces sanitized rows in `intervals_workout_events`
- Produces marker values: `none`, `skip`, `delete`, `ignore`

- [x] **Step 1: Write marker parsing tests**

Add tests with fake events containing `[skip-igp]`, `[delete-igp]`, `[ignore-igp]` in `name` or `description`. Assert marker values are persisted and full descriptions are not stored.

- [x] **Step 2: Write date/hash transition test**

Insert an event, then snapshot the same `intervals_event_id` with changed `start_date_local` and changed `workout_doc`. Assert `last_changed_at` changes and `workout_doc_hash` changes.

- [x] **Step 3: Implement snapshot script**

Implement:

```text
python3 scripts/snapshot-workout-events.py --db /data/state/relay.db --events-json /tmp/events.json --observed-at 2026-09-07T21:30:00Z
```

The script reads Intervals event JSON already fetched by the wrapper/upstream helper, stores only sanitized fields, and hashes canonical `workout_doc` JSON with SHA-256.

- [x] **Step 4: Run lifecycle tests**

Run:

```bash
pytest tests/test_workout_lifecycle_state.py -q
```

Expected: pass.

### Task 3: Stop False `last_synced_at` Updates

**Files:**
- Modify: `scripts/record-sync-state.py`
- Modify: `tests/test_record_sync_state.py`

**Interfaces:**
- Consumes upstream command stdout JSON and upstream config JSON.
- Produces upload confirmations only when stdout reports `uploaded_map` or when a current-cycle uploaded id can be proven.
- Does not update `last_synced_at` merely because an id exists in upstream config.

- [x] **Step 1: Add regression test for stale upstream config**

Create a fake upstream config with `uploaded_workouts={"900000001": 800000001}`
and a command stdout payload with `listed=4, uploaded=0, skipped=4` that does
not mention event `900000001`. Assert the recorder does not update
`last_synced_at` for `900000001`.

- [x] **Step 2: Run regression test and verify it fails**

Run:

```bash
pytest tests/test_record_sync_state.py::test_upstream_config_does_not_refresh_stale_sync_timestamp -q
```

Expected: fail under current implementation.

- [x] **Step 3: Change config import behavior**

Keep config import for backfilling `igpsport_workout_id`, but write it with `last_status='known_mapping'` and `last_seen_at`, not `last_synced_at`.

- [x] **Step 4: Run recorder tests**

Run:

```bash
pytest tests/test_record_sync_state.py -q
```

Expected: pass.

### Task 4: Derive Desired Actions

**Files:**
- Create: `scripts/reconcile-workout-state.py`
- Modify: `tests/test_workout_lifecycle_state.py`

**Interfaces:**
- Consumes `intervals_workout_events`, `workout_sync_state`, `workout_remote_state`, live iGPSPORT ids JSON, and upload window dates.
- Produces `desired_action`: `none`, `upload`, `update`, `hold`, `manual_delete_needed`, `forget_mapping`
- Produces `remote_status`: `unknown`, `exists`, `missing`, `delete_pending`, `delete_confirmed`

- [x] **Step 1: Write action matrix tests**

Cover:

```text
event in window + no mapping -> upload
event in window + mapping exists remotely + unchanged -> none
event in window + mapping missing remotely + no delete marker -> upload
event in window + changed hash/date + mapping exists remotely -> update
event has [skip-igp] -> hold
event has [ignore-igp] -> hold
event has [delete-igp] + mapping exists remotely -> manual_delete_needed
event has [delete-igp] + mapping missing remotely -> forget_mapping
event disappeared for 2 scans + mapping missing remotely -> forget_mapping
event disappeared for 2 scans + mapping exists remotely -> manual_delete_needed
```

- [x] **Step 2: Implement reconcile script**

The script should not call network APIs. It receives a JSON list of live iGPSPORT ids captured by the wrapper or fake tests.

- [x] **Step 3: Run action matrix tests**

Run:

```bash
pytest tests/test_workout_lifecycle_state.py -q
```

Expected: pass.

### Task 5: Wire Snapshot/Reconcile Into Workout Loop

**Files:**
- Modify: `scripts/sync-loop.sh`
- Modify: `tests/test_sync_loop.py`

**Interfaces:**
- Produces lifecycle snapshot before `intervalssync upload-workouts`
- Produces reconciliation after upload and state recording
- Does not block upload if lifecycle snapshot fails; logs sanitized warning and records run failure if upload itself fails

- [x] **Step 1: Add fake lifecycle scripts to sync-loop tests**

In test env, set:

```bash
WORKOUT_EVENT_SNAPSHOTTER=path/to/fake-snapshot
WORKOUT_STATE_RECONCILER=path/to/fake-reconcile
```

Assert they are called in workout mode and not called in activity mode.

- [x] **Step 2: Add wrapper env defaults**

Add:

```bash
WORKOUT_EVENT_SNAPSHOTTER="${WORKOUT_EVENT_SNAPSHOTTER:-/app/scripts/snapshot-workout-events.py}"
WORKOUT_STATE_RECONCILER="${WORKOUT_STATE_RECONCILER:-/app/scripts/reconcile-workout-state.py}"
```

Fallback to `./scripts/...` for local tests like the existing recorder fallback.

- [x] **Step 3: Wire calls around `upload-workouts`**

Use temp files for sanitized event/live-id JSON. Do not print event descriptions or credentials.

- [x] **Step 4: Run wrapper tests**

Run:

```bash
pytest tests/test_sync_loop.py -q
```

Expected: pass.

### Task 6: Document Lifecycle Policy

**Files:**
- Modify: `README.md`
- Modify: `.env.example`
- Modify: the current public engineering and operations guides

**Interfaces:**
- Documents markers `[skip-igp]`, `[ignore-igp]`, `[delete-igp]`
- Documents remote deletion limitation
- Documents manual cleanup flow

- [x] **Step 1: Add README lifecycle section**

Explain:

```text
[skip-igp] or [ignore-igp] prevents upload/update.
[delete-igp] marks a mapped workout as needing manual deletion in iGPSPORT.
After the workout is manually deleted, the relay prunes stale mapping on the next scan.
Completed workouts are kept by default.
Moved/edited workouts are updated when they are inside the upload window.
```

- [x] **Step 2: Add `.env.example` knobs**

Add optional future-safe defaults:

```bash
WORKOUT_DELETE_GRACE_CYCLES=2
WORKOUT_COMPLETED_RETENTION_DAYS=0
```

`0` means do not auto-delete completed workouts.

- [x] **Step 3: Update agent notes**

Add the PowerShell/WSL quoting lesson and the state rule: remote delete first, prune mapping second.

### Task 7: Final Verification

**Files:**
- No new source files beyond prior tasks.

**Interfaces:**
- Produces green local tests and build confidence.

- [x] **Step 1: Run full tests**

```powershell
python -m pytest -q
```

Expected: all tests pass.

- [x] **Step 2: Run syntax checks**

```bash
wsl -d Ubuntu-26.04 --cd /path/to/igpsport-intervals-relay bash -lc 'bash -n scripts/sync-loop.sh && python3 -m py_compile scripts/record-sync-state.py scripts/snapshot-workout-events.py scripts/reconcile-workout-state.py'
```

Expected: exit code `0`.

- [x] **Step 3: Validate Compose config**

```powershell
$env:ENV_FILE='.env.example'; docker compose --env-file .env.example config; $code=$LASTEXITCODE; Remove-Item Env:\ENV_FILE; exit $code
```

Expected: exit code `0`.

- [x] **Step 4: Build image locally**

```powershell
$env:ENV_FILE='.env.example'; docker compose --env-file .env.example build; $code=$LASTEXITCODE; Remove-Item Env:\ENV_FILE; exit $code
```

Expected: image builds and includes all three scripts.

- [ ] **Step 5: Manual server acceptance check**

After deploy, query sanitized state only:

```text
remote_has_289504=false
mapping for synthetic event `900000001` becomes upload/update-ready until re-uploaded
no raw descriptions or secrets in SQLite
container remains running
```
