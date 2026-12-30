#!/usr/bin/env bash
# Run Rentiva on this machine: Django, the Celery worker, the notification
# scanner and the website. Works from a fresh clone. Ctrl+C stops everything.
#
#   backend/scripts/run_local.sh            demo mail is saved in backend/.local/mail
#   backend/scripts/run_local.sh --smtp     security mail, staff invitations and booking receipts are really sent
#   backend/scripts/run_local.sh --no-web   without the website
set -euo pipefail
umask 077

backend=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
frontend=$(cd -- "$backend/../frontend" && pwd)
python="$backend/.venv/bin/python"
state="$backend/.local"
api_port=8000
web_port=5173
smtp=False
web=True

fail() {
  printf '\n%s\n' "$*" >&2
  exit 1
}

for option in "$@"; do
  case "$option" in
    --smtp) smtp=True ;;
    --no-web) web=False ;;
    *) fail "Unknown option $option. Use --smtp or --no-web." ;;
  esac
done

cd -- "$backend"
if [[ ! -f .env ]]; then
  sed "s|^SECRET_KEY=.*|SECRET_KEY=$(python3 -c 'import secrets; print(secrets.token_urlsafe(50))')|" \
    .env.example > .env
  fail "Created backend/.env. Set DB_PASSWORD in it, then run this command again.
No 'rentiva' role in PostgreSQL yet? See docs/backend/RUNNING.md."
fi

mkdir -p "$state"
# One copy per clone: two workers would run every scheduled job twice.
exec 9>"$state/run.lock"
flock -n 9 || fail "Rentiva is already running from this folder."

# Reinstall only for a new environment or a changed requirements.txt.
if [[ ! -x "$python" ]] || ! cmp -s requirements.txt "$state/installed-requirements.txt"; then
  [[ -x "$python" ]] || python3 -m venv .venv
  "$python" -m pip install --quiet --requirement requirements.txt
  cp requirements.txt "$state/installed-requirements.txt"
fi
if [[ $web == True && ! -d "$frontend/node_modules" ]]; then
  npm --prefix "$frontend" ci
fi

for port in $api_port $([[ $web == True ]] && echo $web_port); do
  if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
    fail "Port $port is in use. Stop the program that uses it, then try again."
  fi
done

# Background work runs in the real worker here, as it does on a server.
export DEMO_SMTP=$smtp CELERY_ALWAYS_EAGER=False
# The assistant may answer guests on this machine (plan 02 replaces it).
export ASSISTANT_LOOPBACK_PREVIEW=True
"$python" manage.py prepare_demo
"$python" -c 'import redis, config.settings as s; redis.from_url(s.REDIS_URL, socket_timeout=3).ping()' \
  2>/dev/null || fail "Cannot reach Redis at REDIS_URL in backend/.env. Start Redis, then try again."
if [[ $smtp == True ]]; then
  "$python" -c 'import sys, config.settings as s; sys.exit(not (s.EMAIL_HOST_USER and s.EMAIL_HOST_PASSWORD))' \
    || fail "--smtp needs EMAIL_USER and EMAIL_PASS in backend/.env."
fi
# The programs are not running yet, so uploads finish inside the command. Demo
# people have no mailbox: their mail goes to files even with --smtp.
DEMO_SMTP=False CELERY_ALWAYS_EAGER=True "$python" manage.py seed_demo \
  || printf '\nSome demo data is missing (see above). Rentiva starts without it.\n' >&2

pids=()
cleanup() {
  trap - EXIT INT TERM
  # Each program leads its own group, so its children stop with it.
  for pid in "${pids[@]}"; do kill -TERM -- "-$pid" 2>/dev/null || true; done
  wait
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

start() {
  local log=$1
  shift
  setsid "$@" > "$state/$log.log" 2>&1 9>&- &
  pids+=($!)
}
start django "$python" manage.py runserver "127.0.0.1:$api_port"
start worker "$python" -m celery -A config worker --beat --concurrency=2 --loglevel=INFO \
  --schedule "$state/celerybeat-schedule" --hostname 'rentiva-local@%h'
start notifications "$python" manage.py scan_deliveries --loop
if [[ $web == True ]]; then
  start web npm --prefix "$frontend" run dev -- --port "$web_port" --strictPort
fi

for _ in {1..60}; do
  curl --silent --fail --output /dev/null "http://127.0.0.1:$api_port/api/ready/" && ready=1 && break
  sleep 0.5
done
[[ ${ready:-} == 1 ]] || fail "Django did not start. Read $state/django.log."

admin=$("$python" -c 'import config.settings as s; print(s.ADMIN_URL)')
printf '\n'
[[ $web == False ]] || printf 'Website   http://localhost:%s/\n' "$web_port"
printf 'API docs  http://127.0.0.1:%s/api/schema/swagger-ui/\nAdmin     http://127.0.0.1:%s/%s\n' \
  "$api_port" "$api_port" "$admin"
printf 'Logins    %s\n' "$state/demo-logins.txt"
if [[ $smtp == True ]]; then
  printf 'Mail      security mail, staff invitations and booking receipts are REALLY SENT; other kinds wait\n'
else
  printf 'Mail      saved in %s\n' "$state/mail"
fi
printf 'Logs      %s/*.log\n\nPress Ctrl+C to stop.\n' "$state"

wait -n "${pids[@]}" || true
fail "One of the programs stopped, so the rest were stopped too. Read $state/*.log."
