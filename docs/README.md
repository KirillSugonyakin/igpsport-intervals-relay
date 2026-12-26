# Documentation map

This knowledge base explains not only how to run the relay, but why it behaves
as it does. It is written for cyclists, maintainers, integrators, and coding
agents.

## Start here

- [Configuration](guides/configuration.md)
- [Activity and workout synchronization](guides/synchronization.md)
- [Rider-settings synchronization](guides/rider-settings.md)
- [COROS activity export](guides/coros.md)
- [Operations and troubleshooting](guides/operations.md)

These guides describe current supported behavior. When they disagree with a
historical document, the guides and shipped tests take precedence.

## Architecture and engineering

- [Architecture](design/architecture.md) explains the thin-wrapper design,
  dependency boundary, scheduler, and data flows.
- [State and reliability](design/state-and-reliability.md) explains identity,
  observations, lifecycle decisions, health, privacy, and failure handling.
- [Public knowledge-base design](design/public-knowledge-base.md) explains what
  is published and how private context is excluded.
- [Engineering guide for agents](agent-guide/engineering-guide.md) provides the
  invariants and reading order for safe changes.
- [Release checklist](agent-guide/release-checklist.md) provides reusable
  preflight, migration, rollback, and acceptance gates.

## API and research

- [iGPSPORT Cloud and Intervals.icu API reference](reference/igpsport-intervals-api-reference.md)
  separates official contracts, observed behavior, community findings, and
  inference.
- [Integration capability study](research/integration-capability-study.md)
  records the options considered beyond the original activity relay.
- [Rider-zone conversion research](research/rider-zone-conversion.md) explains
  why arbitrary zone-count conversion is unsafe and documents the supported
  Friel and Coggan transformations.

External APIs and scientific interpretation can evolve. Follow the evidence
labels, source dates, and known-unknown sections, then re-verify changing
contracts before implementing a new write path.

## Historical artifacts

[Historical designs and plans](history/README.md) preserve implementation
reasoning and task decomposition for other maintainers and agents. They are
valuable context, but may contain commands, defaults, or proposed behaviors
that were later replaced. Every historical file carries a warning banner.

## Privacy boundary

All examples are synthetic. This repository intentionally excludes credentials,
private hosts and paths, raw API captures, live athlete values, FIT activities,
workout descriptions, SQLite databases, and deployment evidence. Please keep
new documentation within the same boundary.
