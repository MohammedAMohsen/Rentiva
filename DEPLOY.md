> Stage 04 preparation only: these are installation examples, not authorization to deploy. Templates use the unselected domain rentiva.example.invalid. Stage 07 must replace the inherited health/rollback behavior, configure private storage and rehearse A17 before deployment approval.
>
> Install GNU gettext and run `python manage.py compilemessages --ignore=.venv` before serving account messages. Set `PRIVATE_MEDIA_ROOT=/srv/rentiva/private`, create it with mode 0700 for the service user, and keep it outside the public media alias. This directory is not a web route. The script currently still probes `/api/health/`: a Redis outage can trigger its inherited code rollback; failed systemctl checks can exit before that handler, and migrations are not reversed.

# Deploying to a server

Two parts: **the first setup** (once in the life of the project) and **every
deploy after that** (one command).

The example is a project called **rentiva** on the domain **rentiva.example.invalid**.
Substitute both names.

---

## Part zero: before you start

You need:

- an Ubuntu server (2 GB of RAM is enough to begin)
- a domain pointing at the server's address (an `A` record)
- an account with a mail service (Resend or Postmark) with SPF/DKIM records
  on your domain
- the project pushed to GitHub

Rename the deployment files **before** you push:

```bash
cd deploy
# Template names are already rentiva; choose the real domains.
# Review individual settings rather than running a global replacement.
```

---

## Part one: the first setup (once)

### 1. The packages

```bash
sudo apt update && sudo apt install -y \
    python3-venv python3-dev build-essential \
    postgresql postgresql-contrib \
    redis-server nginx certbot python3-certbot-nginx git curl
```

### 2. A user for the service

Never run the application as root: a hole in the code becomes control of the
whole machine.

```bash
sudo adduser --system --group --home /srv/rentiva rentiva
sudo mkdir -p /srv/rentiva/media /srv/rentiva/backups
sudo chown -R rentiva:rentiva /srv/rentiva
```

> **A security note:** in this guide the service user (`rentiva`) owns the
> application code, because it is the one running `git pull`. The trade-off:
> a code-execution hole in the application can modify the application's own
> code. For full separation, have a separate `deployer` user own the code and
> give `rentiva` read-only access to it, while `/srv/rentiva/media` and
> `/srv/rentiva/backups` stay owned by `rentiva`.

### 3. The database

```bash
sudo -u postgres psql
```

```sql
CREATE DATABASE rentiva;
CREATE USER rentiva WITH PASSWORD 'put-a-strong-one-here';
ALTER ROLE rentiva SET client_encoding TO 'utf8';
ALTER ROLE rentiva SET default_transaction_isolation TO 'read committed';
ALTER ROLE rentiva SET timezone TO 'UTC';
GRANT ALL PRIVILEGES ON DATABASE rentiva TO rentiva;
\c rentiva
GRANT ALL ON SCHEMA public TO rentiva;
\q
```

> The last line is required on PostgreSQL 15 and above — without it the first
> migration fails with `permission denied for schema public`.

### 4. The code

```bash
sudo -u rentiva git clone https://github.com/<you>/rentiva.git /srv/rentiva/app
cd /srv/rentiva/app/backend
sudo -u rentiva python3 -m venv .venv
sudo -u rentiva .venv/bin/pip install -r requirements.txt
```

### 5. The `.env` file

```bash
sudo -u rentiva cp /srv/rentiva/app/deploy/env.production.example /srv/rentiva/app/backend/.env
sudo -u rentiva nano /srv/rentiva/app/backend/.env
```

Generate the key:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(50))"
```

Fill in at least: `SECRET_KEY` · `ALLOWED_HOSTS` · `CSRF_TRUSTED_ORIGINS` ·
`FRONTEND_URL` · `DB_PASSWORD` · `ADMIN_URL` · `MEDIA_ROOT` · `EMAIL_PASS` ·
`DEFAULT_FROM_EMAIL` · **`AXES_ENABLED=True`**. See
[VARIABLES.md](VARIABLES.md).

> `AXES_ENABLED=True` locks an account for an hour after 5 failed sign-ins.
> To unlock one: `python manage.py axes_reset_username user@example.com`

Then protect the file — every secret the project has is in it:

```bash
sudo chmod 600 /srv/rentiva/app/backend/.env
```

### 6. Migrations and files

```bash
cd /srv/rentiva/app/backend
sudo -u rentiva .venv/bin/python manage.py migrate
sudo -u rentiva .venv/bin/python manage.py backfill_profiles
sudo -u rentiva .venv/bin/python manage.py collectstatic --noinput
sudo -u rentiva .venv/bin/python manage.py createsuperuser
sudo -u rentiva .venv/bin/python manage.py bootstrap_manager --email you@rentiva.example.invalid
```

`createsuperuser` opens the admin panel only. `bootstrap_manager` gives that same
account the staff grants to manage the team, settings, catalog and reports; that
manager then invites everyone else from the site.

### 7. The services

```bash
sudo cp /srv/rentiva/app/deploy/systemd/rentiva-*.service /etc/systemd/system/
sudo cp /srv/rentiva/app/deploy/systemd/rentiva-*.timer   /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now rentiva-web rentiva-worker
sudo systemctl status rentiva-web --no-pager
```

Check that the application answers before you add nginx:

```bash
curl -H "Host: rentiva.example.invalid" -H "X-Forwarded-Proto: https" \
     http://127.0.0.1:8001/api/health/
