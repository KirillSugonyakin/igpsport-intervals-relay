#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ACTIVE_CHILD=""
ACTIVE_WATCHDOG=""
TEMP_DIR=""
declare -a MODES=()
declare -A MODE_INTERVALS=()
declare -A MODE_TIMEOUTS=()
declare -A NEXT_DUE=()
declare -A MODE_HEALTH=()

timestamp() { date -u +"%Y-%m-%dT%H:%M:%SZ"; }
log() { printf '[%s] %s\n' "$(timestamp)" "$*"; }
error() { printf '[%s] ERROR: %s\n' "$(timestamp)" "$*" >&2; }
is_true() { case "${1:-}" in 1|true|TRUE|yes|YES|on|ON) return 0;; *) return 1;; esac; }

validate_bool() {
  local name="$1" value="$2"
  case "$value" in
    1|0|true|false|TRUE|FALSE|yes|no|YES|NO|on|off|ON|OFF) ;;
    *) error "$name must be a boolean"; return 1 ;;
  esac
}

cleanup() {
  if [[ -n "$ACTIVE_WATCHDOG" ]]; then
    kill -KILL -- "-$ACTIVE_WATCHDOG" 2>/dev/null || kill -KILL "$ACTIVE_WATCHDOG" 2>/dev/null || true
    wait "$ACTIVE_WATCHDOG" 2>/dev/null || true
    ACTIVE_WATCHDOG=""
  fi
  if [[ -n "$ACTIVE_CHILD" ]]; then
    kill -TERM -- "-$ACTIVE_CHILD" 2>/dev/null || kill -TERM "$ACTIVE_CHILD" 2>/dev/null || true
    wait "$ACTIVE_CHILD" 2>/dev/null || true
    ACTIVE_CHILD=""
  fi
  if [[ -n "$TEMP_DIR" ]]; then rm -rf -- "$TEMP_DIR"; fi
}

capture_command() {
  local stdout_file="$1" stderr_file="$2" status
  shift 2
  "$@" >"$stdout_file" 2>"$stderr_file" &
  ACTIVE_CHILD=$!
  if wait "$ACTIVE_CHILD"; then status=0; else status=$?; fi
  ACTIVE_CHILD=""
  return "$status"
}

capture_operation_until() {
  local deadline="$1" stdout_file="$2" stderr_file="$3" remaining status marker child_pid
  shift 3
  remaining=$((deadline - SECONDS))
  if [[ "$remaining" -le 0 ]]; then
    : > "$stdout_file"
    : > "$stderr_file"
    return 124
  fi
  marker="$TEMP_DIR/watchdog-fired-$RANDOM-$RANDOM"
  setsid "$@" >"$stdout_file" 2>"$stderr_file" &
  ACTIVE_CHILD=$!
  child_pid="$ACTIVE_CHILD"
  setsid bash -c '
    sleep "$1"
    : > "$2"
    kill -TERM -- "-$3" 2>/dev/null || true
    sleep 10
    kill -KILL -- "-$3" 2>/dev/null || true
  ' relay-watchdog "$remaining" "$marker" "$child_pid" &
  ACTIVE_WATCHDOG=$!
  if wait "$ACTIVE_CHILD"; then status=0; else status=$?; fi
  ACTIVE_CHILD=""
  kill -KILL -- "-$ACTIVE_WATCHDOG" 2>/dev/null || kill -KILL "$ACTIVE_WATCHDOG" 2>/dev/null || true
  wait "$ACTIVE_WATCHDOG" 2>/dev/null || true
  ACTIVE_WATCHDOG=""
  if [[ -f "$marker" ]]; then
    kill -KILL -- "-$child_pid" 2>/dev/null || true
    rm -f -- "$marker"
    return 124
  fi
  return "$status"
}

require_env() {
  if [[ -z "${!1:-}" ]]; then error "Missing required environment variable: $1"; return 1; fi
}

validate_uint() {
  local name="$1" value="$2"
  if ! [[ "$value" =~ ^[0-9]{1,9}$ ]]; then
    error "$name must be a non-negative integer"
    return 1
  fi
  printf -v "$name" '%d' "$((10#$value))"
}

