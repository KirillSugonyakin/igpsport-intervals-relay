# Relay reliability increment implementation plan

> **Historical artifact.** This records the design or implementation reasoning at the time it was written. For supported behavior, start with the public README and current guides.

> Historical plan: the advisory marker behavior described here is superseded by
> `2026-09-09-workout-refresh-increment.md`.

> **For agentic workers:** Use `superpowers:executing-plans` to implement this plan task-by-task. Use `superpowers:subagent-driven-development` only if the user chooses delegation. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Fix reproduced failure-handling and lifecycle-planning defects, reduce duplicated state/execution code, and make release success verifiable.

**Architecture:** Retain the Bash scheduler and upstream CLI write path. Introduce small shared Python modules for schema migrations, validated observations, output sanitization, and health. Keep lifecycle actions advisory throughout this increment.

**Tech Stack:** Existing Bash, Python standard library, SQLite, pytest, Docker Compose, and pinned `intervalssync v0.9.3`; no new runtime dependency.

**Spec:** [Relay reliability design](../designs/2026-09-08-relay-reliability-design.md).

**Historical status:** The increment was implemented and accepted. Private
revision and deployment evidence is intentionally excluded; use the reusable
[release checklist](../../agent-guide/release-checklist.md) for its verification
lessons.

**Execution notes:** Tasks 3–5 were committed together because the observation envelope, scan transaction, and confirmation interfaces changed together. Shared reporting and portable integration coverage were likewise verified together. The independent review required strict remote pagination at the API boundary and validated boolean `ok=True` for upload confirmation; both were added with regression tests. The existing upstream bulk ID helper is intentionally bypassed because it hides API errors as partial/empty results.

## Global Constraints

- Keep the relay a thin upstream wrapper; retain upstream `intervalssync v0.9.3` in this increment.
- Preserve default FIT behavior when `ACTIVITY_TYPE` is absent or empty.
- Preserve `RELAY_MODE=sync-activities` as the default mode and its 600-second default interval.
- Workout production cadence is 30 minutes (`SYNC_INTERVAL_SECONDS=1800`) with a 7-day window (`WORKOUT_DAYS_AHEAD=7`).
- Zone sync is a separate explicit operation.
- Lifecycle actions remain advisory. This increment does not filter upstream uploads, remove upstream mappings, or delete remote workouts.
- Verify live remote absence before proposing `forget_mapping`; unknown or invalid observations are not absence.
- Never print or commit `relay.env`, credentials, upstream config, raw API payloads, or generated state. Persist only selected sanitized fields.
- Use one Git environment consistently for the checkout and keep deployment
  authentication outside the repository.
- Run offline pytest tests and Bash syntax checks for code changes. Deploy with
  `./deploy.sh` from the deployment checkout after pushing authorized changes.
  Verify container health and a completed sync cycle, not only a successful image build.
- Keep documentation aligned with implemented behavior; distinguish planned features from supported options.

## Preparation and file boundaries

Read `README.md`, `AGENTS.md`, the release/environment notes, and the linked design before execution. Inspect current git status and preserve unrelated changes. Use a `codex/` branch and an isolated checkout if execution requires isolation. This document does not authorize pushing or deployment.

