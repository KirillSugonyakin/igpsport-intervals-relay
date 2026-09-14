# Initial relay implementation plan

> **Historical artifact.** This records the design or implementation reasoning at the time it was written. For supported behavior, start with the public README and current guides.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a Docker Compose service that repeatedly syncs iGPSPORT Cloud activities to Intervals.icu via upstream `intervalssync`.

**Architecture:** A pinned upstream CLI is installed in the Docker image. A small shell runner validates runtime configuration, writes a private upstream env file, invokes `intervalssync check`, then loops over `intervalssync sync` with timestamped Docker logs.

**Tech Stack:** Docker Compose, Bash, Python 3.13 base image, pytest shell-level tests, upstream `jorge-huxley/intervalssync`.

**Spec:** [`../designs/2026-08-27-relay-to-intervals-design.md`](../designs/2026-08-27-relay-to-intervals-design.md)

## Global Constraints

- Scope is only `iGPSPORT Cloud -> Intervals.icu`.
- Do not implement Strava, RestOrTrain, Bryton, workouts, zones, UI, REST API, database, queues, Kubernetes, notifications, dashboards, or multi-user support.
- Pin upstream `intervalssync` to `v0.9.2` / `e959841c96952a03107a8e56e3372235523da1b0`.
- The private deployment env file is `relay.env`, copied from `.env.example`,
  and never committed.
- Docker Compose must use `restart: unless-stopped`.
- FIT files are initially retained under `./data/fits` by default.

---

### Task 1: Test the Wrapper Contract

**Files:**
- Create: `pytest.ini`
- Create: `tests/test_deploy_script.py`
- Create: `tests/test_sync_loop.py`

**Interfaces:**
- Consumes: desired command-line behavior from the design spec
- Produces: failing tests that drive `deploy.sh` and `scripts/sync-loop.sh`

- [x] **Step 1: Write failing tests**

Tests assert that `deploy.sh` follows the documented Compose deployment style
and that `scripts/sync-loop.sh` validates config, writes the upstream env file,
maps config to upstream flags, and keeps looping after sync failures.

- [x] **Step 2: Run tests to verify they fail**

Run: `pytest -q`

Expected: fail because `deploy.sh` and `scripts/sync-loop.sh` do not exist yet.

### Task 2: Implement Runtime and Deploy Files

**Files:**
- Create: `Dockerfile`
- Create: `docker-compose.yml`
- Create: `.env.example`
- Create: `.gitignore`
- Create: `deploy.sh`
- Create: `scripts/sync-loop.sh`
- Create: `data/fits/.gitkeep`

**Interfaces:**
- Consumes: tests from Task 1
- Produces: runnable Docker service and server deploy command

- [x] **Step 1: Implement minimal files**

`sync-loop.sh` must expose `RUN_ONCE=true` for tests/manual one-shot runs while defaulting to an infinite service loop.

- [x] **Step 2: Run tests to verify they pass**

Run: `pytest -q`

Expected: all tests pass.

### Task 3: Document Operations

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: runtime and deploy behavior from Task 2
- Produces: concise operational documentation

- [x] **Step 1: Document setup and deploy**

Document `relay.env`, `chmod 600 relay.env`, `docker compose --env-file relay.env up -d --build`, `./deploy.sh`, logs, manual sync, stop, update, FIT retention, duplicate prevention, troubleshooting, and pinned upstream upgrade.

- [x] **Step 2: Run documentation-adjacent checks**

Run: `docker compose --env-file .env.example config`

Expected: Compose config renders successfully.

### Task 4: Final Verification

**Files:**
- No new files

**Interfaces:**
- Consumes: complete implementation
- Produces: evidence for completion

- [x] **Step 1: Run full test suite**

Run: `pytest -q`

Expected: all tests pass.

- [x] **Step 2: Validate Compose**

Run: `docker compose --env-file .env.example config`

Expected: exit 0.

- [ ] **Step 3: Build Docker image**

Run: `docker compose --env-file .env.example build`

Expected: exit 0.
