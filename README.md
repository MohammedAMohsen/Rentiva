# Rentiva

Rental equipment software for one company and headquarters, covering multiple sectors. This copy currently contains the adapted DjangoStarter account/infrastructure base, **stage 04**. Catalog, booking, wallet, finance, support, durable notifications and the frontend have not been built. Commercial operations have not opened.

The owner approved the architecture and [adaptation plan](ADAPTATION-PLAN.md). [Changes](CHANGES-FROM-STARTER.md), [status](docs/starter/STATUS.md), [original inventory](docs/starter/BASELINE.json) and [verification](docs/starter/ADAPTATION-RESULTS.json) record actual work. The original dependency-audit failure is retained; the authorized security remediation passed a strict audit without exclusions.

**Approved owner review amendment A-01R:** an optional customer avatar with a fallback will use the unified file system in 05 slice 1 and be displayed in 06. The owner also approved the [account/organization/location review](docs/starter/ACCOUNT-REVIEW.md). These are future implementation decisions; the current API below still has no avatar. The owner requested stopping after the handoff update and starting 05 in a new session.

## Local development

Python, PostgreSQL, Redis and GNU gettext are needed for ordinary development. Tests use isolated PostgreSQL, local-memory cache, eager tasks, in-memory email and temporary files. Local verification uses Python 3.14.4/PostgreSQL 18.6; CI targets Python 3.12/PostgreSQL 16. Local checks are not an executed remote CI run.

This workspace already has a fresh `backend/.venv`, private `.env` (0600) and `rentiva_db`. Do not copy another project's secret or recreate this database when resuming. For another clean development environment, create a fresh environment, install [requirements](backend/requirements.txt), copy [.env.example](backend/.env.example) and configure a newly generated secret, database credentials and distinct storage roots. See [configuration](VARIABLES.md).

From `backend/`, with its virtual environment active:

```bash
python manage.py compilemessages --ignore=.venv
python manage.py migrate
python manage.py runserver
```

Use isolated development data. Google is initially disabled by an empty `GOOGLE_CLIENT_ID`; there is no live mail, payment or AI provider configuration. No profile images/default assets need seeding. Migrations 0001–0006 remain intact; 0007 removes the approved profile fields and adds private contact/preferences. It was applied only to this local database after verifying zero profile rows.

## Current API contract

Versioned routes start at `/api/v1/`. API responses are `Cache-Control: no-store`. OpenAPI at `/api/schema/` is staff-only outside DEBUG. Browser refresh transport intentionally changed under A-03:

| Route | Behavior |
|---|---|
| `GET /auth/csrf/` | Anonymous bootstrap: masked `csrfToken` plus CSRF cookie; no-store |
| `POST /auth/jwt/create/` | Email/password plus `X-CSRFToken`; returns `access`, sets HttpOnly refresh cookie and rotates CSRF |
| `POST /google/` | Requires CSRF; disabled without client ID. Retains verified-email, ban and safe account-link guards if enabled later |
| `POST /auth/jwt/refresh/` | Empty JSON body, refresh cookie and current CSRF header; returns access and rotates/blacklists refresh. JSON refresh-token input is rejected |
| `POST /auth/users/logout/` | Bearer access, empty JSON, owned refresh cookie and CSRF; revokes that session and expires its cookie |
| `GET/PUT/PATCH /profile/me/` | Owner only: `phone`, `organization_name`, `preferred_language`, `theme`. No people list or username lookup |
| `GET /auth/users/me/` | Private identity without a photo; staff API access does not create a customer directory |
| `DELETE /auth/users/me/` | Current-password proof, then `409 account_closure_unavailable`; no delete/deactivation. Admin deletion is blocked |

