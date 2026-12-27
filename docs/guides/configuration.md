# Configuration

The relay reads credentials and behavior settings from an environment file
supplied to Docker Compose. Copy `.env.example` to `relay.env`, keep it outside
version control, and restrict its permissions.

```bash
cp .env.example relay.env
chmod 600 relay.env
```

Use `ENV_FILE=relay.env` to select the service's environment file (default
`prod.env`) and `docker compose --env-file relay.env` for Compose interpolation,
including `COMPOSE_FILE` and the host secret path. Use both in the same command.

## Required account settings

| Variable | Purpose |
| --- | --- |
| `INTERVALSSYNC_IGPSPORT_USER` | iGPSPORT Cloud sign-in email. |
| `INTERVALSSYNC_IGPSPORT_PASSWORD` | iGPSPORT Cloud password. |
| `INTERVALSSYNC_INTERVALS_API_KEY` | API key from Intervals.icu **Settings -> Developer**. |
| `INTERVALSSYNC_IGPSPORT_REGION` | `international` by default; use `china` only for an account registered on `app.igpsport.cn`. |

Never commit the completed environment file or paste it into an issue.

## Enabled jobs

`RELAY_MODES` is a comma-separated list. Supported values are:

| Mode | Direction | Behavior |
| --- | --- | --- |
| `sync-activities` | iGPSPORT -> Intervals.icu | Downloads original FIT activities and uploads them to Intervals.icu. |
| `upload-workouts` | Intervals.icu -> iGPSPORT | Publishes structured workouts in the upcoming calendar window. |
| `sync-rider-settings` | Intervals.icu -> iGPSPORT | Transfers and verifies supported cycling profile fields. |
| `export-coros-activities` | Intervals.icu -> COROS | Exports eligible completed activities and verifies delivery. |

The configured order is preserved. Empty, duplicate, or unknown entries stop
startup with a configuration error. Each mode runs once immediately after the
container starts.

The recommended general configuration is:

```dotenv
RELAY_MODES=sync-activities,upload-workouts
ACTIVITY_SYNC_INTERVAL_SECONDS=600
WORKOUT_SYNC_INTERVAL_SECONDS=1800
```

Automatic rider-settings sync is independently opt-in. Setting
`RIDER_SETTINGS_SYNC_ENABLED=true` appends that mode exactly once, even if it
is already listed in `RELAY_MODES`.

For backward compatibility, a single `RELAY_MODE` and
`SYNC_INTERVAL_SECONDS` can be used instead. Do not define both `RELAY_MODE`
and `RELAY_MODES`.

## Activity settings

| Variable | Default | Meaning |
| --- | ---: | --- |
| `ACTIVITY_SYNC_INTERVAL_SECONDS` | `600` | Seconds between successful activity runs. |
| `ACTIVITY_SYNC_TIMEOUT_SECONDS` | `300` | Hard deadline for one activity operation. |
| `MAX_ACTIVITIES` | `10` | Maximum activities requested by an upstream run. |
| `KEEP_FIT_FILES` | `true` | Retain downloaded FIT files after successful upload. |
| `FIT_DOWNLOAD_DIR` | `/data/fits` | FIT directory inside the container. |
| `ACTIVITY_TYPE` | empty | Optional Intervals.icu type forced onto every uploaded activity. |

Leave `ACTIVITY_TYPE` empty to preserve normal FIT import behavior. A global
value such as `Ride`, `MountainBikeRide`, `GravelRide`, or `VirtualRide` is
useful only when every uploaded activity should receive the same type.

## Planned-workout settings

| Variable | Default | Meaning |
| --- | ---: | --- |
| `WORKOUT_SYNC_INTERVAL_SECONDS` | `1800` | Seconds between planned-workout runs. |
| `WORKOUT_SYNC_TIMEOUT_SECONDS` | `300` | Deadline shared by collection, upload, observation, and reconciliation. |
| `WORKOUT_DAYS_AHEAD` | `7` | Upcoming calendar window, including today. |
| `WORKOUT_DELETE_GRACE_CYCLES` | `2` | Successful missing-event observations before diagnostic mapping cleanup becomes eligible; minimum `1`. |

