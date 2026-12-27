# Slice 11 isolated delivery and recovery

S11-D1–D4 apply only to disposable development/test environments. General domain
mail requires `ISOLATED_NOTIFICATIONS=True`. Existing account security mail
keeps its configured backend and persists its intent before enqueue. Booking
confirmation and change receipts have separate opt-ins and use the same delivery machinery.
The accounts preview captures them locally unless launched with `--smtp`.
[Deployment configuration](../../DEPLOY.md#booking-receipts) covers both switches.

Run from `backend/` with the existing local development connection:

```bash
.venv/bin/python scripts/verify_slice11.py --functional-only --output /tmp/rentiva11/runtime.json
# Full approved fixture and 20 warmups/100 samples at concurrency 1 and 5:
.venv/bin/python scripts/verify_slice11.py --output /tmp/rentiva11-measured/runtime.json
```

The verifier refuses foreign database hosts/names. It creates a unique database,
private provider SQLite/mailbox, its own Redis port, Nginx/Gunicorn and solo Celery
workers. It stops only those disposable processes. The database, acceptance store,
mailbox and private synthetic files disappear at the end; sanitized evidence remains.
Use different output directories for separate executions. Never use a shared Redis
service or actual customer data. The commands do not install system services.

The scanner is an ordinary Django command, independent of Redis/Beat:

```bash
python manage.py scan_deliveries
python manage.py scan_deliveries --loop
```

The loop scans every 60 seconds; each work selection is limited to 100. The prepared
`deploy/systemd/rentiva-notifications.{service,timer}` files remain uninstalled and
disabled. Stage 07 owns installation and operational integration. Existing Beat
jobs, domain clocks and global Celery limits are preserved. Delivery publishers
disable broker publish retries and use a scoped one-second connection timeout;
channel I/O has the approved ten-second timeout.

## Delivery protocol

Pending work gets a 120-second queue lease and unique queue token. Lost enqueue
or queued tasks can be reclaimed before sending. A worker rechecks the current
identity, optional preference/display state, domain revision and expiry, then commits
one numbered attempt with a 60-second send lease before calling the channel outside
the transaction. Stale queue tokens and duplicate workers cannot start another send.

Confirmed temporary rejection has six attempts total, with gaps 60/300/900/3600/21600
seconds after the previous failure. Broker failures spend no send attempt. Permanent
rejection/exhaustion requires review. A timeout, disconnect or death after starting
is unknown; elapsed time and a missing provider record never authorize a resend.
Explicit SMTP 4xx/5xx rejection is distinguished from a lost response; connection
cleanup cannot erase a definitive acceptance/rejection. Acceptance is not proof
of arrival in a person's inbox.

The fake preserves each attempt's outcome independently of the app transaction.
Modes are `accept`, `accept_lost`, `temporary`, `temporary_lost`, `permanent`,
`unavailable`, `die_before_accept` and `die_after_accept`; matching may be disabled.
An absent record remains inconclusive. The fixture records the exiting worker PID
and observes its exit before staging lease expiry. These crashes are confined to
disposable solo workers. The verifier stages retry/queue/send lease timestamps to
avoid waiting policy minutes; tests separately assert the actual approved gaps.

## Postman

Import both files in `postman/`. The **Slice 11** folder contains 20 ordered requests;
the verifier executes those exact requests/examples with curl through Nginx.
Copy tokens/IDs manually; no new Postman scripts are added.

| Variable | Synthetic role/value |
|---|---|
| `notification_owner_token`, `notification_other_token` | Two separate activated customers |
| `notification_staff_token` | Operations/finance/support without delivery-review authority |
| `delivery_reviewer_token` | Current explicit `notifications.review` grant |
| `notification_id`, `foreign_notification_id` | The two customers' separate site notices |
| `delivery_id`, `attempt_id` | Current unknown delivery and its same numbered attempt |

For manual use, follow the previous local guides to create results in a separately
authorized disposable environment. Stop its own test worker before creating the
result if preparing the lost-response fixture. Configure that pending delivery
with `accept_lost` and matching disabled, then start that worker. Use only an
isolated database whose name begins `rentiva_slice11_`; the fake requires
`ISOLATED_NOTIFICATIONS=True` and a private `NOTIFICATION_FAKE_ROOT` outside Git.

Requests 1–6 verify owner inbox/count/read replay and foreign refusal. Requests
7–9 exercise the same audited optional support preference as `/support/preferences/`.
Requests 10–15 cover grant separation, metadata and invalid matching evidence.
Temporarily revoke the review grant before request 16 and restore it before 17.
The independent fake acceptance record is evidence for 17; 18 cannot rematch it.
Request 19 reads paginated reconciliation metadata; 20 refuses anonymous access.

`POST /staff/deliveries/{id}/match/` takes `attempt_id`, `outcome`, `reason` and
an evidence reference. `accepted` records truth without sending. `temporary` means
authoritative non-acceptance and returns only to the remaining bounded retry clock;
`permanent` leaves a visible review result. Not-found/elapsed time are not outcomes.
Matching an obsolete attempt records truth but does not revive its reminder.
The grant gives no support body, financial proof or recipient-address access.
Staff/Admin/finance status alone is insufficient. Audit and attempts omit message
bodies, attachments and security tokens.

## Reminders, language and account security

Pickup is −24 actual hours; outstanding handed-over units have −24/−2-hour return
stages. Objection reminders use 09:00 in the saved zone on the saved last objection
date and show the saved exclusive deadline. Creation schedules future instants only;
outage recovery keeps only useful stages. Amend/extend/cancel/handover/last return
and settlement S2 invalidate obsolete work. Late outcomes are immediate once per
new open late-unit issue; they do not create periodic repeated late emails or money
actions. No-show/inspection/objection/financial decision deadlines are unchanged.

Text/HTML use current account language with Arabic fallback. The first attempt
freezes that language and a digest of recipient, sender and content; a changed
payload cannot reuse the same logical key. Optional support uses actual display
receipts, independently of site notice.read_at, and groups due replies per conversation.
Service/security mail remains independent of that opt-out. Closed/banned identity
and expired/changed security-token context are checked before an attempt. Token
timestamps reconstruct the same signed link across a safe retry; tokens are not
stored in intent/attempt/audit metadata. Account closure minimizes the protected
security address snapshot while retaining matching/idempotency history.

The unchanged approved 03A light PNG is bundled at
`apps/notifications/static/brand/rentiva-logo-light.png` and used by the shared email
wrapper. `NOTIFICATION_LOGO_URL` defaults to HTTPS on `DOMAIN` under `/static/brand/`;
stage 07 must host the collected static asset at the approved public HTTPS location.
The local mailbox does not fetch remote images. No provider or asset hosting is
provisioned here. Unit tests cover ar/en and private content omission.

The real exercise verifies readiness/dependency health, authorized booking and top-up
credit during an isolated Redis outage, then scanner/worker recovery with one notice
acceptance and no repeated ledger/booking effect. It also tests queue loss, duplicate
delivery, known rejection, unknown matching and real worker death before/after acceptance.
