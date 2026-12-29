# Slice 12 local assistant

S12-D1–D5 authorize a deterministic local fake only. No provider/model/tariff,
API key, external trial, paid use, SDK or hosted conversation is configured.
Ordinary catalog, cart, quote and booking routes remain independent of the fake.
The complete20-second turn includes admission, bounded PostgreSQL waits, read tools and finalization; it never renews after a lock wait. Existing tighter rental SQL limits remain in force. The adapter is replaceable; local contract results do not measure real language
understanding, recommendation usefulness, provider latency, billing or retention.

Run from `backend/` using the existing local development connection:

```bash
.venv/bin/python scripts/verify_slice12.py --functional-only --output /tmp/rentiva12-functional/runtime.json
.venv/bin/python scripts/verify_slice12.py --output /tmp/rentiva12-measured/runtime.json
```

The verifier creates a unique disposable PostgreSQL database, private synthetic
files, its own Redis, Nginx, Gunicorn with three workers and an actual Celery
worker. Additional three-worker HTTP servers share that disposable database and
exercise fixed fake failure/delay settings. It stops its processes and removes
the database and files afterwards. Sanitized evidence remains at the output path.
No system service is installed and no external provider connection occurs.

The synthetic fixture has 500 accounts, 300 catalog models, 1,500 units, 30 published packages,
5,000 historical bookings, approximately 20,000 ledger entries, 100 support
conversations/10,000 messages and 1,000 notification events. It seeds the catalog
without loading evaluation labels. `--functional-only` still creates the fixed
fixture and executes the 18 exact Postman requests with curl; it omits benchmarks.
The measured mode uses 20 warm-ups/100 samples at concurrency 1/5 for direct search
and availability, targeting p95 400/800ms. A separate ordinary booking measurement
uses 20 warm-ups and 100 confirmations while two fake calls occupy two of the
three workers; its p95 target remains 1,000ms. Two six-second rounds keep each slow fake turn in flight during the booking
measurement; a separate eight-second injected delay tests round timeout. These
delays are test behavior, not measured provider latency.

## Explicit local configuration

`ISOLATED_ASSISTANT` defaults to false. For a separately created disposable manual
environment, configure these values before starting Django/workers:

```bash
export ISOLATED_ASSISTANT=true
export ASSISTANT_ACCOUNTING='{"input_token_units":1,"output_token_units":4,"daily_budget_units":100000000,"schema_version":"local-v1"}'
export ASSISTANT_FAKE_SCENARIO=default
export ASSISTANT_FAKE_DELAY=0
```

These integer units are an explicit synthetic fixture tariff: one unit per
simulated input token and four per simulated output token. The 100,000,000-unit
fixture budget is neither USD nor permission to spend. No future provider pricing
or budget is selected. Missing/invalid configuration or unavailable accounting
disables new assistant work. Do not copy private `.env` values into evidence.

`ASSISTANT_TRUSTED_PROXIES` is empty by default. Direct guest identity uses
`REMOTE_ADDR`. Only an explicitly trusted exact proxy address may supply a valid
scalar `X-Real-IP`; the proxy must overwrite it from its own client address.
`X-Forwarded-For` never determines an assistant quota key. IP keys are HMACs scoped
to the UTC date; no raw address is retained in assistant accounting.

## Request, review and application

`POST /api/v1/assistant/suggestions/` accepts only declared task fields:
`task`, `query`, `language` (`ar`/`en`), optional sector/package slugs, paired
`start_date`/`end_date`, paired `budget_minor`/`currency`, up to four `owned` entries
containing specifications only, and `required_specs`. Send the returned opaque
`session_id` to continue the same owned task. A UUID alone grants no ownership.
Unknown/private fields are refused. Guest writes require the ordinary CSRF cookie
and `X-CSRFToken`; authenticated requests retain existing JWT authentication.

The response declares `mode=local_fake`, the contract version, task/session status,
validated published model quantities, current server prices, compatibility and
availability, limitations/questions, and ordinary search/cart URLs. A status of
`clarification`, `no_fit`, `unavailable` or `fallback` remains a review outcome.
Missing facts do not establish compatibility. Reasons are plain untrusted text.
No assistant request creates a cart, quote, booking or financial entry.

Apply a reviewed selection only with an explicit ordinary `PATCH /api/v1/cart/`
using its current cart revision, dates and model/package choices. Obtain and review
the ordinary quote, then confirm with the existing idempotent booking route.
Those routes recheck current prices, availability, agreement and funding. An old
assistant price or availability snapshot cannot authorize booking.