```

You should see `{"status":"ok","database":"ok","cache":"ok"}`.

> **Both headers are required.** Without `Host` it answers 400 (the address
> is not in `ALLOWED_HOSTS`), and without `X-Forwarded-Proto` it answers 301
> (the HTTPS redirect). They are exactly what nginx sends.

### 8. The certificate, then nginx

**In that order.** The nginx file points at the certificate, and `nginx -t`
fails if it is not there.

```bash
sudo certbot certonly --nginx -d rentiva.example.invalid -d www.rentiva.example.invalid
```

Then:

```bash
sudo cp /srv/rentiva/app/deploy/nginx/security-headers.conf \
        /etc/nginx/snippets/rentiva-security-headers.conf
sudo cp /srv/rentiva/app/deploy/nginx/rentiva.conf /etc/nginx/sites-available/rentiva
sudo ln -s /etc/nginx/sites-available/rentiva /etc/nginx/sites-enabled/rentiva
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
```

For a project with no front end, delete `root`, `index` and the last two
`location` blocks from the nginx file.

### 9. The firewall

```bash
sudo ufw allow OpenSSH
sudo ufw allow 'Nginx Full'
sudo ufw enable
```

The PostgreSQL and Redis ports stay closed — the application reaches them
over `localhost`.

### 10. Backups

**Set `REMOTE=` in `deploy/backup.sh` on your machine and push it before this
step.** The file is tracked in the repository and `deploy.sh` runs
`git pull --ff-only`, so editing it directly on the server makes the first
deploy that touches this file fail with `local changes would be overwritten`.

```bash
sudo apt install -y rclone
sudo -u rentiva rclone config          # add a crypt destination off the server
sudo systemctl enable --now rentiva-backup.timer
sudo systemctl start rentiva-backup.service
sudo journalctl -u rentiva-backup -n 5 --no-pager
```

> **A backup nobody has restored is not a backup.** Try it once, now:
> ```bash
> sudo -u postgres createdb testrestore
> sudo -u rentiva pg_restore -d testrestore --no-owner /srv/rentiva/backups/db-*.dump
> sudo -u postgres dropdb testrestore
> ```

### 11. A final check

```bash
curl -I https://rentiva.example.invalid/api/health/        # 200
curl -I http://rentiva.example.invalid                     # 301 to https
curl -I https://www.rentiva.example.invalid                # 301 to the canonical name
```

Then open `https://rentiva.example.invalid/<ADMIN_URL>` and sign in.

---

## Part two: every deploy after that

From your machine:

```bash
git push origin main
```

On the server:

```bash
sudo bash /srv/rentiva/app/deploy/deploy.sh
```

The script does everything, in order:

```
→ pulling                     git pull
→ backend                     pip install · migrate · collectstatic
→ frontend: build             (delete the line if you have no front end)
→ restarting services         systemctl restart rentiva-web rentiva-worker
→ health                      confirms the new process actually serves
✓ deployed a1b2c3d
```

**Adding a new app needs nothing extra** — `deploy.sh` runs `migrate`.

The only things that still need a manual step:

| What you did | What you need on the server |
|---|---|
| Added a variable to `.env` | edit `.env` by hand, then `deploy.sh` |
| Changed a systemd file | `cp`, then `daemon-reload`, then `deploy.sh` |
| Changed the nginx file | `cp`, then `nginx -t`, then `reload nginx` |
| Added a periodic task | `deploy.sh` is enough (the worker restarts) |

---

## When something goes wrong

```bash
# the web log, live
sudo journalctl -u rentiva-web -f

# the last 50 lines, errors only
sudo journalctl -u rentiva-web -n 50 --no-pager -p err

# the worker
sudo journalctl -u rentiva-worker -n 50 --no-pager

# are the services running?
sudo systemctl status rentiva-web rentiva-worker --no-pager
```

| Symptom | Most likely cause |
|---|---|
| 502 Bad Gateway | `rentiva-web` is down — check `journalctl -u rentiva-web` |
| A redirect loop | nginx is not sending `X-Forwarded-Proto` |
| 400 on every request | the domain is not in `ALLOWED_HOSTS` |
| The admin has no styling | `collectstatic` was not run, or `location /static/` is wrong |
| Images 404 | `MEDIA_ROOT` ≠ the `alias` in nginx |
| No mail arrives | check the worker log · check `EMAIL_PASS` and SPF/DKIM |
| CSRF error signing into the admin | the domain is missing from `CSRF_TRUSTED_ORIGINS` (**with** `https://`) |
| The service will not start | usually a missing `.env` key — the message in `journalctl` names it |

