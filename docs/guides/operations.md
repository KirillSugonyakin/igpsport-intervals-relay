# Operations and troubleshooting

Docker logs and container health are the relay's operational interface. The
service is designed to stay running through temporary upstream failures and to
retry each mode on its independent cadence.

The commands below assume your private environment file is named `relay.env`.

## Start, inspect, and stop

```bash
ENV_FILE=relay.env docker compose --env-file relay.env up -d --build
ENV_FILE=relay.env docker compose --env-file relay.env ps
ENV_FILE=relay.env docker compose --env-file relay.env logs -f relay
ENV_FILE=relay.env docker compose --env-file relay.env down
```

Each cycle logs its mode, timing, validated counters, fixed failure code when
applicable, and next delay. Logs suppress raw upstream output, API payloads,
per-item identity mappings, descriptions, and rider values.

The Compose configuration rotates five 2 MB JSON log files, retaining about
10 MB in total.

## Validate configuration or run once

Check required local settings without running a sync. A successful check alone
cannot verify remote credentials.

```bash
ENV_FILE=relay.env docker compose --env-file relay.env run --rm -e CHECK_ONLY=true relay
```

Stop the scheduled relay before starting another writer against the same state.
Restart it afterwards. To run every configured mode once, use

```bash
ENV_FILE=relay.env docker compose --env-file relay.env run --rm -e RUN_ONCE=true relay
```

Run only planned-workout export once:

```bash
ENV_FILE=relay.env docker compose --env-file relay.env run --rm \
  -e RELAY_MODE= -e RELAY_MODES=upload-workouts \
  -e RIDER_SETTINGS_SYNC_ENABLED=false -e RUN_ONCE=true relay
```

With `RELAY_MODES`, a one-shot run executes every listed mode in order. If
automatic rider sync is enabled, it is appended and contributes to the
aggregate exit status.

## Health

The container health check reads a local atomic status file and makes no
network request. Health requires at least one completed successful scheduler
cycle from the current process. With multiple modes, the container remains
degraded until every enabled mode's latest run is successful; a successful
activity run cannot conceal a failed workout, rider-settings or COROS run.

Inspect the same check manually:

```bash
ENV_FILE=relay.env docker compose --env-file relay.env exec -T relay \
  python3 /app/scripts/relay_health.py check \
  --path /tmp/relay-health.json
```

An operation that exceeds its configured timeout is terminated and remains
health-critical for that mode until a later successful run.

## Persistent state and backups

The host paths `./data/fits` and `./data/state` are mounted into the container.
They are intentionally ignored by Git but may contain sensitive personal data.
Back them up only to private storage.

Before an upgrade that changes state formats, stop the service briefly and
make one consistent backup of both the SQLite database and the upstream
configuration below `./data/state`. Do not restore only one of them. Restoring
old mappings after new uploads can cause duplicates. Include the COROS delivery
ledger and protect any session and pending rotation files as credentials.

## Updating

Pull reviewed repository changes, rebuild, and force recreation so the running
container uses the new image:

```bash
git pull --ff-only
ENV_FILE=relay.env docker compose --env-file relay.env up -d --build \
  --remove-orphans --force-recreate
ENV_FILE=relay.env docker compose --env-file relay.env ps
```

Do not treat a successful image build as a completed upgrade. Wait for the
container to become healthy and confirm that a complete synchronization cycle
has succeeded.

The included `deploy.sh` automates a fast-forward pull, rebuild, recreation,
and health verification for a server checkout. The script's compatibility
default is `prod.env`; set `ENV_FILE=relay.env` when following this guide's
safer neutral file name:

```bash
ENV_FILE=relay.env ./deploy.sh
```

## Troubleshooting

Show recent status without exposing the environment file:

```bash
ENV_FILE=relay.env docker compose --env-file relay.env ps
ENV_FILE=relay.env docker compose --env-file relay.env logs --tail 100 relay
```

Common checks:

- confirm that the environment file exists and is readable only by its owner;
- verify that `INTERVALSSYNC_IGPSPORT_REGION` matches the account registration
  region;
- replace an expired Intervals.icu API key;
- confirm that the host can reach both cloud services;
- check whether one mode exceeded its configured timeout; and
- inspect free disk space if FIT retention is enabled.

A failed recurring cycle does not normally stop the container. Correct the
underlying account, network, or configuration issue and the scheduler will
retry. Avoid posting complete logs publicly until you have checked them for
personal identifiers.

## Development checks

Install development requirements in an isolated Python environment, then run:

```bash
python -m pytest -q
for script in deploy.sh scripts/*.sh; do bash -n "$script" || exit 1; done
```

The offline suite uses synthetic fixtures and fake upstream responses. Changes
to Docker or Compose files should also be checked by building the image and
reviewing the generated build context for secrets or local data.
