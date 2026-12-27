# Activity and workout synchronization

The relay has two independent synchronization paths. Recorded activities move
from iGPSPORT to Intervals.icu. Planned structured workouts move in the other
direction.

## Recorded activities

For each activity run, the underlying client lists recent iGPSPORT activities,
downloads original FIT files when needed, and submits them to Intervals.icu.
Original FIT import remains the default; the relay does not reinterpret the
activity unless a global `ACTIVITY_TYPE` override is configured.

### Duplicate prevention

The client keeps a durable mapping between iGPSPORT ride IDs and Intervals.icu
activity IDs. It also searches for the expected Intervals.icu external identity
before downloading a FIT file. Known activities are skipped.

If a stored mapping is no longer visible in the normal date window, the client
verifies that activity directly. A confirmed activity remains mapped; a
confirmed not-found result allows the stale mapping to be removed. Network
errors, malformed responses, and ambiguous identity evidence stop the run
before another FIT upload rather than risking a duplicate.

Intervals.icu may recognize a FIT file by content even when an existing
activity has a different external ID. In that case the relay records the
existing activity as linked and does not rewrite its external ID.

## Planned workouts

`WORKOUT_DAYS_AHEAD` counts dates including today. The default window for
`upload-workouts` includes today and the next six dates. A new structured Intervals.icu workout is created once in iGPSPORT.
Changes to its name, date, description, activity type, or structured steps
update the same custom workout when its identity can be established safely.

After an accepted write, the exporter saves the remote ID as pending before
checking the workout detail. Only a matching title and executable step tree
confirm the fingerprint. A failed check retains the ID for the next update.

When an event is replaced and identity is ambiguous, the relay records a
conflict and makes no remote write. It does not guess which workout is the
replacement.

The Intervals.icu event description is preferred, with the nested workout
description as a fallback. iGPSPORT receives at most 500 description
characters. Step classifications such as warmup, cooldown, recovery, rest,
active, and interval come from explicit workout metadata; the relay does not
infer them from block position or power.

Unstructured calendar entries do not become iGPSPORT workouts.

Timed cycling power ramps export as a series of fixed-power steps. The
segments preserve duration and direction, use midpoint power, and are capped
at 12 steps per ramp. Distance-based, open-ended, and ambiguous ramps are
unsupported.

## Skipping a workout

Add this marker to the Intervals.icu workout name or description:

```text
[skip-igp]
```

While present, it suppresses creation, update, and in-window recreation. This
also applies to forced resynchronization. Remove the marker to resume normal
synchronization.

`[skip-igp]` is the only control marker. Text such as `[ignore-igp]` or
`[delete-igp]` has no special effect.

## Manual deletion behavior

If you manually delete an iGPSPORT custom workout while its Intervals.icu event
is still inside the configured upcoming window, a later workout cycle recreates
the latest Intervals.icu version. Add `[skip-igp]` before deletion if you want
to suppress that recreation.

Once the Intervals.icu workout has left the window, manual deletion remains in
effect because the relay no longer fetches or recreates it. Automatic remote
deletion is intentionally not implemented.

## Local lifecycle state

Each workout cycle snapshots a sanitized view of the upcoming Intervals.icu
calendar, observes live iGPSPORT custom-workout IDs, and reconciles diagnostic
state in SQLite. Full workout descriptions and documents are not stored there.

Missing events advance cleanup eligibility only after successful calendar
observations. Failed scans do not count. Reappearance resets the counter, and
events outside the current window are held. Reconciliation requires calendar
and remote observations from the same cycle, so stale evidence cannot authorize
mapping cleanup.

The upstream identity file under `/data/state` remains authoritative. Never
delete or restore it independently of the relay database without reconciling
activities and workouts first; stale identity state can cause duplicates.
