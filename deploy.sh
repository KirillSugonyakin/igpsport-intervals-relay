#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")"

echo "==> Updating repository"
git pull --ff-only
export ENV_FILE="${ENV_FILE:-prod.env}"
if [[ ! -f "$ENV_FILE" ]]; then echo "ERROR: env file not found" >&2; exit 1; fi
compose_args=(--env-file "$ENV_FILE")
verify_timeout="${DEPLOY_VERIFY_TIMEOUT_SECONDS:-600}"
poll_interval="${DEPLOY_VERIFY_POLL_SECONDS:-5}"
for value in "$verify_timeout" "$poll_interval"; do
  if ! [[ "$value" =~ ^[1-9][0-9]{0,5}$ ]]; then echo "ERROR: invalid deployment timeout" >&2; exit 2; fi
done
health_cmd=(python3 /app/scripts/relay_health.py check --path /tmp/relay-health.json)
previous_report="$(timeout 5s docker compose "${compose_args[@]}" exec -T relay "${health_cmd[@]}" 2>/dev/null || true)"
previous_session="$(printf '%s' "$previous_report" | python3 -c 'import json,sys,uuid
try:
 print(uuid.UUID(json.load(sys.stdin)["session_id"]))
except Exception:
 pass')"

echo "==> Building and starting containers"
docker compose "${compose_args[@]}" up -d --build --remove-orphans --force-recreate
if [[ -n "$previous_session" ]]; then health_cmd+=(--different-session "$previous_session"); fi

echo "==> Verifying fresh completed sync cycle"
deadline=$((SECONDS + verify_timeout))
while (( SECONDS < deadline )); do
  remaining=$((deadline - SECONDS))
  container_id="$(timeout "${remaining}s" docker compose "${compose_args[@]}" ps -q relay)" || break
  if [[ -z "$container_id" ]]; then echo "ERROR: relay container absent" >&2; exit 1; fi
  remaining=$((deadline - SECONDS))
  (( remaining > 0 )) || break
  state="$(timeout "${remaining}s" docker inspect --format '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}} {{.RestartCount}}' "$container_id")" || break
  read -r running health restarts <<< "$state"
  if [[ "$running" != running || "$restarts" != 0 ]]; then echo "ERROR: relay stopped or restarted during verification" >&2; exit 1; fi
  remaining=$((deadline - SECONDS))
  (( remaining > 0 )) || break
  if [[ "$health" == healthy ]] && report="$(timeout "${remaining}s" docker compose "${compose_args[@]}" exec -T relay "${health_cmd[@]}" 2>/dev/null)"; then
    printf '%s\n' "$report"
    docker compose "${compose_args[@]}" ps
    echo "==> Deploy complete"
    exit 0
  fi
  remaining=$((deadline - SECONDS))
  (( remaining > 0 )) || break
  delay="$poll_interval"
  (( delay <= remaining )) || delay="$remaining"
  sleep "$delay"
done
echo "ERROR: no fresh successful relay cycle before verification timeout" >&2
exit 1