validate_rider_fields() {
  local raw="$1" field seen="" trimmed
  [[ -n "$raw" ]] || return 0
  if [[ "$raw" == ,* || "$raw" == *, || "$raw" == *,,* ]]; then
    error "RIDER_SETTINGS_SYNC_FIELDS must be a comma-separated field list"
    return 1
  fi
  local -a fields=()
  IFS=',' read -r -a fields <<< "$raw"
  for field in "${fields[@]}"; do
    trimmed="${field#"${field%%[![:space:]]*}"}"
    trimmed="${trimmed%"${trimmed##*[![:space:]]}"}"
    case "$trimmed" in
      ftp|power_zones|max_hr|lthr|hr_zones|resting_hr|weight|height|birth_date|sex) ;;
      *) error "RIDER_SETTINGS_SYNC_FIELDS contains an unsupported field"; return 1 ;;
    esac
    if [[ ",$seen," == *",$trimmed,"* ]]; then
      error "RIDER_SETTINGS_SYNC_FIELDS must not contain duplicates"
      return 1
    fi
    seen="${seen:+$seen,}$trimmed"
  done
  RIDER_SETTINGS_SYNC_FIELDS="$seen"
}

write_upstream_env_file() (
  umask 077
  mkdir -p -- "$(dirname -- "$UPSTREAM_ENV_FILE")" || return 1
  : > "$UPSTREAM_ENV_FILE" || return 1
  chmod 600 "$UPSTREAM_ENV_FILE" || return 1
  printf 'INTERVALSSYNC_IGPSPORT_USER=%s\nINTERVALSSYNC_IGPSPORT_PASSWORD=%s\nINTERVALSSYNC_INTERVALS_API_KEY=%s\nINTERVALSSYNC_IGPSPORT_REGION=%s\n' \
    "$INTERVALSSYNC_IGPSPORT_USER" "$INTERVALSSYNC_IGPSPORT_PASSWORD" \
    "$INTERVALSSYNC_INTERVALS_API_KEY" "${INTERVALSSYNC_IGPSPORT_REGION:-international}" > "$UPSTREAM_ENV_FILE"
)

report_summary() {
  local status="$1" result=0 line
  capture_command "$TEMP_DIR/summary" "$TEMP_DIR/summary-error" python3 "$SCRIPT_DIR/relay_output.py" \
    --stdout-json "$TEMP_DIR/stdout" --exit-code "$status" || result=1
  # Only the trusted formatter's allowlisted output is replayed.
  while IFS= read -r line; do log "$line"; done < "$TEMP_DIR/summary"
  return "$result"
}

record_sync_state() {
  local status="$1" mode="$2" label=success
  [[ "$status" -eq 0 ]] || label=failure
  capture_command "$TEMP_DIR/recorder" "$TEMP_DIR/recorder-error" python3 "$STATE_RECORDER" \
    --db "$SQLITE_DB_PATH" --mode "$mode" --status "$label" --exit-code "$status" \
    --stdout-json "$TEMP_DIR/stdout" --stderr-log "$TEMP_DIR/stderr" \
    --scan-id "${scan_id:-}" --upstream-config "$UPSTREAM_CONFIG_FILE"
}

report_command() {
  local status="$1" mode="$2" result=0
  report_summary "$status" || { log "code=invalid_or_failed_summary"; result=1; }
  record_sync_state "$status" "$mode" || { log "code=state_write_failed"; result=1; }
  return "$result"
}

run_helper_script() {
  local script="$1"
  shift
  if [[ "$script" == *.py ]]; then
    capture_command "$TEMP_DIR/helper" "$TEMP_DIR/helper-error" python3 "$script" "$@"
  else
    capture_command "$TEMP_DIR/helper" "$TEMP_DIR/helper-error" "$script" "$@"
  fi
}

