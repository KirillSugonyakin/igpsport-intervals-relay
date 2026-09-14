# iGPSPORT Cloud and Intervals.icu integration capability study

> **Research document.** Evidence and external APIs can change. Re-verify current service contracts before implementing against these findings.

Date: 2026-09-07

> **Historical spike — partially superseded.** This document records the state
> observed on 2026-09-07. Planned-workout refresh and selective rider-settings
> sync were implemented later. Use the current
> [API reference](../reference/igpsport-intervals-api-reference.md),
> [rider-zone research](rider-zone-conversion.md), and
> [README](../../README.md) for supported behavior. Statements below labelled
> “current,” including the `v0.9.3` pin and manual/future profile-sync advice,
> are historical rather than present-day operating instructions.

## Question

What future integration paths are feasible between iGPSPORT Cloud and Intervals.icu beyond the current `iGPSPORT Cloud -> Intervals.icu` activity relay? In particular: import/export/sync of planned workouts, comments, marks/tags, profile data, and completed workouts.

## Sources Checked

- Intervals.icu Open API feature page: <https://www.intervals.icu/features/open-api/>
- Intervals.icu OpenAPI JSON: <https://intervals.icu/api/v1/docs>
- Intervals.icu API forum guide: <https://forum.intervals.icu/t/api-access-to-intervals-icu/609>
- Intervals.icu integration cookbook: <https://forum.intervals.icu/t/intervals-icu-api-integration-cookbook/80090>
- Intervals.icu iGPSPORT integration request thread: <https://forum.intervals.icu/t/request-to-add-igpsport-integration/91944>
- Intervals Sync upstream project/forum: <https://forum.intervals.icu/t/intervals-icu-sync-tools-free-and-open-source/130444>
- Upstream source inspected locally from `jorge-huxley/intervalssync`, current tag `v0.9.3`.
- iGPSPORT Open Platform page: <https://www.igpsport.com/support/app/openapi>

Observed-behavior checks used a privately controlled test account. Only
capability booleans and response shapes were retained; credentials, tokens,
identifiers, names, values, payloads, and signed URLs were discarded.

## Relay Baseline at the Time of the Spike

This repo pins `jorge-huxley/intervalssync` at `v0.9.3` and wraps:

```text
iGPSPORT activity list -> FIT URL -> FIT download -> Intervals.icu activity upload
Intervals.icu planned workouts -> iGPSPORT custom workouts
```

Current upstream source and docs expose these relevant CLI flows:

- `intervalssync upload-workouts`: Intervals.icu planned workouts -> iGPSPORT custom workouts, and Bryton.
- `intervalssync sync-zones`: Intervals.icu FTP/LTHR/max HR/weight/power zones/HR zones -> iGPSPORT profile.
- `intervalssync sync --activity-type`: set Intervals.icu activity sport type after FIT upload.
- `intervalssync sync --force-resync`: force activity re-upload.

## Sanitized observed-behavior summary

Read-oriented checks confirmed that the following surfaces were reachable at
the time of research:

- iGPSPORT login works for the configured account and region.
- iGPSPORT activity listing works and returns recent activity rows.
- iGPSPORT activity detail returns a FIT URL.
- iGPSPORT fallback FIT download URL endpoint works.
- iGPSPORT custom workout list endpoint works.
- iGPSPORT profile interval/zone endpoint works.
- Intervals.icu API key can read athlete metadata.
- Intervals.icu API key can list activities.
- Intervals.icu activity messages endpoint works.
- Intervals.icu workout calendar event query works with `category=WORKOUT&resolve=true`.
- Intervals.icu sport settings endpoint works and returns power/HR zones.
- Intervals.icu activity/workout tag endpoints were reachable.

## Can Use

### Completed Activities: iGPSPORT -> Intervals.icu

Feasible and already implemented.

iGPSPORT side:

- Password login against regional iGPSPORT API.
- Activity list via `queryMyActivity`.
- FIT URL via `queryActivityDetail/{ride_id}` or `getDownloadUrl/{ride_id}`.
- Original FIT download from object storage.

Intervals side:

- `POST /api/v1/athlete/0/activities` with FIT/TCX/GPX/ZIP/GZ.
- `external_id=igpsport_{ride_id}` for duplicate prevention.
- `PUT /api/v1/activity/{id}` to set activity type after upload.
- `GET /api/v1/athlete/0/activities` to detect existing `external_id`s.

