# Rider settings sync implementation plan

> **Historical artifact.** This records the design or implementation reasoning at the time it was written. For supported behavior, start with the public README and current guides.

**Historical implementation status (2026-09-10):** All tasks were implemented.
The public upstream fork revision was
`81f49ad5356aa41609214bae34bc682497c14ead`. Private deployment evidence is
excluded; its reusable gates are in the
[public release checklist](../../agent-guide/release-checklist.md).

> **For Codex agents:** Execute this plan with test-driven development. Do not
> print or commit credentials, raw upstream payloads, production configuration,
> or live rider snapshots. Read the repository README and release/environment
> notes before implementation or deployment.

**Goal:** Add manual and daily Intervals.icu-to-iGPSPORT rider-settings sync with
selectable fields, model-aware HR/power zone conversion, and exact read-back
verification.

**Architecture:** Intervals.icu owns all managed values. A field registry extracts
and normalizes values, expands explicit dependencies, and routes changes into the
iGPSPORT interval-settings or personal-profile write group. Zone adapters recognize
known source models and perform only semantic coarsening or representation changes;
they never estimate athlete thresholds. The relay schedules the upstream command
and stores status-only operational summaries.

**Technology:** Python 3.13, requests, pytest, Bash scheduler, Docker Compose,
SQLite, private iGPSPORT mobile endpoints, Intervals.icu v1 API.

**Research basis:**
[`../../research/rider-zone-conversion.md`](../../research/rider-zone-conversion.md)

