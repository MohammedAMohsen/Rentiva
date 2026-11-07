# Stage 04 final audit

Dated 2026-11-07. **Stage 04 implementation/audit complete; subsequent account-review recommendations approved; stopped before stage 05 at the owner's request.** The owner approved the architecture, scoped dependency repair and ADAPTATION-PLAN.md with recommended A-01–A-05. At the original audit no product application, Git initialization, commit, remote CI run, provider provisioning or deployment had been performed. The later owner-authorized stage 04 Git/GitHub publication is tracked in [REPOSITORY.md](REPOSITORY.md); it changes no runtime code.

**Subsequent owner review approved:** A-01R supersedes only the avatar-removal decision: a customer avatar is optional and has a fallback. The owner approved all [ACCOUNT-REVIEW.md](ACCOUNT-REVIEW.md) recommendations, explicitly including 05 slice 1 implementation through the unified file system and 06 display. That feature is not implemented by this handoff and is not covered by its 169-test result. The behavior/results below remain the historical implemented 04 baseline; the inventory separately records the documentation-only approval update. Stage 05 starts in a new session, not as part of this handoff update.

## Delivered behavior

The adapted base has private contact/preferences, no people directory or photos, protected account closure refusal, separate private storage configuration, HttpOnly refresh with explicit CSRF/rotation/ownership checks, initially disabled Google, Arabic/English account email, a PostgreSQL-only ready endpoint, and prepared Rentiva template names/docs. Ordinary private API access still uses short-lived bearer access tokens. The private file writer/API, commercial gate, bookings, wallet and role-grant domain are not built.

Migration 0007 was generated and reviewed, then applied to local rentiva_db after verifying zero profile rows. Historical migrations 0001–0006, user identity constraints, ban logic and token mechanisms remain. Only our unchanged seeded default images were removed after matching their original hashes. Readiness also passed a read-only smoke check against the development database.

## Verification evidence

Exact commands, overrides and historical failures are retained in [ADAPTATION-RESULTS.json](ADAPTATION-RESULTS.json). Final selected results are all exit 0; previous failed runs are not hidden. The final one-line JSON whitelist correction changed no dependencies, so the strict dependency audit and compatibility check remain applicable without another identical network audit.

| Check | Exit | Seconds | Output |
|---|---:|---:|---|
| `final-compile` | 0 | 1.15 | [log](logs/adaptation-final-compile.log) |
| `ruff` | 0 | 0.03 | [log](logs/adaptation-ruff.log) |
| `verified-drift` | 0 | 1.52 | [log](logs/adaptation-verified-drift.log) |
| `visual-default` | 0 | 9.73 | [log](logs/adaptation-visual-default.log) |
| `visual-axes` | 0 | 10.3 | [log](logs/adaptation-visual-axes.log) |
| `verified-deploy-check` | 0 | 1.25 | [log](logs/adaptation-verified-deploy-check.log) |
| `verified-deploy-check-axes` | 0 | 1.27 | [log](logs/adaptation-verified-deploy-check-axes.log) |
| `final-pip-check` | 0 | 0.76 | [log](logs/adaptation-final-pip-check.log) |
| `audit` | 0 | 75.35 | [log](logs/adaptation-audit.log) |
| `dev-ready` | 0 | 1.1 | [log](logs/adaptation-dev-ready.log) |

Both production checks retain three `drf_spectacular.W001` warnings for accepting JWT and Bearer header types. The Axes-enabled checks retain the original axes.W006 suppression. No new suppression was introduced. Expected 503 logs in failure-injection tests are assertions of refusal, not failed tests. Shell `bash -n` passed for both scripts; static Nginx route-pattern checks covered login, refresh, logout, change-email and Google. A real Nginx/TLS/service/deployment rehearsal was not run; it belongs to 07.

The source baseline was 124 tests, the security checkpoint 128, and the final suite is **169**. Exactly 11 tests guarding removed approved features were retired; 56 tests were added since the source (including four security-remediation image tests). All other inherited test methods remain, with transport/field/route expectations adapted where the approved contract changed. Default: `Ran 169 tests ... OK (skipped=2)`; Axes enabled: `Ran 169 tests ... OK`. Security audit: `No known vulnerabilities found`, without exclusions.

Local environment: Python 3.14.4 / PostgreSQL 18.6. CI configuration targets Python 3.12 / PostgreSQL 16; remote execution had not been performed at that audit checkpoint; GitHub Actions status after publication is recorded separately. New OS build-tool use is standard GNU gettext, already installed locally and declared in CI for compiling the Arabic catalog. No new Python library was added by adaptation.

## Email visual verification