Recommended next step: update the Docker pin to upstream `v0.9.3`, then expose `--activity-type` and `--force-resync` through env vars if useful.

### Planned Workouts: Intervals.icu -> iGPSPORT

Feasible and implemented as the `RELAY_MODE=upload-workouts` daemon path.

Intervals side:

- `GET /api/v1/athlete/0/events?category=WORKOUT&resolve=true&oldest=...&newest=...` returns resolved planned workout events with `workout_doc`.
- OpenAPI also exposes workout/event CRUD, bulk events, workout download endpoints, and workout library endpoints.

iGPSPORT side:

- `GET /service/mobile/api/WorkOut/CustomWorkout` lists custom workouts.
- `POST /service/mobile/api/WorkOut/EditCustomWorkOut` creates or updates a custom workout.
- Upstream maps Intervals `workout_doc.steps` to iGPSPORT JSON workout structure.

Important implementation detail: upstream tracks `Intervals event id -> iGPSPORT workout id` in GUI/CLI config. This repo persists that config under `/data/state/xdg-config` and stores a separate sanitized SQLite lifecycle view under `/data/state/relay.db`.

The current relay snapshots upcoming Intervals calendar events before upload,
records confirmed upload mappings, collects current iGPSPORT custom-workout IDs
after upload, and writes lifecycle decisions to `workout_remote_state`. It does
not automatically delete remote iGPSPORT workouts. `[skip-igp]` is the only
control marker and suppresses create, update, and in-window recreation.

### Profile / Zones: Intervals.icu -> iGPSPORT

Feasible and now implemented as the selective `sync-rider-settings` path. The
legacy `sync-zones` command remains an explicit manual operation.

Intervals side:

- `GET /api/v1/athlete/0/sport-settings/Ride`.
- `GET /api/v1/athlete/0` for athlete weight.

iGPSPORT side:

- `GET /service/mobile/api/v2/User/UserIntervalInfo`.
- `POST /service/mobile/api/User/UpdatePersonalIntervalInfo`.
- `GET /service/mobile/api/User/UserInfo`.
- `POST /service/mobile/api/User/UpdatePersonalUserInfo` for weight.

The current implementation can transfer FTP, LTHR, maximum and resting HR,
weight, height, birth date, sex, power zones, and HR zones. It is independently
opt-in, supports dry-run, preserves missing values, and verifies changed groups
by reading them back.

### Intervals.icu Comments / Messages

Feasible on the Intervals side.

OpenAPI exposes:

- `GET /api/v1/activity/{id}/messages`
- `POST /api/v1/activity/{id}/messages`
- `GET /api/v1/chats/{id}/messages`
- `POST /api/v1/chats/send-message`

Forum guidance says activity messages are available in chronological order and can be filtered with `sinceId`.

Good uses:

- Pull Intervals activity comments into a local report.
- Add a sync/audit comment after an upload.
- Watch for user comments that request a re-sync or mark an activity for special handling.

Do not assume iGPSPORT has equivalent activity comments. No iGPSPORT comment
read/write endpoint was found in the reviewed sources or observed-behavior
checks.

### Intervals.icu Tags / Marks

Feasible on the Intervals side, with caveats.

OpenAPI exposes:

- `GET /api/v1/athlete/{id}/activity-tags`
- `GET /api/v1/athlete/{id}/event-tags`
- `GET /api/v1/athlete/{id}/workout-tags`
- `PUT /api/v1/activity/{id}` for activity updates.
- `GET/PUT /api/v1/activity/{id}/intervals`.
- `GET /api/v1/activity/{id}/segments`.
- `POST /api/v1/athlete/{id}/events/{eventId}/mark-done`.

Observed-behavior checks confirmed that tag endpoints were reachable. Activity
list rows can include `attachments` and many metadata fields, but the research
did not establish a complete activity-tag mutation contract.

Likely uses:

- Read available tag vocabulary.
- Preserve or apply tags in Intervals via activity/event update flows.
- Use intervals/laps as "marks" inside Intervals analysis.
- Mark planned Intervals events done.

Needs proof:

- Exact request body for adding/removing activity tags via `PUT /api/v1/activity/{id}`.
- Whether Intervals "post-workout notes" are fully exposed in all relevant endpoints. A 2026 forum thread indicates this area changed recently, so verify before building note sync.

## Cannot Reliably Use Yet

### iGPSPORT Official Open Platform Without Approval

iGPSPORT now publishes an Open Platform page. It says the platform uses OAuth2 and requires emailing a developer profile to `the contact address published on the official Open Platform page` for review. It asks for app name/logo/introduction plus `redirect_url` and `callback_url`.

