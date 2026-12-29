# Slice 01 local and Postman guide

Use isolated local accounts/files. The normal development database is `rentiva_dev`; the verifier below creates a separate, uniquely named lab database and removes only that database and its own processes. It never enables commercial operations, contacts live mail or changes system services.

## Reproduce the complete verification

From the project root:

```bash
backend/.venv/bin/python backend/scripts/verify_slice01.py --output /tmp/rentiva-slice01-runtime.json
```

Prerequisites: the existing local PostgreSQL credentials in `backend/.env`, the existing Python environment, Redis, Nginx and curl binaries. The database user must be able to create the disposable database, as Django's normal test runner already requires. No package installation is performed. Ports, private roots and signing key are isolated; only statuses/timings enter the result. The script uses 500 seeded accounts plus one HTTP-created customer, real Celery/Redis/Nginx/Gunicorn and a local fake-mail backend. It exercises actual HTTP, one authenticated curl request and worker processing, then benchmarks supported routes at concurrency 1/5 with 20 warm-up and 100 measured requests each. Future catalog/booking/ledger fixtures do not exist in slice 01.

`--functional-only` performs the same functional flow without asserting wall-clock latency on a shared CI runner. CI includes that functional exercise and strict OpenAPI validation. Local benchmarks use Gunicorn's three bounded workers from the deployment template. Earlier runserver diagnostic results are retained separately; they are not passing benchmarks. These local runs are not a deployment or remote CI result.

## Try the API manually

Use a dedicated local Redis port, for example 16381 if free. In one terminal:

```bash
redis-server --bind 127.0.0.1 --port 16381 --save "" --appendonly no
```

In each Django/worker terminal, from `backend/`, export the same local settings. Do not copy or replace the existing `.env`:

```bash
export REDIS_URL=redis://127.0.0.1:16381
export DEBUG=True CELERY_ALWAYS_EAGER=False
export EMAIL_USER= EMAIL_PASS= GOOGLE_CLIENT_ID= SENTRY_DSN=
```

Then start Django in one terminal:

```bash
.venv/bin/python manage.py migrate
.venv/bin/python manage.py runserver 127.0.0.1:8000
```

And one worker/Beat process in another:

```bash
.venv/bin/celery -A config worker --pool=solo --loglevel=WARNING -B --schedule=/tmp/rentiva-slice01-beat
```

Stop these processes with Ctrl+C when finished. Do not stop any existing shared Redis service. With the isolated fake/console mail configuration above, activation and invitation text appears in the worker terminal. It contains temporary references: do not paste it into reports or export populated Postman secrets. If processing is pending after broker failure, this local command processes the DB work directly:

```bash
.venv/bin/python manage.py process_pending_files
```

1. Import `postman/Rentiva.postman_collection.json` and `Rentiva-local.postman_environment.json`. Select the local environment; use **127.0.0.1 consistently**. Set your isolated email/password only locally. Keep Postman's cookie jar enabled.
2. Run 01 bootstrap; copy `csrfToken` into `csrf_token`. Run 02 signup without a photo. From the worker's activation mail, copy `uid` and `token` into the environment and run 03. Run 04 login; its only script reads the JSON body, then stores `access` as `access_token`. Bootstrap again after login because CSRF rotates.
3. Request 05 profile returns `avatar: null`; 06 status returns three false flags. These are working Backend states, not rendered fallback UI.
4. For the **initial** manager only, register/activate a chosen local account, then run `.venv/bin/python manage.py bootstrap_manager --email manager@example.test`. Replace that example with the chosen activated local email. This command records administrative grants/audit, refuses a second bootstrap and grants no finance/support permission. No persistent manager was created automatically during this slice.
5. Log in as that manager; 07 lists the scoped paginated team. Run 08 invitation to a different activated email, copy its returned ID and the mail's `staff_reference`, then log in as the invited account and run 09. A mismatching third email gets 404; expiry/replay gives 400. An issuer cannot self-accept after changing email. A revoked inviter cannot grant through an old invitation.
6. The sample invitation grants `team.manage` so 07 first returns 200 for the invitee. As the original manager, run 10 with an empty list. Reuse the **unchanged invitee access token**: 07 now returns 403. 11 revokes a separate pending invitation. Own grant editing is refused. A mail state `sending`/`needs_review` is not silently resent: review it, revoke and reissue where appropriate.
7. As settings manager, 12 publishes a new closed configuration version. 19 attempts opening and receives `409 commercial_operations_disabled`, without an additional version. HQ timezone/currency/calendar and actual opening remain later approved work.
8. As a customer, 13 uploads a local JPEG/PNG/WebP; select the file in Postman form-data. Copy `id` into `file_id`, and use 14 until `ready`. Invalid bytes return 422 on polling; oversize returns 413. While pending, linking returns 409 and preserves the old photo.
9. Run 15 to link it, then 05 to copy `avatar.download_reference` into `file_reference`. 16 downloads WebP using Bearer **and** `X-File-Reference`; the reference is not part of the URL. It expires after five minutes and still checks current owner/link. Switch to another account and run 18/16: 404. Staff/Admin flags do not change that result.
10. Run 17 clear; profile returns null and the previous download reference returns 404. Expired unlinked avatars are cleaned after the grace check; held/retained/referenced files are preserved. No evidence-retention deletion or frontend fallback is implemented by this action.

Success examples in the collection are explicitly abbreviated; IDs/timestamps are illustrative. Refusal examples identify the changed input or throttle precondition. An empty 204 body is intentional. No assertion scripts, response-variable capture beyond the two-line login script, real tokens or credentials are saved in the collection/environment.

The worker link `/staff/invitation` is a future frontend route. Until 06, acceptance is the documented API action with the mailed reference. A plain `<img src>` cannot provide the Bearer/reference headers: 06 fetches the private bytes and creates a temporary blob URL, clearing it on change/logout. No Service Worker/shared/offline image cache is allowed.
