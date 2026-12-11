#!/usr/bin/env bash
# Integration test stack: Twin 8011, Brain 8012, Guardian 8013 (NexaGuard, HTTP only). Usage: stack.sh start|stop|restart|status [twin|brain|guardian|relay|all]
# Everything lives in .temp/integration (never committed); keys come from secrets.env and are never printed.
set -u
ROOT="$(cd "$(dirname "$0")" && pwd)"
TWIN_DIR="$(cd "$ROOT/../.." && pwd)"
cd "$ROOT"; mkdir -p run logs
load() { set -a; . "$ROOT/secrets.env"; set +a; }

# secrets.env gives the Twin TWIN_HMAC_SECRET, TWIN_API_KEY (its key at the Guardian), TWIN_TOOLS_API_KEY (the Guardian's key
# on the Twin's /tools/*), TWIN_BRAIN_API_KEY, TWIN_GUARDIAN_API_KEY and TWIN_OPERATOR_KEY
# live.env (optional, never committed) holds GROQ_API_KEY: with it the Twin writes live citizen messages in free play
# (twin/src/twin/live_messages.py); without it that worker stays off and the Citizens tab shows the profile's pool only.
start_twin() {
  load
  local live=0; if [ -f "$ROOT/live.env" ]; then set -a; . "$ROOT/live.env"; set +a; [ -n "${GROQ_API_KEY:-}" ] && live=1; fi
  (cd "$TWIN_DIR" && TWIN_LIVE_MESSAGES="$live" \
   GUARDIAN_URL=http://127.0.0.1:8013 GUARDIAN_EXTENDED_TYPES="${GUARDIAN_EXTENDED_TYPES:-cctv_anomaly,building_fire,unit_status}" \
   BRAIN_URL=http://127.0.0.1:8012 BRAIN_EVENTS_URL="${TWIN_BRAIN_EVENTS_URL-}" TWIN_SEED="${TWIN_SEED:-7}" TWIN_CITY_DIR="$TWIN_DIR/cities" LOG_DIR="$ROOT/logs" \
   TWIN_CARS="${TWIN_CARS:-20}" TWIN_PEDESTRIANS="${TWIN_PEDESTRIANS:-40}" TWIN_CAR_CRASH_RISK="${TWIN_CAR_CRASH_RISK:-0.1}" TWIN_PED_HIT_RISK="${TWIN_PED_HIT_RISK:-0.1}" \
   setsid nohup uv run uvicorn twin.main:app --port 8011 > "$ROOT/logs/twin.out" 2>&1 & echo $! > "$ROOT/run/twin.pid")
}
start_brain() {
  load
  # the Brain polls {url}/healthz and the Guardian answers /health: the query string absorbs the Brain's suffix
  # CIVIS sends the responses it chose through the Guardian's audit (brain/src/civis_brain/guardian_dispatch.py): STACK_BRAIN_EXECUTE=0 turns it off
  (cd "$ROOT/src/brain" && PYTHONPATH="$PWD/src" CIVIS_GUARDIAN_HEALTH_URL="http://127.0.0.1:8013/health?from=brain" \
   CIVIS_PHASE2_EXECUTE="${STACK_BRAIN_EXECUTE:-1}" CIVIS_GUARDIAN_URL=http://127.0.0.1:8013 CIVIS_GUARDIAN_API_KEY="${BRAIN_API_KEY:-}" \
   setsid nohup "$ROOT/venv-brain/bin/python" -m civis_brain --phase2 --env-file "$ROOT/.env.phase2" > "$ROOT/logs/brain.out" 2>&1 & echo $! > "$ROOT/run/brain.pid")
}
# The relay (civis_relay.py): the City Brain's chosen responses to the Guardian's audit, which forwards them to the Twin.
# No longer needed: CIVIS does this itself now. Kept for a Brain started with STACK_BRAIN_EXECUTE=0.
start_relay() {
  (cd "$ROOT" && setsid nohup python3 civis_relay.py > "$ROOT/logs/relay.out" 2>&1 & echo $! > "$ROOT/run/relay.pid")
}
# The Guardian (guardian/INTERFACE.md): the Twin's signing key, the Twin's key at its door, its own verdict key, the operator
# key of its console, and the key it shows on the Twin's /tools/*. Its state starts clean on every start.
start_guardian() {
  load
  rm -rf "$ROOT/run/guardian-state"; mkdir -p "$ROOT/run/guardian-state"
  (cd "$ROOT/src/guardian" && PYTHONPATH="$PWD/src" GUARDIAN_CONFIG_DIR="$PWD/config" GUARDIAN_STATE_DIR="$ROOT/run/guardian-state" LOG_DIR="$ROOT/logs" \
   TWIN_URL=http://127.0.0.1:8011 BRAIN_URL=http://127.0.0.1:8012 \
   setsid nohup "$ROOT/venv-guardian/bin/uvicorn" guardian.main:create_app --factory --host 127.0.0.1 --port 8013 > "$ROOT/logs/guardian.out" 2>&1 & echo $! > "$ROOT/run/guardian.pid")
}

stop_one() {
  local f="$ROOT/run/$1.pid"
  # the relay holds no port, and setsid forks so its saved pid is not the relay's: find it by its command line
  if [ "$1" = relay ]; then
    rm -f "$f"; pkill -f '[c]ivis_relay.py'; sleep 1; pkill -9 -f '[c]ivis_relay.py'; return 0
  fi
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
    printf "%-9s " "$s"; curl -s -m 2 -o /dev/null -w "HTTP %{http_code}\n" "http://127.0.0.1:$(port_of $s)/health" 2>/dev/null || echo "down"
  done
  printf "%-9s " relay; n=$(pgrep -fc '[c]ivis_relay.py'); case "$n" in 0) echo "down";; 1) echo "running";; *) echo "$n copies running: run restart";; esac
}
wait_up() { for _ in $(seq 1 60); do curl -sf -m 2 -o /dev/null "http://127.0.0.1:$(port_of $1)/health" && return 0; sleep 1; done; echo "$1 did not come up; see logs/$1.out"; return 1; }

cmd="${1:-status}"; which="${2:-all}"
# the relay is only for a Brain that does not send its responses itself (STACK_BRAIN_EXECUTE=0): STACK_RELAY=1 starts it too
targets=$([ "$which" = all ] && echo "guardian twin brain${STACK_RELAY:+ relay}" || echo "$which")
case "$cmd" in
  stop)    for t in relay brain twin guardian; do [ "$which" = all ] || [ "$which" = "$t" ] && stop_one "$t"; done ;;
  start)   for t in $targets; do "start_$t"; [ "$t" = relay ] || wait_up "$t"; done ;;
  restart) for t in relay brain twin guardian; do [ "$which" = all ] || [ "$which" = "$t" ] && stop_one "$t"; done
           for t in $targets; do "start_$t"; [ "$t" = relay ] || wait_up "$t"; done ;;
  status)  status ;;
  *) echo "usage: $0 start|stop|restart|status [twin|brain|guardian|relay|all]" ;;
esac
