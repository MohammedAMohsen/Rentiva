# Rentiva configuration reference

Every variable the backend reads, in the same groups as
[`backend/.env.example`](backend/.env.example). That file is for a developer
machine; a server starts from
[`deploy/env.production.example`](deploy/env.production.example).
See [RUNNING.md](docs/backend/RUNNING.md) to run locally and [DEPLOY.md](DEPLOY.md) to deploy.

A variable marked *optional* has a working default and is absent from the
example files on purpose.

## 1. Basics

| Variable | Local | Server | Why |
|---|---|---|---|
| `SECRET_KEY` | generated | a new one, 50 random characters | Signs tokens and sessions. Never share it between projects |
| `DEBUG` | `True` | `False` | `True` on a server shows any visitor your code and settings at the first error |
| `DEMO_MODE` | `True` | `False` | See below |
| `SITE_NAME` | `Rentiva` | `Rentiva` | Appears in every email and in the API docs title |
| `LANGUAGE_CODE` | `ar` | `ar` | Fallback language: `ar`, `en` or `en-us`. An account's own language wins |
| `FRONTEND_URL` | `localhost:5173` | `rentiva.example.invalid` | **No `http://`** — every mailed link is built from it |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | your domains | With `DEBUG=False` Django refuses to start if it is empty |
| `CSRF_TRUSTED_ORIGINS` | the Vite origins | `https://rentiva.example.invalid` | **With** the scheme, unlike `FRONTEND_URL` |
| `CORS_ALLOWED_ORIGINS` | the Vite origins | empty | The front end is same-origin on a server |
| `ADMIN_URL` | `admin/` | a private word | `/admin/` is the first path scanners try. **Change it in `deploy/nginx/*.conf` too**, or the panel disappears with no error |
| `SERVE_SPA` | `False` | `True` | Django serves the built front end |
| `PRIVATE_MEDIA_ROOT` | optional: `private-media/` beside `backend/` | `/srv/rentiva/private` | Private files. Outside the code and never under a public alias |
| `CUTOUT_MODEL_PATH` | optional: empty | `/srv/rentiva/models/isnet-general-use.onnx` | The model that removes a photo's background. Empty switches it off and photos stay original. `manage.py fetch_cutout_model` puts the file there |
| `MEDIA_ROOT` | optional: `backend/media/` | `/srv/rentiva/media` | A deploy replaces the code; `git clean -fd` inside it would delete uploads |
| `SPA_INDEX` | optional: `frontend/dist/index.html` | — | The built front end's page |

### `DEMO_MODE`

