# iGPSPORT Cloud and Intervals.icu API reference

> **Technical reference.** Official contracts, observed behavior, community findings, and inference are labeled separately. Re-check changing APIs before implementation.

This is the repository's research snapshot for agents working on the relay. It was
last verified as a whole on **2026-09-10**. The Intervals.icu operation inventory was refreshed on **2026-12-26**. It describes what is implemented here, what the
vendors document, and what public reverse-engineering projects have discovered.
It is not a promise that an undocumented endpoint will remain available.

The dependency pin in `Dockerfile` identifies the shipped build. Links to
older commits record the evidence available when each section was written.

The short version:

- Intervals.icu has a public, versioned OpenAPI document and supports API keys,
  OAuth, webhooks, and broad read/write access to activities, calendar events,
  workouts, wellness, sport settings, routes, gear, library items, and chats.[^1]
- iGPSPORT advertises an OAuth 2.0 Open Platform, but its public application page
  does not publish the resource API, scopes, or schemas. Access is granted after
  an email application.[^2]
- This relay therefore uses the private web/mobile APIs exercised by iGPSPORT's
  own clients. Those endpoints are useful but unsupported, region-sensitive, and
  subject to silent contract changes.
- The reviewed `intervalssync` fork pinned by this repository is the executable
  source of truth for current iGPSPORT behavior. Community discoveries below are
  leads for future work, not automatically supported relay features.[^3]

Never put credentials, tokens, signed FIT URLs, upstream configuration, raw
account payloads, or generated relay state into issues, logs, fixtures, or docs.
Examples in this document are deliberately schematic.

## Evidence and confidence labels

| Label | Meaning | How an agent should use it |
|---|---|---|
| **Implemented** | Present in the fork pinned by this repository | Preserve unless intentionally changing behavior |
| **Official** | Published by the service owner | Preferred contract; still check the live spec |
| **Community-confirmed** | Independently exercised by one or more public clients | Suitable for a guarded spike, not blind production use |
| **Inferred** | Suggested by client code, payload fields, or UI behavior | Verify with a disposable account and captured status/schema |
| **Historical** | Worked against an older service generation | Use only to understand lineage |
| **Unknown** | No stable public evidence was found | Do not invent an endpoint |

For conflicts, use this precedence:

1. current repository behavior and its pinned dependency;
2. live official documentation or OpenAPI;
3. a recent, reproducible public client pinned to a commit;
4. forum reports and older clients;
5. inference from UI or field names.

## Current relay contract

This section is intentionally narrower than the discovery catalog. It describes
the behavior agents must not accidentally change.

### Activities: iGPSPORT to Intervals.icu

- iGPSPORT activities are listed in pages and their FIT files are downloaded from
  a detail-provided or fallback signed URL.
- A durable ride mapping and Intervals external ID (`igpsport_<ride-id>`) prevent
  duplicate uploads. Direct remote verification distinguishes HTTP 200 from 404;
  ambiguous lookup failures fail closed.
- Intervals HTTP 201 means a new activity was created. HTTP 200 may mean an
  existing content duplicate was linked rather than re-uploaded.
- FIT remains the default activity type when `ACTIVITY_TYPE` is absent or empty.

### Planned workouts: Intervals.icu to iGPSPORT

- Sync runs on a 30-minute production cadence over a rolling 7-day window.
- Upstream `workout_records` is authoritative for iGPSPORT workout identity and
  export fingerprints. Relay SQLite is only a sanitized operational mirror.
- Name, date, description, workout content, and activity-classification changes
  update the same iGPSPORT workout when identity can be established.
- `[skip-igp]` is the **only** control marker. It suppresses create, update, and
  in-window recreation, including with `--force-resync`. `[ignore-igp]` and
  `[delete-igp]` are ordinary text.
- A manual iGPSPORT deletion while the source workout remains in the 7-day window
  recreates the latest Intervals workout. Once it leaves the window, it remains
  deleted. The relay does not automatically delete remote workouts.
- Before forgetting mappings, obtain a complete live iGPSPORT workout listing.

### Zones and profile

The legacy `sync-zones` command remains a separate explicit operation. The broader
rider-settings contract described below is **implemented** by the pinned upstream
commit and an independent relay scheduler mode. Operators can invoke it manually;
automatic execution is opt-in and runs once daily after success, independently
from the 30-minute workout loop.

For operational detail, start with the repository [README](../../README.md) and
the current [engineering guide](../agent-guide/engineering-guide.md).

## Implemented rider-settings sync and zone conversion

This section is the concise implementation contract. The complete evidence,
alternatives, and scientific discussion are in
[Scientific and API basis for rider-zone conversion](../research/rider-zone-conversion.md),
and the executable sequence is in the
[Rider Settings Sync Implementation Plan](../history/plans/2026-09-10-rider-settings-sync-increment.md).

Intervals.icu is the source of truth. The relay transfers selected values and
verifies what iGPSPORT stored; it does not estimate thresholds, score a rider, or
recommend training. Restortrain remains responsible for analysis and scoring.

### Supported cycling fields

| Intervals source | iGPSPORT destination | Conversion and dependency |
|---|---|---|
| `ftp` | interval/profile FTP scalar | positive integer |
| `power_zones`, `power_zone_names` | seven-row power table | recognized Coggan percentages to watts; selecting zones also selects FTP |
| `lthr` | LTHR scalar | positive integer |
| `max_hr` | maximum-HR scalar | positive integer |
| `hr_zones`, `hr_zone_names` | active five-row HR table | recognized Friel 7→5 union; selecting zones also selects LTHR and max HR |
| athlete resting HR | resting-HR scalar | positive integer |
| athlete weight | personal profile weight | prefer `icu_weight`, then `weight`; destination precision is probed before release |
| athlete height | personal profile height | metres to nearest whole centimetre |
| athlete birth date | personal profile birth date | ISO date |
| athlete sex | personal profile sex enum | `M`/`MALE→1`, `F`/`FEMALE→2`; other values fail validation |

Nickname, location, and all unselected destination fields are preserved. `Ride`
is the only model-aware sport in the first increment; other sports remain a
generic future extension. A missing/null Intervals value is `source_missing` and
does not clear iGPSPORT. A present but invalid value or unrecognized zone shape is
a visible failure and causes no write for that destination group.

### Model detection is part of the safety boundary

Cardinality alone never identifies a zone model. Detection must:

1. normalize ordered names by removing zone-number prefixes, case-folding, and
   ignoring punctuation/spacing, with only narrow versioned aliases;
2. validate the expected boundary count, strict ordering, positive threshold,
   and model-specific structure;
3. return `friel_7`, `coggan_7`, `direct_5`, or `unknown` plus an adapter version;
4. refuse `unknown` rather than falling through to positional interpolation.