**Rolling back quickly:**

```bash
cd /srv/rentiva/app
sudo -u rentiva git log --oneline -5
sudo -u rentiva git reset --hard <the-good-commit>
sudo systemctl restart rentiva-web rentiva-worker
```

Code rollback does not reverse migrations. Stage 07 must verify schema compatibility and rehearse an explicit recovery plan; do not assume a reset or an unreviewed restore is sufficient.

---

## Before every deploy

```bash
python manage.py test
pip-audit --strict -r requirements.txt
```

The second is the only one that finds a hole in a library rather than in your
code — a class of problem no human review catches.

**Required before production deployment.** Upgrade Pillow to a published version that fixes [CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9), remove the temporary exception in `.github/workflows/ci.yml`, and run the strict audit without exclusions. Recheck avatar and catalog uploads, transfer receipts, inspection photos, and support images after upgrading. Then run the full tests and the scenarios in [backend/scripts](backend/scripts/README.md).

The temporary exception applies only to CI, only to this CVE on the reviewed pin `pillow==13.0.0`, and expires at **2027-01-09 00:00 UTC**. Rentiva's [image decoder](backend/apps/accounts/validators/image.py) allows JPEG, PNG and WebP. The [upload worker](backend/apps/files/services.py) uses it for profile and catalog images and for [image evidence](backend/apps/files/transfer_images.py). Those paths decode, orient, convert, resize where needed, and re-encode images. They contain no calls to the affected `PIL.ImageMath` operations or its `_imagingmath` extension. Current models use file references for uploads. The historical Django `ImageField` fields were removed. The exception leaves strict resolution and auditing of the remaining findings in place.

## After the first deploy

Turn on the first item in [SCALING.md](SCALING.md) — Sentry. Without it you
will not know about a 500 until a user complains.

### Uploads stuck after a Redis outage

The worker resumes them every minute. To do it at once, or while the worker is
down, run `python manage.py process_pending_files`.

### Background removal

Optional. Without it every equipment photo keeps its background, and nothing else changes.
One photo needs about 850 MB for a few seconds, so give a 2 GB server swap first:

```bash
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

Set `CUTOUT_MODEL_PATH=/srv/rentiva/models/isnet-general-use.onnx` in `backend/.env`, then
download the model once (179 MB). The command checks it and accepts no other file:

```bash
sudo -u rentiva mkdir -p /srv/rentiva/models
cd /srv/rentiva/app/backend
sudo -u rentiva .venv/bin/python manage.py fetch_cutout_model
sudo systemctl restart rentiva-web rentiva-worker
```

The worker handles one photo at a time, waits while less than 1000 MB (swap included) is
free, and after an hour of that gives up on the photo and keeps the original. If memory runs out
anyway, the kernel stops the photo's own process first, not the database. Copy the new
`rentiva-worker.service` to a server installed earlier: its `OOMPolicy` keeps the worker up.

### What the backup leaves out

`backup.sh` copies the database, the equipment photos and their originals. Transfer proofs,
inspection photos, support attachments and profile pictures are **not** copied. This needs a
decision before launch: docs/backend/ARCHITECTURE.md, section 5.

### Notification scanner

`deploy/systemd/rentiva-notifications.service` and `.timer` are unactivated
preparation files. The command `python manage.py scan_deliveries` reads PostgreSQL
without requiring Redis first; queue failure leaves durable pending work. It has
no booking/refund/settlement/financial action authority. Existing Beat jobs remain.
Install them when the owner approves a launch; `scripts/run_local.sh` runs the
same scanner locally. `scripts/scenario_notifications.py` proves the recovery
after a lost broker or worker.

### Mail switches

Apply the notification, support and wallet migrations, then update Django,
Celery workers and the delivery scanner together. Use the authenticated SMTP
configuration and the storefront host in `FRONTEND_URL`. The following switches
default to false. Set the same values on all three processes.

- `BOOKING_CONFIRMATION_EMAIL_ENABLED=True` enables the initial confirmation.
- `BOOKING_CHANGE_EMAIL_ENABLED=True` enables committed amendments, extensions,
  cancellations, bookings not picked up and cancellations by the company.
- `HANDOVER_EMAIL_ENABLED`, `MONEY_EMAIL_ENABLED`, `CLAIM_EMAIL_ENABLED`,
  `SUPPORT_EMAIL_ENABLED`, `STAFF_EMAIL_ENABLED` and `REMINDERS_ENABLED` are
  described in [VARIABLES.md](VARIABLES.md).

The event's transaction marks each eligible delivery at creation. Switching on a
channel skips historical unmarked events, including changes made while disabled.
Pending marked attempts resume after reactivation. The local example turns all
on; in demo mode their mail is saved in files unless you start with `--smtp`.

The scanner recovers unqueued receipts and bounded retries after confirmed
temporary rejection. An ambiguous SMTP result is held for review through the
existing delivery protocol. Verify one test recipient and one acceptance using
the authorized relay during pre-production acceptance.
