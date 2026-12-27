# COROS activity export

The optional `export-coros-activities` mode delivers eligible completed
Intervals.icu activities to COROS Training Hub. It verifies the original FIT's
recorder provenance, tracks delivery in SQLite, and checks the COROS result
before marking an activity delivered. Pending jobs and uncertain matches are
reconciled before another upload.

## Setup and scheduling

Sign in to Training Hub and complete MFA if prompted. Run the pinned
`intervalssync` CLI's authorization command from the relay container and enter
the access token at its hidden prompt. Replace `eu` with `en` if that is the
account's region.

```bash
ENV_FILE=relay.env docker compose --env-file relay.env exec -it relay \
  intervalssync authorize-coros --region eu --session-file /data/state/coros-session.json
```

The session is a credential. Keep the state directory private and keep its
SQLite ledger together with the upstream identity mappings in recovery backups.
With the relay running and its database initialized, set `DAY` to the activity
date (`YYYY-MM-DD`) and `ACTIVITY_ID` to its Intervals.icu ID in your shell.
Run a targeted preview before enabling scheduling.

```bash
ENV_FILE=relay.env docker compose --env-file relay.env exec -T relay \
  intervalssync export-coros-activities --env-file /tmp/intervalssync.env \
  --db-path /data/state/relay.db --session-file /data/state/coros-session.json \
  --oldest "$DAY" --newest "$DAY" --activity-id "$ACTIVITY_ID" --dry-run --json
```

The preview reads both services and opens the ledger read-only. Date ranges
are inclusive and limited to 31 days. Keep the output private.

Append `export-coros-activities` to `RELAY_MODES` and set
`COROS_EXPORT_START_DATE` to an explicit UTC date. The default cycle runs every
30 minutes, scans the most recent seven calendar days bounded by that date,
and registers at most one upload per cycle.

## Reauthorization and monitoring

For remembered-session renewal, authorize again with `--refresh-cookies` and
enable `COROS_AUTO_REFRESH`. Password reauthorization is separate and takes
precedence when enabled. Add `docker-compose.coros-auth.yml` to `COMPOSE_FILE`,
enable `COROS_AUTO_REAUTH`, and point `COROS_LOGIN_SECRET_PATH` at a private,
mode-0600 JSON file with `email` and `password` fields. The overlay mounts it
read-only at `/run/secrets/coros_login`. Keep the file outside the checkout.
Dry runs skip reauthorization. Preserve the same account and any pending
session rotation file. Respect the provider retry delay after rate limiting.

The optional `docker-compose.netdata.yml` overlay and `netdata/coros-relay.conf`
provide host monitoring. Create `/var/lib/relay-to-intervals/metrics` with mode
0755, include the overlay in `COMPOSE_FILE`, and install
`scripts/coros_netdata.py` as `coros-relay.plugin` in Netdata's `plugins.d`.
Install the alert configuration in `health.d`. The collector reads only the
status, timing, and aggregate counters in the local snapshot.

## Upload verification

Supported independently recorded rides first use the original FIT. A confirmed
rejection can permit one compatibility attempt after the destination is checked.
Eligible Concept2 virtual rows use the Intervals.icu generated FIT. Other
rowing and Nordic ski imports remain held for verification. A nearby ambiguous
activity, unknown registration result, or missing import evidence keeps the
activity pending. Preserve the ledger when changing the session or upgrading.

A change to the activity type in COROS alone does not trigger a new upload.
For a suspected duplicate, keep the destination classification intact and
compare the targeted preview with a complete destination listing. Resolve
uncertain matches before retrying.