Playwright Chromium checked all five messages in Arabic and English at widths 320 and 1024 pixels: 20 layouts, correct language/direction, no horizontal overflow or leaked template markup. Arabic mobile activation and English desktop security notice screenshots were visually reviewed. Fixtures used synthetic context and non-routable links; no mail or provider call occurred. This does not establish Outlook/Gmail/native-client rendering. [Recorded layout checks](EMAIL-VISUAL-RESULTS.json).

The first visual preview exposed an inherited invalid multiline `{# ... #}` comment rendered visibly. It was corrected to a Django comment block, and all five-message locale tests now reject leaked template markers. Both complete test modes then passed again with 169 tests. The screenshot tool initially saved its own known transient artifact under the reference's tool-output directory; only that artifact was moved to /tmp and no reference document changed.

## Approved retired tests

These are the exact removed-feature methods, also in [RETIRED-TESTS.json](RETIRED-TESTS.json):

- `BioIsBoundedTests.test_a_normal_bio_is_accepted`
- `BioIsBoundedTests.test_an_oversized_bio_is_refused`
- `PeopleSearchTests.test_inactive_accounts_are_not_found`
- `PeopleSearchTests.test_no_term_lists_nobody`
- `PeopleSearchTests.test_username_and_names_match_by_prefix`
- `ProfilePictureClearingTests.test_a_profile_always_reports_a_picture`
- `ProfilePictureClearingTests.test_clearing_a_cover_restores_the_default`
- `ProfilePictureClearingTests.test_clearing_an_avatar_restores_the_default`
- `ProfilePictureClearingTests.test_not_asking_to_clear_leaves_the_picture_alone`
- `ProfilePictureClearingTests.test_the_verified_badge_cannot_be_self_awarded`
- `SeedMediaDefaultsTests.test_defaults_are_copied_into_media_root`

No auth, Axes, request-size, image decoder/EXIF/pixel, ownership, purpose-bound token, revocation or current-password outcome was retired. Profile creation/repair and all four missing-profile guards remain. Final review also added a 400/no-mutation guard for non-object JSON.

## Complete inherited-file differences

All 71 source files still match their original hashes in read-only DjangoStarter at commit `06bd74512ba8f31338e6cad15407ae9dda41d487`, with clean source Git status. In Rentiva, 35 inherited files changed, five deployment templates were renamed, three obsolete assets/command files were removed, and 28 inherited files remain byte-identical. Each changed/removed/renamed source file appears below. [Machine-readable final inventory](FINAL-INVENTORY.json) also lists added implementation/test/catalog files and their hashes, excluding secrets and runtime files. The reviewed stage 04 logs are now included as versioned handoff evidence through a narrow ignore exception.

