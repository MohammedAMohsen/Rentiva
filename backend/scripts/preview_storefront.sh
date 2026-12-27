#!/usr/bin/env bash
set -euo pipefail
umask 077

backend=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
python="$backend/.venv/bin/python"
lab="$backend/.storefront-preview"
pg_bin=$(pg_config --bindir)
db_user=$(id -un)
db=rentiva_storefront_preview
port=55437
preview_host=127.0.0.1
web_host=$preview_host
web_link_host=$web_host
api_port=8031
web_port=8041
redis_port=
mail_delivery=local
assistant_mode=disabled
preview_options=()
assistant=()
launcher=("$python")
if [[ ! -x "$python" || ! -x "$pg_bin/initdb" ]]; then
  printf 'Rentiva preview needs backend/.venv and PostgreSQL server tools.\n' >&2
  exit 1
fi

usage() {
  printf 'Usage: %s [--finance | --accounts [--smtp] [--groq] [--staff-passkeys] | --groq | --claude DAILY_USD_CENTS]\n' "$0" >&2
  exit 2
}

if [[ $# == 1 && $1 == --finance ]]; then
  lab="$lab/finance"
  db=rentiva_finance_preview
  port=55439
  api_port=8033
  web_port=8043
  preview_options+=(
    DJANGO_SETTINGS_MODULE=config.finance_preview
    ISOLATED_TOPUPS=True ISOLATED_REFUNDS=True
  )
elif [[ ${1:-} == --accounts ]]; then
  assistant_mode=local_fake
  for option in "${@:2}"; do
    case "$option" in
      --smtp) mail_delivery=smtp ;;
      --groq) assistant_mode=groq ;;
      --staff-passkeys) preview_options+=(STAFF_PORTAL_PASSKEYS=True) ;;
      *) usage ;;
    esac
  done
  preview_db=$("$python" "$backend/config/accounts_preview_db.py")
  mapfile -t db_settings <<< "$preview_db"
  db=${db_settings[0]}
  db_user=${db_settings[1]}
  lab=${db_settings[2]}
  port=${db_settings[3]}
  preview_host=127.0.0.2
  api_port=8032
  web_port=8042
  web_link_host=localhost
  redis_port=56382
  if [[ $mail_delivery == smtp ]]; then
    preview_options+=(RENTIVA_ACCOUNTS_SMTP=True)
  else
    preview_options+=(RENTIVA_ACCOUNTS_SMTP=False)
  fi
  preview_options+=(
    DJANGO_SETTINGS_MODULE=config.accounts_preview
    ISOLATED_ACCOUNT_CLOSURE=True
    RENTIVA_ACCOUNTS_FINANCE=True
    BOOKING_CONFIRMATION_EMAIL_ENABLED=True
    BOOKING_CHANGE_EMAIL_ENABLED=True
  )
  if [[ $assistant_mode == local_fake ]]; then
    assistant=(
      ISOLATED_ASSISTANT=True
      'ASSISTANT_ACCOUNTING={"input_token_units":1,"output_token_units":4,"daily_budget_units":100000000,"schema_version":"local-v1"}'
    )
  fi
