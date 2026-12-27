# Architecture

Status: current implemented design.

## Purpose and boundaries

The relay connects iGPSPORT and Intervals.icu and can deliver completed activities to COROS.

```text
iGPSPORT activities  -> Intervals.icu
iGPSPORT workouts    <- Intervals.icu
iGPSPORT rider data  <- Intervals.icu
COROS activities     <- Intervals.icu
```

iGPSPORT owns recorded activities. Intervals.icu owns planned workouts and the
cycling profile values selected for transfer. The relay schedules, transfers,
verifies, and records operational status. It does not analyse training,
calculate thresholds, score workouts, or prescribe zones.

## Thin wrapper

The Docker image installs a reviewed `intervalssync` fork pinned by a full Git
commit. That dependency owns the service-specific authentication, request
formats, FIT transfer, workout conversion, and profile mutation. This
repository wraps it with:

- strict environment validation;
- independent recurring schedules and operation deadlines;
- sanitized output parsing and status codes;
- local health state;
- workout observation and lifecycle diagnostics;
- persistent volumes and deployment verification; and
- offline integration tests with a fake upstream executable.

Keeping this boundary narrow avoids maintaining a second unofficial iGPSPORT
client. A dependency update is therefore a product change: review its API
calls, JSON result contract, mapping migrations, and privacy behavior before
changing the pinned commit.

## Runtime sequence

At startup the shell supervisor:

1. creates an owner-only upstream environment file;
2. validates modes, intervals, timeouts, paths, and rider field selectors;
3. checks required local settings with `intervalssync check`;
4. executes each configured mode immediately, in configured order;
5. records a sanitized result and updates local health; and
6. sleeps until the next mode is due.

Each mode has an independent cadence. Rider-settings failures use a shorter
retry interval. Operation processes run with hard deadlines so a hung API call
cannot leave health permanently in a running state.

## Storage

Docker mounts `/data/fits` and `/data/state` from the checkout. The former is
optional retained source data. Keep the following persistent state together in private backups.

- upstream configuration is authoritative for activity/workout identities and
  export fingerprints;
- relay SQLite is a sanitized operational mirror for run summaries,
  workout observations and advisory actions. It also owns the COROS delivery ledger.
- the optional COROS session and rotation checkpoint are credentials.

Keep all three out of Git. See [COROS activity export](../guides/coros.md).

## Operational interface

Docker logs contain counters, durations, stable status codes, and next-run
timing. Raw stdout, stderr, API responses, per-item mappings, descriptions, and
rider values are suppressed. Docker health reads a local atomic JSON document
and makes no upstream request.

This makes status useful for unattended operation while limiting accidental
data disclosure through routine logs.
