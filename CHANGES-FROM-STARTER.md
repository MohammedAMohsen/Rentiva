# Changes from DjangoStarter

The original source commit and 71 file hashes are in [BASELINE.json](docs/starter/BASELINE.json). DjangoStarter itself remains read-only. No Git initialization, commit or deployment is authorized.

## 2026-11-07 — Scoped dependency-security remediation

- Authorization: the owner approved repairing the failed dependency baseline in the Rentiva copy, preserving existing protections. A breaking change or wider remediation requires another decision before implementation.
- Why: the original audit returned 44 known vulnerability records in DRF, Pillow and social-auth-core. See [the retained original results](docs/starter/BASELINE.md).
- Files: [requirements.txt](backend/requirements.txt), [CI](.github/workflows/ci.yml), [account tests](backend/apps/accounts/tests.py). At that security checkpoint these were the only three inherited files changed; application settings, views, serializers, validators and six migrations still matched their baseline hashes. Subsequent approved adaptation differences are listed below and in the final inventory.
- Security effect: patched dependencies, deterministic pins for the affected social-auth chain, and removal of all five inherited vulnerability exclusions from Rentiva CI. No protection or existing test was removed or relaxed.
- Upstream suitability: yes, these fixes benefit the base generally. DjangoStarter is unchanged; applying them there requires its own authorization.

### Dependency choices and compatibility

| Package | Before | After | Reason and compatibility evidence | License |
|---|---|---|---|---|
| djangorestframework | 3.17.2 | 3.18.3 | Includes 3.18.2 security fixes and its follow-up ordering correction. Current code has no list-input serializer contract affected by the 3.18 change. Existing API/security tests pass. | BSD-3-Clause |
| Pillow | 12.3.0 | 13.0.0 | Fixes audited decoder/EXIF issues. Reviewed removals are not used by the image validator. Python 3.12 in CI and local 3.14 satisfy its Python requirement. | MIT-CMU |
| Djoser | 2.3.3 | 2.3.5 | Officially widens social-auth-app-django to `<8`. Wheel comparison found only a settings-dictionary copy fix outside its social-auth module. Custom account/JWT flows remain covered. | MIT |
| social-auth-app-django | 5.9.0 | 7.2.0 | Supported by Djoser's published range; requires Django >=5.2 and social-auth-core >=6.2,<7. Django stays pinned at 6.0.8. | BSD-3-Clause |
| social-auth-core | 4.9.1 | 6.2.0 | Patched candidate for both new audit findings and the five inherited exclusions. Explicit pins prevent the resolver retaining older installed versions allowed by Djoser's broad range. | BSD-3-Clause |

Only these five installed package versions changed from the saved environment. Their licenses remain permissive and were checked in installed or downloaded wheel metadata. Dependency installation used the normal resolver, without `--no-deps`, metadata rewriting or a fork. No dependency lock file exists in the base; this pass follows its exact-pin requirements convention and records the installed environment separately.

The major social-auth changes apply to an unused integration: `social_django` is absent from `INSTALLED_APPS`, authentication backends and mounted URLs. Google authentication continues through the existing `google-auth` ID-token verification and existing account guards. No provider was enabled. DRF's dropped Django versions and Pillow's dropped Python version do not include this project's local or CI targets. No project-contract breaking change was found in the review or test runs.

