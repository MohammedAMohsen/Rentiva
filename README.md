# Rentiva

Rental equipment software for one company and headquarters, covering multiple sectors. The backend includes private accounts, staff grants, catalog/inventory, source-backed bookings/wallet/refunds, physical operations, settlements and assigned support with actual-display receipts. See the [stage status](docs/backend/PROGRESS.md) for verified checkpoints.

Stage05 Backend is complete and published within the approved isolated scope.
The [final report](docs/backend/reports/FINAL.md) records independent whole-system
acceptance and successful [code CI](https://github.com/MohammedAMohsen/Rentiva/actions/runs/45878651697).
The [handoff](docs/backend/HANDOFF.md) maps apps/APIs and06/07 obligations;
[traceability](docs/backend/TRACEABILITY.md) links requirements to tests. Use the
[verification guide](docs/backend/VERIFICATION.md) and
[connected Postman setup](docs/backend/SLICE-14-LOCAL.md#manual-postman-setup)
for isolated checks. Deployment readiness belongs to the later launch stage.

The owner approved the post-delivery NEED-001 catalog-card image follow-up on
2026-11-27. See the [nullable card image contract](docs/backend/FRONTEND-CONTRACT.md#catalog-card-image--need-001)
and [current report](docs/backend/reports/need-001.md) for its own review/CI state.
Historical slice14 counts/source proofs remain the original delivered checkpoint.

The owner approved the architecture and [adaptation plan](ADAPTATION-PLAN.md). [Changes](CHANGES-FROM-STARTER.md), [status](docs/starter/STATUS.md), [original inventory](docs/starter/BASELINE.json) and [verification](docs/starter/ADAPTATION-RESULTS.json) record actual work. The original dependency-audit failure is retained; the authorized security remediation passed a strict audit without exclusions.

**A-01R:** the optional avatar now uses the shared private-file pipeline. Frontend stage 06 supplies the bundled fallback and authenticated blob display. The owner approved the [account review](docs/starter/ACCOUNT-REVIEW.md), [code style](docs/backend/CODE-STYLE.md), [14-slice plan](docs/backend/BUILD-PLAN.md) and initial file/invitation settings on 2026-11-08. See [progress](docs/backend/PROGRESS.md), the [slice report](docs/backend/reports/slice-01.md) and [local/Postman guide](docs/backend/SLICE-01-LOCAL.md). Independent-review subagents and commit/push after each successful 05 slice are authorized across sessions; [publication status](docs/backend/PUBLICATION.md) records actual remote/CI evidence. Starting the next stage05 Backend slice still requires the owner's instruction; the current stage06 autonomy follows its own prompt.

## Local development

Python, PostgreSQL, Redis and GNU gettext are needed for ordinary development. Tests use isolated PostgreSQL, local-memory cache, eager tasks, in-memory email and temporary files. Local verification uses Python 3.14.4/PostgreSQL 18.6; CI uses Python 3.12/PostgreSQL 16. [Publication evidence](docs/backend/PUBLICATION.md) distinguishes actual GitHub CI results from local checks.

This workspace already has a fresh `backend/.venv`, private `.env` (0600) and `rentiva_db`. Do not copy another project's secret or recreate this database when resuming. For another clean development environment, create a fresh environment, install [requirements](backend/requirements.txt), copy [.env.example](backend/.env.example) and configure a newly generated secret, database credentials and distinct storage roots. See [configuration](VARIABLES.md).

From `backend/`, with its virtual environment active:

```bash
python manage.py compilemessages --ignore=.venv
python manage.py migrate
python manage.py runserver
```

The ordinary server uses the `DB_*` settings in `backend/.env`. A blank `DB_HOST`
selects the local PostgreSQL Unix socket. Use `python manage.py createsuperuser`
for that database.

For the isolated accounts preview, start `bash backend/scripts/preview_storefront.sh --accounts`
from the repository root. Add `--smtp` to use the SMTP provider configured in
`backend/.env`. While this preview is running, use
`python manage.py createsuperuser --settings=config.accounts_preview` from
`backend/` to add an administrator to the preview database. The launcher and
Django both read the preview connection from `ACCOUNTS_PREVIEW_DB_*` in
`backend/.env`. A local
`ACCOUNTS_PREVIEW_SMTP` value controls mail for manual preview commands.
Open the accounts preview at [localhost:8042](http://localhost:8042/).
Browser links to the old IP address redirect here before the application loads.
It uses distinct cookie names from the storefront preview on port 8041. For Google
sign-in, create a Web application client and add `http://localhost:8042`
under Authorized JavaScript origins. Leave Authorized
redirect URIs empty for the JavaScript callback. Put the public Client ID in
`ACCOUNTS_PREVIEW_GOOGLE_CLIENT_ID` in `backend/.env` and restart the preview.
Add `--groq` to the accounts launcher to test the live assistant with synthetic
requests on the same storefront. For SMTP and Groq together, run
`bash backend/scripts/preview_storefront.sh --accounts --smtp --groq`.
Append `--staff-passkeys` to enable staff passkey verification in the accounts
preview at [localhost:8042](http://localhost:8042/staff). Use that hostname for
registration and verification. The preview retains the same PostgreSQL database.
[Staff passkey enrollment and API contract](docs/backend/FRONTEND-CONTRACT.md#staff-portal-passkey-verification)
describes the initial operator-issued code and the recovery flow.
The accounts preview uses the local simulator without `--groq`. It also
supports synthetic wallet top-ups and refunds against the same accounts
database. Find finance and operations preview logins in
`backend/.storefront-preview/accounts/`. Bookings and the payment gateway
continue to use the existing operating version.
A deployed storefront uses its own `GOOGLE_CLIENT_ID` and HTTPS origin.

Use isolated development data. Google is initially disabled by an empty `GOOGLE_CLIENT_ID`. No public profile defaults need seeding. A new accounts migration after 0007 adds the optional private file reference, grants and operating configuration; historical migrations stay intact. Migrations 0001–0006 remain intact; 0007 removes the approved profile fields and adds private contact/preferences. It was applied only to this local database after verifying zero profile rows.

The owner replaced the separate design workflow on 2026-12-07. Stage06 now owns
visual research, UX/UI, frontend implementation and Backend integration together.
It presents one real running prototype for explicit owner approval, then completes
the planned slices autonomously with review, tests and Git/CI publication. Previous
design releases are no longer implementation prerequisites. The 03A logo geometry
is preserved; recoloring all brand assets consistently is delegated to Frontend.
See the [current handoff](docs/backend/HANDOFF.md#design-and-implementation-order).
The owner authorized14-D publication and delivery. The current stage06 assignment
starts with a real prototype; full implementation follows explicit prototype approval. Real-provider activation remains after06 and
before final07 readiness approval, under its separate approval/evaluation gate.

## Current API contract

Versioned routes start at `/api/v1/`. Private and live API responses are `Cache-Control: no-store`; published images and the explicit public catalog snapshot have revalidation-only public caching. OpenAPI at `/api/schema/` is staff-only outside DEBUG. Browser refresh transport intentionally changed under A-03:

| Route | Behavior |
|---|---|
| `GET /auth/csrf/` | Anonymous bootstrap: masked `csrfToken` plus CSRF cookie; no-store |
| `POST /auth/jwt/create/` | Email/password plus `X-CSRFToken`; returns `access`, sets HttpOnly refresh cookie and rotates CSRF |
| `POST /google/` | Requires CSRF; disabled without client ID. Retains verified-email, ban and safe account-link guards if enabled later |
| `GET /google/config/` | Public Web Client ID for rendering the Google button, or `null` while disabled |
| `POST /auth/jwt/refresh/` | Empty JSON body, refresh cookie and current CSRF header; returns access and rotates/blacklists refresh. JSON refresh-token input is rejected |
| `POST /auth/users/logout/` | Bearer access, empty JSON, owned refresh cookie and CSRF; revokes that session and expires its cookie |
| `GET/PUT/PATCH /profile/me/` | Owner only: `phone`, `organization_name`, `preferred_language`, `theme`, read-only `avatar` and write-only `avatar_file`. No people list or username lookup |
| `GET /auth/users/me/` | Private identity without a photo; staff API access does not create a customer directory |
| `DELETE /auth/users/me/` | Current-password proof and obligation checks; approved isolated closure/minimization when `ISOLATED_ACCOUNT_CLOSURE=True`, otherwise `409 account_closure_unavailable`. Admin deletion is blocked |

Refresh cookie: host-only, HttpOnly, SameSite=Lax, path `/api/v1/auth/`, Secure outside DEBUG. Ordinary private API calls still require `Authorization: Bearer <access>`; the cookie alone grants no profile access. Keep access in frontend memory. After login rotates CSRF, read the new CSRF cookie or bootstrap again. Postman uses its cookie jar and current CSRF header. There is no JSON-refresh fallback. [Django CSRF guidance](https://docs.djangoproject.com/en/6.0/howto/csrf/) supports this header/cookie flow.

Account activation/recovery/email changes retain distinct token purposes, expiry, password proof and revocation. All five messages have Arabic/English subjects, text and escaped HTML, using the private preference or Arabic fallback. Phone completion is required by booking confirmation; it is not SMS verification. Slice11 persists security delivery intents with account mutations and recovers them through the independent PostgreSQL scanner; broker failure does not authorize blind resend of an unknown attempt.

## Readiness and private storage

`GET /api/ready/` is unversioned and anonymous: `200 {"status":"ready"}` or `503 {"status":"not_ready"}`. It checks initialization, writable PostgreSQL mode, required migration records/tables and table privileges through read-only probes. It does not call cache, broker or providers, or write business data. `/api/health/` retains its DB/cache dependency semantics and degraded/503 result when cache fails.

Ready uses connection/SQL time limits and internal diagnostics. Migration records/tables do not prove arbitrary out-of-band DDL consistency or guarantee every future write. Stage 07 also bounds its HTTP probe. Technical ready is independent of commercial activation.

`PRIVATE_MEDIA_ROOT` must be a separate non-nested tree from public `MEDIA_ROOT`, outside the repository in production. There is no private alias or DEBUG route; `/private/` and `/private-media/` cannot fall through to the SPA. Private permissions are 0600/0700 for the file writer. Avatar and catalog images share the private-file pipeline with isolated transfer proof. Isolated inspection and support images use the same decoded-content guards and protected storage. Staff/Admin status grants no avatar or transfer-proof access.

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
python manage.py spectacular --validate --fail-on-warn --file /tmp/rentiva-openapi.yml
pip-audit -r requirements.txt
```

Keep a valid separate private path in the environment for production-setting checks. Audit has no vulnerability exclusions. Both Axes modes are required. Shell syntax checks do not establish deployment or real Redis-outage behavior. The [verification runner](docs/backend/VERIFICATION.md) repeats these checks and all functional journeys with sealed local evidence.

[Deployment examples](DEPLOY.md) and `deploy/` use `rentiva.example.invalid`. They are preparation templates: `deploy.sh` still has inherited health/rollback behavior that can roll back code on Redis failure, exit early on a failed service check and leave migrations applied. It also expects the unbuilt frontend. Stage 07 must separate ready/dependency checks, preserve proxy headers, bound/validate responses, verify rollback/schema compatibility and rehearse A17. Nothing has been deployed.

O-01–O-05 still cover HQ timezone/currency/calendar/limits, evidence types/retention and final closure, later Google/phone verification, reminder/support schedules and providers/budget. Narrow A-01–A-05 approvals do not close those groups wholesale. The durable domain scheduler, commercial gate and actual outage booking behavior A15/A16 belong to stage 05. The stage 05 [build plan](docs/backend/BUILD-PLAN.md) records their dependencies.

[BUILD-APPS.md](BUILD-APPS.md) and [START-NEW-PROJECT.md](START-NEW-PROJECT.md) are labelled inherited references; [SCALING.md](SCALING.md) retains operational explanations. The original preparation authorization excluded Git publication; the later stage 04 Git/GitHub authorization below supersedes that restriction only for this handoff. Provider provisioning and deployment remain unauthorized.

## GitHub stage 04 archive

The owner authorized local Git initialization and publication of this stage 04 handoff to the private [MohammedAMohsen/Rentiva](https://github.com/MohammedAMohsen/Rentiva) repository on `main`. [REPOSITORY.md](docs/starter/REPOSITORY.md) records the snapshot identifier and verified publication/work state. Stage 05, providers and deployment remain outside this publication task; the owner will start 05 in a new session.

## Stage 05 slice 01 API

- `GET /api/v1/operating-status/`: public flags, all closed until operating policy is approved. Missing/incomplete configuration is closed.
- `GET /api/v1/staff/team/`, `PUT /staff/team/{user_id}/grants/`: explicit `team.manage`; actors cannot change their own grants. No implicit finance/support access.
- `GET/POST /api/v1/staff/team/invitations/`, `POST /.../{id}/revoke/`, `POST /.../accept/`: 24-hour, email-bound single-use references delivered by worker mail. Acceptance requires the current activated email and inviter authority. Uncertain mail delivery is reviewed, never blindly retried.
- `GET/POST /api/v1/staff/settings/`: explicit `settings.manage`, immutable published versions. Opening commercial operations is refused in this slice.
- `POST /api/v1/files/`: owner avatar multipart upload, 202 pending; worker validates/normalizes. `GET /files/{id}/` is owner-only, with 422 for rejected content. Unsupported evidence purposes remain refused.
- `PATCH /api/v1/profile/me/` with `avatar_file`: link a ready owned avatar-purpose file, or null to clear it. Failure preserves the previous image. `avatar` returns file ID, download URL, `download_reference` and expiry.
- `GET /api/v1/files/{id}/download/`: Bearer plus `X-File-Reference`, current ownership/link and 5-minute expiry; WebP, private/no-store/nosniff. References stay out of URLs/logs. The development CORS allowlist admits this header without widening allowed origins.

No avatar is required at signup or booking; the slice 05 booking tests cover confirmation without one. The 24-hour cleanup grace applies to temporary/unlinked avatars, with preservation/reference checks; it is not an evidence-retention policy. `process_pending_files` and the worker scanner can recover pending work. Only local development migrations ran; no provider, deployment or commercial opening occurred.

## Stage 05 slice 02 API

- `GET /api/v1/catalog/` lists published equipment. It supports mixed-script search, sector/category/brand/tag/specification filters, minor-unit price ranges and deterministic ordering.
- `GET /api/v1/catalog/{slug}/` and `/catalog/compare/?models=first,second` expose public specifications, related accessories, guides and verified images. Undated availability reports `not_checked`. Public prices use the configured HQ currency when present.
- `GET /api/v1/catalog/{sectors,categories,brands,tags,specifications,packages}/` supplies browsable taxonomy, filters and published packages. A package is public while all its current components are public.
- `GET /api/v1/policies/current/` returns published bilingual terms and allowlisted headquarters pickup details. `settings.manage` controls changes through the versioned staff settings route.
- `/api/v1/staff/catalog/` requires `catalog.manage` and handles catalog setup, price and package versions, image links and publication states. `/api/v1/staff/units/` requires `operations` and manages asset records and maintenance windows.
- Upload `catalog_image` through `POST /api/v1/files/` as the catalog editor. After the worker marks it ready, use the signed private preview, then link it by ID to a model image slot. The public route serves the verified WebP only while the image link and model publication are current.

The [local guide](docs/backend/SLICE-02-LOCAL.md) covers the Postman flow and reproducible runtime checks. The [slice report](docs/backend/reports/slice-02.md) covers tests, measurements and review.

## Stage 05 slice 03 API

- `GET/PATCH /api/v1/cart/` reads or edits one owner cart. An anonymous edit needs CSRF and creates a guest cookie. A guest cart expires seven days from its last edit with the approved isolated defaults.
- Registration binds the guest cart before activation. Login merges matching periods or keeps both periods and choices in an owner-only merge intent. `POST /api/v1/cart/merge/` resolves a conflict with the current revision, the selected period and the retained line IDs.
- `POST /api/v1/cart/quote/` issues a 15-minute owner quote, and `GET /api/v1/quotes/{quote_id}/` reads its saved agreement. A quote has separate rental and deposit amounts in integer-string minor units. It does not reserve equipment or charge the customer.
- Catalog list, detail and comparison accept `start_date`, `end_date` and optional `quantity`. Dated responses report verified availability, a check time and the quantity proved when the requested amount cannot fit.
- Publish the approved preview calendar using `python manage.py publish_demo_calendar <manager-email> --isolated` on a disposable database. See the [local and Postman guide](docs/backend/SLICE-03-LOCAL.md).

## Stage 05 slice 04 API

- `GET /api/v1/wallet/` returns the owner's available and held balance. `GET /wallet/ledger/` paginates that owner's movements. API amounts are integer strings in minor units, with the HQ currency and exponent on wallet and top-up responses.
- `POST /files/` with `purpose=transfer_proof` accepts an isolated synthetic proof. Poll `GET /files/{id}/` for readiness before linking it to `POST /topups/`. Top-up lists and details are owner-scoped. A new request requires the locked commercial gate. The same proof and request values recover the existing submission.
- `/api/v1/staff/topups/` and the `match`, `approve`, `reject` and `correct` actions require the current `finance` grant. Approval requires the current matched review. PostgreSQL enforces one verified identity and credit across wallets. Correction reverses available funds from the original source and records a separate remainder when needed.
- Owners and authorized finance staff download the verified private PNG using Bearer and the current `X-File-Reference` from the contextual detail. The file worker removes raw bytes after verification. Linked-proof retention follows the approved isolated policy.
- The committed result records an inbox notification and pending email delivery. The channel dispatcher and recovery follow in slice 11.

Follow the [isolated local and Postman guide](docs/backend/SLICE-04-LOCAL.md) and [slice report](docs/backend/reports/slice-04.md).

## Stage 05 slice 05 API

- `POST /api/v1/staff/quotes/` prepares a draft for one customer ID. It requires the current `operations` grant. The owner finds the draft at `GET /quotes/` and reviews its terms at `GET /quotes/{quote_id}/`.
- `POST /api/v1/bookings/` takes `quote_id`, `revision` and an `Idempotency-Key` header. A new confirmation returns `201`. The same key and inputs recover the committed result with `200`, and `GET /operations/{key}/?action=booking_confirm` supports recovery when the response is lost. Confirmation is limited to 10 requests per minute per account.
- `GET /api/v1/bookings/` lists the caller's bookings. `GET /bookings/{booking_id}/` returns the saved agreement. `GET /notifications/` lists the caller's committed result notifications.
- The service checks the commercial gate, current quote terms, allocatable capacity and funds before committing the booking, rent charge, deposit hold and notification together. A price or policy change requires a new review. Actual unit assignment follows during preparation.

Follow the [isolated local and Postman guide](docs/backend/SLICE-05-LOCAL.md) for both quote paths and the Redis outage exercise.

## Stage 05 slice 06 API

- `POST /api/v1/bookings/{id}/preview/` reviews an amendment or cancellation for the current revision. The response shows retained terms, cancelled days, charges, wallet returns and deposit releases. The preview does not reserve more equipment or move funds.
- `POST /api/v1/bookings/{id}/changes/` commits the reviewed preview with an `Idempotency-Key`. A different current revision, price, fee or capacity can require a new review. `GET /operations/{key}/?action=booking_change` recovers the committed result. `GET /bookings/{id}/revisions/` lists the owner's booking timeline.
- `POST /api/v1/staff/bookings/{id}/inability/` requires the current `operations` grant and records an inability without a cancellation fee. The response omits funding-source details and the internal reason.
- `POST /api/v1/bookings/{id}/copy/` copies the owner's saved equipment choices into an empty cart. A new quote uses current prices and availability.
- The Celery scanner uses the saved local pickup-day closing time. The no-show task rechecks the booking and revision under the booking lock. It records the wallet effects and the pending notice together.

See the [isolated Postman and worker guide](docs/backend/SLICE-06-LOCAL.md).

## Stage 05 slice 07 API

- Operations read `GET /api/v1/staff/today/`, `/staff/calendar/` and `/staff/bookings/{id}/` for the saved equipment, assignment slots and potential schedule risks. `POST /staff/bookings/{id}/prepare/` checks the selected units against connected commitments before writing their condition and accessories.
- The owner reads `/bookings/{id}/operations/`, acknowledges the current preparation and requests `/bookings/{id}/pickup-code/`. Operations complete `/staff/bookings/{id}/handover/` using the registered name and the code. Handover verifies every unit and releases the wallet's refundable-rent headroom in the same transaction.
- Operations record `/staff/bookings/{id}/units/{allocation_id}/return/` and `/inspect/` per allocation. A repeated return recovers the same record. A clear inspection releases that unit's original deposit allocation unless a financial review is needed. The existing preview and commit routes accept `action=extend` for units still out.
- An authorized emergency closure overlapping a saved pickup window sends the booking to operations review and suspends automated no-show. Inspection photos use private, current-resource download authorization and the isolated policy.

See the [isolated operations and Postman guide](docs/backend/SLICE-07-LOCAL.md).

## Stage 05 slice 08 API

- Owners read `/api/v1/settlements/`, `/{case_id}/`, and
  `/{case_id}/revisions/{revision_id}/`. The history list is
  `/{case_id}/revisions/`. Details distinguish publication snapshots from current
  held, collected and independent amounts.
- Finance publishes at `POST /api/v1/staff/settlements/`, then uses
  `/{case_id}/revise/` and `/{case_id}/decide/`. Each mutation carries an
  `Idempotency-Key` and expected revision. Finance history uses the same
  `revisions/` paths under `/staff/settlements/`.
- The owner posts disputed current line amounts and a reason to
  `/settlements/{case_id}/disputes/`. Open ancestral disputes remain attached to
  their original revisions and must be explicitly reviewed in the current decision.
- `GET /settlements/operations/{key}/?action=publish|dispute|decide` recovers an
  owned committed result with current authorization. The deadline scanner only
  marks cases for review. No timer debits money or collects independent debt.

See the [isolated Postman and worker guide](docs/backend/SLICE-08-LOCAL.md).


### Isolated external refunds and account closure (slice 09)

`ISOLATED_REFUNDS=True` enables the synthetic USD manual refund channel.
Finance verifies original-payee destinations through `/staff/refund-sources/`
and its `/{source_id}/destination/` action. Customers use `/refunds/preview/`
and `/refunds/`; changed destinations require fresh per-request preview/consent.
Finance reserves a `/staff/refund-parts/{id}/start/` attempt before recording
`report/` or `match/`; unknown outcomes never authorize resending or release.
`/staff/refund-report/` provides currency/state totals, optional reconciliation,
and a separately authorized audited export. No external transfer is performed.

`ISOLATED_ACCOUNT_CLOSURE=True` enables current-password-protected
`DELETE /auth/users/me/` after all blockers are resolved. `GET /auth/users/closure/`
reviews owner-scoped blockers; DELETE rechecks them atomically. Successful closure
revokes tokens, removes live profile/contact data and preserves protected history.
The default guard remains outside isolated environments. See
[the local setup and Postman flow](docs/backend/SLICE-09-LOCAL.md).

## Stage 05 slice 10 — assigned support

Customers open general or owned booking/top-up conversations, send images and text,
close/reopen, and acknowledge messages only after actual display. Current assignees
read/reply and keep team notes on separate routes. `support.assign` manages the
summary-only queue and assignment/preservation history; it grants no content access.
A top-up context contains only its state/public reference, never proof or amounts.

Opaque `after`/`before` cursors retrieve ten visible messages per page. Notification
read state is separate from displayed-message receipts. A visible reply commits one
site notification and optional-email intent atomically; full channel dispatch is 11.
`ISOLATED_SUPPORT=True` enables approved image limits and public support hours.
Production support hours/retention remain unconfigured. See the [local guide](docs/backend/SLICE-10-LOCAL.md)
and [report](docs/backend/reports/slice-10.md).

## Stage 05 slice 11 — delivery recovery and reminders

`GET /api/v1/notifications/unread/` returns the caller's unread count; site reads
remain independent of actual support display. `/notifications/preferences/`
reads/patches the same audited optional support-email preference. Service/security
mail does not inherit that opt-out. `notifications.review` alone permits the
paginated `/staff/deliveries/`, status/detail/match/audit routes; it grants no
support text, recipient addresses or financial proof.

Delivery attempts, leases, retry clocks and unknown-result evidence live in
PostgreSQL. `python manage.py scan_deliveries` recovers missed enqueue/queue work
independently of Beat/Redis. Started unknown attempts require same-attempt matching,
never a blind resend. Revision-aware pickup/return/objection reminders follow
approved isolated S11-D1–D4 without changing domain or financial deadlines.
Existing account mail now persists its intent in the account mutation transaction;
security links are checked for current context/expiry before sending. Both language
parts use the bundled approved PNG logo and authorized resource links.

New domain channel sending is default-disabled (`ISOLATED_NOTIFICATIONS=False`);
only approved local backends/fake are available in the isolated environment.
Account security retains its existing backend configuration. No live provider,
Push, service installation or deployment is performed. See the
[local exercise and 20 Postman requests](docs/backend/SLICE-11-LOCAL.md).


## Stage 05 slice 12 API

`POST /api/v1/assistant/suggestions/` returns local-fake catalog candidates,
clarification or a search fallback. Guest/account sessions and PostgreSQL quotas
are isolated; the assistant has read-only tools. Current server validation owns
prices, compatibility facts, essential package components and availability.
Only the customer's ordinary explicit cart request applies a selection.
`POST /assistant/sessions/end/` removes the owned task context.

The simulator is disabled by default and needs explicit synthetic accounting
configuration on an isolated database. No model/provider/client/key or paid/free
external trial is configured. See the [local guide](docs/backend/SLICE-12-LOCAL.md),
[slice report](docs/backend/reports/slice-12.md) and
[activation handoff](docs/backend/ASSISTANT-ACTIVATION.md). Real integration and
website evaluation remain after06 completion and before07 final documentation/
readiness, subject to provider/model/cost approval at that checkpoint.

## Stage05 slice13 read contract

`/api/v1/dashboard/` summarizes the active owner's resources; `/staff/me/` returns
current grants/entry routes. `/staff/reports/` requires `reports.view` and inclusive
local date bounds; `/staff/reports/export/` additionally requires `finance.export`
and audits an aggregate CSV. Financial rows describe signed ledger movements,
not revenue. `/headquarters/`, `/content/`, `/content/{slug}/` and `/guides/{slug}/`
complete public reads through existing versioned settings/catalog content.

The explicit `/catalog/snapshot/` is anonymous, published, paginated and cacheable
with revalidation; it omits prices/live availability and all identity/private
files. Other API JSON remains no-store. Account language precedes guest header
and configured fallback. [Frontend contract](docs/backend/FRONTEND-CONTRACT.md)
records cache exclusions, money/timezone, state actions and06 browser obligations.
[Local/Postman guide](docs/backend/SLICE-13-LOCAL.md), [report](docs/backend/reports/slice-13.md).

## Stage05 slice14 — complete and published

The owner accepted13 and authorized14 in small checkpoints.14-A/B add the
connected guest-to-booking-to-return/claim/refund/support Postman journey and
actual isolated Redis recovery; [local guide](docs/backend/SLICE-14-LOCAL.md) and
[slice report](docs/backend/reports/slice-14.md).14-C1 passed the full local gate
and01–14 functional journeys;14-C2 supplies the reference/contract/manual audit.
C3 measurements passed99 targets; the independent whole-system execution passed
635 tests per Axes mode,1436 journey assertions and99 targets on342 stable hashes.
C4 final independent handoff audit/verdict passed; D code publication and
[CI45878651697](https://github.com/MohammedAMohsen/Rentiva/actions/runs/45878651697) passed.
[FINAL](docs/backend/reports/FINAL.md) closes Backend within the approved isolated
scope. Subsequent work follows the current stage06 prototype gate. Real-assistant activation remains after06 and
before07 final documentation/readiness approval, with separate approval/evaluation.
