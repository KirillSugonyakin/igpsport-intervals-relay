# Automatic workout updates and active-window refresh

> **Historical artifact.** This records the design or implementation reasoning at the time it was written. For supported behavior, start with the public README and current guides.

This increment supersedes the marker and execution sections of the 2026-09-07
workout lifecycle plan and the advisory-queue wording in the 2026-09-08
reliability plan. Those documents remain implementation history.

## Delivered behavior

- Keep `sync-activities` at 600 seconds and `upload-workouts` at 1800 seconds
  with a 7-day production workout window.
- Persist authoritative, hashed workout identity and normalized export
  fingerprints upstream while retaining the legacy mapping projection.
- Update changed or replaced logical workouts in place, recreate a manually
  deleted workout inside the active window, and leave an old deleted workout
  absent after it leaves the window.
- Fail closed on incomplete discovery, ambiguous identity, and update ID
  mismatch.
- Support only `[skip-igp]`; remove special handling for `[ignore-igp]` and
  `[delete-igp]`, with an additive legacy-state migration.
- Prefer the event description, count 500-character truncation, and follow only
  explicit step classifications supplied by Restortrain/Intervals.
- Add sanitized workout counters and hashed identity fields through additive
  schema migrations while keeping upstream config authoritative. Keep the
  upstream export hash separate from the relay observation fingerprint.
- Pin the reviewed fork commit, test on Linux and Windows, build and smoke-test
  the offline image, back up production state, deploy, and record sanitized
  acceptance evidence.

## Acceptance

The initial production cycle may report `updated` for legacy mappings while it
seeds export fingerprints. An unchanged following cycle reports all eligible
workouts as `skipped`, with zero `uploaded`, `updated`, `recreated`, `conflicted`,
and `failed`. An Intervals edit updates the same iGPSPORT ID. Manual deletion of
an in-window workout reports `recreated`; deletion of an out-of-window workout
does not recreate it. Both exact relay modes remain healthy on their independent
cadences.
