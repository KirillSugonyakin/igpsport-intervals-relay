# Reusable release and migration checklist

Status: current public guidance derived from earlier release acceptance work.

This checklist deliberately contains no hostnames, accounts, live values, or
private revision evidence. Adapt commands to your own private deployment
environment.

## Before merging

- Review the runtime and dependency diff, including generated request bodies,
  mapping migrations, log output, and error paths.
- Confirm new tests use synthetic fixtures and make no live API calls.
- Run the complete offline test suite and Bash syntax checks.
- Build the image with `.env.example` or another placeholder-only file.
- Run the offline image smoke test.
- Review the Docker build context for credentials, state, FIT files, logs, and
  agent working directories.
- Confirm current docs distinguish implemented behavior from future plans.

## Before state-changing deployment

- Choose the exact reviewed commit and immutable upstream dependency revision.
- Stop the service briefly if a consistent mapping/state snapshot is required.
- Back up SQLite and upstream configuration together to private local storage.
- Verify that the backup does not include credentials or raw activity files
  unless those are intentionally protected.
- Record a rollback procedure that restarts the existing image and preserves
  newly created remote mappings.

Do not restore stale mappings after new uploads without reconciliation. That can
cause duplicate activities or workouts.

## Deployment acceptance

- Require a fast-forward-only source update.
- Rebuild and force recreation of the container.
- Confirm the running process belongs to the new container session.
- Wait for Docker health to become healthy.
- Confirm every enabled mode has completed successfully in the new session.
- Confirm the container has not restarted unexpectedly.
- Inspect only sanitized counters and status codes.

A successful pull, build, container start, or upstream check is necessary but
not sufficient. Acceptance requires a complete successful operational cycle.

## Feature-specific checks

For activity idempotency:

- a known external identity skips download and upload;
- a content-deduplicated upload becomes a durable linked mapping; and
- discovery errors fail before FIT download.

For planned workouts:

- a new structured workout is created once;
- an edit updates the same safely identified workout;
- manual in-window deletion recreates unless `[skip-igp]` is present;
- ambiguity causes no write; and
- a complete remote observation is required for mapping cleanup.

For rider settings:

- dry-run exposes no values unless explicitly requested;
- missing source fields preserve destination fields;
- unsupported zone models fail closed;
- changed groups are read back exactly;
- an unchanged second run sends no mutation; and
- scheduled logs contain counters only.

For COROS export:

- exercise pending imports, uncertain matches and type edits with synthetic data
- verify the targeted dry run leaves the ledger and session unchanged
- preserve account binding and delivery history during session rotation
- check that login secrets stay read-only and metrics contain only status and counts

## Public-release checks

- Select a committed public release tag explicitly.
- Export into an empty staging directory.
- Confirm only allowlisted runtime files and curated `public/docs` appear.
- Scan filenames and contents for credentials, private paths, personal email,
  IDs, raw data, state files, and private infrastructure.
- Validate relative Markdown links and code-block structure.
- Review the complete diff against the public default branch.
- Push manually, then verify the remote revision and repository visibility.