| File | Responsibility |
| --- | --- |
| `scripts/sync-loop.sh` | Startup, mode-specific commands, cycle sequencing, retry cadence, process cleanup |
| `scripts/relay_state.py` (new) | Shared schema, ordered additive migrations, connection initialization |
| `scripts/relay_observations.py` (new) | Internal observation envelope validation and canonical event fingerprinting |
| `scripts/relay_output.py` (new) | Typed command summaries and fixed diagnostic codes; CLI for Bash |
| `scripts/relay_health.py` (new) | Atomic health document updates and read-only checking; CLI for Bash/Compose |
| `scripts/collect-workout-lifecycle-inputs.py` | Upstream reads; validated, sanitized envelopes using supplied window |
| `scripts/snapshot-workout-events.py` | Atomic scan application, event snapshots, missing-scan counters |
| `scripts/reconcile-workout-state.py` | Pure advisory action derivation from validated observations and SQLite |
| `scripts/record-sync-state.py` | Upstream run summaries and confirmed versus backfilled mapping state |
| `tests/conftest.py` (new) | Shared temporary workspace and native Bash/Windows-to-WSL test runner |
| `tests/test_observations.py` (new) | Invalid data, envelope correlation, sanitization and fingerprint contracts |
| `tests/test_state_migrations.py` (new) | Fresh and legacy SQLite upgrade behavior |
| `tests/test_relay_output.py`, `tests/test_relay_health.py` (new) | Safe diagnostics and deterministic health behavior |
| Existing four test files | Startup, actual lifecycle integration, mapping history, deploy behavior |
| `pytest.ini`, `Dockerfile`, `docker-compose.yml`, `deploy.sh` | Test imports, shared-module packaging, health check and release verification |
| `README.md`, `.env.example`, release/environment notes | Supported behavior and operational acceptance instructions |

No package scaffold is necessary. Existing Python entry points import adjacent modules directly; add `scripts` to pytest's `pythonpath` for direct shared-module tests.

## Verification commands

Before test portability is implemented, use the working Windows runtime from the repository root:

```powershell
python -m pytest -q
wsl -d Ubuntu-26.04 --cd /path/to/igpsport-intervals-relay bash -n scripts/sync-loop.sh deploy.sh
```

Task-specific commands below use `python -m pytest`; on this workstation substitute the explicit runtime above. After Task 7, also run `python3 -m pytest -q` natively in Linux with `requirements-dev.txt` installed in an isolated development environment.

## Task 1: Preserve upstream startup failure

**Files:** Modify `scripts/sync-loop.sh`; test `tests/test_sync_loop.py`.

**Interfaces:** Extend `make_fake_intervalssync(tmp_path, *, sync_failures=0, check_exit_code=0)`. Keep the existing `run_script(env)` helper and command-log format. `run_upstream_check` returns the actual check exit status; `main` exits 2 on failure.

- [x] Extend the fake check command to emit its existing safe JSON and exit with `check_exit_code`. Add the regression below and a `CHECK_ONLY=true` variant.

```python
def test_failed_check_stops_before_sync(workspace_tmp_path):
    path = workspace_tmp_path
    bin_dir = make_fake_intervalssync(path, check_exit_code=7)
    result = run_script(base_env(path, bin_dir))
    assert result.returncode == 2
    assert "exit code 7" in result.stderr
    commands = (path / "commands.log").read_text().splitlines()
    assert len(commands) == 1
    assert commands[0].startswith("check ")
```

- [x] Run `python -m pytest tests/test_sync_loop.py -k 'failed_check' -q`; confirm the current implementation fails because it continues after validation.
- [x] Capture status inside the failure branch, before logging or cleanup:

```bash
local status
if intervalssync check --env-file "$UPSTREAM_ENV_FILE" --json >"$stdout_file" 2>"$stderr_file"; then
  status=0
else
  status=$?
fi
# Existing reporting and cleanup run after capture; return "$status".
```

- [x] Run `python -m pytest tests/test_sync_loop.py -q` and the Bash syntax command. Confirm successful startup and failed-cycle retry behavior remain covered.
- [x] Commit the two files with `fix: preserve upstream validation failures`.

## Task 2: Give SQLite one schema owner

**Files:** Create `scripts/relay_state.py`, `tests/test_state_migrations.py`; modify the recorder, snapshotter, reconciler, `pytest.ini`, and `Dockerfile`.

**Interfaces:** `relay_state.init_db(conn: sqlite3.Connection) -> None`. Migration version 1 creates the four existing tables unchanged; version 2 adds the scan table and columns from the design. All three state entry points call this initializer before queries.

