# Slice 09 isolated refunds and closure

From `backend/`, with the existing local development connection and CREATEDB:

```bash
.venv/bin/python scripts/verify_slice09.py --functional-only --output /tmp/rentiva-slice09.json
```

This runs all 29 Postman requests and their anonymous-refusal examples through curl and a disposable PostgreSQL,
Redis, Nginx, Gunicorn and Celery environment. It checks an interrupted attempt
through the actual worker and removes its database and files afterward. Omit
`--functional-only` for 20 warm-up and 100 measured requests at concurrency 1
and 5 for four reads plus refund preview/request transactions (100 separate
synthetic accounts keep the normal write throttle). No bank, gateway or email
provider is called.

## Manual Postman setup

Use a fresh local database named `rentiva_slice09_manual`, created by the local
role (never reuse an operational database). In each terminal, from `backend/`:

```bash
export DB_NAME=rentiva_slice09_manual
export ISOLATED_TOPUPS=True ISOLATED_REFUNDS=True ISOLATED_ACCOUNT_CLOSURE=True
export PRIVATE_MEDIA_ROOT=/tmp/rentiva-slice09-private
export REDIS_URL=redis://127.0.0.1:6399
```

Create that database with your local PostgreSQL role, then run:

```bash
.venv/bin/python manage.py migrate
redis-server --bind 127.0.0.1 --port 6399 --save '' --appendonly no
```

Run Redis, Django and Celery in separate terminals with the same environment:

```bash
.venv/bin/python manage.py runserver
.venv/bin/celery -A config worker --pool=solo --loglevel=WARNING
```

Import both JSON files from `postman/`. Repository token/password values are
empty. In `.venv/bin/python manage.py shell`, create the synthetic fixture:

```python
from getpass import getpass
from django.db import connection
from rest_framework_simplejwt.tokens import AccessToken
from apps.wallet.test_fixtures import account, set_operating
from apps.wallet.refund_fixtures import refund_source

assert connection.settings_dict['NAME'] == 'rentiva_slice09_manual'
owner, other = account('refund-owner'), account('refund-other')
ops = account('refund-ops', 'operations')
finance = account('refund-finance', 'finance', 'finance.export')
password = getpass('Local synthetic owner password: ')
owner.set_password(password)
owner.save(update_fields=['password'])
first, _ = refund_source(owner, finance, 100, 'runtime-first')
second, _ = refund_source(owner, finance, 80, 'runtime-second')
set_operating(finance, False)
```

Set `refund_current_password` locally to the password you entered. Set
`customer_token`, `other_customer_token`, `booking_operations_token`, and
`finance_token` from `str(AccessToken.for_user(the_account))`, locally only.
Set `refund_source_second=second.pk` and
`refund_transfer_second=second.transfer.canonical_reference`.
`refund_source` stages trusted synthetic source/payee records, not live money.
The original company's receiving account is never treated as the payer account.

## Run Slice 09 in order

| After request | Copy result into local variables |
|---|---|
| 01, 16, 19, 23 | `preview_id` → `refund_preview_id` |
| 02 | `id` → `refund_id`; oldest `parts[0].id` → `refund_part_first`; `parts[1].id` → `refund_part_second` |
| 08, 11, 25 | `attempt.send_reference` → `refund_send_reference`; `attempt.destination_id` → `refund_destination_id` |
| 17 | `parts[0].id` → `refund_part_small` |
| 20 | `id` → `refund_final_id`; `parts[0].id` → `refund_part_final` |

01–15 hold 100 from the first source and 50 from the second. The first is sent
and matched complete. The second becomes unknown; start recovers its original
reference, direct rejection fails, and an explicit trusted unsent match releases
only its 50. The remaining available balance is 80.

16–18 reserve 10 then reject it before any attempt, returning it to the same
source. 19–26 reserve all 80, verify a replacement for the same original payee,
refuse the old consent, and require a fresh owner preview/consent before sending.
27 exports currency/state totals with a separate grant and reconciles the ledger.
28 closes the zero-balance account with current-password proof. 29 refuses its
old access token immediately. Review current blockers through
`GET /auth/users/closure/`; the actual DELETE rechecks them atomically.

The API only reserves and records a **simulated manual** transfer. Perform no
channel I/O under its locks. A reserved/processing attempt is not proof of a send.
`sent` remains distinct from `complete`; `unknown` retains its hold until a
matching record proves complete or unsent. No second send is authorized.
A newly registered account with the former email is independent and must pass
normal verification. It cannot recover the closed account's history.

## Worker and evidence checks

The verifier normalizes a synthetic proof in the real worker. It separately
ages a disposable attempt past 15 minutes, runs `scan_refund_attempts` twice,
and proves one transition to unknown with no financial movement. Beat schedules
that scanner every five minutes; abandoned attempts still require human matching.
File cleanup keeps the category's existing 24-hour/30-day rules, extended through
an open refund, rental, settlement, dispute or independent claim, then 30 days from
the latest related closure/review. Original funding allocations identify related
bookings; cleanup takes Booking → Wallet → File locks before rechecking. Closure
does not reset those clocks. Finance can record `available=false` on a new
destination version: new previews exclude it, unstarted parts need fresh consent
to an available same-payee replacement, and existing attempts retain their frozen
reference until matched.

## Retention and restore boundary

No backup is created by this slice's verifier. If persistent isolated presentation
backups are used, retain seven days, keep the latest `account.closed` audit records
outside the older snapshot, and reapply each listed account's minimization before
allowing access. Restore into a separate database/files directory with all external
channels and commercial operations disabled. Preserve the closed internal IDs and
financial links, revoke restored tokens, reconcile wallet/source/hold/refund records,
and verify old tokens and addresses cannot regain history. Never expose an older
snapshot before applying later closure records. Production retention and restore
operations require their own approved policy.