run_operation_helper() {
  local deadline="$1" script="$2"
  shift 2
  if [[ "$script" == *.py ]]; then
    capture_operation_until "$deadline" "$TEMP_DIR/helper" "$TEMP_DIR/helper-error" python3 "$script" "$@"
  else
    capture_operation_until "$deadline" "$TEMP_DIR/helper" "$TEMP_DIR/helper-error" "$script" "$@"
  fi
}

prime_workout_mappings() {
  local deadline="$1" status="$2" label=success
  [[ "$status" -eq 0 ]] || label=failure
  capture_operation_until "$deadline" "$TEMP_DIR/helper" "$TEMP_DIR/helper-error" \
    python3 "$STATE_RECORDER" --db "$SQLITE_DB_PATH" --mode upload-workouts \
    --status "$label" --exit-code "$status" --stdout-json "$TEMP_DIR/stdout" \
    --stderr-log "$TEMP_DIR/stderr" --scan-id "${scan_id:-}" \
    --upstream-config "$UPSTREAM_CONFIG_FILE" --mappings-only
}

write_health() {
  capture_command "$TEMP_DIR/health" "$TEMP_DIR/health-error" python3 "$SCRIPT_DIR/relay_health.py" "$@" --path "$HEALTH_FILE"
}

run_upstream_check() {
  local status
  log "Validating upstream configuration"
  if capture_command "$TEMP_DIR/stdout" "$TEMP_DIR/stderr" intervalssync check --env-file "$UPSTREAM_ENV_FILE" --json; then
    status=0
  else
    status=$?
  fi
  if ! report_summary "$status" && [[ "$status" -eq 0 ]]; then status=1; fi
  if [[ "$status" -ne 0 ]]; then error "Configuration validation failed with exit code $status"; fi
  return "$status"
}