`POST /api/v1/assistant/sessions/end/` accepts the owned `session_id` and clears
context immediately. It does not reset daily quotas. Account logout clears all
account assistant contexts; login/shared-device identity changes clear the signed
guest context without merging it into an account. Guest revocation rejects late
requests carrying the old cookie. Account closure also removes session/owner
associations from telemetry and retains necessary unlinked aggregate spend only.

## Quotas and accounting

PostgreSQL uses fixed UTC minute/day windows and enforces guest 3/minute and 10/day plus 20/day per date-scoped HMAC IP;
accounts receive 5/minute and 50/day across all task sessions. Minute/day windows
use UTC. Each principal has one in-flight turn and the application has two slots;
excess work receives HTTP 429 without a queue. Each task lasts at most 30 idle
minutes/two absolute hours/10 turns. Guest cookies are signed, HttpOnly, SameSite
Strict, scoped to `/api/v1/`, and valid for 47 hours within the 48-hour ceiling.

Each attempted fake round reserves its 8,000/1,500 input/output envelope before
invocation. A turn has at most two rounds/four bounded read calls; task totals
cannot exceed 40,000/8,000 tokens. UTF-8 byte counts are disclosed conservative
local bounds, not a vendor tokenizer. Fake/tool calls run outside quota/domain
transactions. The complete turn has a 20-second deadline and each round at most
eight seconds within the remaining deadline. No automatic retry occurs.

Authoritative `local_fake` usage reconciles a reservation once using its original
fixture tariff. Lost responses/missing usage retain the full worst-case charge;
time passing or a timeout does not refund it. Session end/logout cancels context
access immediately while the execution slot remains occupied until the worker
returns or its 20-second lease ends. A late worker cannot restore ended context.

Controlled scenarios are selected by server configuration, never customer input:
`default`, `refused`, `malformed`, `incomplete`, `invented`, `forbidden_tool`,
`essential_loss`, `wrong_price`, `missing_usage`, `429`, `5xx`, `lost_response`,
`timeout`. `ASSISTANT_FAKE_DELAY` injects bounded local sleeping for deadline tests.
None of these proves actual vendor behavior.

## Retention and restore

Only minimized structured context and the last validated model/quantity selection
are retained for active tasks; raw transcripts/provider responses are not stored.
Free text can still contain identifying information despite redaction. No anonymity
claim or external egress is made. End/logout/closure cleanup is immediate; expired
task access is denied immediately and the cleanup sweep removes expired context
within an hour when the scheduler operates.

The Celery task `apps.assistant.tasks.purge_assistant_data` runs every ten minutes.
An independent command provides cleanup without relying on Beat/Redis:

```bash
.venv/bin/python manage.py purge_assistant_data
```

Guest/IP quota rows and old session identity keys are selected for deletion at
47 hours; telemetry at 29 days/23 hours. This leaves an hour below the maximum
48-hour/30-day retention ceilings for scheduler delays. These bounds require a
working sweep; monitor it and use the command for recovery. Unlinked global daily
spend totals remain without customer/task content.

Exclude task context from isolated backups where possible. Any isolated backup
keeps the existing maximum seven-day window. Before restoring traffic, run the
cleanup/minimization workflow and this command, reapply account closures, and
keep external channels disabled. No production backup or deployment is performed.

## Manual server preparation

Create a separate disposable database **before** migration or account setup.
From `backend/`, generate its name once and create it using the documented local
connection in `.env` (credentials remain in memory):

```bash
export DB_NAME="rentiva_s12_manual_$(.venv/bin/python -c 'from uuid import uuid4; print(uuid4().hex[:12])')"
.venv/bin/python - <<'PY_CREATE'
import os
import re
from dotenv import dotenv_values
import psycopg
from psycopg import sql

values = dotenv_values(".env")
name = os.environ["DB_NAME"]
host = values.get("DB_HOST") or ""
if (not re.fullmatch(r"rentiva_s12_manual_[0-9a-f]{12}", name)
        or values.get("DB_NAME") != "rentiva_dev"
        or host not in ("", "localhost", "127.0.0.1")):
    raise SystemExit("Use only the documented local connection and a fresh manual fixture name.")
with psycopg.connect(dbname="postgres", user=values["DB_USER"],
        password=values.get("DB_PASSWORD", ""), host=host,
        port=values.get("DB_PORT") or "5432", connect_timeout=2,
        autocommit=True) as connection:
    connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
print("Created disposable database:", name)
PY_CREATE
```