elif [[ $# == 1 && $1 == --groq ]]; then
  assistant_mode=groq
elif [[ $# == 2 && $1 == --claude && $2 =~ ^[1-9][0-9]{0,5}$ ]]; then
  assistant_mode=claude
  assistant=(CLAUDE_ASSISTANT_ENABLED=True "CLAUDE_ASSISTANT_DAILY_USD_CENTS=$2")
  launcher+=("$backend/scripts/assistant_preview_env.py" claude)
elif [[ $# != 0 ]]; then
  usage
fi
if [[ $assistant_mode == groq ]]; then
  assistant=(GROQ_ASSISTANT_ENABLED=True)
  launcher+=("$backend/scripts/assistant_preview_env.py" groq)
fi

if [[ -L "$lab" || -L "$backend/.storefront-preview" ]]; then
  printf 'Rentiva preview requires its own local directory at %s.\n' "$lab" >&2
  exit 1
fi
mkdir -p "$lab"
chmod 700 "$lab"
exec 9>"$lab/run.lock"
if ! flock -n 9; then
  printf 'Rentiva preview is already running at http://%s:%s/.\n' "$web_link_host" "$web_port"
  exit 0
fi

if [[ ! -f "$lab/postgres/PG_VERSION" ]]; then
  "$pg_bin/initdb" -D "$lab/postgres" --auth-local=trust --auth-host=reject --locale=C.UTF-8
fi

cleanup() {
  for pid in "${frontend_pid:-}" "${django_pid:-}" "${scanner_pid:-}" "${worker_pid:-}"; do
    if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || true; fi
  done
  wait "${frontend_pid:-}" "${django_pid:-}" "${scanner_pid:-}" "${worker_pid:-}" 2>/dev/null || true
  if [[ -n ${redis_pid:-} ]]; then
    kill "$redis_pid" 2>/dev/null || true
    wait "$redis_pid" 2>/dev/null || true
  fi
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

pg_options=(-h "$lab" -p "$port" -U "$db_user")
if [[ $("$pg_bin/psql" "${pg_options[@]}" -d postgres -Atc \
  "SELECT 1 FROM pg_database WHERE datname='$db'") != 1 ]]; then
  "$pg_bin/createdb" "${pg_options[@]}" "$db"
fi
if [[ ! -s "$lab/django-key" ]]; then
  "$python" -c 'import secrets; print(secrets.token_urlsafe(48))' > "$lab/django-key"
fi

runtime=(env -i "PATH=$PATH" "LANG=C.UTF-8" PYTHON_DOTENV_DISABLED=1
  "SECRET_KEY=$(<"$lab/django-key")" DEBUG=True "ALLOWED_HOSTS=127.0.0.1,localhost,$preview_host"
  ASSISTANT_LOOPBACK_PREVIEW=True
  PYTEST_VERSION=rentiva-storefront-preview "DB_NAME=$db" "DB_USER=$db_user"
  "DB_HOST=$lab" "DB_PORT=$port" "PRIVATE_MEDIA_ROOT=$lab/private"
  "${preview_options[@]}" "${assistant[@]}" "${launcher[@]}")
django=("${runtime[@]}" "$backend/manage.py")
"${django[@]}" migrate --noinput
"${django[@]}" shell < "$backend/scripts/seed_storefront_preview.py"
if [[ $db == rentiva_finance_preview || $db == rentiva_accounts_preview ]]; then
  "${django[@]}" shell < "$backend/scripts/seed_finance_preview.py"
fi
if [[ -n $redis_port ]]; then
  redis-server --bind "$preview_host" --port "$redis_port" --dir "$lab" \
    --save "" --appendonly no --logfile "$lab/redis.log" 9>&- &
  redis_pid=$!
  pong=
  for _ in {1..30}; do
    kill -0 "$redis_pid"
    pong=$(redis-cli -h "$preview_host" -p "$redis_port" ping 2>/dev/null) || true
    if [[ $pong == PONG ]]; then break; fi
    sleep 0.1
  done
  if [[ $pong != PONG ]]; then
    printf 'Accounts preview Redis did not start. Check %s/redis.log.\n' "$lab" >&2
    exit 1
  fi
  (
    cd -- "$backend"
    exec "${runtime[@]}" -m celery -A config worker --pool=solo --loglevel=INFO \
      --beat --schedule "$lab/celerybeat-schedule" --hostname 'rentiva-accounts-preview@%h'
  ) > "$lab/worker.log" 2>&1 9>&- &
  worker_pid=$!
  "${django[@]}" scan_deliveries --loop > "$lab/delivery-scan.log" 2>&1 9>&- &
  scanner_pid=$!
fi
"${django[@]}" runserver "$preview_host:$api_port" --noreload 9>&- &
django_pid=$!

frontend="$backend/../frontend"
if [[ ! -f "$frontend/node_modules/vite/bin/vite.js" ]]; then
  npm --prefix "$frontend" ci
fi
cd -- "$frontend"
RENTIVA_STOREFRONT_PREVIEW="$api_port" RENTIVA_STOREFRONT_MAIL_DELIVERY="$mail_delivery" node node_modules/vite/bin/vite.js \
  --host "$web_host" --port "$web_port" --strictPort --bypass-lock 9>&- &
frontend_pid=$!

printf '\nStorefront  http://%s:%s/\nDjango Admin  http://%s:%s/admin/\nPreview login file  %s/admin-login.txt\n\n' \
  "$web_link_host" "$web_port" "$preview_host" "$api_port" "$lab"
printf 'Assistant mode  %s\n' "$assistant_mode"
if [[ $web_port == 8042 ]]; then
  printf 'Owner login  %s/owner-login.txt\nFinance login  %s/finance-login.txt\nOperations login  %s/operations-login.txt\n' "$lab" "$lab" "$lab"
  printf 'Sample customer login  %s/customer-login.txt\n' "$lab"
  printf 'Worker log  %s/worker.log\nMail delivery  %s\n\n' "$lab" "$mail_delivery"
  wait -n "$django_pid" "$frontend_pid" "$worker_pid" "$redis_pid" "$scanner_pid"
else
  if [[ $db == rentiva_finance_preview ]]; then
    printf 'Customer login  %s/customer-login.txt\nFinance login  %s/finance-login.txt\n\n' "$lab" "$lab"
  elif [[ ${1:-} == --groq ]]; then
    printf 'Sample customer login  %s/customer-login.txt\n' "$lab"
  fi
  wait -n "$django_pid" "$frontend_pid"
fi