run_selected_cycle() {
  local cycle="$1" mode="$2" started deadline status=0 helper_status degraded=0 calendar_ok=0
  local scan_id="" oldest="" newest="" observed_at=""
  local events_file="$TEMP_DIR/events.json" live_ids_file="$TEMP_DIR/live.json"
  started="$(date +%s)"
  deadline=$((SECONDS + MODE_TIMEOUTS[$mode]))
  rm -f -- "$events_file" "$live_ids_file"
  : > "$TEMP_DIR/stdout"
  : > "$TEMP_DIR/stderr"
  local cmd=(intervalssync sync --env-file "$UPSTREAM_ENV_FILE" --json --max-activities "$MAX_ACTIVITIES" --download-dir "$FIT_DOWNLOAD_DIR")
  if [[ "$mode" == upload-workouts ]]; then
    log "$mode cycle $cycle started"
    scan_id="$(python3 -c 'import uuid; print(uuid.uuid4())')" || return 1
    observed_at="$(timestamp)"
    oldest="${observed_at:0:10}"
    local effective_days="$WORKOUT_DAYS_AHEAD"
    (( effective_days >= 1 )) || effective_days=1
    newest="$(date -u -d "$oldest + $((effective_days - 1)) days" +%F)" || return 1
    cmd=(intervalssync upload-workouts --env-file "$UPSTREAM_ENV_FILE" --json --workout-days-ahead "$WORKOUT_DAYS_AHEAD")
    if run_operation_helper "$deadline" "$WORKOUT_LIFECYCLE_COLLECTOR" --env-file "$UPSTREAM_ENV_FILE" --scan-id "$scan_id" --oldest "$oldest" --newest "$newest" --events-json "$events_file"; then
      if run_operation_helper "$deadline" "$WORKOUT_EVENT_SNAPSHOTTER" --db "$SQLITE_DB_PATH" --events-json "$events_file" --scan-id "$scan_id" --oldest "$oldest" --newest "$newest" --observed-at "$observed_at"; then
        calendar_ok=1
      else
        helper_status=$?
        if [[ "$helper_status" -eq 124 ]]; then status=124; else log "code=calendar_snapshot_failed"; degraded=1; fi
      fi
    else
      helper_status=$?
      if [[ "$helper_status" -eq 124 ]]; then status=124; else log "code=calendar_fetch_failed"; degraded=1; fi
    fi
  elif [[ "$mode" == export-coros-activities ]]; then
    log "$mode cycle $cycle started"
    newest="$(date -u +%F)" || return 1
    oldest="$(date -u -d "$newest - 6 days" +%F)" || return 1
    if [[ "$oldest" < "$COROS_EXPORT_START_DATE" ]]; then oldest="$COROS_EXPORT_START_DATE"; fi
    if run_operation_helper "$deadline" "$SCRIPT_DIR/relay_state.py" "$SQLITE_DB_PATH"; then
      cmd=(intervalssync export-coros-activities --env-file "$UPSTREAM_ENV_FILE" --json
        --db-path "$SQLITE_DB_PATH" --session-file "$COROS_SESSION_FILE"
        --oldest "$oldest" --newest "$newest" --limit "$COROS_EXPORT_LIMIT")
    else
      status=$?
      log "code=coros_database_unavailable"
    fi
  elif [[ "$mode" == sync-rider-settings ]]; then
    log "$mode cycle $cycle started"
    cmd=(intervalssync sync-rider-settings --env-file "$UPSTREAM_ENV_FILE" --json --sport "$RIDER_SETTINGS_SYNC_SPORT")
    if [[ -n "$RIDER_SETTINGS_SYNC_FIELDS" ]]; then
      cmd+=(--fields "$RIDER_SETTINGS_SYNC_FIELDS")
    fi
  else
    log "$mode cycle $cycle started"
    mkdir -p -- "$FIT_DOWNLOAD_DIR" || { log "code=fit_directory_failed"; return 1; }
    if is_true "$KEEP_FIT_FILES"; then cmd+=(--keep-files); fi
    if [[ -n "$ACTIVITY_TYPE" ]]; then cmd+=(--activity-type "$ACTIVITY_TYPE"); fi
  fi

  if [[ "$status" -eq 0 ]]; then
    if capture_operation_until "$deadline" "$TEMP_DIR/stdout" "$TEMP_DIR/stderr" "${cmd[@]}"; then
      status=0
    else
      status=$?
    fi
  fi
  if [[ "$mode" == upload-workouts && "$status" -ne 124 ]]; then
    if prime_workout_mappings "$deadline" "$status"; then
      :
    else
      helper_status=$?
      if [[ "$helper_status" -eq 124 ]]; then status=124; else log "code=state_prime_failed"; degraded=1; fi
    fi
  fi
  if [[ "$mode" == upload-workouts && "$status" -ne 124 ]]; then
    if run_operation_helper "$deadline" "$WORKOUT_LIFECYCLE_COLLECTOR" --env-file "$UPSTREAM_ENV_FILE" --scan-id "$scan_id" --oldest "$oldest" --newest "$newest" --live-ids-json "$live_ids_file"; then
      if [[ "$calendar_ok" -eq 1 ]]; then
        if run_operation_helper "$deadline" "$WORKOUT_STATE_RECONCILER" --db "$SQLITE_DB_PATH" --live-ids-json "$live_ids_file" --scan-id "$scan_id" --oldest "$oldest" --newest "$newest" --observed-at "$(timestamp)" --delete-grace-cycles "$WORKOUT_DELETE_GRACE_CYCLES"; then
          :
        else
          helper_status=$?
          if [[ "$helper_status" -eq 124 ]]; then status=124; else log "code=reconciliation_failed"; degraded=1; fi
        fi
      fi
    else
      helper_status=$?
      if [[ "$helper_status" -eq 124 ]]; then status=124; else log "code=remote_fetch_failed"; degraded=1; fi
    fi
  fi
  if [[ "$status" -eq 124 ]]; then
    log "code=operation_timeout mode=$mode"
  fi
  report_command "$status" "$mode" || degraded=1
  if [[ "$mode" == export-coros-activities && -n "$COROS_METRICS_FILE" ]]; then
    local cycle_ok=0
    if [[ "$status" -eq 0 && "$degraded" -eq 0 ]]; then cycle_ok=1; fi
    run_helper_script "$SCRIPT_DIR/coros_netdata.py" write --path "$COROS_METRICS_FILE" \
      --stdout-json "$TEMP_DIR/stdout" --ok "$cycle_ok" --interval "$COROS_EXPORT_INTERVAL_SECONDS" \
      || log "code=coros_metrics_write_failed"
  fi
  local duration=$(( $(date +%s) - started ))
  if [[ "$status" -ne 0 ]]; then
    OPERATION_HEALTH_STATUS=failure
    log "Sync failed with exit code $status after ${duration}s mode=$mode"
    return "$status"
  fi
  if [[ "$degraded" -ne 0 ]]; then
    OPERATION_HEALTH_STATUS=degraded
    log "$mode cycle $cycle degraded after ${duration}s"
    return 1
  fi
  OPERATION_HEALTH_STATUS=success
  log "$mode cycle $cycle finished in ${duration}s"
}