That is promising for a future official integration, especially for callback-driven sports data. It is not currently usable from this repo without iGPSPORT approval, client credentials, scopes, and endpoint documentation.

### iGPSPORT Comments

No usable evidence found.

The activity list/detail payloads show activity metadata, but no known comments/messages equivalent. Upstream does not implement iGPSPORT comments.

### iGPSPORT Tags / Marks / Favorites Write Sync

Not reliable.

iGPSPORT activity rows include fields such as `label`, `isCollected`, `isOpen`, and `unRead`, but upstream does not document or implement write endpoints for these. Treat them as observed metadata, not a supported integration surface.

### iGPSPORT Segments / Routes / Home Training Route Sync

Not reliable.

The upstream author noted in the forum that iGPSPORT segment creation appeared to be tied to previous activities and was "not very promising" for automatic sync at that time, though later they were testing segment creation. No stable code path was found in upstream `v0.9.3`.

### iGPSPORT -> Intervals.icu Custom Workout Export

Unknown.

The custom workout list endpoint works, but current upstream uses it only to list ids before upload/update. It does not export full iGPSPORT custom workout definitions back to Intervals.icu. This may be possible if a detail endpoint exists, but it needs mobile-app traffic capture or targeted endpoint discovery.

## Architecture Options

### Option A: Upgrade And Wrap Upstream CLI

Use upstream `v0.9.3` and extend this repo's shell wrapper with optional modes:

- activity sync loop, current behavior
- one-shot `upload-workouts`
- one-shot `sync-zones`
- optional activity type and force re-sync env vars
- persistent CLI config volume for uploaded workout mapping

This is the lowest-risk path because upstream already owns the iGPSPORT request bodies and edge cases.

### Option B: Vendor Or Reimplement API Clients

Copy/adapt the relevant iGPSPORT and Intervals clients into this repo.

This gives more control over state, logging, and future features, but increases maintenance cost. It also makes this repo responsible for undocumented iGPSPORT backend drift.

### Option C: Apply For Official iGPSPORT OAuth Access

Use iGPSPORT Open Platform and build a proper OAuth/callback integration when approved.

This is the cleanest long-term path if the goal becomes multi-user or production-grade public integration. It is blocked on approval and documentation access.

## Historical recommendation and current outcome

The following staged recommendation records what the spike proposed. Workout
refresh, mapping cleanup, and selective rider-settings synchronization were
subsequently implemented. The current guides, not this historical sequence,
define supported operation.

Short term:

1. Keep workout export on a seven-day window and 30-minute cadence.
2. Use SQLite `workout_remote_state.desired_action` as an advisory operator queue for `upload`, `update`, `hold`, `manual_delete_needed`, and `forget_mapping`. As verified on September 8, the upload command does not consume this queue; marker enforcement and mapping cleanup still need implementation.
3. Keep iGPSPORT deletion manual until a delete endpoint is proven and tested against a disposable workout.
4. Design a selective, verified, independently opt-in rider-settings path
   before scheduling profile mutation.

Medium term:

1. Add a small lifecycle report command that prints sanitized rows from `workout_remote_state`.
2. Add an explicit mapping-forget command for rows with `desired_action='forget_mapping'`.
3. Add read-only Intervals metadata helpers: comments/messages, tags, intervals/segments.
4. Probe exact Intervals tag update bodies against a test activity.
5. Probe iGPSPORT custom workout detail/export only if there is a real need for iGPSPORT -> Intervals workout import.

Long term:

1. Apply for iGPSPORT Open Platform access.
2. If approved, prefer OAuth/callback integration over password-login mobile API calls.
3. Revisit direct official sync once iGPSPORT's announced Intervals work ships.

## Safety Notes

- Do not log completed environment files, bearer tokens, API keys, signed FIT
  URLs, athlete IDs, or raw activity IDs.
- Treat iGPSPORT password-login endpoints as unofficial and subject to breaking changes.
- Treat iGPSPORT profile and workout writes as explicit user actions.
- Use Intervals `external_id` everywhere possible for idempotency.
- Add dry-run before any new write path.
- Never store raw workout descriptions in SQLite; markers may be parsed from descriptions, but only sanitized marker/status fields should persist.
- When PowerShell is the local shell, wrap Bash pipelines inside `wsl ... bash -lc '...'` so pipes and redirection run in Linux, not PowerShell.
