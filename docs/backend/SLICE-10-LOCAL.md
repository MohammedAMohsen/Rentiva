# Slice 10 local/Postman exercise

Use disposable development data. No live mail or provider is needed. From backend,
with PostgreSQL/Redis available and the existing virtual environment:

```bash
ISOLATED_SUPPORT=True .venv/bin/python scripts/verify_slice10.py --output /tmp/rentiva-support-runtime.json
```

The verifier creates its own database, storage, Redis, Nginx, three Gunicorn workers
and Celery, then removes them. It runs all 26 ordered Postman requests and their
success/authentication examples, real image processing/cleanup and reconnect checks.
Without `--functional-only`, it seeds the common catalog/booking/ledger fixture plus
100 conversations/10,000 messages and measures 20 warmups/100 samples at concurrency 1/5.
The ten measurements cover message pages, conversation lists, visible reply commits,
linked-file metadata and private-image descriptors. Reply measurements use separate
assigned accounts so the existing write throttle remains active.

For manual Postman use, create a fresh local database `rentiva_slice10_manual`
with your existing local PostgreSQL role. Never reuse an operational database.
In each terminal, from `backend/`:

```bash
export DB_NAME=rentiva_slice10_manual
export ISOLATED_SUPPORT=True
export PRIVATE_MEDIA_ROOT=/tmp/rentiva-slice10-private
export REDIS_URL=redis://127.0.0.1:6398
.venv/bin/python manage.py migrate
```

Run each service in a separate terminal with the same environment:

```bash
redis-server --bind 127.0.0.1 --port 6398 --save '' --appendonly no
.venv/bin/python manage.py runserver
.venv/bin/celery -A config worker --pool=solo --loglevel=WARNING
```

In `.venv/bin/python manage.py shell`, create synthetic accounts:

```python
from django.db import connection
from rest_framework_simplejwt.tokens import AccessToken
from apps.wallet.test_fixtures import account

assert connection.settings_dict['NAME'] == 'rentiva_slice10_manual'
owner, other = account('support-owner'), account('support-other')
agent = account('support-agent', 'support')
supervisor = account('support-supervisor', 'support.assign')
```

Import the collection and local environment. Set `customer_token`, `other_token`,
`support_token` and `assign_token` locally from `str(AccessToken.for_user(account))`
for owner, other, agent and supervisor respectively. Set `agent_id=agent.pk`.
Do not save real tokens/passwords in repository files or reports. No scripts are
needed: after Create general conversation, copy `id` to `conversation_id`; after
Customer message copy `id` to `question_id`; after Visible reply copy `id` to
`reply_id`; after Account notifications copy `results[0].id` to `notice_id`.

Run the folder **Slice 10 — Support and receipts** in order:

1. Public hours; enable the customer's optional support email.
2. Create a general conversation; inspect the summary-only supervisor queue; assign.
3. Send a customer message. List/fetch as support: it remains unread.
4. Acknowledge only the displayed question.
5. Reply visibly; repeat the identical key/body and get the same reply, HTTP 200.
6. Add a team note. Reconnect as customer: only the two visible messages appear.
7. Read notifications; acknowledge the actual displayed reply separately.
8. Close and explicitly reopen.
9. Read preference/detail/notified reply/team notes; reject another customer and a changed key.
10. Mark the notification read, then document and release a preservation hold.

The collection supplies success and 401 examples. Hours is public and has no 401 example.
Changing the body/files under an existing message key returns 409. A different
customer or an old assignee gets 404 for content/receipts/downloads. The current
supervisor queue does not grant message access. Revoking the support grant takes
effect on the next request, even with the existing JWT.

Create contextual conversations using `{"booking_id":"<owned-booking-UUID>"}` or
`{"topup_id":"<owned-topup-public-UUID>"}`. Choose one context. The top-up serializer
returns only its public ID/state, never proof, transfer reference or amounts.

Upload each image through the existing `POST /files/` multipart request with
`purpose=support_image`, then poll `/files/{id}/` until ready. Send up to 3 owned,
ready, unexpired file UUIDs in `files`. All files link with the message in one
transaction; a failed file never leaves a partial message. JPEG/PNG/WebP only,
5 MiB and 20 million pixels per image; animated images are rejected by the decoder.
The processed private PNG has no EXIF. Obtain an authorized descriptor from
`GET /support/attachments/{file_id}/`, then use its `url` with
`X-File-Reference: <download_reference>`. Check access again after reassignment.
Internal-note images never become visible to the customer. Linked-file metadata
also requires current conversation access, including for its original uploader;
unlinked uploads remain available to their owner for processing-status polling.

Polling uses `GET /conversations/{id}/messages/?after=<opaque-UUID>` or `before`.
Process every batch while `has_more=true`; keep the returned `after` for reconnect.
A cursor is bound to this account/conversation/assignment version and route visibility.
Never infer reads from polling. `POST .../receipts/` takes `{"messages":["<UUID>"]}`
after display; duplicate acknowledgments keep the first timestamp. The customer
sees `shown_at`, without staff identity. Notification `resource_id`/`occurrence_id`
open `GET /conversations/{resource_id}/messages/{occurrence_id}/`; this read also
has no automatic receipt. Notification read uses `POST /notifications/{id}/read/`.

Support notes use the separate staff `/notes/` route. Assignment uses
`POST /staff/conversations/{id}/assign/` with `{"agent_id":null}` to unassign.
A supervisor may resolve assignment responsibilities after a customer closes.
`POST /staff/conversations/{id}/preservation/` takes `enabled` and a documented
`reason`; releasing a hold starts a new 30-day review clock. No preservation reason
appears in customer output.

`GET/PUT /support/preferences/` reads/changes `email_enabled` (initially false).
A visible reply commits its site notice and email intent. Ordinary intent is due
15 actual minutes later; important replies are due immediately. `important=true`
requires the assigned support role. Due unseen replies group by conversation,
without a new numeric grouping window. Slice 11 must recheck display, preference,
current identity and intent state before dispatch; no mail is sent by 10.

Rejected/unlinked images expire after 24 hours. Linked images stay while open and
30 days after latest final closure/review, subject to related financial or documented
holds. Account closure removes unnecessary general text/images, retaining the
assignment/receipt/audit record and protected case history. Staff must resolve
active assignments before closing their own account.