For Friel HR, the LTHR relationship is structural validation: zone 4 must end at
or below LTHR and zone 5a must end at or above it, within integer-rounding
tolerance. All internal endpoints must remain below maximum HR. For Coggan power,
the first six percentage endpoints must be strictly increasing and the seventh
must be an open marker such as Intervals' `999` sentinel. Names and shape must
both match; textbook percentages validate identity but never replace the
athlete's configured values.[^20][^21]

### Friel cycling HR: seven zones to five

The recognized source hierarchy is zones 1, 2, 3, 4, 5a, 5b, and 5c. A five-slot
destination preserves the first four zones and combines the three subdivisions
of zone 5:[^22][^23]

```text
union map:          [[Z1], [Z2], [Z3], [Z4], [Z5a, Z5b, Z5c]]
source ends:        h1, h2, h3, h4, h5a, h5b, h5c/open
destination ends:  h1, h2, h3, h4, max_hr
destination starts: 0, h1, h2, h3, h4
destination table: heartRateLactateThreshold
destination mode:  heartRateComputeMode = 2 (LTHR)
```

No boundary is averaged or interpolated. The relay writes LTHR, maximum HR, the
complete LTHR table, and mode together. It leaves the inactive maximum-HR and HRR
tables byte-for-byte equivalent after normalization. This is semantic coarsening,
not a new zone prescription.

### Coggan cycling power: seven zones to seven

iGPSPORT exposes seven power rows for the researched destination, so conversion
changes representation, not cardinality. For each of the first six Intervals
percentage endpoints:

```text
watts[i] = decimal_round_half_up(ftp * percentage[i] / 100)
final_end = current_igpsport_final_end
starts = 0 followed by the preceding converted ends
```

Positive decimal half-up is explicit because Python's default ties-to-even rule
can change exact half-watt boundaries. The final Intervals sentinel is never
multiplied by FTP; the fetched iGPSPORT terminal cap is preserved. If a future
destination exposes five rows and the source is still recognized Coggan 7, the
predeclared adapter is `[[Z1],[Z2],[Z3],[Z4],[Z5,Z6,Z7]]`. It must not be used
for any unrecognized scheme.[^21]