| File | Change | Reason |
|---|---|---|
| [.github/workflows/ci.yml](../../.github/workflows/ci.yml) | modified | Strict audit without old exclusions; private-root CI setting; compile message catalogs |
| [.gitignore](../../.gitignore) | modified | Ignore private uploads, preserving source exclusions |
| [BUILD-APPS.md](../../BUILD-APPS.md) | modified | Document actual Rentiva base, approved differences, configuration and stage 05/07 limits |
| [DEPLOY.md](../../DEPLOY.md) | modified | Document actual Rentiva base, approved differences, configuration and stage 05/07 limits |
| [README.md](../../README.md) | modified | Document actual Rentiva base, approved differences, configuration and stage 05/07 limits |
| [SCALING.md](../../SCALING.md) | modified | Document actual Rentiva base, approved differences, configuration and stage 05/07 limits |
| [START-NEW-PROJECT.md](../../START-NEW-PROJECT.md) | modified | Document actual Rentiva base, approved differences, configuration and stage 05/07 limits |
| [VARIABLES.md](../../VARIABLES.md) | modified | Document actual Rentiva base, approved differences, configuration and stage 05/07 limits |
| [backend/.env.example](../../backend/.env.example) | modified | Remove obsolete profile-image seed/default feature |
| [backend/apps/accounts/admin.py](../../backend/apps/accounts/admin.py) | modified | Private profile admin fields; refuse user deletion/bulk deletion |
| `backend/apps/accounts/defaults/default.png` | removed | Remove obsolete profile-image seed/default feature |
| `backend/apps/accounts/defaults/defaultCover.png` | removed | Remove obsolete profile-image seed/default feature |
| [backend/apps/accounts/emails.py](../../backend/apps/accounts/emails.py) | modified | Account-selected ar/en subject/text/escaped HTML and preserved token links |
| `backend/apps/accounts/management/commands/seed_media_defaults.py` | removed | Remove obsolete profile-image seed/default feature |
| [backend/apps/accounts/models.py](../../backend/apps/accounts/models.py) | modified | Approved private contact/preferences; retain identity and ban safeguards |
| [backend/apps/accounts/serializers.py](../../backend/apps/accounts/serializers.py) | modified | Explicit private fields, non-object validation, remove public/photo output |
| [backend/apps/accounts/tasks.py](../../backend/apps/accounts/tasks.py) | modified | Localized subjects; retain ID-only/on_commit delivery and destinations |
| [backend/apps/accounts/tests.py](../../backend/apps/accounts/tests.py) | modified | Approved feature retirement, retained guards and new private-profile regressions |
| [backend/apps/accounts/urls.py](../../backend/apps/accounts/urls.py) | modified | Private and browser-session route map; ready outside version; private SPA exclusion |
| [backend/apps/accounts/validators/__init__.py](../../backend/apps/accounts/validators/__init__.py) | modified | Remove obsolete avatar validator exports |
| [backend/apps/accounts/validators/image.py](../../backend/apps/accounts/validators/image.py) | modified | Remove avatar-specific helpers; keep generic decoder/byte/pixel/EXIF guards |
| [backend/apps/accounts/validators/user.py](../../backend/apps/accounts/validators/user.py) | modified | Reserve product routes while preserving identity validators |
| [backend/apps/accounts/views.py](../../backend/apps/accounts/views.py) | modified | Own-identity query, closure guard, private profile, cookie/CSRF endpoints |
| [backend/config/middleware.py](../../backend/config/middleware.py) | modified | JSON unknown API routes and no-store API responses |
| [backend/config/settings.py](../../backend/config/settings.py) | modified | Storage/language/credentialed allowlist/cookie/readiness values; original security mechanisms intact |
| [backend/config/urls.py](../../backend/config/urls.py) | modified | Private and browser-session route map; ready outside version; private SPA exclusion |
| [backend/requirements.txt](../../backend/requirements.txt) | modified | Authorized dependency-security pins, including supported social-auth chain |
| [backend/templates/emails/activation.html](../../backend/templates/emails/activation.html) | modified | Translated, escaped text/HTML and RTL/LTR shared layout |
| [backend/templates/emails/base.html](../../backend/templates/emails/base.html) | modified | Translated, escaped text/HTML and RTL/LTR shared layout |
| [backend/templates/emails/change_email.html](../../backend/templates/emails/change_email.html) | modified | Translated, escaped text/HTML and RTL/LTR shared layout |
| [backend/templates/emails/email_change_requested.html](../../backend/templates/emails/email_change_requested.html) | modified | Translated, escaped text/HTML and RTL/LTR shared layout |
| [backend/templates/emails/password_changed.html](../../backend/templates/emails/password_changed.html) | modified | Translated, escaped text/HTML and RTL/LTR shared layout |
| [backend/templates/emails/reset_password.html](../../backend/templates/emails/reset_password.html) | modified | Translated, escaped text/HTML and RTL/LTR shared layout |
| [deploy/backup.sh](../../deploy/backup.sh) | modified | Rentiva service/path/domain placeholders; preserve hardening; separate private-root/language example |
| [deploy/deploy.sh](../../deploy/deploy.sh) | modified | Rentiva names; compile catalog; remove deleted seeding command; retain 07 health behavior |
| [deploy/env.production.example](../../deploy/env.production.example) | modified | Rentiva service/path/domain placeholders; preserve hardening; separate private-root/language example |
| [deploy/frontend.env.production.example](../../deploy/frontend.env.production.example) | modified | Rentiva service/path/domain placeholders; preserve hardening; separate private-root/language example |
| `deploy/nginx/myproject.conf` → [deploy/nginx/rentiva.conf](../../deploy/nginx/rentiva.conf) | renamed | Rentiva template names/domain; private-prefix refusal and sensitive-route limits where applicable |
| [deploy/nginx/security-headers.conf](../../deploy/nginx/security-headers.conf) | modified | Rentiva template names/domain; private-prefix refusal and sensitive-route limits where applicable |
| `deploy/systemd/myproject-backup.service` → [deploy/systemd/rentiva-backup.service](../../deploy/systemd/rentiva-backup.service) | renamed | Rentiva service/path/domain placeholders; preserve hardening; separate private-root/language example |
| `deploy/systemd/myproject-backup.timer` → [deploy/systemd/rentiva-backup.timer](../../deploy/systemd/rentiva-backup.timer) | renamed | Rentiva service/path/domain placeholders; preserve hardening; separate private-root/language example |
| `deploy/systemd/myproject-web.service` → [deploy/systemd/rentiva-web.service](../../deploy/systemd/rentiva-web.service) | renamed | Rentiva service/path/domain placeholders; preserve hardening; separate private-root/language example |
| `deploy/systemd/myproject-worker.service` → [deploy/systemd/rentiva-worker.service](../../deploy/systemd/rentiva-worker.service) | renamed | Rentiva service/path/domain placeholders; preserve hardening; separate private-root/language example |

