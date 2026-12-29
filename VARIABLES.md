# Rentiva configuration reference

A quick reference for every value. See [DEPLOY.md](DEPLOY.md) to deploy.

Every example here is for an imaginary project called **Rentiva** on the domain
**rentiva.example.invalid**.

---

## 1. Required — in `backend/.env`

| Variable | Current value | Set it to, for example | Why |
|---|---|---|---|
| `SECRET_KEY` | `change-me-...` | `Xk9mQ...` (50 random characters) | Signs tokens and sessions. One key shared by two projects means breaking into one opens the other |
| `SITE_NAME` | `Rentiva` | `Rentiva` | Appears in the text of every email and in the API docs title |
| `DB_NAME` | `rentiva_dev` | `rentiva_dev` locally · `rentiva` on the server | The database name. Tests create `test_rentiva_dev` themselves |
| `DB_USER` | `rentiva` | `rentiva` | A role that owns Rentiva's databases only. PostgreSQL refuses to let it drop a database it does not own |
| `DB_PASSWORD` | `change-me` | a long random value | The `rentiva` role signs in with a password, not with your system account |
| `DB_HOST` | `127.0.0.1` | `127.0.0.1` | Password sign-in goes over local TCP. Empty means the Unix socket, where the system account name must match the role |
| `FRONTEND_URL` | `localhost:5173` | `localhost:5173` locally · `rentiva.example.invalid` on the server | **No `http://`** — every mailed link is built from it |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | `rentiva.example.invalid,www.rentiva.example.invalid` | With `DEBUG=False` the project **refuses to start** if this is empty |

