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
Before enabling scheduling, use `export-coros-activities --dry-run` with an
explicit activity ID and date range to verify selection and the session.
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
read-only. Dry runs skip reauthorization.

The optional `docker-compose.netdata.yml` overlay and `netdata/coros-relay.conf`
provide host monitoring. Create `/var/lib/relay-to-intervals/metrics` with mode
0755, include the overlay in `COMPOSE_FILE`, and install
`scripts/coros_netdata.py` as `coros-relay.plugin` in Netdata's `plugins.d`.
Install the alert configuration in `health.d`. The collector reads only the
status, timing, and aggregate counters in the local snapshot.

## Upload verification

Supported independent-recorded rides first use the original FIT. A confirmed
rejection can permit one compatibility attempt after the destination is checked.
Eligible Concept2 virtual rows use the Intervals.icu generated FIT. Other
rowing and Nordic ski imports remain held for verification. A nearby ambiguous
activity, unknown registration result, or missing import evidence keeps the
activity pending. Preserve the ledger when changing the session or upgrading.