The relay never automatically deletes an iGPSPORT workout. The grace setting
affects diagnostic lifecycle state and mapping maintenance, not remote deletion.
See [Activity and workout synchronization](synchronization.md).

## Rider-settings options

| Variable | Default | Meaning |
| --- | ---: | --- |
| `RIDER_SETTINGS_SYNC_ENABLED` | `false` | Append automatic rider synchronization to the configured modes. |
| `RIDER_SETTINGS_SYNC_SPORT` | `Ride` | Sport whose settings are transferred; only `Ride` is supported. |
| `RIDER_SETTINGS_SYNC_FIELDS` | empty | Comma-separated subset of supported fields; empty means all. |
| `RIDER_SETTINGS_SYNC_INTERVAL_SECONDS` | `86400` | Delay after a successful rider-settings run. |
| `RIDER_SETTINGS_SYNC_RETRY_SECONDS` | `1800` | Delay after a failed rider-settings run. |
| `RIDER_SETTINGS_SYNC_TIMEOUT_SECONDS` | `120` | Hard deadline for one rider-settings operation. |

Supported field names are `ftp`, `power_zones`, `max_hr`, `lthr`, `hr_zones`,
`resting_hr`, `weight`, `height`, `birth_date`, and `sex`. Zone dependencies
are expanded automatically. Details are in [Rider settings](rider-settings.md).

## COROS export

Follow the [COROS activity export guide](coros.md) before scheduling this job.

| Variable | Default | Meaning |
| --- | --- | --- |
| `COROS_EXPORT_START_DATE` | unset | Required for scheduling. Use `YYYY-MM-DD` no later than today in UTC. |
| `COROS_EXPORT_INTERVAL_SECONDS` | `1800` | Delay between exports. |
| `COROS_EXPORT_TIMEOUT_SECONDS` | `180` | Deadline for one export. |
| `COROS_EXPORT_LIMIT` | `1` | Maximum registrations per cycle. |
| `COROS_SESSION_FILE` | `$STATE_DIR/coros-session.json` | Private session inside the container. |
| `COROS_AUTO_REFRESH` | `false` | Enable renewal using enrolled refresh cookies. |
| `COROS_AUTO_REAUTH` | `false` | Enable password reauthorization after rejection. Takes precedence over cookie refresh. |
| `COROS_LOGIN_SECRET_PATH` | unset | Host file required by the auth overlay, mounted at `/run/secrets/coros_login`. |
| `COROS_METRICS_FILE` | unset | Aggregate status snapshot. The Netdata overlay sets `/data/metrics/coros.json`. |

## State and health

| Variable | Default | Meaning |
| --- | --- | --- |
| `STATE_DIR` | `/data/state` | Persistent state directory inside the container. |
| `SQLITE_DB_PATH` | `/data/state/relay.db` | Sanitized operational database. |

Use positive whole numbers. The scheduler accepts zero for activity and workout
intervals (immediately due again) and clamps the workout observation window
to at least one date. Timeouts, rider intervals, deletion grace and the enabled
COROS interval and registration limit must be at least one. A timeout ends the operation with
`operation_timeout`; the scheduler remains alive and retries that mode later.

The upstream configuration stored below `/data/state` is authoritative for
iGPSPORT activity and workout identities. SQLite stores summaries, lifecycle
diagnostics and the COROS delivery ledger. Back up both together.

See [operations](operations.md) for `CHECK_ONLY` and `RUN_ONCE` (both default
to `false`). The deployment script waits up to 600 seconds for verification
and polls every 5 seconds by default. Override these with
`DEPLOY_VERIFY_TIMEOUT_SECONDS` and `DEPLOY_VERIFY_POLL_SECONDS` on the host.