Copy the **printed database name** into `export DB_NAME=<printed-name>` in every
Django/worker terminal; do not generate another name there. The exported value
overrides `.env`. Use the [existing slice01 manual setup](SLICE-01-LOCAL.md#try-the-api-manually)
for isolated Redis, local console mail, private storage, signup/activation of two
synthetic accounts and an initial manager. Keep the same isolated environment in
every terminal and set `PRIVATE_MEDIA_ROOT=/tmp/<printed-name>-private`. Apply
the explicit local assistant configuration above before starting the processes.
Only migrate/seed this new database; never seed the ordinary development database.

Complete the slice01 signup/activation and initial-manager step first. Bootstrap
that manager **once** with `bootstrap_manager --email <synthetic-manager-email>`;
skip bootstrap if slice01 setup already granted the initial manager. The command
refuses a second bootstrap.

After completing account setup, stop its Django server and worker. Keep the
isolated database and Redis instance. From `backend/`, with the same exported
`DB_NAME` and activated manager:

```bash
.venv/bin/python manage.py migrate
.venv/bin/python manage.py shell -c "from apps.assistant_evaluation.fixture import seed_catalog; seed_catalog()"
.venv/bin/python manage.py publish_demo_calendar <synthetic-manager-email> --isolated
.venv/bin/python manage.py runserver --noreload 127.0.0.1:8000
```

In separate terminals with that same isolated environment, keep the isolated
Redis instance from slice01 running (start it only if stopped) and run `.venv/bin/celery -A config worker --pool=solo
--loglevel=WARNING`. Cleanup can be exercised without Beat with
`.venv/bin/celery -A config call apps.assistant.tasks.purge_assistant_data`, or with
the independent `manage.py purge_assistant_data` command. Stop these local
processes before cleanup. In the original terminal, with the same `DB_NAME`,
remove only this manually created database:

```bash
.venv/bin/python - <<'PY_DROP'
import os
import re
from dotenv import dotenv_values
import psycopg
from psycopg import sql

values = dotenv_values(".env")
name = os.environ["DB_NAME"]
host = values.get("DB_HOST") or ""
if (not re.fullmatch(r"rentiva_s12_manual_[0-9a-f]{12}", name)
        or values.get("DB_NAME") != "rentiva_dev"
        or host not in ("", "localhost", "127.0.0.1")):
    raise SystemExit("Refusing to remove a database outside this local manual fixture.")
with psycopg.connect(dbname="postgres", user=values["DB_USER"],
        password=values.get("DB_PASSWORD", ""), host=host,
        port=values.get("DB_PORT") or "5432", connect_timeout=2,
        autocommit=True) as connection:
    connection.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
print("Removed disposable database:", name)
PY_DROP
unset DB_NAME
```

The removal refuses other names and does not terminate connections. Remove only
the private fixture directory you created after its local services are stopped.
The automated verifier above performs the seed, HTTP/Postman, worker and cleanup
steps itself and removes its separate database; its database is not retained for
manual Postman requests after it exits.

## Postman

Import the existing collection and local environment in `postman/`. Only the
**Slice 12** folder and its six placeholders were added; no Postman scripts were
introduced. Use two activated synthetic accounts and the evaluation catalog in a
separate disposable environment. Set `assistant_customer_token`,
`assistant_other_token` and a future open `assistant_day`. Copy `session_id` from
request 02 into `assistant_session_id`. For guest requests copy the CSRF cookie
from request 12 into `assistant_guest_cookies` (`csrftoken=...`) and its token into
`assistant_csrf`. Browser/Postman cookie handling will retain the separate signed
guest cookie returned by request 13. Examples are partial contract assertions.
Requests 02/03 review, 05 applies explicitly, 07/08 end/refuse stale context,
09/10 exercise missing/mismatched facts, 11/13 exercise CSRF, and 17 preserves
essential package components when the budget is too small.

## Required future activation checkpoint

The owner scheduled real integration after `06-frontend` completion and before
final documentation/readiness approval in `07-launch`. Local acceptance cannot
close it. [The activation handoff](ASSISTANT-ACTIVATION.md) is the detailed reference
for adapter replacement, explicit future configuration/secret placeholders,
provider/account/cost/dependency approval, real usage and retention controls,
held-out semantic evaluation, browser testing and the owner's website review.
No provider/model/tariff, external trial or expenditure is approved now.
