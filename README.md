# iGPSPORT Intervals Relay

A self-hosted Docker service for cyclists who use both iGPSPORT and
[Intervals.icu](https://intervals.icu/). It moves activities, planned workouts,
and selected rider settings between the two services without requiring a third
cloud account or a continuously running desktop application.

```text
iGPSPORT activities  -> Intervals.icu
iGPSPORT workouts    <- Intervals.icu
iGPSPORT rider data  <- Intervals.icu
COROS activities     <- Intervals.icu
```

The relay can:

- download original FIT activities from iGPSPORT Cloud and upload them to
  Intervals.icu;
- publish upcoming structured Intervals.icu workouts as iGPSPORT custom
  workouts, then update or recreate them when appropriate;
- optionally copy supported cycling profile values from Intervals.icu to
  iGPSPORT and verify the result;
- optionally deliver eligible completed Intervals.icu activities to COROS; and
- run all enabled jobs on independent schedules while exposing container
  health and privacy-conscious status logs.

Intervals.icu is the source of truth for planned workouts and rider settings.
iGPSPORT is the source of truth for recorded activities. The relay does not
analyse training, calculate thresholds, prescribe zones, or automatically
delete remote workouts.

This is an independent project and is not affiliated with iGPSPORT or
Intervals.icu.

## How it works

The container installs a reviewed, commit-pinned
[`intervalssync`](https://github.com/KirillSugonyakin/intervalssync) fork and
runs a thin scheduling and reliability layer around it. On startup the relay
checks required local settings. Each enabled mode runs immediately, authenticates
with its services during operation and repeats on its own cadence.

```text
Docker Compose
    |
    +-- sync-activities ------ original FIT files ------> Intervals.icu
    +-- upload-workouts ------ structured workouts <---- Intervals.icu
    +-- sync-rider-settings -- cycling profile data <--- Intervals.icu
    |
    +-- export-coros-activities -- completed FIT files -> COROS
    |
    +-- local FIT retention, sanitized SQLite state, health and status logs
```

Temporary network or API failures are recorded as fixed status codes and
retried on the next due cycle. Raw upstream responses, workout documents,
credentials, and rider values are not written to normal logs.

## Quick start

Requirements:

- Docker with Docker Compose;
- an iGPSPORT Cloud account; and
- an Intervals.icu account and API key from **Settings -> Developer**.

Clone the repository and create a private environment file:

```bash
git clone https://github.com/KirillSugonyakin/igpsport-intervals-relay.git
cd igpsport-intervals-relay
cp .env.example relay.env
chmod 600 relay.env
```

Set these required values in `relay.env`:

```dotenv
INTERVALSSYNC_IGPSPORT_USER=you@example.com
INTERVALSSYNC_IGPSPORT_PASSWORD=your_igpsport_password
INTERVALSSYNC_INTERVALS_API_KEY=your_intervals_api_key
```

Then start the service:

```bash
ENV_FILE=relay.env docker compose --env-file relay.env up -d --build
ENV_FILE=relay.env docker compose --env-file relay.env logs -f relay
```

The example configuration enables activity import and planned-workout export.
Rider-settings sync and [COROS activity export](docs/guides/coros.md) are opt-in. See
[Configuration](docs/guides/configuration.md) before changing the defaults.

## What happens to your data

Credentials are passed to the container through your untracked environment
file. Persistent state is stored below the checkout:

```text
./data/fits   downloaded FIT files, when retention is enabled
./data/state  SQLite including the COROS ledger, upstream mappings and optional session
```

These directories can contain personal training data and must remain private.
Set `KEEP_FIT_FILES=false` if you do not want successfully uploaded FIT files
retained for debugging. The service limits Docker log rotation to approximately
10 MB and emits status summaries instead of raw API payloads.

## Guides

- [Documentation map](docs/README.md) — guides for people, references for
  integrators, and context for coding agents.
- [Configuration](docs/guides/configuration.md) — modes, schedules, timeouts, storage,
  and optional Compose overlays.
- [Activity and workout synchronization](docs/guides/synchronization.md) — duplicate
  prevention, workout updates, the `[skip-igp]` marker, and deletion behavior.
- [Rider-settings synchronization](docs/guides/rider-settings.md) — supported cycling
  fields, safe previews, transfer rules, and verification.
- [COROS activity export](docs/guides/coros.md) — session setup, scheduling,
  import reconciliation, and optional monitoring.
- [Operations and troubleshooting](docs/guides/operations.md) — running one cycle,
  health checks, logs, upgrades, backups, and development checks.
- [API reference](docs/reference/igpsport-intervals-api-reference.md) — official
  contracts, observed behavior, community findings, and known unknowns.
- [Rider-zone research](docs/research/rider-zone-conversion.md) — the exercise
  science and API reasoning behind the model-aware conversion.
- [Agent engineering guide](docs/agent-guide/engineering-guide.md) — durable
  invariants, safe extension rules, and a map of historical decisions.

## Scope and limitations

The project deliberately stays narrow. It provides no web UI, training
analysis, workout scoring, automatic threshold estimation, or connectors for
unrelated fitness platforms. `Ride` is currently the only supported sport for
rider-settings transfer. Planned-workout export covers a configurable upcoming
window, seven days by default.

## Security and contributing

Read [SECURITY.md](SECURITY.md) before reporting a vulnerability. Never put
credentials, FIT files, SQLite databases, raw API responses, workout text, or
real user identifiers in a public issue or pull request.

Contributions are welcome. Use synthetic fixtures and follow the safety and
test guidance in [AGENTS.md](AGENTS.md).

## License

MIT. See [LICENSE](LICENSE) and
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