**Agent-facing API contract:**
[`../../reference/igpsport-intervals-api-reference.md`](../../reference/igpsport-intervals-api-reference.md#implemented-rider-settings-sync-and-zone-conversion)

## Research decisions incorporated into this increment

- There is no generic scientific seven-to-five formula. Only recognized models
  may be converted, using a versioned semantic union map.
- Cycling HR is the recognized Friel LTHR hierarchy. Preserve zones 1–4 and merge
  5a/5b/5c into destination zone 5; write iGPSPORT's LTHR table and mode `2`.
- Cycling power is recognized Coggan seven-zone FTP data and the current iGPSPORT
  destination has seven rows. Convert only the six finite percentage endpoints
  to watts with positive decimal half-up rounding and retain its fetched final cap.
- RunRacePlanner and the supplied five-zone workbook are corroborating evidence,
  not calculation dependencies. No runtime network calculator is introduced.
- Intervals values are authoritative. The relay recognizes, transfers, compares,
  and verifies; it performs no physiological analysis, scoring, threshold
  estimation, or coaching recommendation.

## Supported contract

The upstream command is:

```bash
intervalssync sync-rider-settings \
  --env-file PATH \
  --sport Ride \
  [--fields ftp,power_zones,max_hr] \
  [--dry-run] \
  [--show-values] \
  [--json]
```

- Omitted or blank `--fields` selects all supported fields.
- `--show-values` is accepted only with `--dry-run`; normal and scheduled JSON is
  status-only.
- Unknown, empty, duplicate, or unsupported fields fail before login or writes.
- `Ride` is the only supported sport in this increment.
- Supported fields are `ftp`, `power_zones`, `max_hr`, `lthr`, `hr_zones`,
  `resting_hr`, `weight`, `height`, `birth_date`, and `sex`.
- `power_zones` expands to `ftp`.
- `hr_zones` expands to `lthr` and `max_hr`.
- Missing/null source values leave iGPSPORT untouched and report `source_missing`.
- A present but incompatible zone scheme reports `invalid`; it is not silently
  skipped or interpolated.
- Existing `sync-zones` remains backward compatible and does not acquire the new
  personal fields.

Automatic relay configuration is:

```dotenv
RIDER_SETTINGS_SYNC_ENABLED=false
RIDER_SETTINGS_SYNC_SPORT=Ride
RIDER_SETTINGS_SYNC_FIELDS=
RIDER_SETTINGS_SYNC_INTERVAL_SECONDS=86400
RIDER_SETTINGS_SYNC_RETRY_SECONDS=1800
```

Enabling it schedules an immediate startup run, then every 24 hours after success.
Failures retry after 30 minutes. Explicit `RELAY_MODE` or `RELAY_MODES` execution
remains available when automatic sync is disabled.

## Task 1: Build model-aware zone adapters upstream

**Files:** upstream fork `src/intervalssync/igpsport/zone_map.py`,
`tests/test_zone_map.py`.

1. Add failing tests for normalized model-name recognition. Strip zone-number
   prefixes, case-fold, collapse punctuation/spacing, and support narrowly defined
   aliases for the live Friel HR and Coggan power names.
2. Add failing tests that name matches alone are insufficient: boundaries must be
   ordered, thresholds positive, and the LTHR boundary must fall between Friel Z4
   and Z5a.
3. Implement immutable `ZoneScheme`/model identifiers for `friel_7`, `coggan_7`,
   `direct_5`, and `unknown`.
4. Add failing Friel 7→5 tests. Given source upper bounds
   `[h1,h2,h3,h4,h5a,h5b,h5c]`, expect `[h1,h2,h3,h4,max_hr]`, starts
   `[0,h1,h2,h3,h4]`, and no interpolation.
5. Test a final open/high HR band by using max HR as the destination top while
   rejecting any internal bound at or above max HR.
6. Implement the Friel adapter as the union map
   `[[Z1],[Z2],[Z3],[Z4],[Z5a,Z5b,Z5c]]`.
7. Add failing Coggan 7→7 tests. Convert the first six percentage endpoints with
   positive decimal half-up rounding and preserve the fetched iGPSPORT final cap.
8. Add explicit `.5` rounding tests, including an odd preceding watt where Python
   ties-to-even would otherwise round down.
9. Upgrade the current `999` open-zone sentinel test to assert that it is never
   multiplied by FTP and that the existing destination cap is retained.
10. Add a tested Coggan 7→5 semantic adapter
    `[[Z1],[Z2],[Z3],[Z4],[Z5,Z6,Z7]]` for future destination variants; do not use
    it when the live destination exposes seven slots.
11. Delete or stop calling the generic arbitrary-count padding/resampling path for
    managed HR/power fields. Unknown shapes must raise a sanitized validation error.
12. Run `python -m pytest tests/test_zone_map.py -q` and commit the red/green unit.

## Task 2: Extend Intervals source extraction

**Files:** upstream `src/intervalssync/intervals_icu.py`,
`tests/test_intervals_icu.py`.

1. Add failing tests that Ride sport settings retain zone names as well as numeric
   endpoints and thresholds.
2. Extend `SportSettings` with `power_zone_names` and `hr_zone_names` without
   breaking existing constructors/callers.
3. Add a typed athlete-settings fetch for resting HR, weight, height, birth date,
   and sex. Weight precedence is `icu_weight`, then `weight`.
4. Test missing/null values independently from malformed non-null values.
5. Normalize height metres to nearest integer centimetre, date to ISO date, sex
   `M/MALE→1` and `F/FEMALE→2`, and scalar thresholds to positive integers.
6. Do not fetch Wellness history and do not calculate any value from activities.
7. Run `python -m pytest tests/test_intervals_icu.py -q` and commit.

## Task 3: Implement selective rider synchronization

**Files:** upstream `src/intervalssync/igpsport/profile_sync.py`,
`src/intervalssync/igpsport/interval_info.py`, `tests/test_profile_sync.py`.

1. Write field-selection tests for omitted/all, one, several, whitespace,
   duplicates, unknown names, and stable canonical ordering.
2. Implement a field registry with source extractor, dependencies, destination
   group, normalizer, comparer, payload applier, and verifier.
3. Add LTHR mode constant `2` alongside the documented existing max-HR mode.
4. Add interval-group tests proving that selected Friel HR zones update only
   `heartRateLactateThreshold`, `lthr`, `mhr`, and compute mode; max-HR and HRR
   tables remain unchanged.
5. Add interval-group tests proving that Coggan power updates FTP and the seven
   power rows while preserving the current terminal cap and unrelated payload keys.
6. Add personal-group tests proving that the six-field iGPSPORT payload preserves
   nickname, area/location, and every unselected required field.
7. Fetch source and current destination once, compute differences, and perform at
   most one POST per changed destination group.
8. Continue the personal group after an interval-group failure and vice versa, but
   return overall failure if either group has an actual error.
9. Read each written group back. Compare normalized mode, scalar values, every zone
   endpoint, terminal cap, inactive HR tables, and preserved personal fields.
10. Treat a 2xx response followed by mismatch as `verify_failed`.
11. Ensure an unchanged second run performs no POST.
12. Replace legacy value-bearing progress messages for the new command with field
    names and statuses only.
13. Run `python -m pytest tests/test_profile_sync.py -q` and commit.

## Task 4: Add CLI, dry-run, and safe result schema

**Files:** upstream `src/intervalssync/cli/main.py`, `tests/test_cli.py`.

1. Add parser tests for the complete command contract and validation-before-login.
2. Implement `--dry-run` so it executes fetch, detection, dependency expansion,
   conversion, and comparison but never POSTs.
3. Implement `--show-values` only for dry-run. Reject it without `--dry-run` so a
   scheduled mutation can never emit rider values accidentally.
4. Return `requested_fields`, `effective_fields`, and counts for `selected`,
   `updated`, `verified`, `unchanged`, `source_missing`, and `failed`.
5. Return per-field statuses limited to `unchanged`, `would_update`, `verified`,
   `source_missing`, `invalid`, `write_failed`, and `verify_failed`.
6. Include recognized zone model and adapter version, but no payloads or identifiers.
7. Ensure normal `--json` never includes source/current/desired values. Allow those
   selected values only when both `--dry-run` and `--show-values` are explicit.
8. Preserve the existing `sync-zones` parser and output contract.
9. Run `python -m pytest tests/test_cli.py -q`, then the full upstream suite, and
   commit.

## Task 5: Integrate the relay scheduler and sanitized state

**Files:** `scripts/sync-loop.sh`, `scripts/relay_output.py`,
`scripts/record-sync-state.py`, matching relay tests.

1. Add failing scheduler tests for disabled automatic mode, enabled immediate run,
   explicit manual mode, field forwarding, daily success cadence, and 30-minute
   failure retry.
2. Validate booleans, sport, intervals, and field syntax before the first cycle.
3. Append the enabled mode after configured activity/workout modes, exactly once.
   Continue rejecting duplicates supplied explicitly by the operator.
4. Add the upstream command with `--sport`, optional `--fields`, and status-only
   `--json`; never schedule `--show-values`.
5. Keep rider sync health-critical. A failure remains unhealthy until a successful
   rider retry; success of another mode alone must not erase it.
6. Include rider sync in `RUN_ONCE` aggregate exit handling.
7. Add only the new numeric counters to the allowlist and additive SQLite migration.
   Do not store field values, zone arrays, personal attributes, or raw errors.
8. Expand scheduler, output, state-migration, health, and image-smoke fixtures.
9. Run `python3 -m pytest -q` and `bash -n scripts/sync-loop.sh deploy.sh`.
10. Commit the relay integration.

## Task 6: Pin, document, and verify offline

1. Push the upstream `codex/rider-settings-sync` branch and obtain its immutable
   commit SHA.
2. Update the relay Dockerfile pin to that SHA.
3. Update `.env.example`, README, API reference, research report, implementation
   plan, and release/environment notes. Keep planned, implemented, observed, and
   scientifically supported claims visibly distinct.
4. Document both manual forms:

   ```bash
   intervalssync sync-rider-settings --env-file PATH --sport Ride --dry-run
   intervalssync sync-rider-settings --env-file PATH --sport Ride \
     --fields hr_zones,power_zones --dry-run --show-values
   ```

5. Build the production image and run the image smoke suite. Verify the installed
   upstream package reports the pinned SHA/version and exposes the new command.
6. Run the full upstream and relay suites again from clean processes.
7. Inspect `git diff --check`, secret-scan the diff, and confirm existing unrelated
   README/API-reference changes were preserved.
8. Commit documentation and pinning.

The production preflight is deliberately not committed: the account owner runs
`--dry-run --show-values` to review the real source/current/desired values, while
the retained test/release evidence records only model names, field statuses,
counters, and equality checks.

## Task 7: Review, push, merge, and deploy

1. Push relay branch `codex/rider-settings-sync` and open a PR to `main`.
2. Review the branch diff and repeat all required tests before merge.
3. Merge only after tests pass; record relay and upstream immutable SHAs.
4. On production, back up SQLite and the protected upstream configuration without
   printing either.
5. Run the controlled weight-precision canary: write current weight plus 0.1 kg,
   read back, and restore/verify the original in unconditional cleanup. If decimals
   persist, use one decimal; otherwise retain nearest-whole-kg normalization.
6. Configure automatic sync enabled, Ride, blank fields/all, 86,400-second success
   interval, and 1,800-second retry.
7. Deploy from the server checkout with `./deploy.sh`.
8. Verify container health and a completed status-only sync cycle, not just build
   success.
9. Run a second manual status-only dry-run and confirm zero proposed writes.
10. Confirm the active iGPSPORT HR mode is LTHR, HR and power endpoints match the
    expected adapters, the power cap is unchanged, and nickname/location remain
    unchanged. Perform comparisons in memory and log booleans/statuses only.
11. Record sanitized production acceptance in the release notes, commit, push,
    merge if required, and verify the final deployed commit.

## Acceptance criteria

- A read-only all-field dry-run correctly identifies the live Friel HR and Coggan
  power models and shows the exact expected transformation only when values are
  explicitly requested.
- Friel HR is stored in iGPSPORT LTHR mode as zones 1–4 plus combined zone 5.
- Coggan power retains seven slots, uses Intervals FTP/percentages, half-up rounding,
  and the existing destination terminal cap.
- Missing sources never clear destination values; incompatible present schemes
  fail visibly without arbitrary interpolation.
- A successful write is followed by exact read-back verification.
- A second run is idempotent and sends no profile POST.
- Automatic sync runs immediately and daily, retries failures in 30 minutes, and
  participates in health.
- No nickname, location, credentials, raw payloads, or live rider snapshot enters
  logs, SQLite, fixtures, commits, or release evidence.
