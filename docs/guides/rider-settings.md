# Rider-settings synchronization

The optional rider-settings path copies supported cycling profile values from
Intervals.icu to iGPSPORT. Intervals.icu owns the values; the relay transfers
them, reads the affected iGPSPORT settings back, and verifies the result.

It does not calculate FTP, estimate thresholds, analyse performance, score
training, or prescribe zones. Missing source values leave the corresponding
iGPSPORT values unchanged.

## Supported scope

Only the `Ride` sport is supported. The available field selectors are:

```text
ftp, power_zones, max_hr, lthr, hr_zones,
resting_hr, weight, height, birth_date, sex
```

Leave `RIDER_SETTINGS_SYNC_FIELDS` empty to transfer every supported field, or
provide a comma-separated subset:

```dotenv
RIDER_SETTINGS_SYNC_FIELDS=hr_zones,power_zones,weight
```

Required dependent fields are included automatically. Unknown zone schemes
fail closed rather than being converted heuristically.

Recognized Friel cycling heart-rate zones are transferred to iGPSPORT's LTHR
mode. Recognized Coggan power zones retain seven rows and use the transferred
FTP. The relay preserves destination-specific terminal boundaries where
required instead of inventing values.

## Preview without changes

After the container is running, preview an all-field transfer without writes:

```bash
ENV_FILE=relay.env docker compose --env-file relay.env exec -T relay intervalssync \
  sync-rider-settings --env-file /tmp/intervalssync.env \
  --sport Ride --dry-run --json
```

To explicitly inspect selected values during a manual preview:

```bash
ENV_FILE=relay.env docker compose --env-file relay.env exec -T relay intervalssync \
  sync-rider-settings --env-file /tmp/intervalssync.env \
  --sport Ride --fields hr_zones,power_zones \
  --dry-run --show-values --json
```

`--show-values` requires `--dry-run`. The scheduler never enables it. Normal
logs and SQLite state retain counters and status codes, not rider values.

## Run manually

Automatic rider synchronization is disabled by default. Stop the scheduled
relay before this manual write and restart it afterwards.

```bash
ENV_FILE=relay.env docker compose --env-file relay.env run --rm \
  -e RELAY_MODE= -e RELAY_MODES=sync-rider-settings \
  -e RIDER_SETTINGS_SYNC_ENABLED=false -e RUN_ONCE=true relay
```

On success, each changed endpoint group has been read back and verified. A
second run with unchanged inputs performs no update.

## Enable the daily schedule

Set:

```dotenv
RIDER_SETTINGS_SYNC_ENABLED=true
RIDER_SETTINGS_SYNC_SPORT=Ride
RIDER_SETTINGS_SYNC_INTERVAL_SECONDS=86400
RIDER_SETTINGS_SYNC_RETRY_SECONDS=1800
```

The mode runs immediately after startup, then daily after success. A failure is
retried after the shorter retry interval and remains health-critical until a
later rider-settings run succeeds.

The older upstream `sync-zones` command remains an explicit manual operation.
The relay does not schedule it.