- [x] Add fresh-database and legacy-database tests. Build the legacy fixture using the current four `CREATE TABLE` definitions, seed a confirmed mapping and event, and call `init_db` twice. Assert all original values, including null timestamps, survive; new counters are zero and new fingerprints are null.
- [x] Add a rollback test: cause the second statement of a synthetic migration to fail and assert neither its first schema change nor its schema-version update persists.
- [x] Run `python -m pytest tests/test_state_migrations.py -q`; expect import failure initially, then meaningful migration failures until implemented.
- [x] Move existing definitions without renaming columns, then add explicit migration SQL:

```sql
CREATE TABLE workout_scans (
  scan_id TEXT PRIMARY KEY,
  observed_at TEXT NOT NULL,
  oldest TEXT NOT NULL,
  newest TEXT NOT NULL
);
ALTER TABLE intervals_workout_events ADD COLUMN last_observed_scan_id TEXT;
ALTER TABLE intervals_workout_events ADD COLUMN missing_scan_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE intervals_workout_events ADD COLUMN export_fingerprint TEXT;
ALTER TABLE workout_sync_state ADD COLUMN export_fingerprint TEXT;
```

Use `PRAGMA user_version` to track committed migrations. Execute statements individually within an explicit transaction; avoid `executescript` implicit-commit behavior. Recognize a version-zero legacy database, create missing baseline tables, and never rebuild or drop populated tables. Reject a database version newer than the code supports with a fixed diagnostic.

- [x] Replace duplicate initializers with imports, add `scripts` to pytest imports, and copy the new module into `/app/scripts` in the Dockerfile.
- [x] Run migration, recorder, and lifecycle tests, then the full suite. Commit with `refactor: centralize relay state migrations`.

## Task 3: Validate and correlate lifecycle observations

**Files:** Create `scripts/relay_observations.py`, `tests/test_observations.py`; modify collector, snapshotter, reconciler, sync loop, and Dockerfile.

**Interfaces:** Define `ObservationError(ValueError)` with safe fixed messages; `read_observation(path: Path, *, kind: str, scan_id: str, oldest: str, newest: str) -> dict`; `normalize_event(event: dict) -> dict`; `event_fingerprint(event: dict) -> str`. Accepted kinds are `events` and `live_ids`. Add required `--scan-id`, `--oldest`, and `--newest` to internal lifecycle CLIs; retain `--observed-at` for event snapshots.

- [x] Add parameterized tests for missing files, malformed JSON, wrong top-level types, invalid envelope fields, mismatched scan IDs/bounds, malformed event IDs and live IDs, and a mixed valid/invalid collection. All must fail before state writes. A valid empty list must succeed.

```python
def test_malformed_observation_is_not_an_empty_result(tmp_path):
    import pytest
    from relay_observations import ObservationError, read_observation
    path = tmp_path / "live.json"
    path.write_text("synthetic malformed input")
    with pytest.raises(ObservationError):
        read_observation(path, kind="live_ids", scan_id="scan-1",
                         oldest="2026-09-08", newest="2026-09-14")
```

- [x] Run `python -m pytest tests/test_observations.py -q` and establish the failing cases.
- [x] Generate one UUID and one UTC window in `run_workout_cycle`. Pass the exact window to both collector calls, replacing their independent `date.today()` calculation. Make collector network dependencies injectable/importable at call time so offline tests can stub them without requiring the upstream package.
- [x] Validate every item. Accept event IDs and live IDs only as nonempty strings or integers excluding booleans; reject collections containing invalid IDs. Validate dates before persistence. Deduplicate live IDs; reject duplicate event IDs to avoid ambiguous snapshots.
- [x] Implement envelopes with `scan_id`, `oldest`, `newest`, UTC `observed_at`, and `items`. Normalize events in memory to the existing bounded summary fields plus marker/status and fingerprints. Derive markers before dropping descriptions; never serialize raw descriptions or workout documents. Use atomic writes inside the process's private temporary directory.
- [x] Implement `event_fingerprint` now using the design's `v1:` canonical SHA-256 contract, and test deterministic output before discarding raw workout documents. Task 5 adds the field-by-field change cases and connects this value to confirmed upload state; it does not defer the serializer's dependency.
- [x] Remove permissive empty-list/set fallbacks from lifecycle readers. Failed calendar collection or snapshotting prevents reconciliation, while the upstream upload still follows the existing advisory-mode contract. Failed remote collection also prevents reconciliation.
- [x] Test mocked non-list API responses, valid empty API responses, midnight window consistency, and a description containing a synthetic sentinel; the sentinel must appear in neither serialized observations nor logs. Commit with `fix: require valid current lifecycle observations`.

