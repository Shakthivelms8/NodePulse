#!/usr/bin/env bash
# Run against a healthy, disposable NodePulse container with simulation enabled.
set -euo pipefail

id=$(docker inspect --format '{{.Id}}' "${1:?NodePulse container ID required}")
base=http://127.0.0.1:8080
restart_count=$(docker inspect --format '{{.RestartCount}}' "$id")
test "$(docker inspect --format '{{.State.Health.Status}}' "$id")" = healthy

json_field() {
  python3 -c 'import json, sys; print(json.load(sys.stdin)[sys.argv[1]])' "$1"
}

# Allow the container to complete Docker's initial restart-policy window.
uptime=$(curl -fsS --max-time 3 "$base/api/info" | json_field uptime_seconds)
if (( uptime < 10 )); then
  sleep "$((10 - uptime))"
fi

config=$(curl -fsS --max-time 3 "$base/api/admin/config")
old_instance=$(json_field instance_id <<< "$config")
csrf=$(json_field csrf_token <<< "$config")
test -n "$csrf"
test "$(json_field enabled <<< "$config")" = True

status=$(curl -sS --max-time 3 --output /dev/null --write-out '%{http_code}' \
  --request POST --header "Origin: $base" --header "X-CSRF-Token: $csrf" \
  "$base/api/admin/crash")
test "$status" = 202

for ((attempt = 0; attempt < 30; attempt++)); do
  read -r current_id count health <<< "$(docker inspect --format \
    '{{.Id}} {{.RestartCount}} {{.State.Health.Status}}' "$id")"
  if [[ "$current_id" == "$id" && "$count" -gt "$restart_count" && "$health" == healthy ]]; then
    instance=$(curl -fsS --max-time 3 "$base/api/info" | json_field instance_id)
    test "$instance" != "$old_instance"
    curl -fsS --max-time 3 "$base/health" > /dev/null
    printf 'Container %s returned healthy with restart count %s -> %s and a new instance ID.\n' \
      "$id" "$restart_count" "$count"
    exit 0
  fi
  sleep 1
done
echo 'NodePulse did not record a healthy automatic restart within 30 seconds.' >&2
exit 1
