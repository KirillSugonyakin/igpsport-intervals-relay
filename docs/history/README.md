# Historical designs and implementation plans

These files preserve the reasoning that produced the relay: initial wrapping,
stateful workout export, lifecycle observations, reliability hardening, workout
refresh, and rider-settings transfer.

They are published because implementation history helps people and coding
agents understand tradeoffs, recover discarded alternatives, and build better
tests. They are sanitized to remove private environment details and personal
data.

Historical artifacts are not current instructions or an unfinished backlog.
Some contain old defaults, dependency revisions, proposed markers, or steps
that were later superseded. Begin with the [current guides](../README.md),
[architecture](../design/architecture.md), and
[state/reliability model](../design/state-and-reliability.md).

## Designs

- [Initial relay design](designs/2026-08-27-relay-to-intervals-design.md)
- [Reliability increment design](designs/2026-09-08-relay-reliability-design.md)

## Implementation plans

- [Initial relay](plans/2026-08-27-relay-to-intervals.md)
- [Stateful workout synchronization](plans/2026-09-07-stateful-workout-sync.md)
- [Workout lifecycle synchronization](plans/2026-09-07-workout-lifecycle-sync.md)
- [Reliability increment](plans/2026-09-08-relay-reliability-increment.md)
- [Workout refresh increment](plans/2026-09-09-workout-refresh-increment.md)
- [Rider-settings synchronization](plans/2026-09-10-rider-settings-sync-increment.md)

The public knowledge-base migration plan itself remains under
`docs/superpowers/plans` as an agentic maintenance artifact.