## Task 4: Count missing scans and preserve evidence

**Files:** Modify snapshotter, reconciler, sync loop, and `tests/test_workout_lifecycle_state.py`.

**Interfaces:** Add `apply_snapshot(conn, *, scan_id: str, oldest: str, newest: str, observed_at: str, events: list[dict]) -> bool` to the snapshotter; return false for a previously applied scan. Extend `derive_action` with `scan_id: str` and expose the new event fields through `fetch_events`. Use only validated observations from Task 3.

- [x] Add a synthetic scan sequence with one event: present at 10:00, absent at 10:30, absent at 11:00. With grace 2 and live remote presence, expect `none`, `hold`, then `manual_delete_needed`. With verified remote absence after grace, expect `forget_mapping`.
- [x] Add cases for failed calendar scans, duplicate scan replay, successful empty snapshots, reappearance resetting the count, a date leaving the window, absence without a mapping, and a remote fetch failure after successful calendar collection.
- [x] Run `python -m pytest tests/test_workout_lifecycle_state.py -q`; confirm the hour-based implementation fails the new sequence.
- [x] Apply scan insertion, event upserts, and counter updates in one transaction. Skip a duplicate scan before any mutation. For absent events, increment only if their stored date is within the supplied window; otherwise reset to zero. Present events receive `last_observed_scan_id=scan_id` and count zero.
- [x] Replace elapsed-hour disappearance logic with these predicates:

```python
seen_now = row["last_observed_scan_id"] == scan_id
past_grace = row["missing_scan_count"] >= delete_grace_cycles
```

Apply the design's ordered rules: explicit markers, window/status holds, absence/grace, eligible upload/update. A delete marker without a mapping holds. Preserve `last_remote_seen_at` when an ID is absent by using `coalesce(excluded.last_remote_seen_at, workout_remote_state.last_remote_seen_at)`.

- [x] Reject grace zero before upstream invocation and add a startup test. Remove obsolete hour-comparison helpers if no callers remain.
- [x] Run lifecycle and sync-loop tests plus Bash syntax checks. Commit with `fix: base lifecycle absence on successful scans`.

## Task 5: Make status and edit decisions explicit

**Files:** Modify observations module, recorder, snapshotter, reconciler, and observation/lifecycle/recorder tests.

**Interfaces:** `event_fingerprint(event)` returns `v1:` plus SHA-256 of canonical JSON containing `name`, `type`, `start_date_local`, and `workout_doc`. `workout_sync_state.export_fingerprint` is written only from a current-cycle observed event reported in a successful command's `uploaded_map`; pass `--scan-id` to the recorder in workout mode.

- [x] Add fingerprint tests for key-order stability and independent changes to name, activity type, date, and workout steps:

```python
def test_date_only_edit_changes_fingerprint():
    from relay_observations import event_fingerprint
    event = {"name": "Tempo", "type": "Ride",
             "start_date_local": "2026-09-09T00:00:00",
             "workout_doc": {"steps": [{"duration": 60}]}}
    moved = dict(event, start_date_local="2026-09-10T00:00:00")
    assert event_fingerprint(event) != event_fingerprint(moved)
```

