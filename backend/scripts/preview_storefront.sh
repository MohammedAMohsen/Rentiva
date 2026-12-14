#!/usr/bin/env bash
set -euo pipefail
umask 077

backend=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
python="$backend/.venv/bin/python"
lab="$backend/.storefront-preview"
pg_bin=$(pg_config --bindir)
db=rentiva_storefront_preview
port=55437
assistant=()
launcher=("$python")
if [[ $# == 1 && $1 == --groq ]]; then
  assistant=(GROQ_ASSISTANT_ENABLED=True)
  launcher+=("$backend/scripts/assistant_preview_env.py" groq)
elif [[ $# == 2 && $1 == --claude && $2 =~ ^[1-9][0-9]{0,5}$ ]]; then
  assistant=(CLAUDE_ASSISTANT_ENABLED=True "CLAUDE_ASSISTANT_DAILY_USD_CENTS=$2")
  launcher+=("$backend/scripts/assistant_preview_env.py" claude)
elif [[ $# != 0 ]]; then
  printf 'Usage: %s [--groq | --claude DAILY_USD_CENTS]\n' "$0" >&2
  exit 2
fi

if [[ ! -x "$python" || ! -x "$pg_bin/initdb" ]]; then
  printf 'Rentiva preview needs backend/.venv and PostgreSQL server tools.\n' >&2
  exit 1
fi
if [[ -L "$lab" ]]; then
  printf 'Rentiva preview requires its own local directory at %s.\n' "$lab" >&2
  exit 1
fi
mkdir -p "$lab"
chmod 700 "$lab"
exec 9>"$lab/run.lock"
if ! flock -n 9; then
  printf 'Rentiva preview is already running at http://127.0.0.1:8041/.\n'
  exit 0
fi

if [[ ! -f "$lab/postgres/PG_VERSION" ]]; then
  "$pg_bin/initdb" -D "$lab/postgres" --auth-local=trust --auth-host=reject --locale=C.UTF-8
fi

cleanup() {
  for pid in "${frontend_pid:-}" "${django_pid:-}"; do
    if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || true; fi
  done
  wait "${frontend_pid:-}" "${django_pid:-}" 2>/dev/null || true
  if [[ ${started_pg:-0} == 1 ]]; then
    "$pg_bin/pg_ctl" -D "$lab/postgres" -m fast -w stop
  fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if ! "$pg_bin/pg_ctl" -D "$lab/postgres" status >/dev/null; then
  "$pg_bin/pg_ctl" -D "$lab/postgres" -l "$lab/postgres.log" \
    -o "-h '' -k '$lab' -p $port" -w start 9>&-
  started_pg=1
fi

pg_options=(-h "$lab" -p "$port" -U "$(id -un)")
if [[ $("$pg_bin/psql" "${pg_options[@]}" -d postgres -Atc \
  "SELECT 1 FROM pg_database WHERE datname='rentiva_storefront_preview'") != 1 ]]; then
  "$pg_bin/createdb" "${pg_options[@]}" "$db"
fi
if [[ ! -s "$lab/django-key" ]]; then
  "$python" -c 'import secrets; print(secrets.token_urlsafe(48))' > "$lab/django-key"
fi

django=(env -i "PATH=$PATH" "LANG=C.UTF-8" PYTHON_DOTENV_DISABLED=1
  "SECRET_KEY=$(<"$lab/django-key")" DEBUG=True ALLOWED_HOSTS=127.0.0.1,localhost
  ASSISTANT_LOOPBACK_PREVIEW=True
  PYTEST_VERSION=rentiva-storefront-preview "DB_NAME=$db" "DB_USER=$(id -un)"
  "DB_HOST=$lab" "DB_PORT=$port" "PRIVATE_MEDIA_ROOT=$lab/private"
  "${assistant[@]}" "${launcher[@]}" "$backend/manage.py")
"${django[@]}" migrate --noinput
"${django[@]}" shell < "$backend/scripts/seed_storefront_preview.py"
"${django[@]}" runserver 127.0.0.1:8031 --noreload 9>&- &
django_pid=$!

frontend="$backend/../frontend"
if [[ ! -f "$frontend/node_modules/vite/bin/vite.js" ]]; then
  npm --prefix "$frontend" ci
fi
cd -- "$frontend"
RENTIVA_STOREFRONT_PREVIEW=1 node node_modules/vite/bin/vite.js \
  --host 127.0.0.1 --port 8041 --strictPort 9>&- &
frontend_pid=$!

printf '\nStorefront  http://127.0.0.1:8041/\nDjango Admin  http://127.0.0.1:8031/admin/\nPreview login file  %s/admin-login.txt\n\n' "$lab"
wait -n "$django_pid" "$frontend_pid"
