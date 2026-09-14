# Initial relay design

> **Historical artifact.** This records the design or implementation reasoning at the time it was written. For supported behavior, start with the public README and current guides.

## Goal

Build a small Docker Compose service that repeatedly syncs recent iGPSPORT Cloud cycling activities into Intervals.icu using original FIT files through upstream `jorge-huxley/intervalssync`.

## Scope

This project only implements `iGPSPORT Cloud -> Intervals.icu`. It does not add Strava, RestOrTrain, Bryton, workouts, zones, a UI, an API, a database, queues, notifications, or monitoring infrastructure.

## Upstream Dependency

Use upstream `intervalssync` as the transfer engine. The current stable release is `v0.9.2` at commit `e959841c96952a03107a8e56e3372235523da1b0`. PyPI has no `intervalssync` package, so the Docker image installs from that pinned Git tag/commit. Upstream is MIT licensed.

Relevant verified upstream CLI behavior:

- `intervalssync check --env-file PATH --json`
- `intervalssync sync --env-file PATH --json --max-activities N --download-dir PATH [--keep-files]`
- iGPSPORT credentials: `INTERVALSSYNC_IGPSPORT_USER`, `INTERVALSSYNC_IGPSPORT_PASSWORD`, optional `INTERVALSSYNC_IGPSPORT_REGION`
- Intervals.icu credential: `INTERVALSSYNC_INTERVALS_API_KEY`
- JSON result goes to stdout; progress goes to stderr
- exit `0` means success, `1` sync error, `2` missing credentials/config
- duplicate prevention uses Intervals.icu `external_id` values like `igpsport_{ride_id}`

## Deployment Style

Use a conventional single-host Docker Compose deployment:

- the private deployment env file is `relay.env`
- `deploy.sh` runs on the server, performs `git pull --ff-only`, verifies the env file exists, then runs `docker compose --env-file "$ENV_FILE" up -d --build --remove-orphans`
- `ENV_FILE="${ENV_FILE:-relay.env}"` can override the env file
- Compose uses `env_file: - ${ENV_FILE:-relay.env}`
- deployment secrets live only on the host in `relay.env`

Deployment authentication is operator-owned and remains outside the repository.

## Runtime Design

The container entrypoint is a thin shell runner:

1. validate required runtime environment variables without printing values
2. write a private temporary upstream `.env` file inside the container because upstream reads credentials from `--env-file`
3. run `intervalssync check --env-file ... --json` once at startup and fail fast if required configuration is missing
4. run `intervalssync sync --env-file ... --json --max-activities "$MAX_ACTIVITIES" --download-dir "$FIT_DOWNLOAD_DIR"`
5. add `--keep-files` when `KEEP_FIT_FILES=true`
6. log timestamped cycle start/result/duration/next-run messages to Docker logs
7. continue after sync failures and retry on the next cycle

Defaults:

- `SYNC_INTERVAL_SECONDS=600`
- `MAX_ACTIVITIES=10`
- `KEEP_FIT_FILES=true`
- `FIT_DOWNLOAD_DIR=/data/fits`

Compose mounts `./data/fits:/data/fits` so retained FIT files persist across container restarts.

## Error Handling

Missing required config fails startup. A failed sync cycle logs the upstream exit code, progress stderr, JSON result if available, duration, and next retry time, then sleeps and continues. Credentials are never printed.

## Testing

Tests use a fake `intervalssync` executable and never call live iGPSPORT or Intervals.icu accounts. They cover:

- deploy script uses `relay.env`, `ENV_FILE`, and Compose `--env-file`
- missing runtime config fails startup
- startup validation invokes upstream `check`
- sync command includes JSON, max activities, download directory, and keep-files mapping
- a failed sync cycle does not kill the loop

Verification also includes `docker compose config` and a real Docker image build.