- [x] Add action cases for completed, ignored, and no-step events, including mapped/unmapped variants; expect `hold` unless an explicit delete marker takes precedence. Add a date-only edit with matching legacy step hashes and different new fingerprints; expect `update`.
- [x] Run observation, lifecycle, and recorder tests to establish failures.
- [x] Implement canonicalization with `json.dumps(..., sort_keys=True, separators=(",", ":"), ensure_ascii=True)`. Hash the full relevant name before truncating the stored display name. Keep marker precedence and status derivation explicit; missing or empty step lists are `no_steps`.
- [x] Compare current and confirmed fingerprints when both exist. For legacy rows, use only the timestamp fallback specified in the design. Do not manufacture a confirmed baseline during migration or config import.
- [x] Preserve prior confirmed timestamps/fingerprints on failed runs; if a mapping ID changes without confirmation, clear confirmation fields tied to the old ID. A successful upload without a matching current scan may record its ID and success time, but must leave its fingerprint unknown. Config backfill must never overwrite a current successful `uploaded_map` result with a conflicting stale ID.
- [x] Add regressions for failure after prior success, conflicting backfill, and stale snapshots. Run the full suite and commit with `fix: track lifecycle status and confirmed export fingerprints`.

## Task 6: Share command capture and sanitize all diagnostics

**Files:** Create `scripts/relay_output.py`, `tests/test_relay_output.py`; modify sync loop, recorder, Dockerfile, and sync-loop tests.

**Interfaces:** `safe_summary(payload: object) -> dict` returns only validated `ok`, known `source`, and nonnegative integer counters; invalid data raises `ValueError` with a fixed message. CLI: `python3 relay_output.py --stdout-json PATH --exit-code N`. Bash helper: `capture_command STDOUT STDERR COMMAND [ARG ...]`, returning the original child status. Use one `report_command MODE STATUS STDOUT STDERR` helper for common reporting and recording.

- [x] Add sentinel tests for malformed stdout, arbitrary `source`, error text, stderr, nested counter objects, booleans masquerading as integers, and non-object JSON. Assert no sentinel appears in the wrapper's stdout/stderr or persisted run summary.

```python
def test_summary_never_copies_error_text():
    from relay_output import safe_summary
    result = safe_summary({"ok": False, "source": "igpsport",
                           "failed": 1, "error": "synthetic-private-sentinel"})
    assert result == {"ok": False, "source": "igpsport", "failed": 1}
```

- [x] Run output and sync-loop tests and verify new malformed-output/privacy tests fail initially.
- [x] Replace raw-output fallback and stderr replay with fixed diagnostic codes and numeric exit codes. Have the recorder use the same safe field validation. Malformed summaries degrade the cycle even when the upstream exit status is zero; still record the actual upstream status.
- [x] Extract capture/reporting while keeping the two command arrays and workload-specific sequence explicit. Preserve absent/empty `ACTIVITY_TYPE`, FIT retention flags, persistent config location, and `RUN_ONCE` behavior from the design.
- [x] Use a process-private `mktemp -d` workspace for capture files. Add EXIT/INT/TERM traps, track and forward termination to the active child, wait for it, then remove temporary captures. Keep the upstream env file at mode 600 and do not relax permissions during extraction.
- [x] Test actual termination with a fake command that records receipt of TERM; verify the child exits and temporary files disappear. Test helper/state-write failure followed by another recurring cycle. Run full pytest and Bash syntax checks, then commit with `refactor: unify command reporting and private capture cleanup`.

## Task 7: Run real lifecycle integration offline on Windows and Linux

**Files:** Create `tests/conftest.py`; modify all existing test modules, `pytest.ini`, and the testing section in the release/environment notes.

**Interfaces:** Provide `run_bash(script: Path, *, env: dict[str, str], timeout: int = 10) -> subprocess.CompletedProcess[str]` and `bash_path(path: Path) -> str` in shared test support. On Linux execute native Bash; on Windows use WSL with optional `TEST_WSL_DISTRO`, falling back to the machine's default distro. Native Python subprocesses use `sys.executable`.