configure_modes() {
  local mode name seen="" interval using_list=0
  if [[ "${RELAY_MODES+x}" == x ]]; then
    using_list=1
    if [[ -n "${RELAY_MODE:-}" ]]; then
      error "RELAY_MODE and RELAY_MODES cannot be used together"
      return 1
    fi
    if [[ -z "$RELAY_MODES" || "$RELAY_MODES" == ,* || "$RELAY_MODES" == *, || "$RELAY_MODES" == *,,* ]]; then
      error "RELAY_MODES must be a comma-separated list of mode names"
      return 1
    fi
    IFS=',' read -r -a MODES <<< "$RELAY_MODES"
  else
    MODES=("${RELAY_MODE:-sync-activities}")
  fi

  for mode in "${MODES[@]}"; do
    case "$mode" in
      sync-activities|upload-workouts|sync-rider-settings|export-coros-activities) ;;
      *)
        if [[ "$using_list" -eq 1 ]]; then
          error "Unknown RELAY_MODES entry: $mode"
        else
          error "Unknown RELAY_MODE: $mode"
        fi
        return 1
        ;;
    esac
    if [[ ",$seen," == *",$mode,"* ]]; then
      error "Duplicate relay mode: $mode"
      return 1
    fi
    seen="${seen:+$seen,}$mode"
    if [[ "$mode" == sync-rider-settings ]]; then
      interval="$RIDER_SETTINGS_SYNC_INTERVAL_SECONDS"
      MODE_TIMEOUTS["$mode"]="$RIDER_SETTINGS_SYNC_TIMEOUT_SECONDS"
    elif [[ "$mode" == export-coros-activities ]]; then
      if [[ ! "$COROS_EXPORT_START_DATE" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] ||
         [[ "$(date -u -d "$COROS_EXPORT_START_DATE" +%F 2>/dev/null)" != "$COROS_EXPORT_START_DATE" ]] ||
         [[ "$COROS_EXPORT_START_DATE" > "$(date -u +%F)" ]]; then
        error "COROS_EXPORT_START_DATE must be a valid YYYY-MM-DD date through today (UTC)"
        return 1
      fi
      for name in COROS_EXPORT_INTERVAL_SECONDS COROS_EXPORT_TIMEOUT_SECONDS COROS_EXPORT_LIMIT; do
        validate_uint "$name" "${!name}" || return 1
        if [[ "${!name}" -lt 1 ]]; then error "$name must be at least 1"; return 1; fi
      done
      interval="$COROS_EXPORT_INTERVAL_SECONDS"
      MODE_TIMEOUTS["$mode"]="$COROS_EXPORT_TIMEOUT_SECONDS"
    elif [[ "${RELAY_MODES+x}" == x ]]; then
      case "$mode" in
        sync-activities)
          interval="$ACTIVITY_SYNC_INTERVAL_SECONDS"
          MODE_TIMEOUTS["$mode"]="$ACTIVITY_SYNC_TIMEOUT_SECONDS"
          ;;
        upload-workouts)
          interval="$WORKOUT_SYNC_INTERVAL_SECONDS"
          MODE_TIMEOUTS["$mode"]="$WORKOUT_SYNC_TIMEOUT_SECONDS"
          ;;
      esac
    else
      interval="$SYNC_INTERVAL_SECONDS"
      case "$mode" in
        sync-activities) MODE_TIMEOUTS["$mode"]="$ACTIVITY_SYNC_TIMEOUT_SECONDS" ;;
        upload-workouts) MODE_TIMEOUTS["$mode"]="$WORKOUT_SYNC_TIMEOUT_SECONDS" ;;
      esac
    fi
    MODE_INTERVALS["$mode"]="$interval"
    MODE_HEALTH["$mode"]=pending
  done
  if is_true "$RIDER_SETTINGS_SYNC_ENABLED" && [[ ",$seen," != *",sync-rider-settings,"* ]]; then
    MODES+=(sync-rider-settings)
    seen="${seen:+$seen,}sync-rider-settings"
    MODE_INTERVALS["sync-rider-settings"]="$RIDER_SETTINGS_SYNC_INTERVAL_SECONDS"
    MODE_TIMEOUTS["sync-rider-settings"]="$RIDER_SETTINGS_SYNC_TIMEOUT_SECONDS"
    MODE_HEALTH["sync-rider-settings"]=pending
  fi
  RELAY_MODES_CANONICAL="$seen"
}

