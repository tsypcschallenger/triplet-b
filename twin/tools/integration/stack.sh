#!/usr/bin/env bash
# Integration test stack: Twin 8011, Brain 8012, Guardian 8013, broker 1883. Usage: stack.sh start|stop|restart|status [twin|brain|guardian|broker|all]
# Everything lives in .temp/integration (never committed); keys come from secrets.env and are never printed.
set -u
ROOT="$(cd "$(dirname "$0")" && pwd)"
TWIN_DIR="$(cd "$ROOT/../.." && pwd)"
cd "$ROOT"; mkdir -p run logs
load() { set -a; . "$ROOT/secrets.env"; set +a; }

start_twin() {
  load
  local scheme=http port=1883 tls=""
  [ "${TLS:-0}" = 1 ] && { scheme=https; port=8883; tls="GUARDIAN_MQTT_CA_FILE=$ROOT/certs/ca.pem GUARDIAN_MQTT_CERT_FILE=$ROOT/certs/twin.pem GUARDIAN_MQTT_KEY_FILE=$ROOT/certs/twin.key"; }
  (cd "$TWIN_DIR" && env $tls \
   GUARDIAN_URL=$scheme://127.0.0.1:8013 GUARDIAN_MQTT_HOST=127.0.0.1 GUARDIAN_MQTT_PORT=$port GUARDIAN_EVENT_HMAC_KEY="$TWIN_EVENT_HMAC_KEY" \
   BRAIN_URL=http://127.0.0.1:8012 BRAIN_EVENTS_URL="${TWIN_BRAIN_EVENTS_URL-}" TWIN_SEED="${TWIN_SEED:-7}" TWIN_CITY_DIR="$TWIN_DIR/cities" LOG_DIR="$ROOT/logs" \
   TWIN_CARS="${TWIN_CARS:-20}" TWIN_PEDESTRIANS="${TWIN_PEDESTRIANS:-40}" TWIN_CAR_CRASH_RISK="${TWIN_CAR_CRASH_RISK:-0.1}" TWIN_PED_HIT_RISK="${TWIN_PED_HIT_RISK:-0.1}" \
   setsid nohup uv run uvicorn twin.main:app --port 8011 > "$ROOT/logs/twin.out" 2>&1 & echo $! > "$ROOT/run/twin.pid")
}
start_brain() {
  load
  local url=http://127.0.0.1:8013 tls=""
  [ "${TLS:-0}" = 1 ] && { url=https://127.0.0.1:8013; tls="CIVIS_GUARDIAN_CA_FILE=$ROOT/certs/ca.pem CIVIS_GUARDIAN_CERT_FILE=$ROOT/certs/brain.pem CIVIS_GUARDIAN_CERT_KEY_FILE=$ROOT/certs/brain.key"; }
  (cd "$ROOT/src/brain" && env $tls PYTHONPATH="$PWD/src" CIVIS_GUARDIAN_HEALTH_URL=$url \
   setsid nohup "$ROOT/venv-brain/bin/python" -m civis_brain --phase2 --env-file "$ROOT/.env.phase2" > "$ROOT/logs/brain.out" 2>&1 & echo $! > "$ROOT/run/brain.pid")
}
start_guardian() {
  local envf="$ROOT/guardian.env"; [ "${TLS:-0}" = 1 ] && envf="$ROOT/guardian-tls.env"
  (cd "$ROOT/src/guardian" && PYTHONPATH="$PWD" GUARDIAN_ENV_FILE="$envf" \
   setsid nohup "$ROOT/venv-guardian/bin/python" -m src.main > "$ROOT/logs/guardian.out" 2>&1 & echo $! > "$ROOT/run/guardian.pid")
}
start_broker() {
  if [ "${TLS:-0}" = 1 ]; then
    docker rm -f integration-mosquitto-tls >/dev/null 2>&1
    docker run -d --name integration-mosquitto-tls -p 127.0.0.1:8883:8883 -v "$ROOT/mq/mosquitto-tls.conf:/mosquitto/config/mosquitto.conf:ro" -v "$ROOT/certs:/mosquitto/certs:ro" eclipse-mosquitto:2 >/dev/null; return
  fi
  docker start integration-mosquitto >/dev/null 2>&1 || docker run -d --name integration-mosquitto -p 127.0.0.1:1883:1883 -v "$ROOT/mq/mosquitto.conf:/mosquitto/config/mosquitto.conf:ro" eclipse-mosquitto:2 >/dev/null; }

stop_one() {
  local f="$ROOT/run/$1.pid"
  [ -f "$f" ] || return 0
  local pid; pid=$(cat "$f")
  # the process group, since uv starts uvicorn as a child
  kill -- "-$pid" 2>/dev/null || kill "$pid" 2>/dev/null
  for _ in $(seq 1 20); do kill -0 "$pid" 2>/dev/null || break; sleep 0.3; done
  kill -9 -- "-$pid" 2>/dev/null; rm -f "$f"
  # whatever still holds the port (a copy this script lost track of)
  local port; port=$(port_of "$1"); [ -n "$port" ] || return 0
  for p in $(ss -ltnp "sport = :$port" 2>/dev/null | grep -o 'pid=[0-9]*' | cut -d= -f2 | sort -u); do kill "$p" 2>/dev/null; done
  sleep 1
  for p in $(ss -ltnp "sport = :$port" 2>/dev/null | grep -o 'pid=[0-9]*' | cut -d= -f2 | sort -u); do kill -9 "$p" 2>/dev/null; done
}
port_of() { case "$1" in twin) echo 8011;; brain) echo 8012;; guardian) echo 8013;; esac; }
status() {
  for s in twin brain guardian; do
    printf "%-9s " "$s"; if [ "$s" = guardian ] && [ "${TLS:-0}" = 1 ]; then curl -s -m 2 --cacert "$ROOT/certs/ca.pem" --cert "$ROOT/certs/ui.pem" --key "$ROOT/certs/ui.key" -o /dev/null -w "HTTP %{http_code} (mTLS)\n" "https://127.0.0.1:8013/healthz" 2>/dev/null || echo "down"; else curl -s -m 2 -o /dev/null -w "HTTP %{http_code}\n" "http://127.0.0.1:$(port_of $s)/$([ $s = guardian ] && echo healthz || echo health)" 2>/dev/null || echo "down"; fi
  done
  printf "%-9s " broker; docker ps --filter name=integration-mosquitto --format '{{.Status}}' | head -1
}
wait_up() { for _ in $(seq 1 60); do if [ "$1" = guardian ] && [ "${TLS:-0}" = 1 ]; then curl -s -m 2 --cacert "$ROOT/certs/ca.pem" --cert "$ROOT/certs/ui.pem" --key "$ROOT/certs/ui.key" -o /dev/null "https://127.0.0.1:8013/healthz" && return 0; else curl -s -m 2 -o /dev/null "http://127.0.0.1:$(port_of $1)/$([ $1 = guardian ] && echo healthz || echo health)" && return 0; fi; sleep 1; done; echo "$1 did not come up; see logs/$1.out"; return 1; }

cmd="${1:-status}"; which="${2:-all}"
targets=$([ "$which" = all ] && echo "broker guardian twin brain" || echo "$which")
case "$cmd" in
  stop)    for t in brain twin guardian; do [ "$which" = all ] || [ "$which" = "$t" ] && stop_one "$t"; done ;;
  start)   for t in $targets; do "start_$t"; [ "$t" = broker ] && sleep 2 || wait_up "$t"; done ;;
  restart) for t in $targets; do [ "$t" = broker ] || stop_one "$t"; "start_$t"; [ "$t" = broker ] || wait_up "$t"; done ;;
  status)  status ;;
  *) echo "usage: $0 start|stop|restart|status [twin|brain|guardian|broker|all]" ;;
esac