- [x] Add a runner smoke test using a temporary shell script with a path containing spaces and a synthetic environment value containing spaces and shell metacharacters. Assert exact argument preservation on each platform.
- [x] Replace hard-coded `Ubuntu-26.04`, duplicated path conversion, and literal `python` subprocess launches. Keep explicit environment allowlisting; do not pass ambient production credentials into fakes. Use the shared runner for chmod/stat only when native Python cannot supply equivalent checks.
- [x] Run `python -m pytest -q` on Windows, then `python3 -m pytest -q` in Linux. Treat platform failures as failures, not skips of the core integration suite.
- [x] Add an integration test that runs the real snapshotter, recorder, and reconciler with a fake collector emitting the Task 3 envelopes and a fake upstream command emitting synthetic upload mappings. Exercise two full cycles and query selected temporary SQLite fields.
- [x] Add integration variants for calendar failure, invalid remote envelope, state-writer failure, a moved event, and an event leaving the window. Assert upstream call counts as well as cycle status and advisory state. Explicitly verify `[skip-igp]` remains advisory by confirming upstream invocation still occurs.
- [x] Test the collector itself using injected fake network/session functions, including a non-list response and request exception; no test may call either real service.
- [x] Run the full suite in both environments and commit with `test: make relay lifecycle integration portable and offline`.

## Task 8: Verify a fresh successful cycle during deployment

**Files:** Create `scripts/relay_health.py`, `tests/test_relay_health.py`; modify sync loop, Dockerfile, Compose, deploy script, and deploy tests.

**Interfaces:** Health CLI supports `start --path PATH --session-id ID --mode MODE --interval N`, `cycle-start --path PATH --cycle N`, `finish --path PATH --status success|degraded|failure --stage CODE`, and `check --path PATH [--different-session ID]`. Implement `check_health(payload: dict, *, now: datetime, different_session: str | None = None) -> bool` as a pure function for deterministic tests. Timestamps are generated by the CLI; tests supply time directly to the pure function.

- [x] Add tests for missing/malformed health files, startup without completion, fresh success, normal inter-cycle waiting, running after previous success, explicit degraded/failure, stale success, and a matching old process session. No checker test invokes network APIs.
- [x] Run `python -m pytest tests/test_relay_health.py -q` and confirm missing implementation failures.
- [x] Write health documents atomically, initialized with a new UUID at every process start. Retain last successful finish when a later cycle starts; finish records overall status from Tasks 3 and 6, not merely upstream exit zero. If health writing itself fails, emit a fixed diagnostic and return failure for a one-shot run.
- [x] Implement the checker with freshness bound `interval + 600` seconds, require a completed successful cycle, and reject explicit failure/degraded status. CLI check exits 0 or 1 and prints only session ID, cycle, mode, stage, status, and timing fields.
- [x] Package the module and add a Compose health check using `python3 /app/scripts/relay_health.py check --path /tmp/relay-health.json`, interval 30 seconds, timeout 5 seconds, and retries 3.
- [x] Update deployment to capture the previous session through the checker when possible, run the existing Compose up command with `--force-recreate`, then check the new container every 5 seconds for at most 600 seconds. Require running state, Docker healthy status, a different process session, and a completed successful cycle. Fail promptly if the container exits/restarts, and never print a full inspect/config object.
- [x] Replace deploy tests that only match shell text with a fake `git`/`docker` command harness through the shared Bash runner. Cover missing env file, pull/build failure, fresh success, old-session success rejected, degraded cycle, timeout, and early container exit. Let tests inject shorter positive verification timeout/poll intervals through `DEPLOY_VERIFY_TIMEOUT_SECONDS` and `DEPLOY_VERIFY_POLL_SECONDS`; production defaults remain 600 and 5.
- [x] Run health/deploy/integration tests and Bash syntax checks. Commit with `feat: verify completed relay cycles during deployment`.

## Task 9: Document behavior and perform release acceptance

