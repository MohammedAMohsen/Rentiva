# Backend handoff — Stage05 complete

> **2026-12-29:** historical record. Current work follows [docs/plans](../plans/01-backend.md), which replaces the stage 06/07 workflow described here. Evidence logs and reviews named below were removed from the tree and remain in git at commit `e1a7c74`.

Updated2026-11-27. Backend01–14 passed independent whole-system acceptance and
D publication. FINAL records the delivered scope and
PUBLICATION links successful code CI and source proofs.
This handoff supplies contracts and later-stage obligations. It authorizes no
next-stage start, production deployment or real-provider activation.

## NEED-001 UX/UI handoff —2026-11-27

Owner approved the additive catalog-list card image. The current
[card contract](FRONTEND-CONTRACT.md#catalog-card-image--need-001), strict OpenAPI
and executable Postman30a/30b/33a are the data source for home/search/category
cards. Code0930b0a and [CI46049275855](https://github.com/MohammedAMohsen/Rentiva/actions/runs/46049275855)
passed after independent acceptance; the follow-up report owns actual evidence.
`card_image` is nullable and reuses published detail image metadata;
plan null/image-load-error fallback and plain bilingual labels without per-card
detail requests. Current verification/publication status is in
the follow-up report and [PROGRESS](PROGRESS.md), not the
historical342-source C4 checkpoint. NEED-002/003 remain undecided. No design or
frontend section is started or approved by this Backend change.

## Design and implementation order

**Owner supersession — 2026-12-07:** the separate design stage and its release
contract were retired. Stage06 now owns visual research, UX/UI, implementation,
integration and testing as one workflow. See the reference
[workflow decision](/home/mohammed/MyFiles/Rentiva/06-frontend/WORKFLOW-DECISION.md)
and [Frontend prompt](/home/mohammed/MyFiles/Rentiva/06-frontend/FRONTEND-PROMPT.md).

The implementer builds a real prototype inside the product frontend for explicit
owner approval. Once approved, it completes all planned slices autonomously,
with independent reviews, tests, progress records and successful commit/push/CI;
there is no routine owner approval after each slice. Only material decisions and
the final website/production gate require owner involvement. The previous color,
font, layout, component and section-release decisions are not binding. Preserve
03A logo geometry; coordinated palette changes across all assets are delegated.

Backend domain/API/security decisions remain binding. Technical follow-up notes
are in the reference `06-frontend/BACKEND-NOTES.md`; verify each against current
code and OpenAPI. The implementer may make compatible technical additions under
the Frontend prompt; business/security/privacy changes need a material decision.
Real-assistant activation remains after06 and before07 final documentation and
readiness, with separate provider/cost approval. No deployment/live services are
authorized by the workflow change. Historical slice evidence below keeps its
original date and scope and must not reinstate the retired process.

## Start here

1. [PROGRESS](PROGRESS.md): current checkpoint, pending work, bounded resume.
2. [TRACEABILITY](TRACEABILITY.md): every idea feature, eight governing rules,
   A1–A17 and approved amendments mapped to current code/tests/evidence.
3. [FRONTEND-CONTRACT](FRONTEND-CONTRACT.md): locale, amount/date meanings,
   permissions/actions, public projection and mandatory private-cache exclusions.
4. [OpenAPI](openapi.yaml) and [Postman collection](../../postman/Rentiva.postman_collection.json)
   with [empty environment](../../postman/Rentiva-local.postman_environment.json).
   The current independent strict generated schema matches:165 paths/204 operations.
   C3/C4 corrected catalog money output types to the approved string contract;
   C1/C2 schema evidence is historical. Public architecture examples are not routes.
5. [SLICE-14-LOCAL](SLICE-14-LOCAL.md): automatic connected112-request journey and
   exact interactive Postman setup, captures, fixture controls and cleanup.
6. [VERIFICATION](VERIFICATION.md): reproduce the full local gate/journeys;
   [VARIABLES](../../VARIABLES.md), [README](../../README.md) and existing per-slice
   guides cover setup/configuration. Synthetic credentials stay outside Git.
7. [ASSISTANT-ACTIVATION](ASSISTANT-ACTIVATION.md): mandatory later provider gate.

The read-only architecture contract is
[13-frontend-contract.md](/home/mohammed/MyFiles/Rentiva/03-architecture/output/13-frontend-contract.md).
Use it alongside the implemented contract and dated approved amendments.

## Application and API map

Routes below are families under `/api/v1/`; exact IDs, serializers, status/error
codes and pagination are defined by OpenAPI. Pages initially contain ten items.

| Owner under `backend/apps/` | Responsibility | Main API families |
|---|---|---|
|`accounts`|Identity, cookie/CSRF sessions, private profile/avatar link, grants/invitations, operating versions, closure, dashboard and aggregate reports|`auth/`, `profile/me/`, `staff/me/`, `staff/team/`, `staff/settings/`, `operating-status/`, `dashboard/`, `staff/reports/`|
|`catalog`|Published bilingual models/specs/packages/search/comparison, images, HQ/content/guides and offline projection|`catalog/`, `catalog/packages/`, `headquarters/`, `content/`, `guides/`, `policies/current/`, `staff/catalog/`|
|`rentals`|Guest/account cart, calendar/availability/quotes, atomic booking/revisions, units/preparation/pickup/return/inspection|`cart/`, `quotes/`, `bookings/`, `operations/`, `staff/quotes/`, `staff/bookings/`, `staff/units/`, `staff/today/`, `staff/calendar/`|
|`wallet`|Source ledger/topups, settlements/disputes/independent balances, refund consent/attempt/matching|`wallet/`, `topups/`, `settlements/`, `refunds/`, corresponding `staff/` families|
|`files`|Purpose-scoped quarantine/processing/private authorized download and retention|`files/`; contextual file references in owned resources|
|`support`|Owned/assigned conversations, messages, internal notes, cursors/explicit receipts/retention|`conversations/`, `staff/conversations/`|
|`notifications`|Inbox/preferences, durable delivery attempts/reminders/review; PG recovery scanner|`notifications/`, `notifications/preferences/`, `staff/deliveries/`|
|`assistant`|Replaceable local fake, bounded read-only tools, validation, quotas/retention|`assistant/suggestions/`, `assistant/sessions/end/`|

`assistant_evaluation` supplies the independent synthetic oracle/fixture/runner,
not customer data or a second public application. `config` owns readiness,
private headers, logging redaction, locale and route/settings integration.

## Setup, tools and verification boundaries

The adapted starter stack remains pinned in `backend/requirements.txt`;05 added
**no Python dependency**. The approved PostgreSQL `btree_gist` extension/exclusion
constraint is the one adopted database addition: needed to reject overlapping
active unit allocations. Its card, PG16/18 privilege/version, migration/rollback
and isolated dump/restore evidence are in slice02/03 reports. Keep the extension
when reversing an app migration;07 validates target extension/migration rights.

Private files reuse Pillow/Django/Celery; durable delivery uses PG plus existing
Celery/Redis and an independent Django scanner; search uses PG normalization and
aliases; the assistant uses a standard-library adapter/fake. No pg_trgm/vector
store, SDK, live AI client, Push or new hosted service was adopted. Python scripts
for verification/manual fixtures are local tools, not new runtime dependencies.
No provider activates merely because an environment key exists.

C1 implementer gate:633 tests/mode (default two inherited Axes skips, enabled zero),
1436 functional assertions across01–14, oracle10 and7/7 local evaluation acceptance
checks. Local evaluation108/120 overall,76/80 held out and32/40 development does
not establish real-model quality. Keep raw failures/diagnostics and source hashes.
C2 changes documentation/manual tooling only; no domain migration or API change.
Current C3/C4 execution: independent gate10/10/635 tests per mode,1436 journeys,
oracle10/local evaluation,99 measured targets, manual112/374 and runserver112/433
on342 stable source hashes. Catalogue money outputs now match decimal strings;
legacy numeric staff input/model bounds remain. Operations risk skips empty-table
closure subplans within the same SQL snapshot; tests preserve new closure visibility.
The implementer's audit attempts failed external resolver/DNS transport and stay
failed; the independent strict audit passed with a documented command-local
positive DNS cache, preserving TLS verification, pins and full check scope.
Review records the independent final PASS;
[verification](VERIFICATION.md) distinguishes current from historical evidence.
A17 and production backup/restore are not proved by disposable test cleanup.

## Stage06 frontend obligations

- Implement complete customer/staff flows and their loading/empty/error/permission
  states from the API, including quote review, idempotent recovery, failed-change
  preservation, per-unit return, versioned disputes/refunds and support reconnect.
  Re-fetch current operating/booking state before live actions; saved replay output
  is historical. Never treat an action button, cart, quote or AI result as capacity
  or financial authority.
- Use current cookie/CSRF refresh/logout, in-memory access and owner-scoped state.
  Test shared-device account switching, revoked grants, stale cursors, expired
  sessions and deep-link authorization in the actual browser.
- Render ar/en with RTL/LTR, bidi isolation, local dates/IANA instants and currency/
  exponent minor-unit strings. Escape published/assistant/user text. Test small
  screens, keyboard/accessibility, file upload/poll/error states and messages.
- Supply neutral bundled avatar fallback; authenticated bytes become temporary
  blob URLs. Test select/preview/replace/remove, failed replacement, logout and
  identity switching; revoke object URLs and exclude private blobs from caching.
- Implement PWA/install/offline only with a positive allowlist: bundled assets,
  published catalog images and explicit public snapshot. Show age/offline state.
  Keep every other API/schema/auth/private/staff/live price/availability route out
  of SW caches, including errors. Clear old private state and obsolete caches at
  logout/session change/SW upgrade. Revalidate online before any quote/booking.
- Build assistant normal/clarification/no-fit/quota/fallback/apply-to-cart UI with
  the local fake. A real key is not required to complete06; carry the next gate
  into its handoff. Any discovered Backend contract gap needs its owning change,
  documentation/tests and review; consequential policy decisions remain owner-led.

## Real assistant checkpoint after06

**After06 completion and before07 final documentation/readiness approval**, choose
provider/model/settings and evaluate current terms, retention, account access,
exact dependencies and prices. Obtain owner approval for access/cost at that time;
neither USD2/day nor the rejected USD10 trial is an allowance.

Implement the approved real connection, test protocol/tools/usage/unknown cost,
quota/errors/fallback/privacy/latency, repeat held-out ar/en multi-sector evaluation
and blind owner/domain-human review, then test through the actual website. Obtain
the owner's website review, close findings and update final documents before07
readiness approval/publication. Keep real results separate from local fake results.
See [activation requirements](ASSISTANT-ACTIVATION.md). This gate is **unexecuted**.

## Stage07 launch obligations

- Resolve live HQ/currency/calendar, institutions/reference scope/destinations,
  jurisdiction/retention/evidence/backups, storage/mail/provider and commercial
  policy choices under their approval boundary. Test with authorized isolated
  staging data before any operational use. Website publication and opening new
  money/rental obligations are separate decisions; defaults stay closed.
- Review/change inherited `deploy/deploy.sh` and service configuration under A17.
  Separate web/readiness from Redis/channel/dependency health. Redis failure alone
  must not roll back code or report complete deployment success. Failed ready or
  an unexplained worker failure blocks completion. Probe bounded HTTP200 with
  validated body, correct Host/forwarded HTTPS and no redirect-based false success.
- Verify release/schema/migration compatibility, compatible rollback vs restore,
  backups/restoration with current closure/minimization/expiry before access,
  private roots/permissions/download headers, target PostgreSQL extension rights,
  and currency/source-ledger reconciliation after restore. Preserve audit/unknown
  transfer/delivery evidence; do not resend unknown attempts blindly.
- Install/monitor actual worker/Beat and independent PG recovery timer only under
  launch authorization. Exercise broker loss, recovery and queued work without
  duplicate money; prove web/ready/worker observations separately. Validate real
  mail/domain/TLS/asset hosting, production secret/host/proxy settings and monitoring.
- Complete the real-assistant gate above, staging A17 rehearsal, independent launch
  review and owner readiness approval before deployment/publication. No such
  deployment, service installation, real transfer or commercial opening occurred05.

## Backend acceptance and delivery boundary

14-C3 and independent14-C4 passed within the approved isolated Backend scope;
both findings are closed. The owner subsequently authorized14-D: final reports,
scoped code publication and code CI are complete. The documentation-only closing
commit records that success; its own CI/live main/clean worktree are checked at
delivery. Stage05 Backend is complete; the explicit later-stage obligations above
remain open. Use the current integrated stage06 prototype/approval gate for subsequent work.

## Local brand follow-up — 2026-12-05

The owner authorized local UX-BRAND-003 logo recoloring after Backend closure.
See the follow-up report before interpreting the
bundled PNG or source hashes. The brand asset, its regression tests and notes are
authorized for commit/push by the owner after local verification on 2026-12-05.
API/settings behavior and Backend slice closure are unchanged. Live mail and
deployment remain outside this authorization.