Generate the key:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(50))"
```

---

## 2. Important when you deploy

| Variable | Current value | Set it to, for example | Why |
|---|---|---|---|
| `DEBUG` | `True` | `False` on the server | `True` on a real server shows any visitor your code and your settings at the first error |
| `ADMIN_URL` | `admin/` | `shop-panel-7x2k/` | `/admin/` is the first path every scanner tries. **Changed it here? Change it in `deploy/nginx/*.conf` too — otherwise the request never reaches Django and the panel disappears with no error** |
| `CSRF_TRUSTED_ORIGINS` | empty | `https://rentiva.example.invalid,https://www.rentiva.example.invalid` | **With** `https://` here, unlike `FRONTEND_URL` |
| `MEDIA_ROOT` | unset (= `backend/media/`) | `/srv/rentiva/media` | Code is replaceable, uploads are not. Read the note below the table |
| `CELERY_ALWAYS_EAGER` | `False` | `True` locally · `False` on the server | Locally: tasks run immediately, with no Redis and no worker |
| `DEFAULT_FROM_EMAIL` | empty | `Shop <hello@rentiva.example.invalid>` | The visible sender address |

---

## 3. In the code

| File | What to change | Example for Shop |
|---|---|---|
| `apps/accounts/validators/user.py` | `RESERVED_USERNAMES` — **the most important one** | add `cart`, `checkout`, `orders`, `products`, `payment` |
| `apps/accounts/models.py` | the `Profile` fields | drop `github`/`linkedin`, add `phone`/`address` |
| `apps/accounts/emails.py` | the wording of the five messages (activation · reset · password changed · email change requested · confirm the new address) | they are generic now; match your own tone |
| `config/settings.py` | `INSTALLED_APPS` | add `'apps.products'` under `# Local apps` |
| `config/urls.py` | `api_patterns` | add `path("", include("apps.products.urls"))` inside the list |
| `templates/emails/` | the wording and the look | change the colour `#111827` and the language |
| `config/settings.py` | `CELERY_BEAT_SCHEDULE` | it holds two jobs that really run (clearing stale pending emails · flushing expired tokens). **Add to it, do not replace it** |

> **Why keep `MEDIA_ROOT` outside the code folder?** On a server the project
> folder is a checkout of a git repository, replaced and rebuilt on every
> deploy. User uploads are not: they cannot be regenerated. Three real
> dangers when they live inside it: `git clean -fd` (a command people type to
> tidy a messy tree) deletes them for good; a clone-into-a-new-folder deploy
> leaves them behind; and one missing line in `.gitignore` commits them to
> the repository. Outside the folder none of that is possible, and the backup
> targets a fixed path that no deploy moves.
>
> (For accuracy: `git pull` and `git reset --hard` do **not** delete
> untracked files. `git clean -fd` is the one that does.)

Usernames are internal in Rentiva. Product/system route names remain reserved; public people profiles and search have been removed. Deployment templates are already named `rentiva`. Select the real domain and review its individual host/origin settings in stage 07; do not run a mass-renaming command.

---

## 4. Optional

| Variable | When to change it |
|---|---|
| `GOOGLE_CLIENT_ID` | Only if you want Google sign-in. Leave it empty and the endpoint refuses every token — which is correct behaviour |
| `AXES_ENABLED` | **`True` when you deploy.** Locks the **account** (not the address) after 5 failed attempts for an hour. Leave it `False` locally so a forgotten password does not lock you out of your own machine |
| `NUM_PROXIES` | In `settings.py`, not `.env`. **It stays `1`** — even behind Cloudflare. Nginx *overwrites* the header with `$remote_addr`, so there is only ever one entry. Behind a CDN the fix belongs in nginx: `real_ip_header CF-Connecting-IP` with `set_real_ip_from` for the CDN's ranges. Raising the number gives every visitor in the world one shared counter |
| `HSTS_INCLUDE_SUBDOMAINS` · `HSTS_PRELOAD` | `True` by default. Set them `False` if your domain has subdomains you cannot serve over HTTPS — the rule is enforced for a year and cannot be undone quickly |
| `SENTRY_DSN` | **Turn it on when you deploy.** Empty sends nothing; with a DSN from sentry.io the errors reach you with their full traceback instead of waiting for a user to complain |
| `SENTRY_ENVIRONMENT` | `production` or `staging` — to tell servers apart in the Sentry dashboard |
| `SENTRY_TRACES_SAMPLE_RATE` | The fraction of requests recorded for timing. `1.0` until traffic is real, then lower it |
| `EMAIL_HOST` / `EMAIL_USER` / `EMAIL_PASS` | Leave them empty locally: mail is printed to the terminal instead of sent |
| `ACCOUNTS_PREVIEW_SMTP` | Defaults to `False`. Set it to `True` to enable SMTP for manual commands using `--settings=config.accounts_preview`. The preview launcher takes `--smtp`. |
| `SERVE_SPA` | `True` only if a front end is served from the same domain |
| `LOG_LEVEL` | `DEBUG` while chasing a problem, `INFO` otherwise |

---

## 5. Values in the code you may need to tune

| Where | Value | Default | When to change it |
|---|---|---|---|
| `settings.py` → `SIMPLE_JWT` | `ACCESS_TOKEN_LIFETIME` | 15 minutes | The window in which a token that should be dead still works (after a ban, a sign-out). Rotation means an active session never notices. **Do not lengthen it** |
| `settings.py` → `SIMPLE_JWT` | `REFRESH_TOKEN_LIFETIME` | 30 days | How long someone may stay away before being asked to sign in again |
| `settings.py` → `DEFAULT_THROTTLE_RATES` | `user` | 300/min | Raise it if the front end polls heavily |
| " | `auth` | 10/min | **Do not raise it.** This is what stops password guessing |
| `settings.py` → `REST_FRAMEWORK` | `PAGE_SIZE` | 10 | 20 for a product listing |
| `settings.py` → `REST_FRAMEWORK` | `ALLOWED_VERSIONS` | `['v1']` | Add `'v2'` when you ship a second version |
| `validators/image.py` | `MAX_UPLOAD_SIZE` | 10 MB | Must stay ≤ `DATA_UPLOAD_MAX_MEMORY_SIZE` (12 MB) |
| `validators/image.py` | `COVER_MAX_SIDE` / `BODY_IMAGE_MAX_SIDE` | 1600 / 1600 px | Raising them costs storage and load time |
| `validators/user.py` | `BLOCKED_EMAIL_DOMAINS` | 6 throwaway domains | Add whichever ones bother you |
| `validators/image.py` | `MAX_IMAGE_PIXELS` | 50 megapixels | A ceiling on dimensions, not on bytes — a 300 KB image can cost 382 MB of RAM |
| `deploy/nginx/*.conf` | `limit_req_zone` | 30/s general · 20/min for sign-in | The only layer that still works when Redis is down |
| `deploy/nginx/*.conf` | `client_max_body_size` | 12 MB | Must stay larger than `MAX_UPLOAD_SIZE` |

---

## 6. Moving this base into an **existing** project that has data

New projects need nothing here. Bringing these changes into a running
project needs one step before migrating:

`0005_email_case_insensitive` adds the unique `Lower(email)` constraint, and
**does not convert the addresses already stored**. Anyone who registered as
`Ali@example.com` will no longer be able to sign in (sign-in now lowercases
what is typed), and the migration itself fails if two addresses differ only
in case.

Check first:

```sql
SELECT LOWER(email), COUNT(*) FROM accounts_user
GROUP BY LOWER(email) HAVING COUNT(*) > 1;
```

No rows? Add a data migration before `0005`:

```python
from django.db.models.functions import Lower


def lowercase_emails(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    # One UPDATE; the database lowercases every address itself.
    User.objects.update(email=Lower("email"))
```

Rows returned? Merge the duplicate accounts by hand first — there is no safe
automatic answer for that.

## 7. Checklist before the first deploy

- [ ] `SECRET_KEY` is new and shared with no other project
- [ ] `DEBUG=False`
- [ ] `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` hold your domain
- [ ] `ADMIN_URL` is not `admin/`
- [ ] `MEDIA_ROOT` is outside the code folder
- [ ] `CELERY_ALWAYS_EAGER=False`
- [ ] `RESERVED_USERNAMES` updated with your project's routes
- [ ] SPF/DKIM/DMARC records set on the mail domain
- [ ] `python manage.py check --deploy` reports no errors
- [ ] `python manage.py test` is green
- [ ] `AXES_ENABLED=True`
- [ ] `ADMIN_URL` updated **in the nginx file too**
- [ ] Behind a CDN: `real_ip_header` set in nginx (**and `NUM_PROXIES` stays `1`**)
- [ ] `limit_req` enabled in nginx (the protection that survives Redis going down)
- [ ] Backups go to an `rclone crypt` destination
- [ ] `SENTRY_DSN` is set
- [ ] You have **restored** a backup at least once

## Rentiva stage 04 additions

| Setting | Value / contract | Purpose |
|---|---|---|
| `LANGUAGE_CODE` | `ar` default; `en`/`en-us` supported | Fallback only; an explicit private profile language selects account text/HTML and subject |
| `PRIVATE_MEDIA_ROOT` | Separate from and non-nested with `MEDIA_ROOT`; outside the repository in production | Never add a public alias. Example `/srv/rentiva/private`, mode 0700; stage 05 creates the authorized file API |
| `PRIVATE_FILE_UPLOAD_PERMISSIONS` / `PRIVATE_MEDIA_DIR_PERMISSIONS` | 0600 / 0700 | Required for the stage 05 private storage writer; no file model exists in 04 |
| `REFRESH_COOKIE_NAME` | `rentiva_refresh` | Fixed HttpOnly, SameSite=Lax, host-only, path `/api/v1/auth/`; Secure outside DEBUG; lifetime follows refresh JWT |
| `CORS_ALLOW_CREDENTIALS` | True, with explicit allowed origins | Cookie transport, never wildcard origins. Production is same-origin by default |
| `CSRF_TRUSTED_ORIGINS` | Explicit frontend origins; localhost examples are development only | Browser login, Google, refresh and logout require CSRF cookie plus `X-CSRFToken`. Empty production CORS does not exempt CSRF |
| `READY_TIMEOUT_SECONDS` | 2, plus database connection timeout 2 seconds | SQL checks share a deadline and server statement timeouts; stage 07 must also bound its HTTP probe |

`TIME_ZONE=UTC` is persistence/application time, not selection of the headquarters timezone. O-01 supplies an explicit IANA timezone/calendar in stage 05. `GOOGLE_CLIENT_ID` stays empty initially. Completing `phone` does not verify its ownership. No actual credentials belong in this document.

Build Arabic catalogs with GNU gettext available: `python manage.py compilemessages --ignore=.venv`. The `.po` source and compiled catalog are included; CI recompiles before tests. No provider key is required for tests.

## Staff portal passkeys

Staff portal passkeys are off by default. The accounts preview enables them
with `--accounts --staff-passkeys` on `http://localhost:8042` using the same
preview database. Outside that preview, `STAFF_PORTAL_PASSKEYS` enables
enforcement, `STAFF_PORTAL_ORIGIN` selects the exact HTTPS application origin,
and `STAFF_PORTAL_RP_ID` selects the corresponding WebAuthn relying-party
hostname. Production activation follows owner approval and initial enrollment.

## Stage 05 slice 01 initial settings

Owner approved on 2026-11-08, reviewable initial values.

| Setting | Initial value | Purpose |
|---|---|---|
| `PRIVATE_DOWNLOAD_SECONDS` | `300` | Expiring application reference; current Bearer and owner/link check still required |
| `PRIVATE_FILE_GRACE_SECONDS` | `86400` | Quarantine/unlinked-avatar grace; referenced/held/retained files are protected |
| `STAFF_INVITATION_SECONDS` | `86400` | Email-bound single-use staff invitation, without bypassing activation or current inviter grants |
| `FILE_UPLOAD_RATE` | `10/min` | Adds an upload throttle; keeps all inherited scopes. Nginx has an independent 10r/m upload zone |

Both TTLs and invitation lifetime must be positive. These do not select O-01 currency/timezone/calendar or O-02 evidence retention. Private files now use the 0600/0700 writer. DEBUG/test DB connections close after each request; production retains the existing 60-second connection age. API requests are excluded from Silk capture so tokens, private references and upload bodies do not enter its request store.

When the existing optional Sentry configuration is enabled, request-body and local-variable capture are disabled. Recursive scrubbing adds private download/invitation references, storage keys and the refresh-cookie name to the SDK denylist. No monitoring provider was activated by this slice.

## Stage 05 slice 02 catalog files and prices

Catalog image uploads share the existing file limits and `FILE_UPLOAD_RATE`. The worker stores their normalized WebP under a separate prefix in `PRIVATE_MEDIA_ROOT`. Leave the private root outside any public web-server alias. The public image endpoint checks the current model publication and link before serving the verified image.

Public pickup settings and bilingual terms are published through `/api/v1/staff/settings/`. O-01 supplies the headquarters currency and calendar in the dependent slices. Catalog prices store integer minor units and expose a null currency until that decision is implemented.

## Slice 03 preview settings

`GUEST_CART_SECONDS` and `QUOTE_SECONDS` accept positive integers. The isolated defaults are `604800` (seven days since the last edit) and `900` (15 minutes from quote creation). The first edit sets the host-only `rentiva_cart` cookie. Only its digest is stored. CSRF protects guest edits and account transitions that consume the cookie.

The HQ calendar, timezone, single currency and feasibility limits belong to the active PostgreSQL operating version. The demo command installs the reviewed Asia/Gaza and USD values in isolated databases. Commercial opening and the actual operating configuration require their own approval.

## Stage 05 slice 04 isolated top-ups

| Setting | Default | Use |
|---|---|---|
| `ISOLATED_TOPUPS` | `False` | Enables synthetic transfer-proof uploads only in the disposable environment. New requests also require a locked, enabled and approved operating version with the approved USD currency. |
| `ISOLATED_INSPECTION_PHOTOS` | `False` | Enables synthetic inspection-photo uploads for the isolated slice 07 flow. Set it for Django and the Celery worker in the disposable environment. |
| Transfer proof policy | 5 MiB, 20 megapixels | Static JPEG/PNG/WebP. Normalized to private PNG. Unlinked and rejected uploads have a 24-hour grace. Linked files follow the approved 30-day retention and preservation holds. |
| Isolated action throttles | 5/hour submission, 30/min finance writes | Scoped DRF throttles, plus the Nginx per-address top-up limit. |

[Local guide and fixture](docs/backend/SLICE-04-LOCAL.md).


## Slice 09 isolated policy switches

`ISOLATED_REFUNDS` and `ISOLATED_ACCOUNT_CLOSURE` default to `False`. Enable
only for the approved synthetic USD manual refund/closure environment. They do
not open commercial operations or configure a bank/provider. The refund scanner
runs every five minutes and flags attempts older than 15 minutes; it moves no
money. See `docs/backend/SLICE-09-LOCAL.md` for retention and restore restrictions.

### Isolated support (slice 10)

`ISOLATED_SUPPORT` defaults to false. Enabling it authorizes only the approved
isolated image policy and Sunday–Thursday 09:00–18:00 Asia/Gaza support schedule,
with 2026-11-18 closed. `SUPPORT_HOURS` is independent of rental configuration.
Support images: static JPEG/PNG/WebP,5 MiB/20,000,000 pixels, three per message.
Orphan/rejected expiry24 hours; linked retention30 days after latest closure/review,
with reopen/financial/documented holds. Actual channel dispatch belongs to11.

### Isolated notifications (slice 11)

| Setting | Default | Use |
|---|---|---|
| `ISOLATED_NOTIFICATIONS` | `False` | Enables approved local domain-channel dispatch and reminders. Existing account security uses its configured backend and durable intents. |
| `NOTIFICATION_FAKE_ROOT` | Empty | Private, disposable provider SQLite/0600 mailbox outside Git; requires the isolated switch. Never a public mail route. |
| `NOTIFICATION_LOGO_URL` | `https://DOMAIN/static/brand/rentiva-logo-light.png` | The default embeds the Rentiva wordmark as a 320×100 PNG with an opaque neutral background, displayed at 160×50. An explicit alternate HTTPS URL serves the custom asset. |

Delivery: six attempts total after proven temporary non-acceptance; gaps
60/300/900/3600/21600 seconds. Scanner every60 seconds, selections100; queue lease120
seconds, attempt lease60 seconds, channel timeout10 seconds. Broker publishing has
scoped one-second connect/I/O timeouts and no publish retry. These do not alter
existing global Celery limits or domain scanners. Unknown results need matching;
not-found/elapsed time is insufficient. Minimal attempt/review history lasts for
the isolated database; protected account snapshots are minimized at closure.
Production contracts/retention/live providers remain unconfigured. No new package.


## Local assistant simulator (slice 12)

`ISOLATED_ASSISTANT=False` disables assistant turns by default. Enabling it selects
only the built-in local fake; keys or model settings cannot select an external
provider. Ordinary search, cart and booking do not depend on this flag.

`ASSISTANT_ACCOUNTING` must be explicit JSON with positive integer
`input_token_units`, `output_token_units`, `daily_budget_units` and a short
`schema_version`. The local example is `1`, `4`, `1000000`, `local-v1`; these are
synthetic fixture units, not USD, vendor tokenization or spending approval.
Missing/invalid configuration or unavailable PostgreSQL accounting fails closed.

`ASSISTANT_TRUSTED_PROXIES` is an empty comma-separated list by default. Add only
exact proxy peer IPs after verifying that the proxy overwrites `X-Real-IP` and
prevents direct untrusted access. The assistant ignores `X-Forwarded-For`; an
untrusted peer cannot choose its IP quota identity. Shared proxy/NAT addresses
can share the guest daily cap. Never log the raw address or HMAC key.

`ASSISTANT_FAKE_SCENARIO=default` chooses a server-controlled local fixture.
`ASSISTANT_FAKE_DELAY=0` injects local seconds (bounded at 60; each round still
stops at its eight-second limit). These are test controls, unavailable through
the API body. The local guide lists failure scenarios and separates injected
waits from measured tool/server work. No provider secret is needed.

The purge task runs every ten minutes when Beat/worker are running. Use
`python manage.py purge_assistant_data` as the independent cleanup/restore hook.
Exclude active assistant context from isolated backups; keep any isolated backup
at most seven days. Before exposing a restored database, keep external calls
disabled, run this purge/minimization command and verify no expired context is
accessible. A stopped scheduler cannot prove a physical retention deadline;
access expiry remains enforced on every turn. See the slice 12 local guide and
[future activation checkpoint](docs/backend/ASSISTANT-ACTIVATION.md).

Slice13 adds no environment variable. Existing `LANGUAGE_CODE` (initial ar), ar/en
account preference and visitor `Accept-Language` control response/message language.
Published currency/calendar determine report boundaries and metadata; absent HQ
zone returns503 for reports. `configuration.public_pages` is bounded bilingual
versioned content managed with `settings.manage`, not environment configuration.
See [frontend contract](docs/backend/FRONTEND-CONTRACT.md).