aggregate_health() {
  local mode state
  CYCLE_HEALTH_STATUS=success
  CYCLE_HEALTH_STAGE=complete
  for mode in "${MODES[@]}"; do
    state="${MODE_HEALTH[$mode]}"
    if [[ "$state" == failure ]]; then
      CYCLE_HEALTH_STATUS=failure
      CYCLE_HEALTH_STAGE=upstream
      return
    fi
    if [[ "$state" != success ]]; then
      CYCLE_HEALTH_STATUS=degraded
      CYCLE_HEALTH_STAGE=processing
    fi
  done
}

main() {
  umask 0077
  HEALTH_FILE="${RELAY_HEALTH_FILE:-/tmp/relay-health.json}"
  rm -f -- "$HEALTH_FILE" || exit 2
  require_env INTERVALSSYNC_IGPSPORT_USER || exit 2
  require_env INTERVALSSYNC_IGPSPORT_PASSWORD || exit 2
  require_env INTERVALSSYNC_INTERVALS_API_KEY || exit 2
  SYNC_INTERVAL_SECONDS="${SYNC_INTERVAL_SECONDS:-600}"
  MAX_ACTIVITIES="${MAX_ACTIVITIES:-10}"
  KEEP_FIT_FILES="${KEEP_FIT_FILES:-true}"
  FIT_DOWNLOAD_DIR="${FIT_DOWNLOAD_DIR:-/data/fits}"
  UPSTREAM_ENV_FILE="${INTERVALSSYNC_ENV_FILE:-/tmp/intervalssync.env}"
  RUN_ONCE="${RUN_ONCE:-false}"
  CHECK_ONLY="${CHECK_ONLY:-false}"
  MAX_CYCLES="${MAX_CYCLES:-0}"
  ACTIVITY_SYNC_INTERVAL_SECONDS="${ACTIVITY_SYNC_INTERVAL_SECONDS:-600}"
  ACTIVITY_SYNC_TIMEOUT_SECONDS="${ACTIVITY_SYNC_TIMEOUT_SECONDS:-300}"
  WORKOUT_SYNC_INTERVAL_SECONDS="${WORKOUT_SYNC_INTERVAL_SECONDS:-1800}"
  WORKOUT_SYNC_TIMEOUT_SECONDS="${WORKOUT_SYNC_TIMEOUT_SECONDS:-300}"
  WORKOUT_DAYS_AHEAD="${WORKOUT_DAYS_AHEAD:-7}"
  STATE_DIR="${STATE_DIR:-/data/state}"
  SQLITE_DB_PATH="${SQLITE_DB_PATH:-$STATE_DIR/relay.db}"
  COROS_EXPORT_START_DATE="${COROS_EXPORT_START_DATE:-}"
  COROS_EXPORT_INTERVAL_SECONDS="${COROS_EXPORT_INTERVAL_SECONDS:-1800}"
  COROS_EXPORT_TIMEOUT_SECONDS="${COROS_EXPORT_TIMEOUT_SECONDS:-180}"
  COROS_EXPORT_LIMIT="${COROS_EXPORT_LIMIT:-1}"
  COROS_SESSION_FILE="${COROS_SESSION_FILE:-$STATE_DIR/coros-session.json}"
  COROS_METRICS_FILE="${COROS_METRICS_FILE:-}"
  ACTIVITY_TYPE="${ACTIVITY_TYPE:-}"
  WORKOUT_DELETE_GRACE_CYCLES="${WORKOUT_DELETE_GRACE_CYCLES:-2}"
  RIDER_SETTINGS_SYNC_ENABLED="${RIDER_SETTINGS_SYNC_ENABLED:-false}"
  RIDER_SETTINGS_SYNC_SPORT="${RIDER_SETTINGS_SYNC_SPORT:-Ride}"
  RIDER_SETTINGS_SYNC_FIELDS="${RIDER_SETTINGS_SYNC_FIELDS:-}"
  RIDER_SETTINGS_SYNC_INTERVAL_SECONDS="${RIDER_SETTINGS_SYNC_INTERVAL_SECONDS:-86400}"
  RIDER_SETTINGS_SYNC_RETRY_SECONDS="${RIDER_SETTINGS_SYNC_RETRY_SECONDS:-1800}"
  RIDER_SETTINGS_SYNC_TIMEOUT_SECONDS="${RIDER_SETTINGS_SYNC_TIMEOUT_SECONDS:-120}"
  STATE_RECORDER="${STATE_RECORDER:-$SCRIPT_DIR/record-sync-state.py}"
  WORKOUT_LIFECYCLE_COLLECTOR="${WORKOUT_LIFECYCLE_COLLECTOR:-$SCRIPT_DIR/collect-workout-lifecycle-inputs.py}"
  WORKOUT_EVENT_SNAPSHOTTER="${WORKOUT_EVENT_SNAPSHOTTER:-$SCRIPT_DIR/snapshot-workout-events.py}"
  WORKOUT_STATE_RECONCILER="${WORKOUT_STATE_RECONCILER:-$SCRIPT_DIR/reconcile-workout-state.py}"
  export XDG_CONFIG_HOME="${XDG_CONFIG_HOME:-$STATE_DIR/xdg-config}"
  UPSTREAM_CONFIG_FILE="$XDG_CONFIG_HOME/intervalssync-cli/config.json"
  local name
  for name in SYNC_INTERVAL_SECONDS ACTIVITY_SYNC_INTERVAL_SECONDS ACTIVITY_SYNC_TIMEOUT_SECONDS WORKOUT_SYNC_INTERVAL_SECONDS WORKOUT_SYNC_TIMEOUT_SECONDS RIDER_SETTINGS_SYNC_INTERVAL_SECONDS RIDER_SETTINGS_SYNC_RETRY_SECONDS RIDER_SETTINGS_SYNC_TIMEOUT_SECONDS MAX_ACTIVITIES MAX_CYCLES WORKOUT_DAYS_AHEAD WORKOUT_DELETE_GRACE_CYCLES; do
    validate_uint "$name" "${!name}" || exit 2
  done
  if [[ "$WORKOUT_DELETE_GRACE_CYCLES" -lt 1 ]]; then error "WORKOUT_DELETE_GRACE_CYCLES must be at least 1"; exit 2; fi
  validate_bool RIDER_SETTINGS_SYNC_ENABLED "$RIDER_SETTINGS_SYNC_ENABLED" || exit 2
  if [[ "$RIDER_SETTINGS_SYNC_SPORT" != Ride ]]; then error "RIDER_SETTINGS_SYNC_SPORT must be Ride"; exit 2; fi
  if [[ "$RIDER_SETTINGS_SYNC_INTERVAL_SECONDS" -lt 1 ]]; then error "RIDER_SETTINGS_SYNC_INTERVAL_SECONDS must be at least 1"; exit 2; fi
  if [[ "$RIDER_SETTINGS_SYNC_RETRY_SECONDS" -lt 1 ]]; then error "RIDER_SETTINGS_SYNC_RETRY_SECONDS must be at least 1"; exit 2; fi
  for name in ACTIVITY_SYNC_TIMEOUT_SECONDS WORKOUT_SYNC_TIMEOUT_SECONDS RIDER_SETTINGS_SYNC_TIMEOUT_SECONDS; do
    if [[ "${!name}" -lt 1 ]]; then error "$name must be at least 1"; exit 2; fi
  done
  validate_rider_fields "$RIDER_SETTINGS_SYNC_FIELDS" || exit 2
  configure_modes || exit 2
  TEMP_DIR="$(mktemp -d)"
  trap cleanup EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  write_upstream_env_file || { error "code=env_write_failed"; exit 2; }
  local session_id
  session_id="$(python3 -c 'import uuid; print(uuid.uuid4())')"
  local health_interval="${MODE_INTERVALS[${MODES[0]}]}" mode
  for mode in "${MODES[@]}"; do
    if [[ "${MODE_INTERVALS[$mode]}" -lt "$health_interval" ]]; then
      health_interval="${MODE_INTERVALS[$mode]}"
    fi
    NEXT_DUE["$mode"]="$SECONDS"
  done
  write_health start --session-id "$session_id" --mode "$RELAY_MODES_CANONICAL" --interval "$health_interval" || { error "code=health_write_failed"; exit 2; }
  run_upstream_check || exit 2
  if is_true "$CHECK_ONLY"; then log "CHECK_ONLY=true; validation complete"; exit 0; fi
  local cycle=0 cycle_status now due_count wait_seconds next
  while true; do
    now="$SECONDS"
    due_count=0
    for mode in "${MODES[@]}"; do
      if [[ "$now" -ge "${NEXT_DUE[$mode]}" ]]; then due_count=$((due_count + 1)); fi
    done
    if [[ "$due_count" -eq 0 ]]; then
      wait_seconds=-1
      for mode in "${MODES[@]}"; do
        next=$((NEXT_DUE[$mode] - now))
        if [[ "$wait_seconds" -lt 0 || "$next" -lt "$wait_seconds" ]]; then wait_seconds="$next"; fi
      done
      sleep "$wait_seconds" &
      ACTIVE_CHILD=$!
      wait "$ACTIVE_CHILD" || true
      ACTIVE_CHILD=""
      continue
    fi
    cycle=$((cycle + 1))
    if write_health cycle-start --cycle "$cycle"; then
      for mode in "${MODES[@]}"; do
        if [[ "$now" -lt "${NEXT_DUE[$mode]}" ]]; then continue; fi
        OPERATION_HEALTH_STATUS=degraded
        run_selected_cycle "$cycle" "$mode" || true
        MODE_HEALTH["$mode"]="$OPERATION_HEALTH_STATUS"
        if [[ "$mode" == sync-rider-settings && "$OPERATION_HEALTH_STATUS" != success ]]; then
          NEXT_DUE["$mode"]=$((SECONDS + RIDER_SETTINGS_SYNC_RETRY_SECONDS))
        else
          NEXT_DUE["$mode"]=$((SECONDS + MODE_INTERVALS[$mode]))
        fi
      done
      aggregate_health
      if [[ "$CYCLE_HEALTH_STATUS" == success ]]; then cycle_status=0; else cycle_status=1; fi
      if ! write_health finish --status "$CYCLE_HEALTH_STATUS" --stage "$CYCLE_HEALTH_STAGE"; then
        log "code=health_write_failed"
        [[ "$cycle_status" -ne 0 ]] || cycle_status=1
      fi
    else
      log "code=health_write_failed"
      cycle_status=1
    fi
    if is_true "$RUN_ONCE"; then exit "$cycle_status"; fi
    if [[ "$MAX_CYCLES" -gt 0 && "$cycle" -ge "$MAX_CYCLES" ]]; then log "Reached MAX_CYCLES=$MAX_CYCLES; exiting"; exit 0; fi
  done
}

main "$@"