Primary publisher evidence: [DRF release notes](https://www.django-rest-framework.org/community/release-notes/#3183), [Pillow 13 changes](https://pillow.readthedocs.io/en/stable/releasenotes/13.0.0.html), [Djoser 2.3.5 changes](https://raw.githubusercontent.com/sunscrapers/djoser/2.3.5/CHANGELOG.rst), [Djoser published constraints](https://raw.githubusercontent.com/sunscrapers/djoser/2.3.5/pyproject.toml), [social-app 7.2 metadata](https://pypi.org/pypi/social-auth-app-django/7.2.0/json), [social-core 6.2 release](https://github.com/python-social-auth/social-core/releases/tag/6.2.0).

### Tests and actual verification

Four tests were added in `ImageUploadSecurityTests`:

- `test_each_allowed_format_is_resized_and_stored_as_webp`: actual JPEG/PNG/WebP uploads pass through the application validator and reach the avatar ceiling.
- `test_orientation_is_applied_and_private_exif_is_removed`: a rotated JPEG is corrected and its metadata is absent from the stored WebP.
- `test_a_disallowed_decoder_is_refused_despite_an_allowed_extension`: a BMP disguised as PNG is rejected.
- `test_the_byte_ceiling_is_enforced_before_decoding`: an oversized upload is refused by the byte guard.

All 124 inherited tests remain unchanged. Existing pixel-ceiling, request-size, authentication, token revocation, Axes, ownership, email and error-contract guards remain in the suite. Incremental DRF verification passed the 124-test suite; Pillow verification passed ten image tests, including the four additions. The final suite has 128 tests: default mode passes with the original two Axes skips; Axes-enabled mode passes all 128. Ruff, dependency compatibility, migration drift and both deployment checks pass. The deployment checks still report the original three `drf_spectacular.W001` bearer-format warnings; no additional suppression was added.

The strict dependency audit passed with exit code 0 and `No known vulnerabilities found`, without any vulnerability exclusions. All eight final gate/compatibility commands and both incremental checks passed. [Exact commands, exit codes, environment changes and logs](docs/starter/SECURITY-RESULTS.json).

### Environment and remaining scope

Verification is local on Python 3.14.4 / PostgreSQL 18.6, not an executed GitHub CI run on Python 3.12 / PostgreSQL 16. One Pillow download timed out before installation; a normal resumed-capable retry succeeded. The unused `requests==2.34.0` wheel downloaded during metadata review was not installed; the existing `requests 2.34.2` already satisfies the chain.

The original failed baseline command data, inventory and logs are retained. After the full gate passed, [ADAPTATION-PLAN.md](ADAPTATION-PLAN.md) was prepared for owner review. It proposes changes but does not implement them. Product O-01 through O-05 remain open except for any narrower choice the owner subsequently approves.

## 2026-11-07 — Approved adaptation batch 1: private rental profile

- Authorization: the owner approved ADAPTATION-PLAN.md and recommended A-01 through A-05 with “ممتاز اكمل”.
- Replaced nine inherited social-profile fields with private phone, organization name, language and theme. Public list/lookup routes and their serializer, profile-image defaults and seeding command were removed. User identity, all token guards and profile creation/repair remain.
- Migration 0007 was generated and inspected; its nine removals and four additions match A-01. Before applying it to rentiva_db, a count verified zero profile rows. Historical migrations 0001–0006 are unchanged. No production database was used.
- Eleven removed-feature tests are enumerated in [RETIRED-TESTS.json](docs/starter/RETIRED-TESTS.json). Eleven private-profile tests replace them. Existing body-size, missing-profile, version and ownership tests were retargeted to the remaining contract; image tests now use the retained generic validator and keep their security assertions.
- Initial test failures exposed assumptions about the removed lookup routes and DRF response objects. Version/ownership tests now check the retained private route and absent public lookup. Unmatched API routes receive a flat JSON 404 and API responses are no-store in the existing middleware. The JSON-wire assertion uses response.json(). No security outcome was dropped.
- Actual complete suite: Ran 128 tests, OK (skipped=2). Logs and prior failures are retained in [ADAPTATION-RESULTS.json](docs/starter/ADAPTATION-RESULTS.json).
- Removed the obsolete seed command call from deploy/setup documentation and script; deployment health/rollback behavior is unchanged. This is a feature-reference cleanup required by A-01.
- Upstream suitability: profile/product choices are Rentiva-specific; the generic JSON 404/cache protection may benefit the base after separate review.

## 2026-11-07 — Approved adaptation batches 2–5

| Batch | Change and reason | Files/tests | Security / upstream suitability |
|---|---|---|---|
| A-02 closure and storage | Retain current-password validation, then 409 without deletion/deactivation. Block Admin user deletion/bulk deletion. Validate separate public/private roots, including symlinks and the production code boundary | accounts views/admin, config/storage/settings, examples, CI; eight closure/storage tests | Protect future history; private writer/API remain in 05. Generic storage boundary may benefit the base |
| A-03 browser sessions | Access remains bearer JWT; refresh moves from JSON to host-only HttpOnly SameSite=Lax cookie, Secure outside DEBUG, path /api/v1/auth/. Explicit CSRF for login/Google/refresh/logout, bootstrap and login CSRF rotation; existing ownership, blacklist, active/hash/ban safeguards retained | accounts/sessions/views, URL map/settings, Nginx sensitive-route pattern, transport adaptations in inherited tests; 15 enforced-CSRF/session tests | Approved intentional API transport change. No JSON fallback, extra provider or auth framework. Consider upstream only as a separately reviewed choice |
| A-04 initial authentication | Empty Google client ID retained; verified email/password initially, phone completion is not phone verification | Existing Google tests and settings retained | No provider credentials or SMS integration. First-booking phone/activation guards belong in 05 |
| A-05 email/site | Rentiva brand, Arabic fallback and explicit English/account preference for all five subjects/text/escaped HTML, correct RTL/LTR; keep both email-change destinations and on_commit/ID-only task scheduling | emails/tasks, six templates, Arabic .po/.mo catalog, settings/examples, six language tests; CI and deploy template compile catalogs with GNU gettext | No Python dependency added. Account broker-outage limitation remains documented; durable domain delivery belongs in 05 |
| Readiness | Unversioned ready checks app initialization, PostgreSQL write mode, migration history/tables and table privileges; uses only read probes/transaction-local timeouts. Keep health DB/cache semantics; ready never invokes cache/broker/throttling through Redis | config/readiness/URLs/settings, ten readiness tests including actual PostgreSQL read-only session | Conservative release readiness, not a guarantee of every future write. Nginx/HTTP bounds and real outage deployment rehearsal remain 07 |
| Identity isolation | Staff account API remains scoped to its own identity; explicit 404 JSON for removed routes and no-store API responses | Existing middleware, UserViewSet queryset and one staff-directory regression | Maintenance access remains in Admin until scoped 05 staff APIs exist |

The full suite passed at each completed batch: 136 after closure/storage, 151 after sessions, 167 after locale/readiness. An additional staff-identity test brought it to 168. Final review found that the new unknown-field whitelist needed to defer non-object JSON to DRF's native validation; it was corrected and a new test now proves 400 without profile changes. Earlier failed results remain recorded, rather than replaced by a claim of uninterrupted success.

## 2026-11-07 — Deployment templates, documentation and final audit

- Renamed project paths, service/template names and public domain placeholders to Rentiva/rentiva.example.invalid; preserved service hardening, proxy headers and independent rate zones. Extended the sensitive Nginx pattern to refresh/logout; no private media alias exists. Private-looking paths are excluded from the SPA and explicitly refused by Nginx templates.
- Deployment script differences are naming, compilation of the required message catalog and removal of the deleted seed command. Its inherited health/systemctl/rollback behavior is deliberately unchanged for stage 07. No deployment, Nginx reload, service or provider configuration command was run.
- README describes the actual base and changed API. VARIABLES/DEPLOY/SCALING and inherited guides identify stage responsibilities and placeholders. Added private-media ignore rule; preserved all environment/media exclusions. No Git repository or commit was created.
- Complete file inventory, retired tests, gate results, limitations and open choices are in [the final stage report](docs/starter/FINAL.md). Authoritative commands/logs are [ADAPTATION-RESULTS.json](docs/starter/ADAPTATION-RESULTS.json).

- Final visual review: 20 Chromium layouts (five emails × two languages × two widths) fit without overflow; mobile Arabic and desktop English screenshots were inspected. Fixed an inherited multiline template-comment rendering bug, added assertions against leaked template markers and reran both full suites: 169 tests, OK. No actual email client/provider was used. Only our initial known screenshot artifact was moved from the reference tool-output directory to /tmp; reference documents remain unchanged. Evidence: [EMAIL-VISUAL-RESULTS.json](docs/starter/EMAIL-VISUAL-RESULTS.json).

## 2026-11-07 — Owner review amendment A-01R and account-field recommendations

- Accepted product decision: the owner's request to restore the personal avatar as an option with a fallback supersedes only the avatar-removal part of A-01. It does not restore public profiles, people search, cover/social/identity fields or use a photo as pickup/identity proof.
- Documentation: amended ADAPTATION-PLAN.md; added [ACCOUNT-REVIEW.md](docs/starter/ACCOUNT-REVIEW.md); synchronized README, status/plan and the historical handoff note. This amendment changes no code, dependency, migration or asset. The original 169-test results remain historical evidence for the unchanged runtime.
- Recommended sequencing, pending review: implement the optional Profile file reference through the shared private-file foundation in 05 slice 1; render the fallback/select/replace/remove flow in 06. Use a new migration after 0007, without undoing the original history or restoring public default-image seeding.
- Recommended field scope, pending review: keep existing identity/contact/preferences and optional organization name; select personal/organization per agreement and preserve the reviewed values in its snapshot. Defer customer location/address, organization website and legal/billing additions until a specific approved purpose exists. Do not create organization-wide account access or a shared wallet.
- Security and tests proposed: actual-image validation and EXIF stripping, owned/ready/avatar-purpose linking, private download authorization, safe replacement/removal/fallback and no shared cache. No implementation or renewed product test run is claimed here; runtime/test hashes are compared to the prior final inventory.
- Upstream suitability: the avatar is a Rentiva product choice. DjangoStarter and the approved reference documents are unchanged. Stage 05 has not started.

## 2026-11-07 — Account-review recommendations and sequencing approved

- Approval source: the owner approved the recommendations in ACCOUNT-REVIEW.md, explicitly including the optional avatar in 05 slice 1 using the unified file system, and requested updating this handoff then stopping. The owner will start 05 in a new session. The pending recommendations recorded in the preceding entry are now approved future decisions.
- Accepted scope: optional private avatar/fallback, owned/ready/avatar-purpose linking, preserved image guards and 512 px derivative, private authorized delivery and reference-aware cleanup through the unified file system; fallback/account display belongs to 06. Keep the eight other profile removals and closed public people routes. Keep existing contact/preferences and optional organization name; choose personal/organization per agreement with a reviewed contact/organization snapshot. Defer customer locality/address, organization website and additional legal/billing fields until an approved need exists. No shared organization wallet/access is introduced.
- Updated handoff documents: ACCOUNT-REVIEW.md, ADAPTATION-PLAN.md, README.md, STATUS.md, PLAN.md and FINAL.md. The final inventory records this approval-only revision and verifies unchanged runtime/test files. Existing historical audit/test evidence is preserved.
- Implementation status: no avatar endpoint/field, migration, file writer, asset or stage 05 build plan was implemented. No product test rerun is claimed for a text-only update; the prior 169-test result still describes the unchanged 04 code. DjangoStarter/reference documents and Git/deployment state remain unchanged.
- Current stop: no further work in this session after the documentation/link/inventory checks. The next session follows the original 05 protocol and the accepted review without reopening its settled choices.

## Owner-authorized stage 04 Git/GitHub publication

- Scope: the owner authorized local Git initialization, a private Rentiva repository on their GitHub account, an initial stage 04 commit/push and a versioned repository/branch/commit/work-state handoff. No phase 05 build plan, product code, provider or deployment is included.
- Repository creation/identity: authenticated GitHub account MohammedAMohsen matches the connected account and existing Git identity; repository MohammedAMohsen/Rentiva was created private and verified. Main follows the existing Git init default and CI filter. No global Git identity/account setting changed.
- Packaging: a narrow .gitignore exception includes only the 46 reviewed docs/starter/logs/*.log check outputs, so report evidence links survive the push. Runtime logs, .env, virtual environments, media/private uploads and caches remain ignored. A scoped redacted-pattern scan of the intended source/evidence found no private-key, GitHub-token, AWS-key, literal-JWT or credential-URL matches.
- [REPOSITORY.md](docs/starter/REPOSITORY.md) records actual commit/push state after creation. A follow-up documentation commit records the initial snapshot SHA rather than attempting a self-referential hash. Historical baseline/test snapshots remain unchanged; the current final inventory is refreshed for publication metadata and included evidence.

- Verified initial publication: [c063b8e82a7fb53035c660fd95c1396200d944e9](https://github.com/MohammedAMohsen/Rentiva/commit/c063b8e82a7fb53035c660fd95c1396200d944e9) on `main` in the private [https://github.com/MohammedAMohsen/Rentiva](https://github.com/MohammedAMohsen/Rentiva). GitHub ref and local origin/main matched. Snapshot checkpoint verification: `2026-11-07T16:28:27.626309+00:00`, working tree clean. This following documentation commit records that already-pushed code snapshot; stage 05 remains unstarted.

### Publication-time CI test-fixture correction

The first pushed snapshot's GitHub CI failed in `BrowserSessionTests.test_trusted_development_origin_supports_credentials`: it configured CSRF_TRUSTED_ORIGINS but implicitly used the local .env CORS allowlist. The empty CI allowlist correctly omitted the header. A local blank-allowlist reproduction failed identically.

Added only `CORS_ALLOWED_ORIGINS=["http://localhost:5173"]` to that test's override. AST comparison confirmed every test body/assertion is unchanged; application settings and security policy are untouched. The targeted test and both full 169-test modes passed with the global allowlist empty, and Ruff passed. No dependency or business/API change was required. Evidence is in docs/starter/CI-PUBLICATION-RESULTS.json; a corrective commit preserves the original history and is revalidated on GitHub before final handoff.

- Corrective checkpoint [`08752c0841250f8bf03efd799d58608c354e288f`](https://github.com/MohammedAMohsen/Rentiva/commit/08752c0841250f8bf03efd799d58608c354e288f) is pushed and passed [the complete GitHub workflow](https://github.com/MohammedAMohsen/Rentiva/actions/runs/42392155865) on Python 3.12/PostgreSQL 16. Both 169-test modes and all configured checks passed. The final publication-record commit preserves this success/evidence and the first failed run, without further code changes or any stage 05 work.

## 2026-11-08 — Stage 05 slice 01: private files, avatar and staff foundation

- Authorization: the owner approved CODE-STYLE, BUILD-PLAN, all 14 slices, earlier topup event persistence and initial file/invitation/upload settings, then explicitly requested slice 01 including A-01R. Independent-review subagents are authorized throughout 05 across new sessions/agents; BUILD-PLAN/PROGRESS preserve this instruction and full-system review checkpoints. Git publication/deployment/providers remain separate.
- Accounts: added explicit per-account staff grants and audited initial-manager command, email-bound/single-use invitations with current inviter/recipient checks, self-grant/self-accept refusal and safe uncertain-mail handling. Sensitive actions lock current identity/grants; maintenance flags grant no domain access. Added versioned default-closed operating configuration and public flags; no commercial opening is implemented/authorized.
- Files/avatar: one private FileObject pipeline, server-generated keys, bounded quarantine saved after commit, ID-only worker, actual-image decoding with existing byte/pixel/EXIF guards and 512px WebP output, purpose/owner/readiness linking, private reference header download, checksum/current-link checks and reference-aware grace cleanup. Profile uses nullable avatar_file; Admin cannot set/transfer it. No public image seeding, identity proof, cover/social fields or separate avatar uploader. Only avatar purpose is enabled; evidence policies remain later work.
- API/security: added scopes/routes under api_patterns and reserved file/status roots, independent Nginx upload/invitation limits, allowed X-File-Reference on existing allowed CORS origins, and excluded sensitive API data from Silk storage. DEBUG/test connections close per request after a real development-server connection exhaustion; production retains60s. OpenAPI explicitly describes JWT/Bearer alternatives, without changing authentication; strict schema now has no warnings. Added schema/compatibility and disposable real-worker/proxy functional checks to CI. No dependency changed or provider enabled.
- Migrations: new accounts0008/0009 and files0001/0002 only; existing0001–0007 untouched. Backfill creates empty grants and closed state. Applied only to rentiva_db locally and disposable test/lab databases. No real manager email or customer data was seeded into the development DB.
- Tests: preserved169 inherited methods; only PrivateRentalProfileTests.test_private_representation_is_explicit and test_contact_and_preferences_can_be_saved extend expected output with the approved avatar/null field. No test retired or security assertion removed. New tests cover grants/invitations/languages/operating guards, decoder/size/EXIF/ownership/download/cache/admin/cleanup, real PostgreSQL revocation/configuration/link-cleanup races, schema and optional monitoring redaction. Four independent reproducing tests remain across files/tests_review.py and accounts/tests_review.py. Current total219; both modes pass (default with original2 skips).
- Review repairs: eliminated rollback-orphan bytes and preserved transient storage-read retries; corrected the ContentFile name regression, moved post-commit storage failure to a real autocommit test, made HTTP revoke proof exercise an actually granted permission, corrected Postman refusal examples, and preserved case-insensitive invitation email matching/language lookup. Disabled request-body/local-variable capture and scrubbed private references when optional monitoring is enabled; retryable storage errors omit private keys. Initial failures/review rounds are preserved. No financial/commercial/retention rule changed to pass tests.
- Evidence and limitations: docs/backend/reports/slice-01.md, its ten-command final gate, independent reviews, runtime/benchmark lab and four safe email previews. Real Redis/worker/Nginx/Celery were exercised with isolated fake mail; no live mail, native email-client test, frontend/PWA, booking/topup journey, remote CI or deployment is claimed. A15 full actions/A16/A17 remain with their owning future slices/stage.
- Upstream candidates for separate authorization: explicit JWT/Bearer schema, private-reference header/cache handling and DEBUG connection policy. Product grants/avatar/operating models remain Rentiva-specific. DjangoStarter/reference projects are unchanged.

## 2026-11-08 — Continuing stage 05 publication authorization

The owner explicitly instructed publishing slice 01 now and repeating commit/push automatically after each successful stage 05 slice. BUILD-PLAN.md and PROGRESS.md preserve this authorization across sessions/agents, superseding the earlier local-only restriction. Publication requires the full gate, independent pass and any due comprehensive review, followed by remote/CI verification; it does not start the next slice automatically. Material architecture proposals still require the owner's approval and scheduling before implementation. Actual publication evidence is in docs/backend/PUBLICATION.md; deployment and live providers remain separate.

Published code checkpoint `2b9dc6ddcb19df47df5ac3a0f684e51afce34c94` to private `origin/main`; the live remote matched it. [GitHub CI](https://github.com/MohammedAMohsen/Rentiva/actions/runs/42508931227) passed on Python3.12/PostgreSQL16, including both test modes and real worker/proxy functional verification. This supersedes only the initial slice report's pre-publication remote-CI limitation. Following documentation records immutable publication evidence without changing the validated product source. Slice02 remains unstarted for the owner's new session.

## 2026-11-09 — Stage 05 slice 02: published catalog and staff inventory

- Added `catalog` for sector/category trees, brand/tag/specification data, equipment, price versions, accessories, image links and package revisions. Anonymous reads scope publication before search, pagination and comparison. Search normalizes bilingual text and uses indexed identity and alias keys.
- Added `rentals` for unit records and bounded half-open maintenance/unavailability ranges. Operations owns unit writes. Inventory writers lock the equipment model before the unit and retain retired units and cancelled blocks.
- Added public pickup information and versioned bilingual terms to the operating settings flow. Closed commercial flags stay enforced. Catalog image uploads use the existing worker and validation limits with separate storage keys and a publication-checked API route.
- Added Django/DRF isolation, validation, version history, query count and PostgreSQL race coverage. Updated OpenAPI, the [Postman guide](docs/backend/SLICE-02-LOCAL.md) and CI with the real slice 02 HTTP/worker exercise. The [slice report](docs/backend/reports/slice-02.md) records completed checks and review.

## Stage 05 slice 03

Rentiva adds revisioned guest/account carts, atomic registration and login linking, conflict review, HQ calendar rules and private quote snapshots. Catalog availability and quote checks batch overlapping demands and verify whole-interval assignments. PostgreSQL protects active unit allocations with a partial GiST exclusion constraint. The migration retains the shared `btree_gist` extension on rollback. The existing Beat entries remain and an expiry job removes unlinked guest carts. See the [slice report](docs/backend/reports/slice-03.md) and [local guide](docs/backend/SLICE-03-LOCAL.md).

## Stage 05 slice 04

Rentiva adds a source-backed wallet, private proof-linked manual top-ups, immutable ledger movements, hold and release primitives, and durable notification intent for finance outcomes. PostgreSQL enforces the verified transfer identity across customer accounts. Decisions and corrections enter the wallet services and preserve source allocations and the history of matching. The private file worker applies the approved isolated proof size, decoder, normalization and retention policy. New requests require the locked commercial gate and the isolated configuration. See the [local guide](docs/backend/SLICE-04-LOCAL.md) and [slice report](docs/backend/reports/slice-04.md).

## Stage 05 slice 05

- Rentiva adds private booking confirmation for reviewed cart and phone quotes, plus owner booking, operation result and inbox reads. Existing authentication and Nginx controls apply. The dedicated confirmation scope is `10/min` per account.
- Confirmation reuses PostgreSQL operating, authorization and inventory locks. The saved agreement, capacity, source-backed rent and deposit effects, and durable notice share one transaction. The new migrations link capacity rows to bookings and link money allocations to the priced slot segment. Earlier migrations stay intact.
- [OpenAPI](docs/backend/openapi.yaml), [Postman instructions](docs/backend/SLICE-05-LOCAL.md) and [CI](.github/workflows/ci.yml) cover the new contract. CI runs the isolated booking flow with a real worker and a Redis outage.

## 2026-11-10 — Stage 05 slice 06: reviewed booking changes and cancellation

- Rentals now records reviewed changes against a base revision and saves retained price segments with their original references. Confirmation checks the reviewed difference under the booking, inventory and wallet locks before saving the next revision.
- Wallet returns are linked to the original allocation. A late cancellation or no-show keeps the first cancelled saved day for each affected slot, capped by the rent paid for that slot's cancelled days. Reductions and company inability still settle while the commercial gate is closed.
- A no-show worker acts on a booking ID and current revision after the saved pickup-day closing time. Financial effects refer to the same recorded event. Result recovery stays scoped to the customer or the currently authorized Operations actor who submitted the action.

## 2026-11-10 — Stage 05 slice 07: physical operations

- Rentals adds checked assignment, prepared condition acknowledgment, single-use pickup codes, per-unit return and inspection, and operations day/calendar views. Handover and pre-handover refunds share the booking and wallet locks.
- Inspection photos reuse the private file pipeline, with the approved isolated retention and resource-specific access rules. Return holds use the original funding allocations. Potential late or condition claims remain linked to physical records for slice 08.
- An extension reuses booking preview/commit and saves current-rate segments for outstanding units only. Emergency closures suspend affected no-show decisions and preserve the intervals needed for settlement review.

## Stage 05 slice 08 — versioned settlements

Add immutable published claim revisions, per-line disputes, explicit human
financial decisions and linked source movements. Each returned allocation has
its own claim case. Publication and dispute release only the remaining original
deposit allocations; a higher revised assessment creates an independent
remainder without recapturing released money. Corrected decisions refund their
original settlement allocations. Account notices and pending delivery records
commit with each result. Private photo cleanup preserves open claims and
independent amounts. The deadline worker only flags human review. Owner/finance
history and replay APIs, Postman and an isolated worker/proxy exercise accompany
the change. No provider or commercial configuration was activated.


## Slice 09 — external refunds and protected closure

Added verified original-payee/destination versions, customer previews/consent,
source-bound refund parts/holds, attempt-first manual outcome matching and scoped
finance reports/export. A worker only flags abandoned attempts for matching.
Added explicit closed account state and isolated password-protected minimization,
reusing the existing token revocation and avatar lifecycle. Sensitive owner/staff
writes share the customer identity lock; closure holds it exclusively. Protected
agreements/ledger references remain. Closed accounts cannot be reopened by stale
identity writes or Google/activation flows. Existing file clocks now include
open refunds and their latest completion. Original funding proofs also follow
linked rentals, settlements, disputes and independent claims, then the latest
closure/review under Booking → Wallet → File locks. No new dependency/provider.

## Stage 05 slice 10

Add assigned support, separate internal notes, opaque message cursors, actual-display
receipts, private support images and retention/minimization. Reply/site notice/email
intent commit together. Notification reads remain separate. Shared identity locking
permits explicitly read-only access to preserved closed account history; new content
continues to reject closed customers. Active support assignments prevent staff closure
until reassigned/unassigned. No new dependency or delivery dispatcher.

## Stage 05 slice 11

Complete the existing event/inbox/delivery foundation with numbered attempts,
fenced queue/send leases, PostgreSQL retry clocks, independent scanner recovery
and same-attempt reconciliation. Add owner unread/preferences and a separate
metadata-only review grant/audit. Group due support replies with current display
and preference checks; schedule useful saved-revision pickup/return/objection
reminders and one immediate notice per new late-unit issue. Security mail persists
with its account mutation, retains stable token timestamps and is checked before
dispatch; closure minimizes its protected address snapshot. Text/HTML use ar/en
and the unchanged bundled approved logo. Local provider evidence survives worker
exit independently of the app result. No new package or live provider; systemd
examples stay uninstalled and commercial gates remain closed by default.


## Stage 05 slice 12 — local read-only assistant

Added a provider-neutral local simulator boundary, bounded published-catalog read
tools, server validation, isolated task identities and PostgreSQL usage/budget
reservations. Suggestions do not write carts, quotes, bookings or money. Direct
catalog search additionally recognizes joined model/alias names with existing
PostgreSQL string expressions, preserving exact-match ranking. Login/logout and
closure clear assistant context, and monitoring excludes task bodies. A scheduled
and independent command purge expired local context and redacted telemetry.
No dependency or external provider was added. Actual activation/evaluation remains
after stage 06 and before stage 07 final documentation/readiness approval.

## Stage05 slice13 — portals, public content and language contract

Added owner dashboard/current staff capabilities, aggregate reports/audited finance
CSV, published public pages in existing operating versions, HQ/guide reads and an
explicit price-free public catalog snapshot. Existing JWT validation now selects
account language before DRF field validation; scoped middleware translates static
errors and restores request language. Money/private resources retain no-store;
only the explicit anonymous snapshot joins published images in the public cache
allowlist. No dependency, migration, provider, frontend or deployment was added.

## Stage05 slice14-A — connected booking verification checkpoint

Added a43-request connected Postman journey and disposable HTTP/worker verifier
from guest choices through registration, explicit merge, synthetic source-backed
funding and avatar-free organization booking. The shared curl helper accepts an
optional cookie jar; existing callers keep their prior behavior. Added the
functional checkpoint to CI configuration. No production domain behavior,
dependency or migration changed. Remaining lifecycle, final full-system review
and Backend handoff are pending; no stage06 work or successful-slice publication
has occurred for this partial checkpoint.

## Stage05 slice14-B — connected lifecycle and recovery verification

Extended the same14-A customer/booking/source through failed/successful changes,
handover, partial return/extension, inspection, revised disputes/human settlement,
unknown/matched refund and linked support/reconnect. The local script stops Redis
during that original topup approval/booking confirmation and independently
recovers the two durable notices. Existing policies/services remain unchanged;
pickup/deadline fixture retiming is confined to a guarded throwaway database.
CI is configured for the112-request functional journey. Final measurements,
whole-system gates/review, handoff and publication remain pending14-C/D.

## Stage05 slice14-C1 — reproducible local verification

Added a guarded Python wrapper for the existing ten-command gate and functional
01–14/oracle/local evaluation, with fresh output directories, a unique disposable
TEST database, source hashes and redacted command outputs. It does not replace
independent review or measured performance acceptance. The accepted local run
passed633 tests per mode and1436 runtime assertions without domain/dependency/
migration/security changes. Final reference/handoff/performance/review and
publication remain pending14-C2/C3/C4/D.

## Stage05 slice14-C2 — reference, contracts and manual handoff

Audited the whole idea/architecture/ADRs/Backend protocol, accepted decisions and
slice01–14 reports. Added a current feature/rule/A1–A17 traceability index and draft
app/API/configuration handoff with explicit06,07 and after06 real-assistant gates.
The consolidated Postman guide now has a guarded interactive disposable fixture
using the existing stack; credentials/images remain private and temporary. It
passed112 saved requests/367 implementer checks, including actual broker recovery
and cleanup. Fixed a stale README security-delivery description to match11.
No API/domain/dependency/migration/security-policy change; full measured and
independent acceptance/publication remain14-C3/C4/D, before06.


## Stage05 slice14-C3a — partial performance evidence

Added guarded orchestration for existing measured01–13 runs and focused query
checks, plus a prepared (not yet runtime-validated) avatar-write/settlement
supplement.14 query tests/mode and36 targets01–06 passed.07 staff-today C5 still
misses400ms in two preserved attempts; a planner-statistics probe led only to
ANALYZE of that verifier's fresh bulk fixture. Product queries/security/targets
are unchanged. C3 is incomplete; safe diagnostic stop before a third repeat.
342 source hashes and clean disposable teardown are saved. Independent review,
publication and Backend acceptance remain pending;06 is unstarted.


## Stage05 slice14-C3/C4 — verified corrections and final independent audit

Completed99 measured targets and full isolated journey evidence. Operations risk
uses a same-statement guard for empty closure tables, retaining new closure
visibility. Catalog public/staff money outputs now follow the existing string
contract, preserving old numeric staff input/model bounds; schema/Postman/tests
follow. Handoff carries05-ux-ui/approved-release prerequisites and06/07 duties.
The fresh independent full-system review PASS closes the error/quality findings:
635 tests per mode,1436 journey assertions,99 targets, manual112/374/runserver
112/433 and strict audit on342 stable sources. Temporary DNS caching only
stabilized audit transport; TLS/pins/check scope remain unchanged and prior
failures are retained. D publication/final reports/CI and later stages remain
unstarted under the owner's explicit stop.


## 2026-11-26 — Stage05 final delivery and authorized publication

The owner subsequently authorized14-D, superseding the historical stop beforeD.
Final reports/handoff and code publication are complete. Code0373c17 preserves
all342 accepted source hashes; CI45878651697 passed635 tests per Axes mode,
1436 journey assertions, oracle10/local evaluation and strict audit/schema.
See [FINAL](docs/backend/reports/FINAL.md). Closing metadata changes documentation/evidence only and is
verified against live main/CI at delivery. No new architecture, dependency,
migration or operating policy is introduced. Stop before05-ux-ui/06; deployment,
real-provider/spend and commercial activation remain outside this delivery.


## 2026-11-27 — approved NEED-001 catalog card image follow-up

Catalog list/detail/comparison add a nullable read-only card_image projection
using the existing public-image serializer, normalized derivative and publication
checks. The first READY catalog-purpose linked image is selected in the parent's
SQL snapshot with no per-card query. OpenAPI/Postman/manual/UX contracts follow.
The new actual-URL check exposed a pre-existing test-proxy Host port loss; the
local verifier now preserves authority and downloads the returned WebP URL.
No production proxy, migration, dependency, campaign, product variant or design
was introduced. [Current report](docs/backend/reports/need-001.md) records actual
verification/review/CI; earlier slice14 source proofs stay historical.