Refresh cookie: host-only, HttpOnly, SameSite=Lax, path `/api/v1/auth/`, Secure outside DEBUG. Ordinary private API calls still require `Authorization: Bearer <access>`; the cookie alone grants no profile access. Keep access in frontend memory. After login rotates CSRF, read the new CSRF cookie or bootstrap again. Postman uses its cookie jar and current CSRF header. There is no JSON-refresh fallback. [Django CSRF guidance](https://docs.djangoproject.com/en/6.0/howto/csrf/) supports this header/cookie flow.

Account activation/recovery/email changes retain distinct token purposes, expiry, password proof, revocation and `transaction.on_commit` scheduling. All five messages have Arabic/English subjects, text and escaped HTML, using the private preference or Arabic fallback. Phone completion is not SMS verification; the first-booking requirement belongs to the future stage 05 service. Existing account mail enqueueing can still fail after commit when the broker is unavailable; durable domain delivery is stage 05 work.

## Readiness and private storage

`GET /api/ready/` is unversioned and anonymous: `200 {"status":"ready"}` or `503 {"status":"not_ready"}`. It checks initialization, writable PostgreSQL mode, required migration records/tables and table privileges through read-only probes. It does not call cache, broker or providers, or write business data. `/api/health/` retains its DB/cache dependency semantics and degraded/503 result when cache fails.

Ready uses connection/SQL time limits and internal diagnostics. Migration records/tables do not prove arbitrary out-of-band DDL consistency or guarantee every future write. Stage 07 also bounds its HTTP probe. Technical ready is independent of commercial activation.

`PRIVATE_MEDIA_ROOT` must be a separate non-nested tree from public `MEDIA_ROOT`, outside the repository in production. There is no private alias or DEBUG route; `/private/` and `/private-media/` cannot fall through to the SPA. Private permissions are 0600/0700 for the future stage 05 writer. No contextual file API exists yet; support staff status must never grant transfer-proof access.

## Verification and remaining checkpoints

From `backend/`, with CI tools `ruff` and `pip-audit` installed:

```bash
python manage.py compilemessages --ignore=.venv
ruff check .
python manage.py makemigrations --check --dry-run
python manage.py test
AXES_ENABLED=True python manage.py test
DEBUG=False ALLOWED_HOSTS=example.com python manage.py check --deploy --fail-level ERROR
DEBUG=False ALLOWED_HOSTS=example.com AXES_ENABLED=True python manage.py check --deploy --fail-level ERROR
python -m pip check
pip-audit -r requirements.txt
```

Keep a valid separate private path in the environment for production-setting checks. Audit has no vulnerability exclusions. Both Axes modes are required. Shell syntax checks do not establish deployment or real Redis-outage behavior.

[Deployment examples](DEPLOY.md) and `deploy/` use `rentiva.example.invalid`. They are preparation templates: `deploy.sh` still has inherited health/rollback behavior that can roll back code on Redis failure, exit early on a failed service check and leave migrations applied. It also expects the unbuilt frontend. Stage 07 must separate ready/dependency checks, preserve proxy headers, bound/validate responses, verify rollback/schema compatibility and rehearse A17. Nothing has been deployed.

O-01–O-05 still cover HQ timezone/currency/calendar/limits, evidence types/retention and final closure, later Google/phone verification, reminder/support schedules and providers/budget. Narrow A-01–A-05 approvals do not close those groups wholesale. The durable domain scheduler, commercial gate and actual outage booking behavior A15/A16 belong to stage 05. Stop after the stage 04 audit; stage 05 needs an explicit request.

[BUILD-APPS.md](BUILD-APPS.md) and [START-NEW-PROJECT.md](START-NEW-PROJECT.md) are labelled inherited references; [SCALING.md](SCALING.md) retains operational explanations. The original preparation authorization excluded Git publication; the later stage 04 Git/GitHub authorization below supersedes that restriction only for this handoff. Provider provisioning and deployment remain unauthorized.

## GitHub stage 04 archive

The owner authorized local Git initialization and publication of this stage 04 handoff to the private [MohammedAMohsen/Rentiva](https://github.com/MohammedAMohsen/Rentiva) repository on `main`. [REPOSITORY.md](docs/starter/REPOSITORY.md) records the snapshot identifier and verified publication/work state. Stage 05, providers and deployment remain outside this publication task; the owner will start 05 in a new session.
