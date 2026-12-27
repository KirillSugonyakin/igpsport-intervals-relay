# State and reliability model

Status: current implemented design.

## Identity is evidence

Activity and workout writes must be idempotent. The relay treats identity as
evidence that must be confirmed, not guessed.

For activities, a durable iGPSPORT-to-Intervals mapping and Intervals external
identity lookup prevent repeated FIT uploads. If a mapped activity disappears
from a normal date window, a direct lookup distinguishes confirmed absence from
temporary discovery failure. Errors fail closed before download and upload.

For workouts, upstream records own event identity, remote workout ID, and
normalized export fingerprints. Replacement events are rebound only when the
candidate is unambiguous. Otherwise the cycle reports a conflict without a
write.

For COROS, preserve the account binding and SQLite delivery ledger. A pending
import can outlive a process restart or session renewal. Check import evidence
and the complete destination listing before attempting another registration.
An uncertain match holds the upload. A destination activity type edit alone
does not justify sending the FIT again.

## Observation before decision

A workout cycle captures a sanitized Intervals calendar observation, runs the
upstream exporter, obtains a complete iGPSPORT custom-workout ID listing, and
then reconciles state. Calendar and remote observations must belong to the same
cycle. Invalid or missing observations preserve the existing advisory queue.

Missing-event grace advances only on successful calendar observations. Replay
is idempotent, reappearance resets the count, and out-of-window events are
held. Remote absence is never inferred from a request failure or partial list.

The relay intentionally does not implement automatic iGPSPORT deletion.
Lifecycle actions are diagnostics and mapping-maintenance guidance.

## Health semantics

Health begins in a starting state and requires a completed successful scheduler
cycle from the current process. With multiple modes, every enabled mode must
have a current successful result. A later activity success cannot conceal a
workout, rider-settings or COROS failure.

The acceptable idle age derives from the shortest configured interval plus a
fixed margin. Process-session identity prevents a newly created container from
claiming health based on its predecessor's file. Timeouts terminate the whole
supervised operation tree and remain health-critical until that mode succeeds.

## Failure behavior

- Configuration and upstream preflight failures stop startup.
- Recurring API and transfer failures degrade health but leave the scheduler
  alive for a later retry.
- Malformed upstream summaries are failures even when the command exits zero.
- State-helper or reconciliation failure degrades the complete cycle.
- `RUN_ONCE=true` returns a failing aggregate status suitable for automation.
- Logs expose stable codes and numeric counters, not raw upstream errors.

## Privacy model

SQLite stores selected identifiers, timestamps, fingerprints, markers, status,
and counters needed for operations. Calendar snapshots do not store full
descriptions or workout documents. Rider-setting logs do not store values.
Temporary raw captures are created with owner-only permissions and removed on
success and failure paths.

Privacy is part of reliability: an error path that dumps a response or leaves a
world-readable temporary file is considered a functional failure.