New implementation is confined to the approved existing accounts/config structure: `accounts/sessions.py`, three account test modules, `config/storage.py`, `config/readiness.py`, `config/tests.py`, migration 0007 and the Arabic catalog. Product app directories still contain only `accounts`. The root plan/change record and docs/starter reports preserve the checkpoints. Existing source license and security-critical unchanged services/tokens/Google verifier remain intact.

## Risks, limitations and open decisions

- Intentional API changes approved in A-01/A-03 are public profile removal, private-field replacements and cookie refresh instead of JSON. Clients must bootstrap/currently refresh CSRF and send cookies on the selected origin. Do not mix localhost and 127.0.0.1 hosts in one browser session.
- A-02 intentionally refuses account closure after password proof. Final retention/closure policy under O-02 must be settled before the completed journey is enabled. Admin maintenance does not grant finance or receipt access.
- The private-root boundary and 0600/0700 settings prepare storage; actual authorized file writing, validation/retention and evidence downloads belong to 05. No real private file service is claimed.
- Ready checks writable mode, migration records, tables and table privileges through SELECTs and transaction-local SQL settings. This is not an out-of-band DDL audit, a test of every write, or a hard HTTP/network deadline. The two-second DB connection/SQL limits need the external bounded HTTP check in 07.
- `/api/health/` remains dependency health; cache degradation is observable. Actual Redis-outage booking correctness A16, durable delivery/reconciliation and the independent scheduler belong to 05. Existing account-mail enqueueing can still fail after commit on broker outage; no durable account outbox was silently added.
- `deploy.sh` still has inherited health/systemctl/code-rollback behavior and expects the unbuilt frontend. Stage 07 must implement bounded ready/dependency separation, migration-compatible recovery and A17; the current copy is not deployment-ready. Nginx/service/certificates were not started or configured.
- O-01 remains HQ timezone, currency, work calendar and booking limits. Persistence stays UTC; the computer timezone is not policy. O-02 still needs file types/limits, retention and final closure. O-03's approved initial transport/identity choices do not authorize later provider/SMS activation. O-04's language default is settled, but reminders/support hours remain open. O-05 still needs providers, budget/caps and retention. Use isolated fakes before live channels.

## Source feedback and next checkpoint

Generic candidates for a separate DjangoStarter review are the dependency fixes/removal of obsolete audit exceptions, native 400 preservation when whitelisting JSON fields, JSON 404/no-store behavior, storage-boundary checks and the ready/dependency split, and valid multiline Django template comments. Cookie transport is an explicit product choice, not an automatic upstream change. This task changed no source file in DjangoStarter.

The owner reviewed the handoff and approved the account-review recommendations. [README/API contract](../../README.md) distinguishes implemented behavior from those approved future changes. **Stop here as explicitly requested; the owner will start stage 05 in a new session.** That session follows the 05 entry/build-plan/review protocol. No backend domain slice has started; The owner separately authorized stage 04 Git/GitHub publication, recorded in REPOSITORY.md; deployment and future stage 05 work remain separate.

## Publication-time CI fixture correction

The initial GitHub run failed in the trusted-development CORS test because it inherited a local development allowlist. A blank-allowlist local reproduction confirmed the cause. The decorator now explicitly supplies both CSRF trust and the test CORS origin; no assertion, application setting or security check was removed or relaxed. The targeted test, Ruff and both 169-test modes passed locally with the global CORS allowlist empty. [Publication validation](CI-PUBLICATION-RESULTS.json) records the failure and retests; [REPOSITORY.md](REPOSITORY.md) records the remote commit/run status when verified. This is a stage 04 test-isolation correction, not stage 05 work.

Remote closing validation succeeded on [`08752c0841250f8bf03efd799d58608c354e288f`](https://github.com/MohammedAMohsen/Rentiva/commit/08752c0841250f8bf03efd799d58608c354e288f), [GitHub run 42392155865](https://github.com/MohammedAMohsen/Rentiva/actions/runs/42392155865): Python 3.12 / PostgreSQL 16, both 169-test modes and all configured gate steps passed. Historical local snapshots remain as originally recorded. The final publication-record commit contains documentation/evidence only and does not begin stage 05.