**Files:** Modify `README.md`, `.env.example`, and the current public agent
guide; update this plan's checkboxes only as work is verified.

- [x] Document scan-based grace, invalid-observation handling, legacy fingerprint behavior, degraded cycle exit status, safe diagnostics, health freshness, and deployment timeout settings. Keep the explicit advisory-marker and manual-deletion limitations. Do not introduce a supported completed-retention option.
- [x] Run the full offline suite on the documented Windows runtime and Linux. Run `bash -n scripts/sync-loop.sh deploy.sh`; compile Python entry points/modules with `python3 -m compileall -q scripts`. Inspect the staged diff for unintended files and whitespace errors using WSL git.
- [x] Validate Compose with the example env only and build the image. In Linux, use:

```bash
ENV_FILE=.env.example docker compose --env-file .env.example config --quiet
ENV_FILE=.env.example docker compose --env-file .env.example build
```

- [x] Smoke-test the built image with fake upstream binaries and synthetic observations; cover both modes and verify the new modules are importable from their installed paths. This test must not use production env or mount production state.
- [x] Commit documentation with `docs: describe relay reliability and release verification`. Prepare a review summary with the regression matrix results and any unresolved limits.
- [x] When release is authorized, stop the service briefly and create a private, consistent server-local backup of the SQLite database and upstream config using the existing protected state directory. Do not print or copy backup contents off the server. Restart the old service if pre-deploy preparation fails.
- [x] Push authorized changes, then use Windows SSH to run `./deploy.sh` in the
  deployment user's relay checkout through the locally defined
  `RELAY_HOST_ALIAS`. Resolve that private endpoint only from local, untracked
  operator configuration.
  Confirm the deployed revision, selected container health fields, and a completed
  successful cycle from the new process.
- [x] Confirm selected configuration values still specify workout mode, 1800 seconds, and 7 days; inspect only sanitized counters/actions and health summaries. Verify subsequent cadence through timestamps without triggering a competing manual sync.
- [x] Rollback readiness verified: the previous image and private consistent backup are retained; first-cycle acceptance passed, so rollback was not invoked. If acceptance fails, stop the new container, restore the prior image, and preserve state for inspection. Migrations are additive; verify old-code compatibility before restarting the old image. Restore the private state backup only if necessary, with the service stopped and only after checking whether the new process uploaded anything, so rollback does not erase new mappings and cause duplicates.
- [x] Record the actual release revision and completed-cycle evidence in a new dated agent note. Do not mark acceptance complete based solely on image build or container startup.

## Acceptance matrix

| Requirement | Task and evidence |
| --- | --- |
| Failed check stops startup | Task 1, check exit 7 -> wrapper exit 2, one upstream command |
| Legacy data preserved by migrations | Task 2, seeded legacy database and rollback tests |
| Invalid observations never mean absence | Task 3, malformed/mixed/mismatched envelope tests |
| Two missing successful scans mean two scans | Task 4, deterministic 10:00/10:30/11:00 sequence |
| Window expiry and absent unmapped events hold | Task 4, action matrix |
| Completed events and date-only edits handled | Task 5, status/fingerprint tests |
| Mapping success remains evidence-based | Task 5, stale/failing/backfill tests |
| Raw private text never enters logs or summaries | Tasks 3 and 6, synthetic sentinel assertions |
| Default FIT behavior and advisory scope preserved | Tasks 6 and 7, both mode integration tests |
| Real lifecycle scripts work together offline | Task 7, Windows and Linux suite results |
| Deployment requires new-process full-cycle success | Task 8, fake deployment sequences and Task 9 live acceptance |
| Manual deletion and separate zone sync preserved | Task 9 docs and review of unchanged upstream write commands |

## Follow-up increment

After this reliability increment is accepted, separately design planner-controlled upload selection and mapping cleanup. That work must confirm the pinned upstream's selection interface, preserve manual deletion, require current remote absence before forgetting mappings, and test actual export suppression/re-upload end to end. It is not an unfinished task within this plan.