Opens the features that only invented data may use: top-ups, refunds, inspection
photos, account closure, support images and hours, and all notification channels.
Without it they are closed; [ARCHITECTURE.md](docs/backend/ARCHITECTURE.md#5-ما-يبقى-مغلقاً-عند-النشر-ويحتاج-قراراً)
lists the decision each one waits for.

- Django refuses to start with it when `DEBUG=False`, or when `DB_HOST` is
  another machine. `PGHOSTADDR` and `PGSERVICE` must be unset for the same
  reason. The message says what to change. A tunnel to a remote database looks
  local, so no setting can catch it.
- Mail is saved in `backend/.local/mail`. `scripts/run_local.sh --smtp` sets
  `DEMO_SMTP=True` for that run: security mail, staff invitations and booking
  receipts are really sent, as on a server, and the other kinds wait.
- It does not open operations by itself: bookings and top-ups also need an
  approved operating version, which `manage.py prepare_demo` creates.
- Tests ignore the value in `.env` and turn it on where they need it.

## 2. Database

| Variable | Local | Why |
|---|---|---|
| `DB_NAME` | `rentiva_dev` (`rentiva` on a server) | Tests create `test_<name>` themselves |
| `DB_USER` | `rentiva` | A role that owns Rentiva's databases only, so PostgreSQL refuses to let it drop another project's |
| `DB_PASSWORD` | a long random value | The role signs in with a password, not with your system account |
| `DB_HOST` | `127.0.0.1` | Empty means the Unix socket, where the system account must match the role |
| `DB_PORT` | `5432` | |

## 3. Redis

| Variable | Local | Server | Why |
|---|---|---|---|
| `REDIS_URL` | `redis://127.0.0.1:6379` | the same | Database 1 is the cache, 2 the Celery queue, 3 its results. Every name starts with `rentiva` |
| `CELERY_ALWAYS_EAGER` | `True` | `False` | `True` runs tasks inside the request, for a bare `runserver`. `run_local.sh` starts a real worker and overrides it |

On a shared Redis never call `cache.clear()`: it empties the whole database,
other projects included.

## 4. Mail

| Variable | Why |
|---|---|
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USER`, `EMAIL_PASS` | The SMTP account. Locally they are used only with `--smtp`. For Gmail use an app password. With `DEBUG=True`, no demo mode and no `EMAIL_USER`, mail is printed to the terminal |
| `DEFAULT_FROM_EMAIL` | The visible sender. Empty = `EMAIL_USER` |
| `BOOKING_CONFIRMATION_EMAIL_ENABLED` | Receipt for a new booking. Works on a server without demo mode |
| `BOOKING_CHANGE_EMAIL_ENABLED` | Receipts for changes, extensions, cancellations and bookings not picked up. The same |
| `HANDOVER_EMAIL_ENABLED` | Handover, returned units, inspections and late equipment. The same |
| `MONEY_EMAIL_ENABLED` | Top-ups and refunds. Both features are closed outside demo mode |
| `CLAIM_EMAIL_ENABLED` | Claims, objections and decisions |
| `SUPPORT_EMAIL_ENABLED` | An unread support reply, without its text |
| `STAFF_EMAIL_ENABLED` | The half-hourly staff digest, the morning summary and urgent alerts. The bell works without it |
| `REMINDERS_ENABLED` | Pickup, return and objection reminders, in the bell and by mail. Always on in demo mode |
| `NOTIFICATION_LOGO_URL` | Optional HTTPS address of the logo in mail. Default: `https://FRONTEND_URL/static/brand/rentiva-logo-light.png` |
| `NOTIFICATION_FAKE_ROOT` | Optional, for tests: a private folder for a mail simulator that can lose or refuse messages. Needs `DEMO_MODE` |

## 5. Sign-in

| Variable | Why |
|---|---|
| `GOOGLE_CLIENT_ID` | Google Web client ID. Empty = Google sign-in refuses every token |
| `AXES_ENABLED` | **`True` on a server.** Locks the account, not the address, for an hour after 5 failed sign-ins |
| `STAFF_PORTAL_PASSKEYS` | Optional, off. Staff confirm portal entry and money actions with a passkey |
| `STAFF_PORTAL_ORIGIN`, `STAFF_PORTAL_RP_ID` | Required with it: the exact site origin and its host name. Locally `http://localhost:5173` and `localhost` |

## 6. Assistant

[Plan 02](docs/plans/02-assistant.md) replaces this part. Turn on at most one
provider; with two, the assistant is disabled. A key alone turns nothing on.

| Variable | Why |
|---|---|
| `ISOLATED_ASSISTANT` | A local simulator. It also needs `ASSISTANT_ACCOUNTING` |
| `GROQ_ASSISTANT_ENABLED`, `GROQ_API_KEY` | Groq |
| `CLAUDE_ASSISTANT_ENABLED`, `ANTHROPIC_API_KEY`, `CLAUDE_ASSISTANT_DAILY_USD_CENTS` | Claude, with a daily limit in US cents |
| `ASSISTANT_ACCOUNTING` | Optional JSON of invented cost units for the simulator, for example `{"input_token_units":1,"output_token_units":4,"daily_budget_units":1000000,"schema_version":"local-v1"}` |
| `ASSISTANT_TRUSTED_PROXIES` | Optional. Exact proxy addresses whose `X-Real-IP` is believed |
| `ASSISTANT_FAKE_SCENARIO`, `ASSISTANT_FAKE_DELAY` | Optional test controls of the simulator |
| `ASSISTANT_LOOPBACK_PREVIEW` | Set by `run_local.sh`: skips guest quotas on this machine. Ignored without `DEBUG` |

## 7. Monitoring

| Variable | Why |
|---|---|
| `LOG_LEVEL` | `DEBUG` while chasing a problem, `INFO` otherwise |
| `SENTRY_DSN` | **Set it on a server.** Empty sends nothing. Request bodies, local variables and private references are never sent |
| `SENTRY_ENVIRONMENT`, `SENTRY_TRACES_SAMPLE_RATE` | The server's name in Sentry, and the share of requests timed |
| `TEST_LOG` | Optional: `TEST_LOG=ERROR` shows the traceback behind a 500 in a test |

## 8. Limits (all optional)

| Variable | Default | What it limits |
|---|---|---|
| `PRIVATE_DOWNLOAD_SECONDS` | `300` | Life of a private download link. Permission is still checked on every download |
| `PRIVATE_FILE_GRACE_SECONDS` | `86400` | Life of an uploaded picture nobody linked |
| `STAFF_INVITATION_SECONDS` | `86400` | Life of a staff invitation |
| `GUEST_CART_SECONDS` | `604800` | Life of a guest cart after its last change |
| `QUOTE_SECONDS` | `900` | Life of a quote and of a change preview |
| `FILE_UPLOAD_RATE` | `10/min` | Uploads per account. Nginx has its own limit |
| `HSTS_INCLUDE_SUBDOMAINS`, `HSTS_PRELOAD` | `True` | Set `False` if a subdomain cannot serve HTTPS: the rule lasts a year and cannot be undone quickly |

## 9. Values in the code

| Where | Value | When to change it |
|---|---|---|
| `settings.py` → `SIMPLE_JWT` | access 15 minutes, refresh 30 days | The access life is how long a banned session still works. **Do not lengthen it** |
| `settings.py` → `DEFAULT_THROTTLE_RATES` | `auth` 10/min | **Do not raise it.** It stops password guessing |
| `settings.py` → `NUM_PROXIES` | `1` | Stays `1` behind a CDN too. The fix there is `real_ip_header` in Nginx |
| `settings.py` → `SUPPORT_HOURS` | demo hours | Before opening support to customers |
| `validators/image.py` | 10 MB, 50 megapixels, 1600 px | `MAX_UPLOAD_SIZE` must stay below `DATA_UPLOAD_MAX_MEMORY_SIZE` (12 MB) |
| `validators/user.py` | `RESERVED_USERNAMES`, `BLOCKED_EMAIL_DOMAINS` | When a route or a throwaway mail domain is added |
| `deploy/nginx/*.conf` | `limit_req_zone`, `client_max_body_size` | The only limit that still works when Redis is down |

Rebuild the Arabic text after changing it (needs GNU gettext):
`python manage.py compilemessages --ignore=.venv`.

## 10. Checklist before the first deploy

- [ ] `SECRET_KEY` is new and shared with no other project
- [ ] `DEBUG=False` and `DEMO_MODE=False`
- [ ] `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` hold your domain
- [ ] `ADMIN_URL` is not `admin/`, and Nginx has the same value
- [ ] `MEDIA_ROOT` and `PRIVATE_MEDIA_ROOT` are outside the code folder
- [ ] `CELERY_ALWAYS_EAGER=False`
- [ ] `AXES_ENABLED=True`
- [ ] SPF, DKIM and DMARC are set on the mail domain
- [ ] `python manage.py check --deploy` reports no errors and the tests pass
- [ ] Behind a CDN: `real_ip_header` is set in Nginx
- [ ] Backups go to an `rclone crypt` destination, and one has been **restored**
- [ ] `SENTRY_DSN` is set
- [ ] Every item in [ARCHITECTURE.md, section 5](docs/backend/ARCHITECTURE.md#5-ما-يبقى-مغلقاً-عند-النشر-ويحتاج-قراراً) is decided or deliberately left closed