Complete numeric examples for both transformations are in the research report's
[synthetic worked examples](../research/rider-zone-conversion.md#synthetic-worked-examples).

### Why the relay does not use a general converter

Exercise intensity is continuous, while numbered five- and seven-zone systems
are coaching representations built around only a few robust physiological
anchors such as LT1/VT1 and LT2/VT2. Fixed percentages, zone counts, and similar
labels are not generally interchangeable.[^24][^25]

RunRacePlanner is useful corroborating implementation evidence: its public client
preserves the first four dividers and merges the high end when reducing six zones
to five. It does not accept seven-zone input, and its expansion ratios have no
cited scientific derivation, so it is neither a runtime dependency nor the source
of this mapping.[^26] An independently supplied five-zone workbook was also inspected. Its
Recovery/Endurance/Tempo/Threshold/VO2 structure supports the target five-category
vocabulary, but it does not define a seven-to-five mapping and therefore supplies
no missing boundary arithmetic.

### Mutation and verification contract

The synchronizer fetches source and destination once, computes dependencies and
changes in memory, and sends at most one write per changed iGPSPORT group:

- interval settings: FTP, power rows, LTHR, maximum/resting HR, HR mode/table;
- personal profile: weight, height, birth date, and sex while preserving required
  nickname/location fields from the fetched payload.

After every successful response it re-fetches the written group and compares
normalized mode, scalars, every endpoint, the unchanged power cap, inactive HR
tables, and preserved personal fields. A 2xx response followed by any mismatch is
`verify_failed`. A second run against verified state must issue no write.

Manual selection accepts one field or a comma-separated set; omitted/blank means
all supported fields. Dependencies are automatic. Normal and scheduled results
contain field names, adapter versions, statuses, and counters only. Real values
may be displayed only by an explicit manual `--dry-run --show-values`; they must
never enter committed documentation, service logs, SQLite, or release evidence.

## iGPSPORT Cloud

### Service surfaces and regions

Public clients expose several distinct surfaces. Do not mix their paths or
authentication assumptions.

| Surface | International | China | Status |
|---|---|---|---|
| OAuth/OIDC authority | `https://oauth.en.igpsport.com` | `https://oauth.zh.igpsport.com` | Discovery documents are public[^4] |
| Web/mobile API origin | `https://prod.en.igpsport.com` | `https://prod.zh.igpsport.com` | Private client API; implemented/community-confirmed |
| Older web origin | `https://my.igpsport.com` | region-dependent | Historical cookie API |
| Browser app | region-dependent iGPSPORT web app | `https://app.igpsport.cn` observed | UI, not an API contract |

The generic `https://oauth.igpsport.com` discovery document has historically
advertised China endpoints and an unusual issuer. Select the region explicitly;
do not infer an API origin from the generic host.

### Official Open Platform

The official application page says the platform uses OAuth 2.0. An applicant
emails iGPSPORT with an application name, 120x120 PNG logo, short introduction,
redirect URL, sports-data callback URL, and company/site details.[^2] The public
page does **not** disclose:

- client registration self-service;
- resource endpoint paths or schemas;
- scopes and consent semantics;
- rate limits;
- webhook event shapes, retries, or signature verification;
- sandbox/test accounts.

OIDC discovery confirms authorization, token, user-info, revocation, and
introspection endpoints at each regional OAuth authority.[^4] Discovery proves
the identity service exists; it does not prove that a private client credential,
password grant, or undocumented resource endpoint is authorized for third-party
use. Never copy official-app client secrets found in public code.

### Implemented authentication

The pinned relay dependency signs in through the private web endpoint:

```text
POST {prod-region}/service/auth/account/login
Content-Type: application/json

{
  "appId": "igpsport-web",
  "username": "<secret>",
  "password": "<secret>"
}
```

The response envelope supplies a bearer access token. Mobile requests also need
the member identity derived by the pinned client from token/profile data. Treat
both as secrets. Do not log the response envelope or decoded token.

Some newer China-focused tooling reports a second signing layer obtained from
`/service/edge-core/api/public/key`, followed by timestamp/nonce/signature
headers produced by shipped web code.[^5] That differs from the working bearer
flow in this relay. It may be endpoint- or rollout-specific. Do not transplant a
WASM signer, disable TLS verification, or embed captured mobile credentials;
first reproduce the requirement against a disposable China-region account.

### Implemented activity operations

Base origin is `https://prod.en.igpsport.com` or
`https://prod.zh.igpsport.com`.

| Method and path | Purpose | Important request/response fields | Confidence |
|---|---|---|---|
| `POST /service/auth/account/login` | Acquire bearer token | request: `appId`, username, password; response envelope contains token | Implemented |
| `GET /service/web-gateway/web-analyze/activity/queryMyActivity` | Page through the athlete's rides | `pageNo`, `pageSize`, `sort=1`, `reqType=0`; ride ID, title, start time | Implemented |
| `GET /service/web-gateway/web-analyze/activity/queryActivityDetail/{rideId}` | Activity metadata and usually FIT URL | `data.fitUrl` when present | Implemented |
| `GET /service/web-gateway/web-analyze/activity/getDownloadUrl/{rideId}` | Obtain fallback signed FIT URL | response data is or contains a URL | Implemented |
| `GET /service/web-gateway/web-analyze/activity/queryActivityLap/{rideId}` | Lap detail | lap collection | Community-confirmed[^5] |

List paging has been observed with chunks of at most 20 in the pinned client.
Field casing has varied (`rideId`/`RideId`, `title`/`Title`, and start-time
variants), so normalize defensively. FIT links are short-lived object-store
capabilities: download them without adding the iGPSPORT bearer header unless the
returned URL requires it, and never persist or print the signed query string.

### Implemented workout operations

The mobile base is `{prod-region}/service/mobile/api`.

| Method and path | Purpose | Notes | Confidence |
|---|---|---|---|
| `GET /WorkOut/CustomWorkout` | List custom workouts | international form uses `PageIndex`, `PageSize` | Implemented |
| `POST /WorkOut/EditCustomWorkOut` | Create or update | body is a `data` wrapper; an existing ID selects update | Implemented |
| `GET /WorkOut/GetWorkOutList` | China-region list variant | commonly `pageNo`, `pageSize` | Community-confirmed[^5] |
| `GET /WorkOut/GetWorkOutDetail?id={id}` | Read one workout | used after each accepted relay write; compare only the executable structure | Implemented[^28] |
| `POST /WorkOut/CustomWorkOutDel?id={id}` | Delete candidate A | casing/query placement from one recent client | Inferred/conflicting |
| `POST /WorkOut/CustomWorkoutDel` | Delete candidate B | another client places ID in body; casing differs | Inferred/conflicting[^6] |

Remote deletion is deliberately not implemented by this relay. The two public
clients disagree on both path casing and ID placement. Treat deletion as a
destructive research operation: verify exact region, list the target before and
after, use a disposable workout, and never bulk-probe variants.

The workout document is a tree of ordinary steps and repetition blocks. Public
clients consistently expose concepts equivalent to:

| Dimension | Seen values |
|---|---|
| Node | `Step`, `Repetition` |
| Intensity | `WarmUp`, `Active`, `CoolDown`, `Rest` |
| Length | `Second`, `Meter`, `Kcal`, `Repetition`, open-ended |
| Target | speed, FTP percentage, custom power, heart-rate, cadence, active/open |

Names and enum spellings are private-contract details. Generate them through the
pinned exporter and compare a sanitized shape to a workout created in the official
app before extending the mapping.

#### Workout-step contract snapshot — 2026-10-14

The iGPSPORT app has a separate **Secondary target type** selector. An observed
iOS screen showed Speed, CAD, and HR Zones while Power Zones was primary.[^27]
Read-only cloud inspection of a disposable native workout subsequently confirmed
that the mobile detail model stores this as `secondaryIntensityTarget`, not the
older exporter-specific `cadenceTarget` field.[^28] No raw account payload is
retained in this repository.

| iGPSPORT field | Verified native shapes | Relay status |
|---|---|---|
| `length` | `Second` with a positive whole second; `Meter` with a positive whole metre; omitted when `openDuration="true"` | Time, manual end, and whole-metre leaf distance supported |
| `intensityTarget` | `Power`, `PowerCustom`, `PercentOfFtp`, `HeartRate`, `HeartRateCustom`, `Speed` | Power/FTP and HR supported; Speed is catalogued but deferred |
| `secondaryIntensityTarget` | `Cadence`, `HeartRate`, `HeartRateCustom`, `Power`; app also exposes Speed | Cadence supported; other secondary semantics deferred |
| `intensityClass` | `WarmUp`, `Active`, `CoolDown`, `Rest` | Supported from explicit Intervals metadata only |
| hierarchy | `Step` and nested `Repetition` | Supported; repetition aggregate duration/distance is never exported as a leaf stop condition |
| descriptive fields | `name`, short `note`, generated `uuid` | Name supported; descriptions remain subject to the existing 500-character workout limit |

The exact observed target contracts are:

```text
PowerCustom:    {unit, value: 0, minValue, maxValue}
PercentOfFtp:   {unit, value: 0, minValue, maxValue}
HeartRate:      {unit, value: zoneNumber}
HeartRateCustom:{unit, value: 0, minValue, maxValue}
Cadence:        {unit: "Cadence", value: 0, minValue, maxValue}
```

`Speed` was observed as a native primary target with numeric bounds; community
models represent those bounds as millimetres per second. That unit conversion is
not enabled in the relay until a resolved Intervals speed/pace source fixture and
device read-back are both available. Treat native cloud storage, relay support,
and on-device execution as separate evidence levels.

The exporter converts timed power ramps to at most 12 fixed-power time
segments, preserving their duration and direction with midpoint targets.
A synthetic export with cadence and a repeat block passed cloud read-back.
Native ramp import and on-device execution remain unverified.

The exporter fails closed on unsupported ramp forms (including distance-based
and open-ended ramps), freeride/max-effort steps, pace-selected workouts, calorie stops,
fractional/non-positive stops, ambiguous AUTO power-plus-HR targets, cadence
without a supported primary target, and unverified secondary HR/power/speed.
It blocks the whole workout, preserves an existing remote mapping, and continues
with other workouts. This is preferable to silently changing the rider's
instruction.

After a create or update iGPSPORT accepts, the exporter checkpoints the returned
ID with a pending verification status, then calls `GetWorkOutDetail`. It compares
title plus the executable tree (stop condition, primary and secondary target,
classification, and repetition nesting) while ignoring generated IDs. Only a
matching read-back gets the export fingerprint and enters `synced_map`; a failed
read-back keeps the pending ID so the next cycle updates that same remote workout
rather than creating a duplicate.

### Implemented zones/profile operations

| Method and path | Purpose | Safe update rule | Confidence |
|---|---|---|---|
| `GET /v2/User/UserIntervalInfo` | Read interval-zone settings | retain the complete response in memory | Implemented |
| `POST /User/UpdatePersonalIntervalInfo` | Update zones | mutate only intended fields, preserving unknowns | Implemented |
| `GET /User/UserInfo` | Read user/profile settings | obtain member/profile context | Implemented |
| `POST /User/UpdatePersonalUserInfo` | Update profile, including weight | preserve unknown fields and read back | Implemented |

These operations use private mobile models with fields the relay does not own.
The safe pattern is read, copy, selectively mutate, write, read back, and compare
only sanitized selected fields.

### Additional community-discovered surfaces

These are not relay features.

#### Aggregate statistics

Recent clients use different member-statistics endpoints by region:

```text
China:         GET /service/sportg/sporth/memberRecordPlus/getMemberDataStatisticsV4
International: GET /service/sportg/sporth/memberRecordPlus/getMemberDataStatistics
```

Their parameter casing and sport-type representation also differ.[^5] Probe with
a read-only request and reject an unexpected envelope instead of interpreting
empty data as zero activity.

#### Segments and rankings

China-region tooling exposes a family under
`/service/web-gateway/segments4j`, including collected/created segment lists,
detail and overview, score checks, rankings, top/recent records, segment notes,
and a map-bounding-box search.[^5] The same tooling reports the international
surface as unavailable or empty. Segment-note list endpoints are credible
evidence for comment-like reads only; they do not establish note creation or
general activity comments or tags.

#### Routes

A recent Go client reads and exports cloud routes:[^7]

```text
GET /service/web/api/Routes/RouteListForWeb?pageIndex={n}&pageSize={n}&type=mine
GET /service/web/api/Routes/ExportRoutesWeb?routeId={id}&fileType={format}
```

`fileType=3` is used for GPX by that client. Official apps/manuals demonstrate
route import and device sync, but this research found no reproducible, stable
cloud route-create/update endpoint. Route upload is therefore **Unknown**, not a
missing path to guess.

#### Map and product-support downloads

Public utilities use read-only endpoints under `/service/web/api/Map`, such as
`MapInfoList`, and a support product list under
`/service/web/api/Support/ProductSupportList` to discover firmware/map assets.[^8]
These are adjacent download catalogs, not authenticated athlete-cloud APIs.

#### Activity upload/import

iGPSPORT's browser UI can import activities, and one automation project drives
that UI to upload files.[^9] Browser automation is evidence of a product
capability, not evidence of a stable upload API. No independently reproducible
public cloud upload contract was found. Prefer the UI for manual import; do not
ship selectors or captured network calls as a relay API without a separate spike.

#### Device-local alternatives

Community discussions describe exporting FIT through the website/app, USB file
access, and Gadgetbridge work on offline route/workout transfer.[^10] These paths
can reduce cloud dependency but are device integrations, outside this relay's
cloud scope.

### Historical API generation

Older clients logged in with cookies at `my.igpsport.com/Auth/Login`, listed
`Activity/MyActivityList`, and downloaded `/fit/activity?type=0&rideid=...`.[^11]
Later clients record migration to bearer auth and `getDownloadUrl` after direct
object-store access changed.[^12] Keep the old paths only as migration clues. A
200 HTML login page from an old route is not a successful API response.

### iGPSPORT capability matrix

| Capability | Current relay | Best public evidence | Production posture |
|---|---:|---|---|
| Account login | Yes | private web login | Guarded, credential-based |
| Activity list/detail/FIT | Yes | multiple recent clients | Supported here |
| Activity laps | No | recent MCP client | Read-only spike candidate |
| Activity upload | No | browser UI automation only | No stable API found |
| Activity update/delete | No | no stable evidence | Unknown |
| Custom workout list/create/update | Yes | pinned fork + recent clients | Supported here |
| Custom workout delete | No | conflicting private paths | Destructive; do not use |
| Zones/profile read/update | Explicit operation | pinned fork + clients | Supported, read-back required |
| Aggregate statistics | No | regional private endpoint | Read-only spike candidate |
| Segments/rankings/notes | No | China-only client evidence | Regional/experimental |
| Route list/export | No | recent Go client | Read-only spike candidate |
| Route cloud create/update | No | app capability only | Unknown |
| Maps/firmware catalogs | No | public utilities | Out of relay scope |
| General tags/comments/favorites | No | payload/UI hints only | Unknown |
| Official third-party OAuth resources | No | application page only | Contact iGPSPORT |

## Intervals.icu

### Official authentication

The live OpenAPI document is the canonical endpoint/schema inventory.[^1]
It declares two alternative security schemes:

1. **Personal API key:** HTTP Basic authentication with literal username
   `API_KEY` and the athlete's API key as password.
2. **OAuth access token:** HTTP Bearer authentication for an approved OAuth app.

The API key is shown in the Intervals.icu settings page. Never encode it into a
repository URL, command history, or example. A schematic request is:

```bash
curl --user 'API_KEY:<secret>' \
  'https://intervals.icu/api/v1/athlete/0/activities?oldest=YYYY-MM-DD&newest=YYYY-MM-DD'
```

Athlete ID `0` means the authenticated athlete in common personal-key workflows.
For OAuth, request only needed scopes. Published scope families include
`ACTIVITY`, `WELLNESS`, `CALENDAR`, `CHATS`, `LIBRARY`, and `SETTINGS`, with
`READ`/`WRITE` access; write implies read.[^13]

OAuth endpoints are:

```text
GET  https://intervals.icu/oauth/authorize
POST https://intervals.icu/api/oauth/token
DELETE https://intervals.icu/api/v1/disconnect-app
```

### Rate limits and HTTP behavior

Intervals currently documents personal-key limits of 5,000 requests/day and a
2,500-request rolling 15-minute window, plus 10 requests/second/IP. A 429 response
includes `Retry-After`.[^14] OAuth apps have app/user quotas whose defaults and
approved ceilings differ; do not assume a personal key's daily quota applies.

Agent rules:

- honor `Retry-After` and add bounded jitter;
- use date filters and pagination instead of repeatedly fetching full history;
- cache immutable downloads by remote ID/fingerprint;
- retry idempotent reads on transient 5xx/network failures;
- retry writes only when the operation is provably idempotent or reconciled by
  `external_id`/remote listing;
- treat 200, 201, 204, and 404 according to the individual operation, not as a
  universal success/failure convention.

### Endpoint catalog

The following compact catalog covers all operation families in the live OpenAPI
snapshot. Exact query parameters and response schemas must be read from the live
spec before implementation because the API is actively extended.[^1]

#### Activities and files

```text
GET    /api/v1/athlete/{id}/activities
GET    /api/v1/athlete/{id}/activities.csv
GET    /api/v1/athlete/{athleteId}/activities/{ids}
GET    /api/v1/athlete/{id}/activities-around
GET    /api/v1/athlete/{id}/activities/search
GET    /api/v1/athlete/{id}/activities/search-full
GET    /api/v1/athlete/{id}/activities/interval-search
GET    /api/v1/activity/{id}
PUT    /api/v1/activity/{id}
DELETE /api/v1/activity/{id}
GET    /api/v1/activity/{id}/file
POST   /api/v1/activity/{id}/file
GET    /api/v1/activity/{id}/fit-file
GET    /api/v1/activity/{id}/gpx-file
GET    /api/v1/activity/{id}/map
GET    /api/v1/activity/{id}/streams
PUT    /api/v1/activity/{id}/streams
PUT    /api/v1/activity/{id}/streams.csv
GET    /api/v1/activity/{id}/intervals
PUT    /api/v1/activity/{id}/intervals
PUT    /api/v1/activity/{id}/intervals/{intervalId}
PUT    /api/v1/activity/{id}/split-interval
PUT    /api/v1/activity/{id}/delete-intervals
POST   /api/v1/athlete/{id}/activities
POST   /api/v1/athlete/{id}/activities/manual
POST   /api/v1/athlete/{id}/activities/manual/bulk
DELETE /api/v1/activity/{id}/tombstone
```

The spec also provides activity weather summaries, time-at-HR, segment results,
power-vs-HR, spike/load models, interval statistics, best efforts, histograms,
and athlete/activity power, pace, and HR curve/model endpoints. There are bulk
activity retrieval and FIT-file download operations for multiple IDs.

Uploads accept activity files (not only FIT; inspect the current media types).
Updates are partial: official forum guidance recommends sending only changed
fields. Some numeric fields use `-1` rather than JSON null to clear a value, so
check that field's schema/forum guidance before clearing it.[^15]

#### Calendar events and planned workouts

```text
GET    /api/v1/athlete/{id}/events{format}
POST   /api/v1/athlete/{id}/events
PUT    /api/v1/athlete/{id}/events
DELETE /api/v1/athlete/{id}/events
GET    /api/v1/athlete/{id}/events/{eventId}
PUT    /api/v1/athlete/{id}/events/{eventId}
DELETE /api/v1/athlete/{id}/events/{eventId}
POST   /api/v1/athlete/{id}/events/bulk
PUT    /api/v1/athlete/{id}/events/bulk-delete
POST   /api/v1/athlete/{id}/events/{eventId}/mark-done
POST   /api/v1/athlete/{id}/events/apply-plan
POST   /api/v1/athlete/{id}/duplicate-events
POST   /api/v1/athlete/{id}/duplicate-workouts
GET    /api/v1/athlete/{id}/workouts.zip
GET    /api/v1/athlete/{id}/event-tags
GET    /api/v1/athlete/{id}/events/{eventId}/download{ext}
```

Use `category=WORKOUT&resolve=true` when reading planned workouts for export.
The default event range is short (commonly one week), so always provide explicit
`oldest` and `newest` dates. The optional `ext` selector can request generated
workout formats such as `zwo`, `fit`, `mrc`, or `erg` where supported.[^16]

Important event identity fields include `id`, `start_date_local`, `category`,
`type`, `name`, `description`, `workout_doc`, `tags`, `oauth_client_id`, and
`external_id`. For integrations, make `(oauth_client_id, external_id)` stable and
unique. Do not use mutable name/date as the primary identity.

Intervals' structured workout model contains nested step/repetition nodes with
duration, repetitions, warmup/cooldown flags, intensity, ramp/freeride/max-effort,
and power/HR/pace/cadence targets. Resolved reads add calculated target fields
such as `_power`, `_hr`, and `_pace`.[^16] In current cycling examples,
`workout_doc.target` selects `POWER` or `HR`; the selected leaf target is carried
in `power` or `hr`, while `cadence` is a sibling secondary instruction. Resolved
watts/BPM fields are values, not a request to invent an additional target.

The relay selects the explicit `workout_doc.target` when present. For legacy
`AUTO`, it accepts one unambiguous family only. It prefers `_power`/`_hr` only
for their selected source family, validates unresolved units, and never treats a
zone number or a percentage as an absolute value. The current source-to-native
mapping is:

| Intervals leaf | iGPSPORT output | Status |
|---|---|---|
| `distance: 800`, optional estimated `duration: 96` | `length: {unit: Meter, value: 800}` | Supported; distance takes precedence |
| `duration` | `length: {unit: Second}` | Supported |
| `until_lap_press` | `openDuration: "true"`, no length | Supported |
| selected power + resolved watts | primary `PowerCustom` | Supported |
| selected `%ftp` without resolved watts | primary `PercentOfFtp` | Supported |
| selected HR + resolved BPM or `hr_zone` | primary `HeartRateCustom` or `HeartRate` | Supported |
| sibling `cadence` in rpm | secondary `Cadence` | Supported |
| HR/custom-HR/power/speed as a secondary instruction | no inferred mapping | Deferred until source semantics are explicit |

There is an important 2026 compatibility caveat: `workout_doc`-only events can be
valid through the API while some web-generated FIT/device-export pipelines omit
or degrade steps. Description DSL or an uploaded workout file remains the safer
cross-device source when end-device delivery matters.[^17] Verify both the API
download and the actual target-device export path.

#### Wellness, athlete, settings, and sports

```text
GET    /api/v1/athlete/{id}
PUT    /api/v1/athlete/{id}
GET    /api/v1/athletes
GET    /api/v1/athlete/{id}/profile
GET    /api/v1/athlete/{id}/athlete-summary{ext}
GET    /api/v1/athlete/{id}/connections
GET    /api/v1/athlete/{id}/wellness
GET    /api/v1/athlete/{id}/wellness/{date}
PUT    /api/v1/athlete/{id}/wellness/{date}
POST   /api/v1/athlete/{id}/wellness
PUT    /api/v1/athlete/{id}/wellness-bulk
GET    /api/v1/athlete/{athleteId}/sport-settings
POST   /api/v1/athlete/{athleteId}/sport-settings
PUT    /api/v1/athlete/{athleteId}/sport-settings/{id}
DELETE /api/v1/athlete/{athleteId}/sport-settings/{id}
```

The wellness schema covers daily readiness/training metrics and health inputs;
sport settings cover per-sport zones, thresholds, load and classification
settings. The live spec additionally includes training-plan get/update, device
class settings, athlete plans, sport matching/apply/reorder operations, and
fitness-model events. Request `SETTINGS:READ`/write scope as applicable for OAuth
access rather than assuming activity scope covers profile or zones.[^13]

#### Routes, gear, library, chats, and custom items

```text
Routes:       GET/PUT route, athlete route list, route similarity
Gear:         list/create/read/update/delete, reminders, replace, recalculate
Library:      folders and workout CRUD, import/convert/duplicate/apply, tags,
              sharing and shared-workout operations
Chats:        chat/message CRUD, groups, athlete chats, activity messages
Custom items: list/create/read/update/delete, reorder, image upload
Weather:      activity/location forecast and historic weather operations
```

For activity messages the documented write body uses `content`; do not assume a
generic `message` property.[^15] Library and calendar workout objects overlap but
have different lifecycle and sharing semantics. Routes currently expose a much
smaller operation family than events or activities; consult the current spec
before assuming create/delete behavior.

### Complete live OpenAPI operation inventory

This is the full method/path inventory from the 121-path, 154-operation OpenAPI snapshot
accessed on 2026-12-26. It is included for repository searchability; parameters,
request bodies, response models, and newly added paths still come from the live
spec.[^1]

<details>
<summary>Show all 121 Intervals.icu paths</summary>

```text
GET,PUT,DELETE  /api/v1/activity/{id}
GET             /api/v1/activity/{id}/best-efforts
PUT             /api/v1/activity/{id}/delete-intervals
GET,POST        /api/v1/activity/{id}/file
GET             /api/v1/activity/{id}/fit-file
GET             /api/v1/activity/{id}/gap-histogram
GET             /api/v1/activity/{id}/gpx-file
GET             /api/v1/activity/{id}/hr-curve{ext}
GET             /api/v1/activity/{id}/hr-histogram
GET             /api/v1/activity/{id}/hr-load-model
GET             /api/v1/activity/{id}/interval-stats
GET,PUT         /api/v1/activity/{id}/intervals
PUT             /api/v1/activity/{id}/intervals/{intervalId}
GET             /api/v1/activity/{id}/map
GET,POST        /api/v1/activity/{id}/messages
GET             /api/v1/activity/{id}/pace-curve{ext}
GET             /api/v1/activity/{id}/pace-histogram
GET             /api/v1/activity/{id}/power-curves{ext}
GET             /api/v1/activity/{id}/power-curve{ext}
GET             /api/v1/activity/{id}/power-histogram
GET             /api/v1/activity/{id}/power-spike-model
GET             /api/v1/activity/{id}/power-vs-hr{ext}
GET             /api/v1/activity/{id}/segments
GET             /api/v1/activity/{id}/sft-analysis
PUT             /api/v1/activity/{id}/split-interval
PUT             /api/v1/activity/{id}/streams
PUT             /api/v1/activity/{id}/streams.csv
GET             /api/v1/activity/{id}/streams{ext}
GET             /api/v1/activity/{id}/time-at-hr
DELETE          /api/v1/activity/{id}/tombstone
GET             /api/v1/activity/{id}/weather-summary
PUT             /api/v1/athlete-plans
GET             /api/v1/athlete/{athleteId}/activities/{ids}
GET,PUT,POST    /api/v1/athlete/{athleteId}/sport-settings
GET,PUT,DELETE  /api/v1/athlete/{athleteId}/sport-settings/{id}
GET             /api/v1/athlete/{athleteId}/sport-settings/{id}/matching-activities
GET             /api/v1/athlete/{athleteId}/sport-settings/{id}/pace_distances
GET,PUT         /api/v1/athlete/{id}
GET,POST        /api/v1/athlete/{id}/activities
GET             /api/v1/athlete/{id}/activities-around
GET             /api/v1/athlete/{id}/activities.csv
GET             /api/v1/athlete/{id}/activities/interval-search
POST            /api/v1/athlete/{id}/activities/manual
POST            /api/v1/athlete/{id}/activities/manual/bulk
GET             /api/v1/athlete/{id}/activities/search
GET             /api/v1/athlete/{id}/activities/search-full
GET             /api/v1/athlete/{id}/activity-hr-curves{ext}
GET             /api/v1/athlete/{id}/activity-pace-curves{ext}
GET             /api/v1/athlete/{id}/activity-power-curves{ext}
GET             /api/v1/athlete/{id}/activity-tags
PUT             /api/v1/athlete/{id}/apply-plan-changes
GET             /api/v1/athlete/{id}/athlete-summary{ext}
GET             /api/v1/athlete/{id}/chats
GET             /api/v1/athlete/{id}/connections
GET,POST        /api/v1/athlete/{id}/custom-item
PUT             /api/v1/athlete/{id}/custom-item-indexes
GET,PUT,DELETE  /api/v1/athlete/{id}/custom-item/{itemId}
POST            /api/v1/athlete/{id}/custom-item/{itemId}/image
POST            /api/v1/athlete/{id}/download-fit-files
POST            /api/v1/athlete/{id}/download-workout{ext}
POST            /api/v1/athlete/{id}/duplicate-events
POST            /api/v1/athlete/{id}/duplicate-workouts
GET             /api/v1/athlete/{id}/event-tags
PUT,POST,DELETE /api/v1/athlete/{id}/events
POST            /api/v1/athlete/{id}/events/apply-plan
POST            /api/v1/athlete/{id}/events/bulk
PUT             /api/v1/athlete/{id}/events/bulk-delete
GET,PUT,DELETE  /api/v1/athlete/{id}/events/{eventId}
GET             /api/v1/athlete/{id}/events/{eventId}/download{ext}
POST            /api/v1/athlete/{id}/events/{eventId}/mark-done
GET             /api/v1/athlete/{id}/events{format}
GET             /api/v1/athlete/{id}/fitness-model-events
GET,POST        /api/v1/athlete/{id}/folders
PUT,DELETE      /api/v1/athlete/{id}/folders/{folderId}
POST            /api/v1/athlete/{id}/folders/{folderId}/import-workout
POST            /api/v1/athlete/{id}/folders/{folderId}/share-with-me
GET,PUT         /api/v1/athlete/{id}/folders/{folderId}/shared-with
GET,PUT         /api/v1/athlete/{id}/folders/{folderId}/workouts
POST            /api/v1/athlete/{id}/gear
PUT,DELETE      /api/v1/athlete/{id}/gear/{gearId}
GET             /api/v1/athlete/{id}/gear/{gearId}/calc
POST            /api/v1/athlete/{id}/gear/{gearId}/reminder
PUT,DELETE      /api/v1/athlete/{id}/gear/{gearId}/reminder/{reminderId}
POST            /api/v1/athlete/{id}/gear/{gearId}/replace
GET             /api/v1/athlete/{id}/gear{ext}
GET             /api/v1/athlete/{id}/groups
GET             /api/v1/athlete/{id}/hr-curves{ext}
GET             /api/v1/athlete/{id}/mmp-model
GET             /api/v1/athlete/{id}/pace-curves{ext}
GET             /api/v1/athlete/{id}/power-curves{ext}
GET             /api/v1/athlete/{id}/power-hr-curve
GET             /api/v1/athlete/{id}/profile
GET             /api/v1/athlete/{id}/routes
GET,PUT         /api/v1/athlete/{id}/routes/{route_id}
GET             /api/v1/athlete/{id}/routes/{route_id}/similarity/{other_id}
GET             /api/v1/athlete/{id}/settings/{deviceClass}
GET             /api/v1/athlete/{id}/totals
GET,PUT         /api/v1/athlete/{id}/training-plan
GET,PUT         /api/v1/athlete/{id}/weather-config
GET             /api/v1/athlete/{id}/weather-forecast
PUT,POST        /api/v1/athlete/{id}/wellness
PUT             /api/v1/athlete/{id}/wellness-bulk
GET,PUT         /api/v1/athlete/{id}/wellness/{date}
GET             /api/v1/athlete/{id}/wellness{ext}
GET             /api/v1/athlete/{id}/workout-tags
GET,POST        /api/v1/athlete/{id}/workouts
GET             /api/v1/athlete/{id}/workouts.zip
POST            /api/v1/athlete/{id}/workouts/bulk
GET,PUT,DELETE  /api/v1/athlete/{id}/workouts/{workoutId}
GET             /api/v1/athletes
POST            /api/v1/chats/send-message
GET             /api/v1/chats/{id}
PUT             /api/v1/chats/{id}/block
GET             /api/v1/chats/{id}/messages
PUT,DELETE      /api/v1/chats/{id}/messages/{msgId}
PUT             /api/v1/chats/{id}/messages/{msgId}/seen
DELETE          /api/v1/disconnect-app
POST            /api/v1/download-workout{ext}
GET             /api/v1/folder-search
GET             /api/v1/pace_distances
GET             /api/v1/shared-event/{id}
```

</details>

### Webhooks

OAuth applications can configure webhooks in Intervals app management. The
platform includes the configured secret in the payload; validate it before
processing and make handlers idempotent.[^18]

Relevant event families reported in official documentation/forum guidance include:

- `ACTIVITY_UPLOADED` and `ACTIVITY_ANALYZED` (analysis may arrive later);
- `CALENDAR_UPDATED`, including integration identity fields;
- sport-settings updates;
- wellness and chat changes where enabled.

Legacy event-updated/deleted names are deprecated in favor of calendar update
notifications. Strava-origin activity webhooks are intentionally not forwarded
in some configurations. Webhooks should trigger a targeted reconciliation, not
be trusted as the entire state or processed exactly once.

### Intervals capability matrix

| Capability | Official API | Relay use/status |
|---|---:|---|
| API-key and OAuth authentication | Yes | API key currently used by upstream configuration |
| Activity file upload/download | Yes | iGPSPORT FIT upload is implemented |
| Activity metadata/streams/interval edits | Yes | Mostly unused; available for future work |
| Activity analysis/curves/search | Yes | Unused, read-only opportunities |
| Calendar event/workout CRUD | Yes | Workout reads and identity reconciliation implemented upstream |
| Structured workout documents | Yes, with export caveats | Exported through pinned upstream logic |
| Wellness | Yes | Available, not core relay path |
| Sport settings/zones | Yes | Read during explicit zone sync |
| Routes | Yes, limited family | Not used |
| Gear | Yes | Not used |
| Workout library | Yes | Not used |
| Chats/activity messages | Yes | Not used |
| Webhooks | Yes for OAuth apps | Polling relay does not depend on them |

## Cross-service mapping guidance

| Concept | iGPSPORT | Intervals.icu | Relay rule |
|---|---|---|---|
| Activity identity | ride ID | activity ID plus `external_id` | persist ride mapping and stable external ID |
| Raw activity | signed FIT URL | activity file upload/download | stream FIT; never persist signed URL |
| Planned-workout identity | private custom-workout ID | event ID + OAuth/external identity | upstream `workout_records` wins |
| Date/time | regional/local fields vary | local and UTC-aware event/activity fields | parse explicitly; never drop timezone silently |
| Workout structure | private mobile step tree | description DSL, file, or `workout_doc` | use pinned exporter and fingerprint normalized content |
| Zones | private profile/interval DTO | sport settings | explicit read-copy-write-readback only |
| Deletion | private, conflicting workout API | documented DELETEs | no automatic iGPSPORT deletion |
| Tags/notes | little reliable evidence | documented tags/messages | do not project Intervals features onto iGPSPORT |

### Safe reconciliation sequence

1. Fetch a complete, bounded source listing.
2. Validate envelope, identity, and required timestamps before mutating anything.
3. Resolve stable identity (`ride_id`, event ID, external identity, remote workout
   ID) before comparing mutable content.
4. Normalize content and compute/export the fingerprint using upstream logic.
5. Apply only the required create/update operation.
6. Re-list or GET the remote object and validate selected sanitized fields.
7. Update the operational mirror only after remote confirmation.

An empty or malformed upstream listing is not evidence that all objects were
deleted. Fail closed and retain mappings.

## Research and implementation playbook

Before adding any newly discovered iGPSPORT endpoint:

1. Pin the evidence to a commit and record its region and observation date.
2. Compare it with the pinned `intervalssync` fork and live response status.
3. Use a disposable account/object for writes; begin with read-only requests.
4. Capture only field names, types, status codes, and redacted/synthetic shapes.
5. Reject HTML, redirects to login, missing envelopes, and unexpected content
   types even when HTTP status is 200.
6. Add bounded timeouts, TLS verification, rate limiting, pagination bounds, and
   schema validation.
7. Prove idempotency and reconciliation before retrying writes.
8. Add fixtures constructed from sanitized synthetic data, never copied payloads.
9. Document the capability as implemented only after tests and read-back pass.

For Intervals work, regenerate decisions from the live OpenAPI rather than a
third-party wrapper. Community SDKs are useful examples—one TypeScript client
tracks all 117 path families from a recent spec snapshot—but official schemas and
forum errata take precedence.[^19]

## Known unknowns

As of the snapshot date, public research did not establish stable contracts for:

- iGPSPORT official Open Platform resource endpoints, scopes, quotas, and
  webhook verification;
- iGPSPORT cloud activity create/update/delete;
- iGPSPORT cloud route create/update/delete;
- general iGPSPORT activity tags, comments, favorites, or privacy writes;
- a region-independent iGPSPORT workout-delete contract;
- guarantees around iGPSPORT private endpoint stability or backward compatibility.

Absence of public evidence is not proof a capability does not exist. It is a
reason to label it Unknown and contact iGPSPORT or run an isolated, authorized
spike—not to guess URLs or replay credentials from third-party code.

## Sources

[^1]: Intervals.icu, [live OpenAPI document](https://intervals.icu/api/v1/docs) and [Open API overview](https://www.intervals.icu/features/open-api/), accessed 2026-09-09.
[^2]: iGPSPORT, [Open Platform application page](https://www.igpsport.com/support/app/openapi), accessed 2026-09-09.
[^3]: KirillSugonyakin, [`intervalssync` reviewed relay fork at `90a8066`](https://github.com/KirillSugonyakin/intervalssync/tree/90a8066f45de3e1cf6e29dc17b58ec6c589f533c), and jorge-huxley, [upstream at `b3695dd`](https://github.com/jorge-huxley/intervalssync/tree/b3695dd0ad6a0ffbc3fdbea31a3876757a18221d), inspected 2026-10-15.
[^4]: iGPSPORT, [international OIDC discovery](https://oauth.en.igpsport.com/.well-known/openid-configuration) and [China OIDC discovery](https://oauth.zh.igpsport.com/.well-known/openid-configuration), accessed 2026-09-09.
[^5]: dengxuhui, [`igpsport-mcp` at `ca600bf`](https://github.com/dengxuhui/igpsport-mcp/tree/ca600bfa08d7c07a765fd594d43cc768c53493de), inspected 2026-09-09. This is community reverse engineering; its TLS/signing choices are not recommendations.
[^6]: kamikadzem22, [`igpsport-unoffical-api` at `8e294cd`](https://github.com/kamikadzem22/igpsport-unoffical-api/tree/8e294cd6ccf9939f291223bbe66c82aaf28d417c), inspected 2026-09-09.
[^7]: NenoSann, [`igpsport_sync` at `52b0087`](https://github.com/NenoSann/igpsport_sync/tree/52b0087a96c1c177d87cdf74167b493dcbad8bb2), inspected 2026-09-09.
[^8]: TKlerx, [`igpsport-map-updater` at `4a4d11a`](https://github.com/TKlerx/igpsport-map-updater/tree/4a4d11a64973d538ec95924aaeee39c3eb8c1971), inspected 2026-09-09.
[^9]: moruoxian, [`SyncOnelapToXoss` at `e6f89bf`](https://github.com/moruoxian/SyncOnelapToXoss/tree/e6f89bf59ec96735f08ec76d60b3740599df5638), inspected 2026-09-09.
[^10]: 4PDA community threads, [iGPSPORT device discussion](https://4pda.to/forum/index.php?showtopic=1069267&st=700) and [Gadgetbridge integration discussion](https://4pda.to/forum/index.php?showtopic=1089747&st=20), accessed 2026-09-09. Forum claims are leads, not API contracts.
[^11]: simple4wan, [`ride-sync` at `5d518ac`](https://github.com/simple4wan/ride-sync/tree/5d518ac3b318d02320946818d3769113a3c21b0e), inspected 2026-09-09.
[^12]: fooooxxxx, [`igpsport-export-fit-files` at `d1b5195`](https://github.com/fooooxxxx/igpsport-export-fit-files/tree/d1b519551069db14796a56b3b7e6230692bd8695), inspected 2026-09-09.
[^13]: Intervals.icu forum, [OAuth support and scopes](https://forum.intervals.icu/t/intervals-icu-oauth-support/2759), accessed 2026-09-09.
[^14]: Intervals.icu forum, [API access, authentication, and rate limits](https://forum.intervals.icu/t/api-access-to-intervals-icu/609), accessed 2026-09-09.
[^15]: Intervals.icu forum, [API integration cookbook](https://forum.intervals.icu/t/intervals-icu-api-integration-cookbook/80090), accessed 2026-09-09.
[^16]: Intervals.icu forum, [uploading planned workouts](https://forum.intervals.icu/t/uploading-planned-workouts-to-intervals-icu/63624) and [downloading planned workouts](https://forum.intervals.icu/t/downloading-planned-workouts-from-the-api/93737), accessed 2026-09-09.
[^17]: Intervals.icu forum, [`workout_doc` creation discussion](https://forum.intervals.icu/t/api-create-or-update-workout-without-using-description-text-syntax/124215), [empty web-generated FIT report](https://forum.intervals.icu/t/events-created-via-api-with-workout-doc-the-web-download-produces-an-empty-fit-while-the-api-download-does-not-which-representation-feeds-device-sync/132326), and [pace-target export report](https://forum.intervals.icu/t/pace-targets-lost-in-garmin-export-for-api-created-running-workouts-steps-arrive-on-watch-as-no-target-parsed-correctly-in-workout-doc/130706), accessed 2026-09-09.
[^18]: Intervals.icu forum, [API integration cookbook webhook section](https://forum.intervals.icu/t/intervals-icu-api-integration-cookbook/80090) and [OAuth support](https://forum.intervals.icu/t/intervals-icu-oauth-support/2759), accessed 2026-09-09.
[^19]: yerzhansa, [`intervals-icu-api` TypeScript client at `3bc897b`](https://github.com/yerzhansa/intervals-icu-api/tree/3bc897be5510a73394e4bf7faed4dd4b339ad50c), inspected 2026-09-09.
[^20]: Intervals.icu, [Open API overview](https://www.intervals.icu/features/open-api/) and forum clarification, [“Athlete power zones from API not same as sports profile”](https://forum.intervals.icu/t/solved-athlete-power-zones-from-api-not-same-as-sports-profile/128277), accessed 2026-09-10.
[^21]: Andrew Coggan, [“Cycling Power Zones Explained: Coggan's 7-Level System”](https://www.trainingpeaks.com/blog/power-training-levels/), TrainingPeaks, accessed 2026-09-10.
[^22]: Stages Cycling, [Heart Rate Zones](https://manuals.stagescycling.com/en/dash-m200-l200/user-manual/settings/user-settings/heart-rate-zones/), device manual, accessed 2026-09-10.
[^23]: TrainingPeaks, [Zones Calculator Overview](https://help.trainingpeaks.com/hc/en-us/articles/360017420092-Zones-Calculator-Overview), updated 2025-04-24.
[^24]: Marco Weber et al., [“Heart Rate Variability-Derived Thresholds for Exercise Intensity Prescription in Endurance Sports: A Systematic Review”](https://pmc.ncbi.nlm.nih.gov/articles/PMC10354346/), *Sports Medicine - Open* 9, 2023.
[^25]: Stephen Seiler and Espen Tønnessen, [“Intervals, Thresholds, and Long Slow Distance: the Role of Intensity and Duration in Endurance Training”](https://sportscience.sportsci.org/2009/ss.htm), *Sportscience* 13, 2009.
[^26]: RunRacePlanner, [Heart Rate Zones Converter](https://runraceplanner.com/en/zones-converter/pulse) and its published [client conversion bundle](https://runraceplanner.com/_next/static/chunks/8353-3a51bd1bd6960531.js), inspected 2026-09-10.
[^27]: iGPSPORT iOS workout-step editor UI observed 2026-10-14. It records visible UI choices only; no request/response payload was captured or retained.
[^28]: Read-only detail retrieval for a disposable native iGPSPORT workout and three synthetic Intervals calendar workouts, performed 2026-10-14. This evidence was projected into field names and value categories only; no account IDs, names, descriptions, credentials, or raw payloads were retained.
