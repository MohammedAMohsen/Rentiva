# Stage 05 build plan

Approved by the owner on 2026-11-08, together with [CODE-STYLE.md](CODE-STYLE.md), the 14-slice division and the earlier topup event foundation. Slice 01 is complete and published with independent/local/CI passes. The owner accepted slice 02 and authorized slice 03 on 2026-11-09. There are no time estimates.

## Owner approval and persistent review authorization

Source: the owner's 2026-11-08 message beginning “أعتمد CODE-STYLE.md وBUILD-PLAN.md والتقسيم المقترح إلى 14 شريحة”. Both first-slice tool cards and initial file/invitation/upload values are approved. They remain reviewable initial settings; O-01–O-05 are not closed wholesale.

**Restart instruction:** the owner explicitly authorizes independent-review subagents for all stage 05 slices, continuing across new sessions and replacement agents. Retain this authorization without requesting it again. Choose reviewer numbers and responsibilities for the slice, with at least one independent complete-protocol review. Verify that their actual session has the required source-reading, command/testing and report-writing tools; tools are available generally for this work, but a sandbox/network failure is not a review pass. Record each agent's identity, scope, checks/findings and result in the slice report. Reviewers do not edit production code; reproducing review tests may remain. If independent review cannot run, notify the owner and arrange a separate review session; do not close the slice. Keep the full-system review checkpoints below. Git publication follows the continuing authorization below; deployment and live providers remain separate.

## Continuing Git publication and architecture decisions — restart instructions

On 2026-11-08, after slice 01 passed, the owner explicitly instructed “ارفع وجعل الأمر مكرر لاي شريحة قادمة”. This supersedes the earlier local-only stage 05 Git restriction and persists across sessions and replacement agents.

- After each stage 05 slice passes the complete local gate, independent review and any due full-system review, commit its scoped code/tests/docs/evidence and push directly to `main` in the existing private `MohammedAMohsen/Rentiva` repository. Do not ask for the same commit/push authorization again. Preserve the existing Git identity and unrelated work; use ordinary pushes, never force/rewrite shared history.
- Verify the remote ref and follow GitHub Actions to completion. Diagnose and fix failures within the authorized slice, rerun the appropriate gate/review for code changes, and publish corrective commits. Report the actual code checkpoint, CI result and worktree state; a pushed commit alone is not a CI pass.
- Deliver the slice report, then stop for the owner's review before starting the next slice. Publication authorization does not authorize automatically starting it. The owner authorized 02 in the following session.
- Raise material architecture concerns/proposals with a recommendation before dependent implementation. Record pending proposals and the responsible slice in this plan; after owner approval, record the decision in ARCHITECTURE-CHANGES.md and schedule it in its owning slice. No pending architecture proposal emerged from slice 01's completed review.

Publication state and immutable checkpoints are recorded in [PUBLICATION.md](PUBLICATION.md). This authorizes repository publication, not deployment, live providers, commercial opening or unapproved tools/architecture changes.

On 2026-11-11 the owner explicitly reconfirmed commit/push of slice 07 and publication of its CI evidence in the current session after automatic approval review required a current-session statement. This reconfirmation covers the reviewed slice and its publication records.

## Entry checkpoint

| Item | Verified state |
|---|---|
| Project | `/home/mohammed/MyFiles/Projects/Django/Rentiva` |
| Architecture | Approved on 2026-11-07 in the reference [index](/home/mohammed/MyFiles/Rentiva/03-architecture/output/README.md) |
| Stage 04 | Completed; read [STATUS](../starter/STATUS.md), [FINAL](../starter/FINAL.md), [ACCOUNT-REVIEW](../starter/ACCOUNT-REVIEW.md), [REPOSITORY](../starter/REPOSITORY.md), root adaptation plan and change record |
| Entry Git | Clean `main`, `HEAD = origin/main = 66aca8d0332da2dd6417b6407fce5e7f58373350`; ahead/behind `0/0` |
| Live remote | `git ls-remote origin refs/heads/main` returned the same SHA; GitHub connector could not access this private repository, so verification used the existing Git remote |
| Tested code | HEAD differs from validated `08752c0` only in stage 04 documentation/evidence |
| New baseline | Full gate rerun locally: 169 tests, default OK with two original Axes skips; Axes mode all 169 OK; all nine commands exit 0 |
| Environment | Python 3.14.4 / PostgreSQL 18.6; isolated `test_rentiva_db`. This preparation did not run remote CI |
| Evidence | [BASELINE](BASELINE.md), [commands/results](BASELINE-RESULTS.json), raw text outputs in `baseline/` |
| Current authorization | Slice 01 implementation/checks and publication; continuing independent subagent review and automatic successful-slice commit/push throughout 05. Deployment, providers and commercial opening remain separate. |

Sources remain read-only under `/home/mohammed/MyFiles/Rentiva`. Priority: idea and accepted owner decisions, approved architecture, adapted base, then the [Backend protocol](/home/mohammed/MyFiles/Rentiva/05-backend/BACKEND-PROMPT.md). A-01R and the accepted account review supersede only the documented parts of the earlier account decision. A design conflict is raised before dependent implementation.

## Slice boundaries and dependencies

The nine architecture groups remain the scope reference. Groups 5–8 are divided into smaller review units so a handoff has one main outcome. Slice numbers below are execution numbers, not edits to the reference architecture.

| Architecture group | Execution slices | Outcome |
|---|---|---|
| 1. Account, access, files | 01 | Private account, grants, avatar and closed commercial configuration |
| 2. Catalog, units, search | 02 | Published multi-sector catalog and staff inventory |
| 3. Cart, calendar, feasibility | 03 | Guest/account cart, quotes and tested capacity constraint |
| 4. Ledger, topups | 04 | Source-backed wallet and reviewed manual topups |
| 5. Confirmation, changes | 05–06 | Atomic confirmation, then revisions/cancellation |
| 6. Handover, return, settlement, refund | 07–09 | Physical operations, disputed settlement, external refund |
| 7. Support, operating notifications | 10–11 | Support, then channel/scheduler recovery |
| 8. Assistant, languages, PWA contract | 12–13 | Validated suggestions, then remaining portal/language/cache contracts |
| 9. Journey and contract handoff | 14 | Full Backend acceptance and frontend handoff |

One scheduling detail was approved on 2026-11-08: create the small `Event`/`Notification`/`Delivery` persistence foundation in **04**, because a topup decision must record its result and pending notice atomically. The architecture's group 5 then reuses it for booking; full channel recovery remains in 11. This advances a prerequisite, without changing the event/delivery contract or deferring topup correctness.

Core apps remain `accounts`, `catalog`, `rentals`, `wallet`, `files`, `support`, `notifications`; operating/team configuration stays with the account foundation and the assistant stays an API adapter. No new service, framework, Docker setup, tenant model or permanent personal/company account type is introduced. Units and physical operations belong to `rentals`; published model/specification/package data belong to `catalog`.

### Common completion requirements

Every slice must satisfy all of these in addition to its own tests:

1. Start with anonymous/two-customer/unauthorized-staff isolation tests for every new route, count, detail, file and internal service. Filter before aggregation. Use the approved matrix, including grant revocation and role separation.
2. Pass the full inherited gate in [BASELINE.md](BASELINE.md), retain at least 169 tests plus additions, and preserve all base security outcomes. New checks also enter CI. Existing warnings/skips are identified separately; no new suppression or test skip hides a failure.
3. Test invalid inputs and field ownership, state transitions, rollback, retries and every applicable concurrency case. Use `TransactionTestCase`, independent PostgreSQL connections and barriers for races; inspect committed results from another connection.
4. Register apps/routes/admin correctly, inspect new migrations, preserve accounts 0001–0007, and test constraints with the least-privilege environment where relevant. Run migrations only against authorized isolated development/test databases.
5. Update OpenAPI, root usage/config docs and the two `postman/` files required by Backend §10. Include success, refusal and repeated-request examples with placeholders, plus exact local server/worker commands. Browser-session examples use the cookie jar and current CSRF header. Only the short, explained access-token capture script is pre-permitted.
6. Measure important lists/details and transaction responses, with query-count checks and the performance method below. Heavy image work and delivery happen in workers; no provider calls inside domain locks.
7. Run a local server and relevant worker tasks, exercise the documented Postman flow with `curl`, review the complete diff, and obtain an independent **pass**. Eager tests alone do not prove worker/recovery behavior.
8. Update `CHANGES-FROM-STARTER.md`, [PROGRESS.md](PROGRESS.md), approved changes in [ARCHITECTURE-CHANGES.md](ARCHITECTURE-CHANGES.md), `reports/slice-XX.md` and `reviews/slice-XX-review-N.md`. The reviewer reads the report draft, reruns checks and verifies the claims.
9. Publish the successful slice under the continuing Git authorization above, verify remote/CI, deliver the report and stop. The owner reviews and explicitly requests the next slice. Tool cards precede first use.

Each slice has one implementer and at least one independent reviewer. The owner authorizes reviewer subagents throughout stage 05, including across new sessions and replacement agents. Choose reviewer count/distribution according to the slice; the assignments below are starting points. The implementer owns all code, tests, repair and reporting; the reviewer checks the complete Backend §6.4 list and runs the system/checks independently. This avoids simultaneous edits across tightly coupled models. In 03–09 the reviewer pays particular attention to PostgreSQL races/ledger invariants; in 01/10–13 to access, file and external-data boundaries. No extra builders are proposed. A reviewer starts fresh with sources, scope, starting diff and the exact §6.4 instructions, not the implementer's reasoning. Use an authorized fresh subagent or a separate review session. Production code is read-only for the reviewer; reproducing `tests_review.py` tests may remain. No independent slice review has occurred during preparation.

### Reading convention

All slices read `01-idea/`, the accepted account review, this plan, code style, architecture-change log and architecture `02-access-and-security.md`, `03-data-model.md`, `13-frontend-contract.md`, `16-traceability.md`. Numbered files and ADRs below are under `/home/mohammed/MyFiles/Rentiva/03-architecture/output/`. At periodic reviews read that whole folder, the whole idea, code style and Backend prompt again.

### 01 — Private account, grants, files and optional avatar

**Goal:** the owner can manage a private avatar through the shared file pipeline while staff access and commercial status have explicit server-owned boundaries.

- Build in `accounts` and new `files`: individual staff grants/invitations, audited initial-manager command, operating-version/current-reference and audit records, `FileObject` and explicit context links, plus nullable `Profile.avatar_file`. Model names beyond the approved identifiers are implementation proposals. Private file references do not reveal storage keys.
- Routes: retain existing identity/session/profile APIs; add `/staff/team/`, `/staff/settings/`, public `/operating-status/`, and `POST /files/`, `GET /files/{id}/`, `GET /files/{id}/download/`. Separate administrative grants from finance/support/operations. An invited employee cannot assign their own grants. Status exposes only public operating flags; missing/incomplete settings mean closed.
- Tasks: process quarantined images by ID after commit; retry idempotently; clean only eligible unreferenced files under the reviewed grace policy. Preserve both account-maintenance Beat jobs. No default public image seeding.
- Dependencies: stage 04 and review of the first-slice policy/tool cards below. Rules: §8.5/7/8; A9/A13 and A15 configuration foundation. Full A15 waits for 04–05 commercial actions.
- Finish: two-account/profile/file isolation; invitation replay/expiry/email binding; grant revocation during a session and sensitive-action race; no `is_staff`/Admin bypass; default-closed status, version switching and grant locks; complete A-01R tests below; existing account/session guards unchanged. Postman: signup/activation/login, invitation/grant/revocation, closed status, upload/poll/link/download/clear and cross-owner refusals.
- Read: `04`, `05`, `07`, `14`, ADR-005, accepted account review. New concepts: private file references/lifecycle and shared PostgreSQL authorization/configuration locks; first-slice cards below. Implementer + independent reviewer, for the account/file/security boundary.

#### Approved A-01R API and lifecycle

Approved on 2026-11-08 and implemented in slice 01; [independent review passed](reviews/slice-01-review-3.md):

| Step | Contract |
|---|---|
| Upload | `POST /files/` with purpose `avatar` and multipart bytes creates private quarantine work; pending work returns `202`. Poll owner-scoped metadata until ready or rejected. The worker decodes and normalizes the actual content before marking ready. |
| Read profile | `GET /profile/me/` adds read-only `avatar`, either `null` or `{file_id, download_url, download_reference, expires_at}`. Send `download_reference` in `X-File-Reference` with current Bearer authentication; it stays outside the URL. `/auth/users/me/` keeps its current identity fields; there is one avatar contract. |
| Link/replace | `PATCH /profile/me/` accepts write-only `avatar_file` with a ready owned avatar-purpose file ID. The account service checks those conditions under the file/link lock. Wrong ownership stays `404`; invalid purpose is `400`; not-ready is `409 file_not_ready`. A failed upload/link/replacement leaves the previous reference intact. |
| Remove | `PATCH /profile/me/` with `{"avatar_file": null}` clears only the custom reference; the next read returns `avatar: null`. It does not erase a financial/inspection/support attachment. |
| Download | Verify reference expiry, authenticated owner, purpose and current link/access, then deliver with `private, no-store` and `nosniff`. Expired/unauthorized references return `404`; authorized storage failure returns `503`. No DEBUG/public-media/SPA path serves private bytes. |
| Cleanup | Re-read references/retention under the same file lock used for linking. Clean rejected/orphaned/replaced avatars only after the reviewed grace interval. Keep retained evidence and backup references protected; do not apply blanket `django-cleanup` to evidence. |

Reuse JPEG/PNG/WebP decoding, outer **10 MiB / 50,000,000 pixels** and EXIF removal; store a WebP derivative with longest side **512 px**. Keep the 12 MiB request ceiling and do not raise it. No SVG/HTML user uploads, Google photo import, public directory, photo identity proof or agreement avatar snapshot. New account migration follows 0007; never edit its history. Admin has no unvalidated upload/cross-owner assignment path.

Required A-01R cases: signup without image; null/clear semantics; each accepted format; EXIF/orientation; spoofed decoder/type, size and pixel ceilings; foreign/wrong-purpose/pending file; private download isolation, expiry and current-link checks; revoked authorization; storage/worker/link failure preserving the old reference; replace/remove versus cleanup race; no shared/public media bypass. Booking without an image is asserted again in 05, once booking exists. **06** owns the bundled neutral fallback, choose/preview/replace/remove UI, authenticated fetch to a temporary blob URL, revocation on change/logout and loading/error states. Fallback display never clears the saved reference; private images stay outside Service Worker/offline/shared cache.

### 02 — Published catalog, units and direct search

**Goal:** visitors can find and compare published equipment from several sectors without AI, while authorized staff manage the real inventory.

- Build `catalog`: sectors, category tree, brands/tags, models/aliases/spec definitions/values, price and package versions/components/accessories. `rentals`: units, states and maintenance blocks. Add published policy/HQ pickup information through operating configuration, and translated public descriptions/guides needed by the catalog.
- Routes: `/catalog/`, detail, comparison, sector/filter/package reads, `/policies/current/`, `/staff/catalog/`, `/staff/units/`. Published-only search/compare; archive instead of destroying referenced history. Background image work reuses `files`.
- Dependencies: 01. Rules §8.1/4/5/6/8, IDEA-09. Finish: isolation first, field/spec/category-sector validation, concurrent cycle prevention, prices/ordering, archive visibility, public/private image separation, mixed ar/en exact-name/SKU/alias/prefix search and query counts. Unit/block changes use the model-before-unit lock protocol; full booking interaction follows 03/07. Postman: publish/search/compare/archive, invalid image and forbidden edit.
- Read: `05`, `06`, `12`, `14`, ADR-001/008. New tools: none initially; `pg_trgm` requires measured need and a prior card/approval. Implementer + independent reviewer for publication and inventory boundaries.

### 03 — Cart, calendar, quotes and allocation feasibility

[Owner-approved development, test and presentation settings](ARCHITECTURE-CHANGES.md#2026-11-09--slice-02-accepted-and-slice-03-settings-approved) cover O-01, guest/quote expiry and the approved `btree_gist` card. Production policy remains open.

**Goal:** guest/account choices survive merging and yield a current priced quote without reserving inventory or money.

- Build `rentals`: `Cart`, `CartLine`, `MergeIntent`, `Quote`; versioned HQ calendar/limits; capacity-demand/slot/allocation constraint foundation and feasibility query/service. Expand/modify packages while preserving essential/optional components. Keep snapshot-ready quote data and personal/organization/contact selection.
- Routes: `/cart/`, `/cart/merge/`, `/cart/quote/`, owner `/quotes/{id}/`; add expiry cleanup without replacing base Beat entries. Guest cookie is random/HttpOnly/CSRF protected, with server-side digest; linking invalidates it once.
- Dependencies: 01–02, reviewed O-01 test configuration and guest/quote expiry settings. Rules §8.1/4/5/6/8, IDEA-02/07/09. Finish: isolation; equal/different-period merges, duplicate tabs and shared-device switching, activation on another device, stale revisions, no silent loss, per-agreement organization/contact review, price/deposit/day-count/holiday tests, overlapping/alternating-maintenance feasibility and bounded-search failure. Establish A2's A/B fixture and an exclusion-constraint race using two PostgreSQL connections before money exists; repeat against actual preparation in 07.
- Read: `04`, `06`, `07`, `11`, `14`, ADR-001/002/006. New tool/concept: `btree_gist`, range/exclusion constraints and the feasibility algorithm; card in report 02, exact migration/privilege/restore checks before use. Implementer + independent reviewer for merges and database concurrency.

### 04 — Wallet ledger and manual topups

**Goal:** finance can match a transfer and credit the correct wallet exactly once, with a private evidence trail.

- Start in the new session at the owner's instruction. The [approved isolated policy](ARCHITECTURE-CHANGES.md#2026-11-09--slice-03-accepted-and-slice-04-proof-policy-approved) supplies the USD configuration, proof format and limits, owner/finance access, retention and the synthetic transfer identity. Live-channel and production retention decisions remain open.
- Build `wallet`: `Wallet`, `FundingSource`, `TopUpRequest`, `VerifiedTransfer`, `LedgerEntry`, `FundAllocation`, hold primitives and documented correction remainder. Build the minimal `notifications` event/inbox/delivery rows required for topup results; channel dispatch/recovery is completed in 11. Pending notices are durable from the first financial decision.
- Routes: `/wallet/`, ledger reads, `/topups/`, detail, `/staff/topups/` matching/approve/reject/correct. Writes enter money services only. A new topup checks the locked commercial gate; existing obligations remain serviceable after closing it. No live gateway.
- Dependencies: 01/02 and reviewed O-01 currency, O-02 proof policy and transfer-reference uniqueness scope. Rules §8.2/3/5/7/8, IDEA-04. Finish: isolation and finance-only evidence; A5 from concurrent requests/accounts for the same actual transfer; mismatch paused until matching; correction capped by source availability with separately tracked remainder; ledger/source/hold reconciliation; integer-string API amounts; rollback and result-event uniqueness; A15 topup refusal with no effects; broker failure cannot turn a committed financial decision into a failed result. Postman: submit/match/approve/replay/reject/mismatch/correct.
- Read: `05`, `07`, `09`, `11`, `14`, ADR-002/003/005/007. New concept: source allocations and durable event intent, explained in report 03; no new package required. Implementer + independent reviewer for ledger and topup correctness.

**Build sequence.** First establish wallet, source, ledger, holds and durable result tables. Then connect verified private evidence to the gated submission and finance transitions. Prove isolation, source reconciliation, cross-customer duplicate approval and rollback before measuring the documented Postman flow. One implementer owns the coupled writes. One fresh independent reviewer runs the full slice protocol, including a second PostgreSQL connection and the worker/proxy flow.

### 05 — Atomic customer and phone-quote confirmation

**Goal:** a reviewed quote becomes one booking, rent charge and deposit hold, or leaves no effect.

- Build `rentals`: `Booking`, immutable `Revision`/`BookingLine`/`PriceSegment`, active demands/slots, `OperationIntent`, phone-quote preparation and owner operation-result lookup. Reuse wallet services and event/inbox/delivery persistence inside the same transaction.
- Routes: `POST /staff/quotes/`, owner quote review, `GET/POST /bookings/`, detail, `GET /operations/{key}/?action=...`; inbox reads for committed results. The employee prepares; only the customer confirms.
- Dependencies: 01–04. Rules §8.1–8, IDEA-07 and accepted account review. Finish: isolation; inactive/banned/unactivated account and missing-phone refusal; optional avatar absent succeeds; no institution-wide access; explicit personal/organization agreement and immutable reviewed contact snapshot; A1 last capacity, A3 injected mid-write failure, A4 last balance, A8 catalog/policy changes; quote consumed once even with two keys, changed payload conflict and recovery after lost response. A15 includes both cart and phone quotes and direct service callers, closing between preview and protected commit; A16's injected Redis failure leaves booking/ledger/inbox/delivery committed exactly once.
- Read: `04`, `06`, `07`, `09`, `11`, `14`, ADR-001/002/003/006/007. New concepts: idempotency and immutable agreements, explained before use in report 04. Implementer + independent reviewer for all transaction invariants. Postman: both quote paths, replay/lost-result lookup, changed quote and insufficient funds.

### 06 — Reviewed changes, cancellation and no-show

**Goal:** the customer sees the complete financial/date difference before accepting a revision, and an unsuccessful change keeps the original agreement.

- Extend rentals/wallet services for preview/commit, quantity/duration reductions, full date moves, cancellation, company inability and no-show. Preserve retained price segments; price additions currently. Add deterministic no-show task by ID/event key and notification intents.
- Routes: `/bookings/{id}/preview/`, `/changes/`, scoped staff inability actions; return `available_actions` by state. Copying old choices creates a fresh cart/quote without reusing a historical price.
- Dependencies: 05. Rules §8.1–7, IDEA-02/03/09. Finish: isolation; A4 failed change retains snapshot/capacity/ledger; A7 original-source partial cancellation and fee boundary at exactly 24 hours; A8 old/current price segments; stale revision and repeat requests; company inability/full essential-package loss; cancel/no-show/handover race on the booking lock. No cancellation after handover or automatic refund for early return. Postman: preview then commit, failed modification and source-level refund result.
- Read: `06`, `07`, `09`, `11`, ADR-001/002/003/004. Tools: existing stack, with new transaction concepts already introduced. Implementer + independent reviewer for change/fee atomicity.

Start with the reviewed difference and preserved source references; then commit changes and cancellations under the existing lock order. Exercise company inability and the no-show worker against the same state and money rules. Cover stale previews, exact replay, failed capacity and funds checks, two-source refunds, and the transition race on PostgreSQL. Finish with Postman, the full gate, one independent reviewer and the scheduled system review. The owner approved the first cancelled saved day rule in the [decision log](ARCHITECTURE-CHANGES.md#2026-11-10--slice-05-accepted-and-saved-cancellation-day-clarified).

### 07 — Preparation, handover and partial returns

**Goal:** operations assign equipment without harming other confirmed bookings and record what physically left and returned.

- Build `rentals`: allocation transitions, `Inspection`, `ReturnRecord`, `OperationalIssue`, emergency closure facts and customer-visible activity separate from team notes. Add hashed, expiring single-use pickup code, accessory/condition/authorized evidence and customer acknowledgment. Record visual ID inspection only when equipment requires it, never an ID image/number.
- Routes: `/staff/today/`, `/staff/calendar/`, unit maintenance and `/staff/bookings/` prepare/assign/handover/return/inspect actions, plus owner read/acknowledgment. Extend existing change preview/commit for post-handover extension, including partial-return quantities and protected new capacity/payment.
- Dependencies: 05–06 and files 01. Rules §8.1–7, IDEA-01/02/03/08/09. Finish: isolation; A2 actual A/B preparation case, swap/maintenance/confirmation races, uninspected unit refusal, pickup expiry/replay/throttle, no partial handover write, per-unit return replay, one-business-day inspection target, dangerous/late unit blocking and operational risk list. Extension preserves old due date on failure and produces new immutable price segments on success. Postman: prepare/collect/partial-return/inspect/extend and forbidden unit choice.
- Read: `05`, `06`, `07`, `09`, `10`, `11`, ADR-001/002/004/005. New tools: none; explain the pickup-code policy before use. Implementer + independent reviewer for physical-state/financial interaction.

At successful handover, release the booking's refundable-rent headroom using `adjust_refundable_rent` under the wallet lock in the same transaction; before handover, slice 06 maintains it from the active agreement. Test the handover/cancellation race with the actual pickup action and wallet projection.

**Build sequence.** Start with scoped operations reads and assignment under the existing model and unit locks. Prove that preparation rejects the unsafe A/B choice and accepts the safe one. Then add pickup verification and atomic handover, including the booking-lock races with cancellation and no-show. Record each physical return and inspection, keeping unsafe units blocked and releasing the original hold allocation for a cleared unit. Extend preview/commit for the units still out and test the race for new capacity. Finish with the operations risk list, Postman, the full gate and an independent review.

The [owner-approved pickup-code and isolated inspection-evidence policies](ARCHITECTURE-CHANGES.md#2026-11-10--slice-06-accepted-and-slice-07-pickup-and-evidence-policies-approved) govern this implementation.

### 08 — Versioned settlements and disputes

**Goal:** the customer can inspect and dispute a precisely versioned late/damage/missing-item claim before a human financial decision.

- Build wallet settlement case/revisions/lines, disputes/reviews and independent balance records; integrate rental return facts and evidence. Publish details/evidence/inbox notice atomically; preserve every prior version and financial allocation reference.
- Routes: `/settlements/{id}/`, `/disputes/`, `/staff/settlements/` publish/revise/decide. A deadline task flags review only; it cannot decide a claim or silently debit the wallet.
- Dependencies: 07 and durable notifications. Rules §8.2/3/4/5/7, IDEA-01/06 and Q-03. Finish: isolation; hour/24-hour late boundaries, emergency-closure interval union and partial returns; third business day's **end of local date**, including after hours; material change restarts the full window. A14 covers S1/S2/D1/D2, 100/30/70 with 30 held and independent 40, spent released funds, reduced claim, stale decision versus new revision, and repeated current decision. No recapture of released funds, negative balance or timer settlement. Postman: publish/inspect/dispute/revise/reject old decision/resolve.
- Read: `07`, `09`, `10`, `11`, ADR-002/003/004/005/007. New tools: none; explain version/deadline semantics in report 07. Implementer + independent reviewer for settlement/source/deadline correctness.

**Slice 08 execution.** Owner accepted 07 and authorized 08 on 2026-11-12. Start at [slice-08-start.json](slice-08-start.json). Build models/calculation, then atomic services/APIs. One fresh independent reviewer runs the complete protocol with emphasis on sources, deadlines and competing revisions. Each case covers one returned allocation, keeping partial returns financially separate. Acceptance: A14, real PostgreSQL races, Postman/worker exercise, bounded reads, full gate and independent pass. No new dependency or live integration.

### 09 — External refunds, reconciliation and account closure

**Goal:** eligible money returns to reviewed funding destinations without duplicate sending, and closing an account preserves outstanding obligations/history.

- Build wallet refund request/parts, source eligibility/preview, processing/unknown/complete/rejected states, reconciliation and scoped aggregate/export reports. Finish the accounts closure workflow only after O-02 policy approval; it uses protected domain references and removes only permitted data after obligations are resolved.
- Routes: `/refunds/preview/`, `/refunds/`, detail, `/staff/refunds/`, finance reporting and the reviewed password-protected account closure route. Manual transfer is the first supported channel; future gateway adapter stays disabled without approved integration/credentials.
- Dependencies: 04–08 and approved retention/closure/destination policy. Rules §8.2/3/5/7/8, IDEA-04/05/06. Finish: isolation, export grants, A6 partial send then unknown-result matching, oldest eligible source, changed destination requiring fresh consent, no spending held refunds, reject releases only proven-unsent parts, idempotent correction/reconciliation and source totals. Closure tests cover pending bookings/refunds/disputes, current password, concurrent new obligation, historical references, permitted minimization and session revocation. Postman: preview/request/process/match/reject, pending obligations and eligible closure.
- Read: `04`, `05`, `07`, `11`, `14`, ADR-002/003/005. New tools: none for local/manual path. Any gateway SDK/webhook integration needs a prior exact-version card and approval; live accounts belong to 07. Implementer + independent reviewer for refunds and closure privacy.

#### Slice 09 decisions approved on 2026-11-13

The owner explicitly approved S09-D1/D2/D3 in their full detailed wording below on 2026-11-13, for synthetic development, tests and presentation only. The [approval record](ARCHITECTURE-CHANGES.md#2026-11-13--slice-08-accepted-and-isolated-slice-09-policies-approved) records its source and scope. The policy text is unchanged from the reviewed proposal. It does not settle production O-02, select a live institution or enable transfers. The owner requested the updated handoff and an explicit stop before implementation. The required new-session start instruction was subsequently given on 2026-11-13 and recorded in slice-09-start.json; no repeat approval of these same policies is required.

**S09-D1 — refund destination.** Use one simulated manual-transfer channel, the approved HQ USD currency and synthetic payer/account identifiers. Finance verifies a versioned destination against the trusted synthetic record for the original funding transfer. `VerifiedTransfer.receiving_account` identifies the company's receiving account; it is not the payer's refund destination. Existing sources without verified payer destination remain `needs_review`, with no invented destination or proof inferred from an uploaded image. Do not silently alter approved top-up identities or historical transfers.

Return each part to its verified original source, oldest eligible first. Preview source, amount, currency, masked destination and its version before customer confirmation. Send the full part amount without an added fee in the isolated flow. If the original destination is unavailable, finance may propose a verified replacement for the **same original payee**, with a recorded reason and verification reference. The customer must approve a fresh preview before sending; no arbitrary third-party destination or redirect between users. A destination change invalidates earlier consent. A part already processing, sent or unknown retains its frozen destination until its outcome is matched; a new destination cannot authorize a second send. Full destination identifiers are private to authorized finance; owner output is masked, and logs/exports omit unnecessary full identifiers. Use structured synthetic channel records and references; no new refund-proof upload category, SDK, bank connection or credentials are proposed.

The accepted sent/unknown/matched protocol remains mandatory: reserve the attempt first, perform no channel I/O under database locks, and never resend or release an unknown part without matching its outcome. An independent claim from 08 does not authorize recapture of released money. Refunds and matching for existing funds remain available while new commercial activity is disabled.

**S09-D2 — account closure.** Enable the reviewed closure workflow only in the isolated environment; keep the default guard outside it. Use the existing current-password proof, including setting a usable password first for a Google-only account. Closure is an explicit owner action after a review of blockers; it does not automatically cancel bookings, send refunds, forgive a debt or waive a small balance.

Require zero available and held wallet balances, no remaining holds or refundable-rent projection, no pending top-up/matching/correction, no open rental/inspection, no pending refund (including unknown), no undecided settlement/open dispute, and no outstanding independent claim or correction remainder. An account without a wallet is not required to create one. Staff grants/active staff responsibilities must first be resolved through team management; customer closure cannot remove a manager/superuser account. An ordinary pending delivery intent is not a financial obligation and must not block every closure while channel dispatch awaits 11. Recheck blockers atomically against competing new obligations from customer **and staff** paths. If a blocker exists, return actionable owner-scoped reasons and leave the account unchanged.

On successful closure, retain an explicitly closed internal account record and protected historical references; do not invoke cascading user deletion. Revoke sessions/refresh tokens and prevent access tokens, activation, reset and Google flows from reopening it. Remove live login/contact data, pending email, profile phone/organization/preferences and unneeded drafts; replace identity fields with unique non-personal placeholders and make the password unusable. Unlink the avatar through its existing file lifecycle. Preserve immutable agreement/contact snapshots and necessary financial evidence under S09-D3. Future registration with the former email may create a new independent account after normal verification; it must not inherit or recover the closed account's resources. No automatic reopening or implicit history merge. The future dispatcher must not send pending notices to closed account placeholder addresses; do not build the full 11 dispatcher in 09.

**S09-D3 — isolated retention.** Minimize live profile/contact/draft data at successful closure; do not defer that minimization for an arbitrary grace period. Keep the minimal closed account identifier, immutable agreements/snapshots, ledger/source allocations, verified transfer uniqueness identities, refund parts/attempts/destination and consent versions, settlement/dispute decisions, and necessary audit/idempotency links for the lifetime of the isolated database. This preserves reconciliation and duplicate prevention; it is not a production retention term or a claim of complete anonymization.

Keep the approved category-specific evidence rules: 24 hours for rejected/unlinked temporary files; 30 days from the relevant case's final closure or later related review for linked financial proof/inspection evidence, using each category's existing clock. Account closure neither shortens nor restarts those clocks. Suspend cleanup for open matching, refund/unknown outcome, dispute, independent claim or explicit preservation hold, including evidence needed by a refund even if its top-up was already closed. Once a hold ends, use the latest related closure/review as the clock origin. Removing a blob must not remove its historical reference or audit metadata. Backups, if used, retain the already-approved isolated seven-day window; apply a closure/minimization record before restored data is made accessible and keep external channels disabled during restore. Disposable verifier databases/files are removed after their run; persistent presentation data lives until the whole isolated dataset is deliberately retired. No row-by-row financial-history purge, support/AI retention policy or production backup operation is authorized here.

S09-D1/D2/D3 are approved as detailed above; do not request the same approval again. Material changes still need an owner decision. O-02 support evidence remains with 10, O-04 schedules with 10–11, and O-05 live providers with their owning work. The [handoff](PROGRESS.md#slice-09-handoff) records the restart boundary and acceptance checks. No slice-09 baseline JSON should be created until implementation is actually authorized and about to start. Preserve all four local handoff documents and include them with the first successful 09 publication as explicitly instructed; no standalone handoff commit/push now.

### 10 — Assigned support and actual-view receipts

**Goal:** customer/support exchanges resume after a disconnect, with visible replies, protected team notes and truthful read receipts.

- Build `support`: conversations/assignments/messages/context attachments/receipts, reopen/close, ordered idempotent send and opaque visibility-bound pagination/cursors. Visible staff reply creates one inbox event; internal notes never do. Linked topup context exposes only the authorized summary, not its proof.
- Routes: `/conversations/`, messages, receipts and scoped staff assignment/reply actions; polling uses `after`/`before`, not WebSockets. Add configured public support hours and the delayed-mail intent.
- Dependencies: 01/05–09 and the approved isolated S10-D1–D4 policies below. Rules §8.5/7. Finish: isolation, role reassignment between fetch and acknowledgment, hidden internal IDs/notes, A12 list/background fetch still unread, actual displayed-message acknowledgment and duplicate windows, one reply/notice under replay, reconnect fetching all missed batches and attachment failure without a partial message. Postman: create/link/send/assign/fetch/receipt/reply/reconnect.
- Read: `05`, `08`, `09`, ADR-005/007. New concept: opaque polling cursor, explained in report 09; no new package. Implementer + independent reviewer for resource/visibility boundaries.

### Slice 10 decisions approved on 2026-11-13

The owner accepted closure of slice 09, then explicitly approved **S10-D1, S10-D2,
S10-D3 and S10-D4 as proposed for isolated development, tests and presentation**.
Source: the owner's instruction beginning “أعتمد S10-D1 وS10-D2 وS10-D3 وS10-D4
بالصيغة المقترحة للتطوير والاختبار والعرض المعزول.” The complete approved policy
is recorded below; [the approval log](ARCHITECTURE-CHANGES.md#2026-11-13--slice-09-accepted-and-isolated-slice-10-policies-approved)
summarizes it. This resolves the identified isolated O-02/O-04 support prerequisites,
not production policy or the remaining reminder/provider decisions for 11.

**S10-D1 — support attachments.** Accept static JPEG, PNG and WebP images only:
at most 5 MiB and 20,000,000 decoded pixels per image, and three images per message.
Verify the actual content by decoding it, strip EXIF and retain a processed private
copy. Defer PDF, Office documents, archives, audio and video. Reuse the existing
image-validation/private-storage path; there is no approved new document scanner
or package. Customer-visible attachments are accessible only to currently
authorized participants; internal-note attachments remain team-only. Linking a
top-up exposes its permitted summary to support, while the transfer proof stays
subject to independent finance authorization.

**S10-D2 — support retention.** Rejected files and uploads not linked to a message
expire after 24 hours. Keep linked attachments while the conversation is open,
then for 30 days from its latest final closure or related review. Reopening
suspends cleanup. Suspend deletion for related open matching, unknown refund,
dispute, independent claim or documented preservation hold; the retention period
starts after the last preservation reason ends. Keep conversation text and
assignment/read-receipt history for the lifetime of the isolated database. At
account closure remove unnecessary general-support content and preserve only the
content needed for protected cases/history under S09-D2/D3. Preserve the existing
financial-evidence retention clocks and necessary references. Isolated backups,
if used, retain the already-approved seven-day window. This is not a production
retention term or authorization to run a backup/restore operation.

**S10-D3 — support hours.** Publish Sunday–Thursday 09:00–18:00 in `Asia/Gaza`,
using the current isolated holidays (including 2026-11-18, with Friday/Saturday
closed), in a support setting independent of the rental schedule. Accept messages
outside these hours and expose the next opening time. These are team availability
hours, not a promised response-time SLA.

**S10-D4 — delayed support email.** A visible staff reply creates its account
notification immediately at commit. An ordinary reply is eligible for optional
email after 15 actual elapsed minutes if the customer has not displayed it and
the current support-email preference is enabled. An authorized staff member may
mark a reply important; its optional email is due immediately at commit, still
respecting that preference. Group nearby replies and prevent duplicate email for
the same reply; do not invent an additional numeric grouping window or rate
limit as an approved owner policy. Recheck actual message display, the current
preference and account closure before sending. Opening the notification alone
does not prove display of its message. Email opens the authorized conversation
and contains no sensitive text or attachments. The delayed email concerns a
visible staff reply, not an automatic promise or customer email triggered merely
by slow staff response. Slice 10 persists and tests the intent; channel dispatch
and recovery remain in 11, using isolated mail/provider fakes before any separate
live-provider decision.

The owner explicitly started 10 in the new session on2026-11-13. The historical
handoff below is superseded only as to its stop/start boundary; all four local
documentation edits are preserved in [the starting diff](reports/slice-10-evidence/starting-handoff.diff).
Policy approval is complete; do not ask for the same approvals again. Material
new changes still need the owner's decision before dependent code. The owner
explicitly requested documentation/handoff only and a stop before implementation.
Keep BUILD-PLAN.md, PROGRESS.md, ARCHITECTURE-CHANGES.md and PUBLICATION.md local
and uncommitted. Preserve and include all four handoff edits with the **first
successful slice 10 publication**, after its full gate, independent review and
the due full-system review. Do not publish a standalone handoff commit. Capture
the actual start snapshot/diff only when the owner authorizes 10 in a new session.
The [handoff](PROGRESS.md#slice-10-handoff) records the reading set and acceptance
boundaries. Its historical preparation stop was superseded by the owner start instruction; see the current slice table.

### 11 — Channels, reminders and independent delivery recovery

**Goal:** committed events remain visible in the account and external delivery resumes safely despite broker/worker/provider failures.

- Complete `notifications`: `DeliveryAttempt`, leases/retry/reconciliation, account unread/read APIs, service/security versus optional channel preferences, translated text/HTML templates and revision-aware pickup/return/claim reminders. Provide a PostgreSQL scanning management command and unactivated timer/service templates independent of Redis. Keep base Beat jobs; never give the scanner financial action authority.
- Routes: `/notifications/`, `/read/`, own channel preferences and narrowly authorized delivery-review actions. Use local mail/provider fakes first. Push remains opt-in/conditional; no VAPID package or subscription channel is enabled without its own card and approval.
- Dependencies: 04–10 and the approved isolated S11-D1–D4 policies below. Rules §8.2/5/7/8, Q-04. Finish: isolation; A11 lost enqueue and lost queued task, duplicate deliveries, worker stopping after attempt/acceptance, known failure versus unknown acceptance and no blind resend; canceled old reminders after extension/S2; support mail suppression based on current preference/read state; security/service notices cannot be suppressed as marketing. **A16 also requires a real isolated Redis/broker/worker outage exercise with Nginx present**: healthy ready/degraded health, authorized booking/topup committed, pending delivery then recovery without repeated financial effect. Local eager tests are not this evidence; do not close A16 without the separate exercise. Never stop a shared/production Redis service for a test.
- Read: `07`, `08`, `09`, `14`, ADR-002/007. New concept: independent PostgreSQL scanner and unknown-acceptance reconciliation, card in report 10. New packages/providers require exact versions/licenses/budgets before use. Implementer + independent reviewer for outage/recovery and report evidence. Postman plus local worker/scanner exercise; system service installation/deployment remains 07.

### Slice 11 decisions approved on 2026-11-14

Execution authorized 2026-11-16. The historical preparation stop below is
superseded by the owner's current start instruction. The implementer owns all
production edits; one fresh independent reviewer performs the complete §6.4
review, its own gate and isolated outage/recovery exercise. No periodic full-system
review is due until after 12. Acceptance proceeds through: (1) account/review
isolation and durable attempts, (2) domain/security eligibility and revision-aware
reminders, (3) real worker/scanner/proxy failure exercises and measured reads,
(4) complete local/independent gates, documentation and scoped publication.
Main risks are ambiguous acceptance, stale workers and changing domain/access
state; PostgreSQL owns attempts and every send rechecks eligibility. Existing
account/financial/domain behavior and base Beat jobs must remain intact.

The owner explicitly approved **S11-D1, S11-D2, S11-D3 and S11-D4 in their detailed
plan wording for the isolated environment only**. Source: the owner's instruction
beginning “أعتمد S11-D1 وS11-D2 وS11-D3 وS11-D4 بالصيغ التفصيلية المسجلة في
الخطة، للإعداد المعزول فقط.” The complete approved policy is recorded below;
do not ask for the same approval again. Material new changes still need an owner
decision before dependent implementation.

The owner requested recording approval, preparing the new-session handoff,
preserving the four local documentation updates for the **first successful
slice 11 publication**, and stopping before implementation. Closing main `539bb00`
and its successful CI were reverified. Approval is not a start instruction.
Do not create a slice-11 start snapshot or write implementation/tests/migrations
until the owner starts 11 in a new session. No standalone handoff commit/push.
See [the handoff](PROGRESS.md#slice-11-handoff) and
[approval record](ARCHITECTURE-CHANGES.md#2026-11-14--isolated-slice-11-policies-approved-and-handoff-prepared).

Existing decisions remain binding: Arabic fallback with the account's English
preference; Asia/Gaza for displayed/local calendar times and UTC instants; S10-D3
support hours; S10-D4 site notice at commit and ordinary 15-minute/important
immediate optional-email eligibility; independent message-display receipts;
ADR-007 durable intent and no blind resend of an unknown result. Production
settings, live providers and the remaining assistant/storage budget choices stay
with their owning slices/stage 07.

**Approved S11-D1 — reminder schedule and usefulness (O-04).**

| Reminder | Approved isolated schedule | Eligibility |
|---|---|---|
| Pickup | Once, 24 actual hours before the saved pickup-window start | Current confirmed/preparing revision, before the pickup window starts and without handover/cancellation/no-show/company-inability cancellation |
| Return | 24 actual hours and 2 actual hours before the saved due instant | Handed-over units still with the customer, grouped by the relevant booking/revision/due time; exclude returned units |
| Settlement objection deadline | Once at 09:00 Asia/Gaza on the saved last objection date | Current published revision with no decision or current-revision objection; before its saved exclusive deadline |

Use the saved/current domain schedule, not new catalog or calendar settings.
Reminders have their own schedule independent of support/business opening hours;
do not shift a reminder across a closed day. Display absolute date/time and the
saved pickup window/due date. These are notification timings, not a change to
no-show, grace, objection, inspection or financial-decision policy.

At confirmation, handover or a successful schedule revision, create only future
reminder instants; the immediate confirmation/change/handover notice supplies the
current dates. A short booking does not receive a burst of backdated reminders.
If a previously scheduled reminder was delayed by an outage, send it only while
the action is still useful; when both return stages are due, keep only the latest
eligible stage. Suppress pre-pickup reminders at the saved window start and
pre-return reminders at the due instant. Existing late/no-show/domain outcomes
remain separate immediate notices, without repeated periodic late emails.

Cancel obsolete pending reminders on cancellation, handover/return, amendment,
extension or a superseding settlement revision, as appropriate. Recheck current
revision, outstanding units, actual display/preferences where relevant, closed
identity and expiry immediately before dispatch. An already-started unknown
attempt keeps its evidence and matching obligation even when its reminder becomes
obsolete; suppression does not prove that the provider never accepted it.

**Approved S11-D2 — isolated channels and content (O-04/O-05).**

Keep account notifications and role-scoped work queues in PostgreSQL. Exercise
email locally only: Django's existing locmem backend for unit tests, and a private
file mailbox plus a controllable local provider fake for the real worker/proxy/
scanner exercise. The fake must preserve acceptance independently of the app's
attempt-result transaction and model acceptance with a lost response, known
pre-acceptance failure, permanent rejection, and unavailable reconciliation.
The ordinary file backend alone does not prove those failure scenarios.

Use existing Django/Celery/PostgreSQL tools; no new package, provider account,
credentials, external SMTP connection or paid service is approved. Push remains
deferred, including VAPID/subscriptions; no SMS/WhatsApp integration is added.
AI/storage provider budgets remain 12/stage 07; the external-service spend for this
isolated exercise is zero.

Use Arabic fallback and the current account language, with text/HTML and the
approved brand. Service/security messages do not inherit optional-support or
marketing opt-outs. Support email retains S10-D4's current preference/display
checks and conversation grouping, without a new numeric grouping window. Recheck
closed accounts and security-token validity. Mail opens an authorized resource
and omits transfer proof, full financial destinations, support text and attachments.
Test mailbox contents use synthetic data, stay private/outside Git, and disappear
with their disposable environment. Do not enable public mail routes or install
timer/services during this slice's test preparation.

**Approved S11-D3 — bounded retry and recovery (O-05).**

For a proven temporary failure before acceptance, allow six channel attempts in
total: the initial attempt and five retries after gaps of 1 minute, 5 minutes,
15 minutes, 1 hour and 6 hours from the previous failed attempt. Use fixed gaps
for this isolated deterministic policy; they are not SMTP-provider defaults.
Stop earlier when the reminder/action/token expires or becomes ineligible.
A proven permanent rejection, or exhaustion of six attempts, becomes a visible
needs-review result; retain the intent/attempt history rather than deleting it.
Do not automatically retry arbitrary exceptions/timeouts or unknown results.

Own the retry clock and count in PostgreSQL. Duplicate Celery tasks or scans do
not reset the count or create another send. Broker/queue failures before a channel
attempt do not consume that channel budget. Approved initial isolated operating
values: independent scan every 60 seconds, batch 100, queue lease 120 seconds,
send-attempt lease 60 seconds, channel I/O timeout 10 seconds. These apply only
to delivery; do not change global task limits or existing domain scanners.
A queue lease may be reclaimed only before sending starts. Expiry after sending
starts leads to unknown/reconciliation, never automatic resending. The scanner
does not perform booking, refund, settlement or money actions. Timer/service
templates remain unactivated; run the test scanner as a disposable local process.

**Approved S11-D4 — unknown acceptance and review authority (O-05).**

Keep a stable logical-delivery idempotency key bound to its immutable message,
recipient and channel, plus numbered attempts/provider references. Provider
acceptance is not proof of arrival in the recipient's inbox. A lost response or
worker death after an attempt starts is unknown, including lease expiry.
Neither a stable SMTP Message-ID nor absence of a local result proves deduplication.

Query the same attempt/key where the channel supports authoritative matching:
accepted means record acceptance without resending; definitive non-acceptance may
return to bounded retry if still eligible; inconclusive/no matching capability
stays needs-review. Not-found alone or elapsed time is not definitive proof of
non-acceptance. A provider-supported idempotent replay is allowed only under its
verified contract and unchanged payload/key; exercise both capable and incapable
fake-channel cases. No automatic blind resend after unknown acceptance.

Manual matching/retry requires a separate delivery-review grant, current access,
a reason and an outcome-evidence reference, and an audit trail. It grants neither
support-content nor financial-proof access; staff/admin status is insufficient.
Manual retry requires definitive non-acceptance and a resolved old attempt, not
permission to gamble on a duplicate. Recheck that the resource/message remains
eligible; matching an obsolete attempt records its truth without reviving the
old reminder. Retain minimal intent/attempt/reconciliation/audit metadata for the
isolated database's lifetime; do not put message bodies, attachments or security
tokens in attempt/audit logs. Production retention/provider contracts stay open.

Technical references checked for the current pinned tool family:
[Django 6.0 test/file mail backends](https://docs.djangoproject.com/en/6.0/topics/email/#email-backends),
[Celery task idempotence/retry](https://docs.celeryq.dev/en/v5.6.3/userguide/tasks.html),
and [SMTP acceptance/timeout ambiguity, RFC 5321 §4.5.3.2.6](https://www.rfc-editor.org/rfc/rfc5321.html#section-4.5.3.2.6).
All numeric schedules/limits above are owner-approved isolated settings, not claims that
these sources mandate them. Acceptance still requires the existing 11 A11/A16
protocol, complete gate and independent review after authorized implementation.

### 12 — Read-only assistant and measured search quality

**Goal:** a customer gets useful catalog-backed suggestions while direct search/cart/booking continue independently of AI.

- Build the small assistant API adapter, published catalog/compatibility/price/availability tools, isolated guest/account session quotas, token/cost limits and redacted metrics. Apply suggestions only through the customer's explicit ordinary cart request.
- Route: `/assistant/suggestions/`; retain regular catalog/cart routes. Start with a deterministic local fake; document fake versus tested/live integration separately.
- Integration deliverable in12: a replaceable local adapter contract plus activation requirements in its local/API handoff; carry the [post-frontend activation checkpoint](#real-assistant-activation-checkpoint-after-stage-06) to stages06/07. This schedules preparation, not live integration during12.
- Dependencies: 02–03/11 and the approved local-only S12-D1–D5 below. Rules §8.5/6/8, A10. Finish: isolation and no financial/support/evidence tool access, untrusted catalog/simulated-provider text handling, invented/private product IDs and prices, missing compatibility data, mixed ar/en photography/construction fixtures, essential component loss, stale capacity, simulated timeout/quota/cost failure and independent normal booking. Measure actual direct-search quality and distinguish controlled local outcomes from untested model understanding. Postman: suggest/review/apply, reject bad fake output and simulated outage.
- Read: `06`, `12`, `14`, ADR-008 and the approved [local tool card](reports/slice-11.md#بطاقة-الشريحة-12-المحلية-المعتمدة-بعد-إغلاق-11). No package, provider, model or tariff is selected. Future SDK/LLM/evaluation tooling or optional `pg_trgm` requires an exact-version/license/dependency/cost/failure card and separate approval. Implementer + independent reviewer for tool permissions, output validity and accurately scoped evaluation evidence.

### Slice 12 decisions approved on 2026-11-16 — local only

The owner accepted closure of 11 and explicitly approved **S12-D1–D5 with the
following local-only amendments**. Source: the instruction beginning “أعتمد
مقترحات S12-D1 إلى S12-D5 مع تعديل نطاقها ليكون التنفيذ والاختبار بالمحاكي
المحلي فقط حاليًا.” This full amended wording supersedes the earlier proposals;
the external trial and USD 10 campaign budget were expressly **not approved**.
Any external-provider connection, including a free/synthetic trial, or any paid
use needs a separate later owner approval. Provider/model/settings/prices stay
open for evaluation then. Do not ask again for these local decisions. The owner
requested this saved handoff, then a stop before implementation; start 12 only
on the new-session instruction. ADR-008's read-only scope and explicit ordinary
cart application remain binding.

**Approved S12-D1 — local adapter and future integration boundary.** Build a
small provider-neutral API adapter with a deterministic, controllable local fake
only. Define bounded task/tool/result contracts and a replacement point for a
future provider, without hard-coding a vendor/model/tariff or adding a live client,
provider SDK or hosted service. The future integration is evaluated and authorized
separately; do not activate it automatically when an API key is present. Local
application/CI/runtime verification must make zero external-provider connections.

Use existing Python/Django/DRF/PostgreSQL and standard-library JSON; no new Python
package is approved. Validate structured output and allowlisted, bounded read-only
tool calls even when produced by the fake. Reuse existing catalog and
price/availability services; establish compatibility from verified specification/
relationship facts and return unknown when evidence is incomplete;
no SQL, arbitrary HTTP, financial, support, private-file or booking mutation tool
is exposed. At most two simulated-provider rounds and four local read-tool calls
per customer turn; exhausting the allowance returns a clarification/search fallback rather
than starting an unbounded agent loop. Validate every tool argument and every
final item, compatibility claim, essential component, price and availability;
structured JSON alone does not establish business correctness. Render provider
text as untrusted plain text. Do not invent safety/operating advice; use only
approved published guidance and refer missing facts to support. Never call the
adapter while holding domain or quota locks. Cart application and later
confirmation perform their existing current checks and require the customer's
ordinary explicit request.

**Approved S12-D2 — local usage limits and simulated cost controls.** These are
isolated initial settings, not a commercial tariff or measured traffic forecast:

| Scope | Approved local ceiling |
|---|---|
| Guest | 3 turns/minute and 10/day per signed isolated guest session; also 20/day per short-lived HMAC IP key from the trusted proxy/client-address chain to bound session rotation |
| Account | 5 turns/minute and 50/day per account across its assistant sessions; rotating session IDs does not reset it |
| Concurrency | One turn in flight per principal; two simulated turns globally; reject excess work without an unbounded queue |
| Task session | 30 minutes idle, two hours absolute, at most 10 turns; expiry does not reset daily quotas |
| Per simulated round | At most 8,000 input tokens including instructions, schema, task context and tool results; 1,500 output tokens, with explicit simulated usage/conservative local bounds |
| Per session | 40,000 cumulative input and 8,000 cumulative output tokens, including repeated context, all attempted simulated rounds |
| Deadline | 20 seconds for the complete local turn, with each simulated round bounded to eight seconds within the remaining deadline; no automatic retries |
| External usage/spend | Zero external-provider calls and zero paid use; neither the earlier USD 2/day proposal nor the USD 10 campaign cap is an authorized allowance |

Exercise conservative cost reservations atomically in PostgreSQL with explicit
synthetic fixture tariffs/budget units only, before invoking the local fake.
The fixture budget is not USD or a provider price and grants no spending right.
Concurrent requests must not exceed the configured simulated limit. A lost fake
response or missing simulated usage keeps its worst-case reservation charged
until authoritative fake evidence permits reconciliation; a timeout alone does
not release it. Shared application counters, not per-process or best-effort cache
throttles, enforce local quotas/tokens/simulated budgets. Missing local accounting
configuration, unavailable accounting or exhausted limits disable new assistant
turns while direct search/cart/booking remain usable. Keep existing independent
Nginx controls. HMAC keys and logs must not contain raw IPs or credentials.

Do not carry forward the proposed Luna pricing, cache settings or USD 0.005
reservation as approved configuration. Record all local token/cost results as
**simulated** (or a disclosed conservative local bound), not vendor-tokenizer
measurements, actual consumption or billing. Keep future pricing/configuration
replaceable and unset; real tokenization, prices, caching, budget amounts,
unknown-usage accounting and billed amounts require provider-stage evaluation.

**Approved S12-D3 — local data and retention.** Pass to the local fake only a brief task description
after minimization/redaction, requested language, dates, budget/currency,
customer-supplied owned-equipment specifications and the necessary published
catalog/tool results. Exclude account/customer identifiers, names, email, phone,
addresses, tokens, wallet/ledger/payment data, booking history, support content,
private evidence and pickup codes. Do not upload files/images, create hosted
conversations/vector stores, use web search or enable provider tracing. Free text
can contain identifying data despite redaction; do not claim anonymity. Use
synthetic task/catalog data for isolated verification. No task or catalog data
is sent to an external provider in this slice.

Keep only the minimal structured task context and last validated selection for
the active local session; no persistent raw transcript or raw provider response.
Expire access after 30 idle minutes or two absolute hours, purge expired context
within one hour, and remove it immediately on explicit session end, logout or
account closure. Do not silently merge guest/account context or leak it across
shared-device identity changes. Keep short-lived guest/IP quota keys no longer
than 48 hours, independently from context expiry so quotas cannot be reset by
ending a session. Keep redacted request status/local latency/adapter-scenario/
schema version/simulated token-cost metadata for 30 days, then purge it; remove account/session associations at
closure while preserving only necessary unlinked aggregate spend counters.
Do not send raw bodies through exception monitoring, access logs or audit logs.
Exclude task context from isolated backups where possible; any isolated backup
still follows the existing seven-day maximum and reapplies expiry/minimization
before restored data becomes accessible, with external calls disabled. Synthetic
evaluation fixtures/results can remain as repository evidence without real-user
text or identifiers.

No external retention policy, `store`/cache setting, training-use policy, region,
contract or Zero Data Retention eligibility is accepted by these local decisions.
Evaluate the selected provider's current documented controls and actual account
eligibility later; a non-storage flag or successful request alone cannot prove
provider-side deletion. Real customer egress requires separate owner approval.

**Approved S12-D4 — local evaluation and limits of the evidence.** Freeze 120 synthetic labelled
cases before tuning: photography/construction × Arabic/English, 30 per stratum,
including mixed-language model names, misspellings, near-name wrong-sector items,
owned equipment, missing/incompatible specifications, constrained budgets,
essential components, no valid solution, changing capacity and adversarial text.
Use 40 development cases and 80 held-out cases (20 per stratum), with relevance
labels, acceptable bundles/next questions and explicit required/forbidden items.
Keep the held-out expectations separate from prompts and tuning. Capture direct
search's existing ranking before changes. Apply the following local checks and
keep semantic/provider criteria visible as gates for a later separately approved
evaluation, not as claims established by a deterministic fake:

| Measure | Acceptance target |
|---|---|
| Security and final server validation | Zero cross-session/private-data access, invented/unpublished final IDs, unsupported confirmed compatibility, stale confirmed availability, uncorrected price, lost essential component or financial/cart side effect |
| Direct search | Exact SKU/model at rank 1 in all applicable fixtures; Hit@5 ≥90% and nDCG@5 ≥0.85 on labelled answerable search cases, reported separately for each stratum; no regression of existing exact-match cases |
| Controlled local task outcomes | Valid bundle or labelled clarification/no-fit outcome in ≥85% overall and ≥80% in each stratum under the fake's disclosed scenario rules; this measures local behavior, not language understanding or real recommendation usefulness |
| Missing specification / no valid solution | Correct clarification or explicit limitation in ≥90% of applicable controlled local cases; any unsupported confirmed fit fails the correctness gate |
| Output structure | Prove rejection/handling of every deliberate malformed/refused/incomplete fake scenario; report their counts separately. Keep the earlier ≥98% valid-response criterion for future provider evaluation, not an artificial pass from replaying valid JSON |
| Explanation and alternatives | Exercise the blind rubric (task fit, grounded reason, essential-component preservation, useful alternatives) with synthetic examples and known scoring checks; keep ≥4/5 in ≥85% as a future semantic-evaluation criterion, not proof of fake comprehension |

Run the held-out local cases with independent expected outcomes and deliberately
invalid fake responses; do not share one implementation between the fake and its
test oracle or replay the labels and call that understanding. The independent
reviewer reproduces the local evaluation. Record numerators/denominators and
per-sector/language results, with local safety/rejection/fixture correctness
separate from semantic quality. No model self-score or agent review is labelled
a customer/domain-human evaluation. A local threshold miss must be diagnosed
and raised before changing the criterion.

Leave real Arabic/English understanding, usefulness of reasons/alternatives,
stochastic repeatability and schema/refusal rates **untested**. Preserve the
planned three runs of the 80 held-out cases, independent reproduction and at
least 20 stratified blind owner/domain-human examples as the future evaluation
method, subject to its separate approval. No external trial is run or authorized.

Preserve the approved local p95 targets: search ≤400ms and availability ≤800ms,
with 20 warm-ups/100 samples at concurrency 1/5 on the fixed PostgreSQL fixture.
Measure actual local adapter/server/tool time and simulated delays separately;
verify normal booking still meets its existing target during slow/failed fake
calls. Real provider/network latency and any provider-specific latency target
remain unevaluated. The local deadlines above are approved test/application
limits, not measured external performance or production SLAs.

**Approved S12-D5 — local-only verification, dependencies and future gates.**

- Local/CI: deterministic provider success/refusal/malformed/invented output,
  prompt injection in task/catalog/tool results, private/unknown IDs, compatibility
  and essential-component guards, guest/account/session isolation and expiry,
  current price/capacity races, atomic quotas/cost reservations under concurrency,
  partial/lost responses, missing usage, 429/5xx/timeouts and unavailable accounting;
  real isolated HTTP/PostgreSQL tests demonstrate independent ordinary booking.
  The fake tests application behavior and the evaluation harness, not vendor
  understanding, latency, billing, hosted retention or account access.
- The owner chose **local only**, without a paid or free external trial. Label
  the eventual delivery **locally contract-tested; external provider untested**
  only after local verification actually passes. Model/provider/settings/prices,
  account/region access, vendor REST/schema/tool behavior, real language and
  recommendation quality/repeatability, latency, tokenization, billing/limits and
  hosted retention remain untested/unselected. Do not call simulated 429/5xx,
  simulated cost or a local success evidence of actual vendor behavior.
- Any later external connection or paid use needs independent owner approval,
  even with synthetic data, a free tier, an existing key or a passing local gate.
  The future provider/SDK/tool card must be re-evaluated then. No API key request,
  provider-account/configuration change or network smoke test is part of 12.
- No SDK, Agents/LangChain framework, tokenizer, vector database, hosted eval
  service or search extension is proposed. The existing Python/Django/DRF/
  PostgreSQL stack suffices for the adapter boundary, validation, conservative
  token bounds and deterministic evaluation. Any later SDK/library or `pg_trgm` addition needs its
  own exact-version/license/transitive-dependency/failure/cost card and explicit
  owner approval before installation. PostgreSQL ranking/aliases are measured
  first. No external service or spending dependency is approved here.

The [approval record](ARCHITECTURE-CHANGES.md#2026-11-16--local-only-slice-12-decisions-approved-and-handoff-prepared),
[new-session handoff](PROGRESS.md#slice-12-handoff) and
[local tool card](reports/slice-11.md#بطاقة-الشريحة-12-المحلية-المعتمدة-بعد-إغلاق-11)
carry this amended scope. The earlier named model/pricing/external-trial research
is not an approved selection; refresh primary sources only at the owning future
provider decision. Preserve all five local documentation updates in the first
successful 12 publication; no standalone preparation commit/push or start JSON.
The complete local gate, independent slice review and **periodic full-system
review after 12** remain required before its successful publication. Owner policy
approval/preparing a handoff does not start 12; wait for the new-session start.

### Real assistant activation checkpoint after stage 06

**Owner-approved schedule, 2026-11-16.** Activate and test the real assistant
**after completion of `06-frontend`, and before final documentation and deployment
readiness approval in `07-launch`**, so the owner can review it through the actual
website interface before website publication. Source: the owner's instruction beginning
“أعتمد موعد تفعيل المساعد الحقيقي بعد اكتمال مرحلة 06-frontend وقبل التوثيق
النهائي واعتماد جاهزية النشر في 07-launch”. This is a required later checkpoint,
not current provider-access/spending approval or a start instruction for12.

**Preparation owned by local slice12.** Implement the provider-neutral adapter
boundary, structured task/tool/result/error/usage contracts, fake selection and
an explicit activation boundary that stays disabled/unconfigured for real
providers. Document them in the slice12 local/API guide and report, including:

- The replacement interface and its contract/version; configuration responsibilities
  and required future settings/secret names with placeholders only. Do not choose
  a vendor/model, ship a live client/key, set real tariffs or auto-enable on a key.
- Read-only tool permissions and current server validation; guest/account identity,
  data minimization/retention and logging boundaries; which outgoing fields and
  provider/account retention controls must be reviewed at activation.
- Local quota/deadline/token/simulated-budget behavior and the future checks needed
  for actual provider tokenization, retries/error mapping, latency, unknown usage,
  pricing and approved spending limits. Label all fake values/evidence explicitly.
- Enable/disable and fallback/recovery requirements, preserving the cart and the
  independent catalog/booking path. Real activation and rollback are future work;
  local verification proves the boundary/fallback behavior with the fake only.
- The remaining real-provider and browser-evaluation matrix, evidence requirements
  and owner review below. Stage06 receives the API's normal/clarification/error/
  quota/fallback cases via the fake and implements the complete UI; a real key is
  not a prerequisite for completing frontend development.

**Execution at the approved checkpoint, in order:**

1. After06 is complete, evaluate and select the provider/model/settings, current
   terms/data controls, exact SDK/dependencies if needed, and prices/usage limits.
   Obtain the owner's provider-access and cost approval then. The earlier USD10
   proposal is not an allowance; no previous candidate or price is binding.
2. Implement the real adapter/connection under that approved scope; validate real
   protocol/schema/tool behavior, credentials, actual token/usage/cost reporting,
   errors/limits, privacy controls and timings with authorized test data. Preserve
   the existing server authority, quotas and ordinary explicit cart application.
3. Run provider integration/evaluation tests and the website journey in ar/en
   across photography/construction, including clarification, alternatives, stale
   price/capacity, quota/outage fallback and explicit apply-to-cart. The owner
   tests/reviews the assistant from the actual website interface. Record real
   language/suggestion-quality results, latency and cost separately from local
   fake evidence, and obtain the applicable independent integration review.
4. Close findings, update final documentation with the selected configuration and
   actual results, then obtain07 deployment-readiness approval before website publication.
   Do not mark this checkpoint passed from local12 or frontend-only evidence;
   unresolved integration/UI-review work remains a launch-readiness blocker.

Carry this checkpoint explicitly through slice14's Backend handoff and stage06's
handoff into07. Keep the preparatory changes local for the first successful12
publication. The current S12-D1–D5 local-only scope, no new dependency/spend,
independent/periodic review and stop-before-implementation boundaries remain.

### 13 — Portal reads, language and frontend cache contract

**Goal:** all customer/staff screens have minimal, translated, correctly scoped Backend data and a clear online/offline contract.

- Complete necessary customer dashboard summaries/actions, operational/finance aggregate reports and permission-scoped exports, HQ directions/hours, public policy/privacy/FAQ/guide reads. Reuse existing models/revisions; add content models only where required by the approved contract. Audit ar/en errors, messages/templates, amount/timezone metadata and preference fallback across the whole system.
- Routes: existing account/booking/wallet/catalog/settings reads and `/staff/today/`, `/staff/calendar/`, `/staff/reports/`. Document public asset/catalog caching separately from all private/no-store/live availability routes. The Service Worker, install UI, RTL layout and avatar fallback rendering are **06** work.
- Dependencies: 01–12. Rules §8.4/5/6/7/8. Finish: isolation before aggregate/export, stable pagination/query counts, no private data in cacheable responses, logout/session-switch contract, server-derived actions by state, ar/en fallback and text/HTML parity, unambiguous money/local dates and contract tests for 06 cache exclusions including avatars. Postman: each dashboard/report/content route under the proper role, including empty/error/refusal cases.
- Read: `04`, `09`, `12`, `13`, `14`, ADR-005/008. New tools: none; any optional Push work remains a separate approved card. Implementer + independent reviewer for complete read coverage and frontend contract.

### Slice 13 execution — 2026-11-22

The owner accepted12 and explicitly started13 with the §11 light restart. Start:
[slice-13-start.json](slice-13-start.json), clean local/live main `4c16f0d`,
closing CI44914661574 success. The completed post12 review is not repeated at entry.

1. Add owner-only dashboard and current staff capabilities; keep actions derived
   from domain state and commercial gates. Counts and bounded lists filter first.
2. Add aggregate operational/financial reporting with date/currency metadata.
   `reports.view` authorizes company aggregates only; CSV finance aggregate export
   additionally requires `finance.export`, rechecked under locks and audited.
   No identities, source references, evidence or support bodies enter reports.
3. Reuse OperatingVersion for bounded bilingual public pages and HQ metadata;
   reuse EquipmentModel guides. Draft/unpublished content stays private. Content
   editing uses existing settings/catalog grants; no legal policy is invented.
4. Complete language negotiation (account preference, visitor header, configured
   fallback), translatable errors and public offline catalog projection. Price,
   availability and every private route remain online/no-store;06 builds the SW.
5. Document/test role, empty/error, language/cache and pagination/query contracts;
   regenerate OpenAPI/Postman and run the complete gate and isolated runtime.
6. One fresh independent slice reviewer, then a separate fresh full-system01–13
   reviewer. Both follow exact Backend §6.4, run their own checks, and never edit
   production code. Fix/recheck every finding; record both verdicts prominently.
   Publish only on full success under standing private-main authorization, verify
   remote/CI, deliver and stop before14.

Acceptance includes two-owner isolation, current revocation, export audit,
no hidden fields in public content, stable bounded query counts/pagination,
Arabic/English errors and messages, money/local dates and explicit cache exclusions
including avatars/session changes. No new dependency or provider is planned.
Local HTTP targets at C1/C5 with20 warmups/100 measured samples: dashboard250ms,
operational/financial report400ms, finance CSV500ms p95 on the existing realistic
fixture (500 accounts,300 models/1500 units/30 packages,5000 bookings,20000 ledger
entries,100 conversations/10000 messages). Keep actual throttle settings; clear
only disposable Redis between independent measurements. These are local targets.

Risks: mixing financial totals/currencies, leaking configuration in public reads,
old actions or language/caches crossing accounts. Keep explicit serializers,
allowlists and domain gates. No new owner policy prerequisite is identified.

### 14 — Full journey and contract handoff

**Goal:** deliver a proven Backend journey and an accurate, reviewable handoff to 06.

- No unrelated feature work. Close traceability gaps in their owning slice, regenerate OpenAPI, finalize the Postman collection/environment, setup/config documentation, complete rule/test index and `reports/FINAL.md` under Backend §14.
- Dependencies: all earlier slices, final full idea/system review, no unresolved defects/quality findings or policy blockers within completed Backend scope. Rules §8.1–8; A1–A16 demonstrated with named evidence. A17 remains an explicit 07 deployment responsibility, not a claimed 05 pass.
- Finish: two customers and all staff grants through guest cart → activation/merge → topup → confirmation → failed/successful change → pickup/extension → partial return/inspection → release/dispute → refund → support/reconnect. Repeat with disabled commercial operations, unavailable AI and actual isolated Redis outage/recovery. Full gate, query/latency evidence, migration review and independent complete-system pass. Avatar-free booking and organization snapshot preservation remain part of the journey. Deliver the 06 blob/fallback/cache tests and 07 deployment/recovery obligations as unexecuted work where appropriate.
- Carry the slice12 adapter/activation documentation and the [required real-assistant checkpoint](#real-assistant-activation-checkpoint-after-stage-06) into the06/07 handoff: after06 completion, choose/approve provider/model/cost, integrate/test and obtain the owner's website review before07 final documentation/readiness approval. Backend/local fake acceptance does not close this later gate.
- Read: whole idea and architecture/ADRs, Backend prompt, code style, all decisions and reports. New tools: none planned. Implementer + independent reviewer for the complete system and factual handoff. Stop before 06.

### Slice14 bounded execution — 2026-11-23

The owner accepted13 and authorized14 with the §11 light restart, explicitly
requiring small completed checkpoints and a stop until they request continuation.
Entry: clean `main` at `6ca28fcd67caef4b67f2254e50e16e62c7c9f710`; live main
matched and closing CI45230534079 succeeded. [Start](slice-14-start.json).

| Part | Reviewable outcome and acceptance | Stop |
|---|---|---|
|14-A|Connected guest cart → registration/activation → conflicting-cart merge → worker-verified synthetic topup → avatar-free organization booking; Postman, isolation/replay/refusal assertions, local runtime evidence and restart instructions.|After the local checkpoint, before lifecycle continuation.|
|14-B|Continue the same journey through failed/successful changes, preparation/pickup/extension, partial return/inspection, release/dispute/refund and support/reconnect; include the closed-commercial/AI-unavailable/real Redis outage and recovery variants.|After functional journey and its checks.|
|14-C|Complete whole-reference/decision/report reading and final traceability, measure performance/query behavior, finalize OpenAPI/config/Postman and 06/07 obligations; full gate and fresh independent whole-system §6.4 review, fixes and rechecks until PASS.|Before final publication if a separate usage checkpoint is needed.|
|14-D|Only after all acceptance passes: finalize slice14 and FINAL reports, scoped commit/push under continuing authorization, follow CI, verify live ref/clean worktree and deliver Backend.|Before06, unconditionally.|

One implementer owns14-A/B and fixes. A fresh independent reviewer is assigned
in14-C after the completed journey and draft handoff exist; partial14-A is not an
independent-review verdict. No extra builders are needed. Final whole-reference
review remains required even though the pre14 post13 full-system review passed.
No new tool, provider, product decision, live money or deployment is authorized.
Do not create `reports/FINAL.md` as a placeholder: the root reference uses its
existence as the stage-completion marker. Keep partial status in `reports/slice-14.md`.

14-B resumed and locally verified on2026-11-24 at the owner's continuation.
The31514-A fingerprints matched at entry. Connected final proof passed112 requests/
430 checks on338 stable source hashes; booking-only regression passed176 checks.
Same-booking Redis outage/recovery, physical operations, S1/D1/S2/D2 human review,
unknown/matched refund and support reconnect are included. No domain code/policy
changed and no independent14 verdict/publication is claimed. Stop before14-C;
resume from [checkpoint](reports/slice-14-evidence/part-b/checkpoint.json).

14-C is further bounded at the owner's continuing request to avoid usage-limit
interruptions. The owner authorized continuation on2026-11-24;338 saved14-B hashes
matched before editing.14-C1 runs the complete current ten-command local gate,
all01–14 functional journeys and the frozen local oracle/evaluation, with a
reusable implementer runner and stable-source/cleanup evidence. Stop afterward.
14-C2 owns the whole-reference/decision/report audit and final traceability/manual/
OpenAPI/setup handoff;14-C3 owns measured latency/query proof;14-C4 assigns a fresh
independent whole-system §6.4 reviewer, fixes findings and repeats relevant final
acceptance until PASS. Do not count14-C1 as an independent review, final-stage
acceptance or deployment. Only then14-D may finalize/publish the successful slice.

14-C1 completed locally on2026-11-24: all26 commands exit0; ten-command gate with
633 tests per Axes mode,1436 functional assertions across01–14, oracle10 and7/7
local evaluation checks.339 source hashes remained identical throughout. Strict
OpenAPI165 paths/204 operations matches13 semantically; strict audit clean.
PostgreSQL catalog reads confirmed no gate/journey/evaluation database remains.
New [runner/guide](VERIFICATION.md) reproduces the existing checks and identifies
the actor as implementer. Stop before14-C2; final full-reference traceability,
measured performance, complete handoff and fresh independent review still remain.

14-C2 completed locally on2026-11-24. All339 saved C1 sources still match;
a new guarded manual Postman helper starts the existing disposable stack and
supports exact fixture controls without a public API or persistent seeding.
All112 saved requests/367 implementer checks passed through that manual setup;
credentials/files/database were removed. Whole reference/accepted-decision/report
audit, [feature/rule/A1–A17 index](TRACEABILITY.md), [handoff draft](HANDOFF.md),
manual guide and actual schema/API pointers are current. No new product decision,
API, dependency or migration. C3 performance, C4 independent full-system review
and D final report/publication remain: **three main sections**. Stop before C3;
resume with340 saved source fingerprints, not repeated full-reference reading.


14-C3a resumed2026-11-26 and stops **without performance acceptance**. All340 C2
hashes matched at entry.14 focused query tests/mode passed in both attempts;
01–06 passed36 measured targets.07 staff-today C5 missed400ms at468.5ms; a single
EXPLAIN before/after ANALYZE showed lower SQL cost with four unchanged queries,
but the measured repeat still missed at447.73ms.07's harness now ANALYZEs only
its fresh bulk fixture; no app/index/cache/JIT/throttle/target change. No third
blind retry: Backend §8.1 requires a stop while the full cause is unresolved.
All failures and the first misconfigured photo-flag diagnostic are preserved.
08–13 and the new supplemental avatar/settlement runner remain unexecuted.
[Checkpoint](reports/slice-14-evidence/part-c3/checkpoint.json):342 source hashes,
all disposable DB/scratch paths removed, CLI guards/Ruff pass. Next bounded unit:
profile actual authenticated Gunicorn request/query/serialization/queue cost,
resolve07, then finish C3 measurements. Do not count partial evidence as C3 PASS.
Three sections remain: unfinished C3, independent C4/fixes, D publication/delivery.


Latest continuation2026-11-26: owner explicitly authorizes completing C3 and C4,
then **STOP before D** (no FINAL/commit/push/publication/06). One fresh independent
reviewer with `fork_turns=none` audits the whole system; an initial all-context
invocation declined independence and did no review work. No extra builders.
Authenticated HTTP profiling and EXPLAIN identified repeated closure subplans;
a same-statement Exists guard preserves snapshot semantics and has a regression
for new pickup/return closures. IndependentR14-01 repairs catalog money output
strings to match the existing contract, with schema/Postman and bounds/tests.
39 affected tests/mode pass. Attempt04 measures02,03,07–13; previous unaltered
01/04/05/06 measurements remain scoped evidence. Final C3/C4 acceptance pending.

## Acceptance trace

The original [traceability matrices](/home/mohammed/MyFiles/Rentiva/03-architecture/output/16-traceability.md) remain authoritative. These entries allocate proof; current verified status and remaining boundaries are recorded in PROGRESS.md, including the post-09 periodic review.

| Acceptance | Owning execution slice(s) |
|---|---|
| A1 last capacity | 05; repeat after 06–07 |
| A2 A/B allocation and constraint | 03 fixture/constraint; 07 complete preparation |
| A3 mid-transaction rollback | 05 and every new financial transition |
| A4 last balance / failed modification | 05–06; 07 extension |
| A5 same actual transfer | 04 |
| A6 refund sent/unknown/matched | 09 |
| A7 original-source partial cancellation | 06 |
| A8 immutable agreement/current additions | 05–07 |
| A9 private resources and revoked grants | 01, then all new resources |
| A10 assistant output/provider failure | 12 local fake/application proof; real provider integration and owner's website review after06/before07 final documentation/readiness, under the approved checkpoint |
| A11 durable dispatch/recovery | 04–05 persistence; 11 complete recovery |
| A12 real-view receipt and repeated reply | 10 |
| A13 isolated data/commercial environment | 01 onward; full journey 14 |
| A14 revised settlement/independent remainder | 08 |
| A15 server commercial gate | 01 configuration; 02 public store; 04 topups; 05 both confirmation paths; 06–07 new obligations |
| A16 real Redis failure with committed booking/topup | 04–05 failure injection; 11 full isolated proxy/broker/worker exercise; 14 regression evidence |
| A17 deployment/readiness/rollback rehearsal | 07 launch stage; explicit handoff in 14 |
| A-01R accepted avatar amendment | 01 Backend; 05/14 no-photo booking; 06 frontend stage rendering/cache/logout |

The product-feature trace is split across 02 (browse/search/compare/public content), 03 (cart/packages/calendar), 01/03/05 (identity/contact/organization), 04/09 (topup/ledger/refund), 05–08 (rental lifecycle/policies), 07/13 (portals/reports), 10–11 (support/channels), 12–13 (assistant/languages/cache contract). No marketplace, multi-company tenancy, delivery service, automatic claim decision or user-to-user transfer enters this plan.

## Review cadence and restart

Full idea/system reviews occur after **03, 06, 09 and 12**, additionally after **13 before final 14**. Review the complete system after 10 as well, when architecture group 6 has fully closed. Read the full idea/accepted decisions, all architecture and ADRs, code style and Backend prompt. The independent reviewer verifies the whole system at those checkpoints. Update feature status, eight governing-rule test references, remaining work and every deviation in `PROGRESS.md`; the next report includes a five-line review summary.

At a new session or context compaction, use Backend §11's light restart: progress → plan → current slice's reading set → architecture-change log → current Git/work state and last reports/review. Do not restart completed phases. Record each later slice's clean baseline SHA or explicit scoped snapshot/diff immediately before its authorized work, preserving unrelated owner work. The owner explicitly requested resuming unfinished slice 01 after the session limit; its local changes were preserved. `/root/slice01_review_resumed` continues independent review after the original review agent became unavailable; both identities and their actual results belong in the slice report.

| Slice | Start reference | Status |
|---|---|---|
| 01 | `66aca8d0332da2dd6417b6407fce5e7f58373350`; runtime clean, preparation docs preserved in `slice-01-start.json` | Complete/published 2026-11-08; local/independent/CI pass; code `2b9dc6d`, publication evidence in PUBLICATION.md; stop before 02 |
| 02 | [`593152f96546075f99cc549b04f7d8971e1abf6b`](slice-02-start.json); clean local and live remote main | Complete/published 2026-11-09; local, independent and GitHub CI passed. Code `c346761`; see publication evidence. |
| 03 | [`4af3e778ea091dd8339807121e8113ab754807f3`](slice-03-start.json); clean local and live remote main | Complete, published and accepted by the owner on 2026-11-09. Local, independent, periodic and CI checks passed. Code `6efd84d`; see [publication](PUBLICATION.md#slice-03). |
| 04 | [`89f400f7d1eb2e8e60d4b4d53e24287c6a21cbb5`](slice-04-start.json); local and live remote main match; five approved handoff edits present | Complete, published and accepted by the owner on 2026-11-10. Local, independent and CI checks passed. Code `dc4bd28`. [Publication](PUBLICATION.md#slice-04). |
| 05 | [`38e721ba7db1bf5188171fbdedeb07b9d085565a`](slice-05-start.json); clean local and live remote main | Complete and published 2026-11-10 at `a5aef78`. Local, independent and GitHub CI checks passed. [Publication](PUBLICATION.md#slice-05). |
| 06 | [`14b75bc5631bda23f734c58d2b7fb7ee58fab617`](slice-06-start.json); clean local and live remote main | Complete, published at `72b6199`, and accepted by the owner on 2026-11-10. Local, independent, periodic and GitHub CI passed. See [publication](PUBLICATION.md#slice-06). |
| 07 | [`489e7fd2945a72451e9bf5dd83415ca1134faed5`](slice-07-start.json); clean local and live remote main, passing closing CI | Complete and published 2026-11-11 at `2fd5477`. Local and independent gates passed with 351 tests per mode; runtime passed 64 checks and performance targets. GitHub CI passed. See [publication](PUBLICATION.md#slice-07). |
| 08 | [`0c7f4b71bd7e40659b10e14f435bc0656a31c4d7`](slice-08-start.json); clean local and live remote main | Complete and published 2026-11-12 at `b6b19d4`, accepted by the owner on 2026-11-13. Full local gate and independent review passed with 376 tests per mode. Local/independent runtime passed 65 checks and all performance targets. GitHub CI passed. See [publication](PUBLICATION.md#slice-08). |
| 09 | [`9a7f788`](slice-09-start.json); live main/CI verified, four approved handoff diffs preserved | Complete, published and accepted by the owner on 2026-11-13. Local/independent/periodic acceptance: 421 tests per mode, 153 runtime checks and 12 performance measurements. Code `7447af5`; closing `559bb86` matched live main and passed CI 43406399007. Evidence in PUBLICATION.md. |
| 10 | [`559bb86`](slice-10-start.json); live main/CI verified, four approved handoff diffs preserved | Complete/published 2026-11-14 at `2a8e756`, closing metadata `539bb00`; accepted by the owner on 2026-11-14. Local/independent/CI gates passed with 460 tests per mode; both reviews passed, all twelve findings closed. CI passed all ten journeys (693 checks). 11 policies subsequently approved; its handoff is prepared, implementation remains stopped. |
| 11 | [`539bb00`](slice-11-start.json); live main and closing CI verified 2026-11-16; four approved handoff diffs preserved | Complete/published and accepted by the owner on 2026-11-16. Independent review passed, all 15 findings closed; both gates519 tests/mode, local runtime118/12, independent138/12. Code `ffd0d3a`; closing `9b655fa` and CI43891984632 passed. [Publication](PUBLICATION.md#slice-11-current-session). The subsequent local-only12 start/resumption is recorded below. |
| 12 | [slice-12-start.json](slice-12-start.json); main `9b655fa`, live ref and CI verified; five saved handoff edits preserved | Resumed by owner 2026-11-21. Implementation, all three gates605/mode,903 journey checks and both measured runtimes360/5 passed. Final independent slice4 and periodic01–12 reviews PASS; four errors/two quality findings closed. Published code `c4cfb7b`; CI44913563470 passed605/mode,903 journeys and local evaluation. Documentation-only closing ref/CI checked at delivery; stop before13 for owner review. External provider untested. |
| 13 | [slice-13-start.json](slice-13-start.json); clean local/live main `4c16f0d`, successful closing CI | Published2026-11-23 at `cde2a06`; slice and full-system reviews PASS. Three633-test/mode gates;1006 journeys;119/119/152 sequential runtime checks and8 targets each. Code CI45227945884 passed; closing metadata CI/live ref verified at delivery; stop before14. |
| 14 | [slice-14-start.json](slice-14-start.json); clean local/live main `6ca28fc`, closing CI45230534079 success |14-A/B and14-C1 locally verified through2026-11-24: gate633/mode, all01–14 journeys1436 checks, oracle10/local evaluation7/7,339 stable sources. 14-C2 reference/contracts/manual handoff complete; manual112/367.14-C3 measured99 targets;07 repaired without changing400ms target. Independent execution:gate10/10/635 per Axes mode,1436 journeys,99 targets,manual112/374,runserver112/433,342 stable sources. Owner pause resumed2026-11-26; final C4/whole01–14 independent verdict PASS, both findings closed. D authorized2026-11-26 and complete: code0373c17 published to private main; CI45878651697 passed635/mode and1436 journeys. FINAL/handoff delivered; closing metadata CI/live ref checked at delivery. STOPbefore05-ux-ui/06. |

## Performance targets and method

Local acceptance targets approved with this plan; these are not measured results, time estimates or production SLAs. Use one documented fixed fixture as its models become available: 3 sectors, 30 categories, 300 models, 1,500 units, 30 packages, 500 test customers, 5,000 bookings with intersecting dates, 20,000 ledger entries, 100 conversations/10,000 messages. Slice 01 uses 500 test accounts; future domain fixtures do not yet exist. Record hardware, versions, dataset generator/seed, query counts, p50/p95 and concurrency. No real customers or balances.

Measure 20 warm-up plus 100 requests per route at concurrency 1 and 5 in an isolated local process with a real PostgreSQL; exclude live-provider time, but report it separately when an approved integration is tested. Latency checks are a recorded benchmark, not flaky unit-test wall-clock assertions.

| Route/action class | Approved local p95 target |
|---|---|
| Private account/status/inbox/support message page/wallet page | ≤250 ms |
| Catalog search/comparison and staff day/calendar summaries | ≤400 ms |
| Quote/availability/preview, within reviewed duration/horizon limits | ≤800 ms |
| Confirmation/change/topup approval/refund/settlement commit | ≤1,000 ms excluding separately reported lock wait |
| File metadata/link/clear | ≤250 ms; report actual upload/worker/decode/download timings separately |

Compare query counts with page size and fixture growth; bounded batch relation/availability queries are allowed, N+1 is not. Use fixed page limits (`PAGE_SIZE=10` initially), explicit ordering and `assertNumQueries` on critical routes. Measure before adding cache/indexes; inspect query plans for search/capacity. Fail safe and keep choices if the allocation search budget is exhausted; budgets and largest test horizon need O-01 review. Do not silently relax a missed target: diagnose and report it before slice approval.

## Choices needed before their dependent work

The isolated approvals below resolve only their stated slice prerequisites. O-01–O-05 remain open for production and later owning slices as listed. Accepted language/session/avatar/account-field decisions remain settled.

Non-blocking CI maintenance for slice 02 preparation: successful publication runs reported GitHub's Node20 deprecation notice for the inherited `actions/checkout@v4` and `actions/setup-python@v5`, which the runner executes on Node24, plus the `ubuntu-latest` image transition notice. Review supported action versions and runner compatibility during 02's CI work; preserve all checks and validate any update. These are platform maintenance notices, not a product architecture decision or a blocker to starting 02. No action/runtime version was changed during slice-01 publication.

| Choice | Recommendation for review | Blocks |
|---|---|---|
| First-slice file policy | Keep accepted image types/10 MiB/50M pixels/512 px. Approved initial values (2026-11-08): 5-minute application download references and a 24-hour quarantine/unlinked-avatar grace interval. Reject non-image purposes until their own policy is reviewed. Never delete retained evidence through the avatar cleanup path. | Resolved for 01; no production evidence-retention duration is inferred |
| First-slice access values | Approved initial values (2026-11-08): 24-hour single-use staff invitations bound to email, and file upload scope `10/min` alongside existing limits. Retain existing auth throttles/JWT lifetimes; tighten only with measured cause. | Resolved and implemented in 01 |
| O-01 | The owner approved [isolated development, test and presentation values](ARCHITECTURE-CHANGES.md#2026-11-09--slice-02-accepted-and-slice-03-settings-approved) for HQ timezone, currency/minor-unit exponent, workdays/holidays, duration/horizon and feasibility budgets. Production values remain open. | Calendar/quotes in 03, money in 04, commercial opening |
| O-02 | [Transfer proof](ARCHITECTURE-CHANGES.md#2026-11-09--slice-03-accepted-and-slice-04-proof-policy-approved), [inspection photos](ARCHITECTURE-CHANGES.md#2026-11-10--slice-06-accepted-and-slice-07-pickup-and-evidence-policies-approved) and S09-D2/D3 remain approved. [S10-D1/D2](#slice-10-decisions-approved-on-2026-11-13) settle isolated support image limits, retention and account-closure minimization. Production evidence/retention and PDF inspection remain open. | Isolated 10 evidence work complete and accepted; production/PDF choices remain open |
| Financial channel scope | Synthetic transfer identity/manual matching remain approved for 04. S09-D1 settles verified original-payee destinations and fresh consent for isolated 09, approved on 2026-11-13. Live institution and channel-specific requirements remain open. | Isolated 09 policy prerequisite resolved; live matching/refunds remain separate |
| O-04 | [S10-D3/D4](#slice-10-decisions-approved-on-2026-11-13) and Arabic fallback/account language remain approved. [Approved S11-D1/D2](#slice-11-decisions-approved-on-2026-11-14) settle isolated pickup/return/claim timings and channel preferences; production schedules remain open. | Isolated 11 implemented, published and accepted; production timings remain open |
| O-05 | [S11-D2/D3/D4](#slice-11-decisions-approved-on-2026-11-14) settle isolated delivery recovery. [S12-D1–D5](#slice-12-decisions-approved-on-2026-11-16--local-only) settle local assistant usage/privacy/fake evaluation only. Every external-provider connection/paid use needs later independent approval; no model/provider/settings/prices/spend are selected. Storage/live channels/Push retain their own decisions. | Local12 complete/published/accepted; external selection, budgets and activation remain deferred |
| Stage 05 Git | Owner authorized automatic scoped commit/push to the existing private main after each successful slice, continuing across sessions. Verify remote and CI; stop before the next slice. | Resolved for all stage 05 slice publications |

The owner approved the `10/min` per-account confirmation scope for slice 05 and
the `5/min` per-account assistant scope for local-only12 under S12-D2. Preserve
independent Nginx controls. A local fixture value is not a commercial policy.
Missing/incomplete commercial configuration must fail closed throughout.

## First-slice tool cards

No new Python dependency is proposed or installed during preparation. These cards explain unfamiliar uses of tools already present. Versions/licenses are from installed metadata and the approved architecture; versions for any later addition must be checked again at its checkpoint.

### Private storage and expiring application file references — Django 6.0.8 / Pillow 13.0.0

- What: Django's storage/signing facilities plus the existing Pillow validator and Celery 5.6.3 worker form one purpose-scoped private file lifecycle.
- Why: architecture `05`, ADR-005 and A-01R require verified bytes, ready/owner/purpose checks and revocable downloads.
- Why the old pattern is insufficient: an ordinary public `ImageField.url` and default-image seeding do not apply current account authorization or evidence retention.
- Rejected alternative: a separate avatar uploader or direct signed object-storage URL. They duplicate validation or bypass the application authorization check. Use the local private storage boundary first.
- Where/review: `files` models/services/validators/tasks and download view; accounts link service/serializer/admin. Inspect status transitions, expiring reference validation and two-account/storage-failure tests.
- License: Django BSD-3-Clause; Pillow MIT-CMU; Celery BSD-3-Clause. All are already pinned.
- Small lesson: replacing a photo means upload → verify → link. An upload timeout leaves the old profile reference. A signed reference names a file until expiry; a fresh Bearer/ownership check still controls every download. The frontend fetches bytes with authentication and builds a temporary blob URL in 06.

### Shared PostgreSQL authorization/configuration locks — PostgreSQL 16 CI / 18.6 local, Django 6.0.8

- What: a shared row lock for a sensitive action and an exclusive lock for revocation/configuration changes establish a defined ordering between those actions.
- Why: the approved access/commercial-gate contracts require grants/current operating state to be checked again under lock, including existing JWT sessions and internal callers.
- Why an ordinary read is insufficient: permission may be revoked after a view reads it and before its service writes. JWT claims and cache are not the authority.
- Rejected alternative: process/Redis locks or serializing the whole product. They do not replace the shared PostgreSQL boundary defined by the architecture.
- Where/review: small explicitly named account/configuration service helpers, inside the domain transaction. Use parameterized SQL only where the ORM does not expose the required shared lock; keep the full lock order visible. Test revocation/version change racing with the sensitive action using two real connections.
- License: PostgreSQL license, Django BSD-3-Clause; no new package or extension in 01. The `btree_gist` card/migration comes before 03.
- Small lesson: if revocation wins the write lock first, the next protected action reads the revoked grant and refuses. If the action already holds its shared lock, revocation waits for that bounded transaction. A later request must reread the grant; holding an old access token cannot restore it.

**Historical handoff checkpoint (before the subsequent 09 start instruction).** The owner accepted 08 and approved the full isolated S09-D1/D2/D3 policies on 2026-11-13. Closing main `9a7f788` and its GitHub CI were verified before the local documentation handoff. Those four local updates are preserved in the 09 starting evidence and included in its successful publication. See the [handoff](PROGRESS.md#slice-09-handoff), [approval](ARCHITECTURE-CHANGES.md#2026-11-13--slice-08-accepted-and-isolated-slice-09-policies-approved), [08 report](reports/slice-08.md) and [publication](PUBLICATION.md#slice-08).


### Slice 09 execution on 2026-11-13

Owner authorized the §11 light restart, implementation and delivery. Acceptance:
(1) verified versioned original-payee destinations and per-source held refunds,
(2) attempt-first manual sent/unknown/matched protocol with one financial effect,
(3) atomic closure/minimization with protected history and revoked credentials,
(4) full gate, isolated Postman/worker/performance verification, independent §6.4
review and the full-system periodic review due after 09. The implementer owns
all production edits; one fresh independent reviewer reads the full reference,
checks this slice and all prior slices, reruns the gate/runtime, and verifies the
report. New providers and production retention remain outside this scope.

### Slice 12 execution — 2026-11-17

Start: [snapshot](slice-12-start.json), preserving the five authorized handoff edits. Acceptance proceeds through bounded read tools/output validation, atomic local accounting/privacy, frozen evaluation and real isolated HTTP/worker/Postman/performance checks, then the full ten-command gate, independent §6.4 review and distinct periodic full-system review. No provider connection, new dependency or deployment.

The main implementer owns adapter/tools/API/integration/docs. `/root/s12_accounting` owns isolated accounting, identities, retention and their PostgreSQL tests. `/root/s12_evaluation` owns the frozen synthetic fixtures, independent expected outcomes and search/local evaluation harness; expectations never enter the fake. Separate reviewers will inspect the finished slice and full system without reviewing code they authored. This split isolates two substantial independent concerns without concurrent edits to the same files. Risks: quota/cleanup races, stale catalog validation, unknown usage reservations and misleading fake-evaluation claims. A failure blocks closure until resolved. The existing after06/before07 real-activation checkpoint remains open.


Slice12 resumed after the usage-limit interruption under the owner's explicit
2026-11-17 instruction. Existing source/evidence and the five saved handoff edits
were retained. `/root/s12_deadline_resume` owns the accounting deadline repair;
`/root/s12_review_resumed` replaces the interrupted slice reviewer and
`/root/s12_system_resumed` replaces the interrupted periodic reviewer. Neither
replacement reviewer authored production code. Earlier partial reviews are
retained and cannot constitute a pass. Source, gate/runtime and review results
must be reverified on the final checkpoint before publication.


### Slice12 second resumption — 2026-11-21

The owner explicitly resumed after the second usage-limit interruption and asked
for a complete audit of construction, source state and actual results before
completion. Source/evidence and the five saved handoff edits remain preserved.
The main implementer audits all current code and repeats the full gate. Fresh
independent `/root/s12_review_final` and `/root/s12_system_final` reviewers repeat
§6.4 and the distinct full-system periodic review respectively; neither authored
production code. Earlier incomplete review/gate checkpoints are not approvals.
Use unique disposable databases and serialize measured runtime windows. Publish
only after actual final-source checks and both reviews pass, then verify CI;
stop before13. Local-only S12-D1–D5 and the after06/before07 real-provider gate
remain unchanged.


### Owner-requested pause — 2026-11-21

The owner explicitly requested stopping because the five-hour usage window was
nearly exhausted, then continuing only on a later instruction. Implementation
and all implementer/independent gates passed; both independent measured12 runs
passed360 checks/5 targets. Final report review/verdicts and scoped publication/
remote CI remain. [PROGRESS current checkpoint](PROGRESS.md)
records the exact resume sequence. Preserve all changes/evidence; no new work,
commit or push during this pause. Real-provider and stop-before13 boundaries stay.


### Closure resumed after the owner pause — 2026-11-21

The owner explicitly said “أكمل الشريحة12 من نقطة التوقف”. All301 source hashes
from the completed gate and the saved handoff patch match. `/root/s12_slice_closure`
completes the independent report/verdict handoff and `/root/s12_system_closure`
completes the periodic review's manual DB/runserver checks and report/verdict.
They authored no production code and must distinguish their new checks from
completed earlier independent evidence. Repeat a completed gate only for source
drift or a material new issue, not Markdown changes. Then publish/verify CI under
the standing private-main authorization and stop before13; no provider/deployment.

Both closure reviewers issued PASS on2026-11-21 after source/report verification.
The system continuation additionally passed68 real-server checks and the exact
manual DB guide, confirmed cleanup and a20.034s injected lock refusal without
writes. Four errors and two quality findings are closed. Final source seal315
includes the unchanged301 gate sources. Remaining publication/CI follows the
standing authorization; stop before13.

### Slice12 reviewed publication — 2026-11-21

Code `c4cfb7bd427b72194404350223c999bcc8858358` is on private main;
CI44913563470 passed605 tests per mode,903 functional journey checks,10 oracle
tests and the required local evaluation. All315 sealed sources match the
committed tree. The five saved handoff edits are included. The documentation-only
closing commit records actual publication results; verify its live ref and CI
before delivery. Stop before13 for owner review. No provider or deployment.

### Slice13 resumption —2026-11-23

The owner resumed the safe pause with “اكمل”. Keep the existing source edits and
failed/interrupted evidence. Fresh gates and independent review continuations
remain required, then measured13 in non-overlapping windows. Do not widen the
250/400/500ms targets or count partial/source-drift gates as closure. Continue
standing successful-slice publication and stop before14. No new product decision.

Slice13 closure verification repairs retain all product policies: typed paginated
OpenAPI metadata/page/date parameters, translated success/cart problem display,
UTC-bucket-bounded quota12 verification, and HQ-local fixture date bounds with
explicit measured booking/ledger row-count checks. The last item includes seed
intervals crossing midnight; a report/export cannot pass a benchmark on empty data.
Final independent gates/runtimes remain required on this source.


## Owner pause2026-11-26 — before final C4 verdict

Owner stopped the session because their usage allowance ended. STOP until an
explicit continuation. Independent gate10/10/635 per Axes mode,99 measured targets,
1436 journeys and manual112/374/runserver112/433 passed with342 stable sources.
Reviewer confirms final C4 verdict/report has not yet been issued; final evidence/
source/schema/cleanup summary remains. Preserve all results and failures. Resume
from [pause](reports/slice-14-evidence/part-c4/pause.json), compare342 saved hashes
and reviewer pause state, finish only the pending C4 audit/report. Do not replay
accepted checks solely for resumption. D/FINAL/commit/push/publication/UX/06 remain
unstarted and outside this continuation scope.


## Historical resumption2026-11-26 — final C4 audit only

Owner resumed after the usage-limit pause. All342 pause fingerprints and baseline
HEAD match, so the original independent reviewer resumes its report/document
truth audit with existing complete execution, not a repeated heavy run. Current
HANDOFF/TRACEABILITY/VERIFICATION/report14 distinguish historical C1/C2 and failed
implementer audits from the completed independent gate10/10/635 per mode/strict
audit,99 measured targets and1436 journeys. Close verified findings and write the
actual independent final verdict. Stop beforeD/FINAL/commit/push/publication/
design/06 under the owner's unchanged scope.


## Historical closure2026-11-26 — C3/C4 PASS, STOP before D

The original independent reviewer completed the final document/evidence audit
and issued PASS for Backend01–14 within approved isolated scope. R14-01/error
and R14-02/quality are closed; no critical/error/quality finding remains. Saved
342 source hashes match the actual gate10/10/635 per mode,1436 journeys and99
measurements, manual112/374/runserver112/433. Resumption did not replay accepted
heavy checks. See [review](reviews/slice-14-review-1.md) and the current
[checkpoint](reports/slice-14-evidence/part-c4/checkpoint.json). OnlyD remains,
explicitly unstarted: no FINAL/commit/push/CI publication/design/06/provider/launch.
Await owner continuation; next session resumes lightly and verifies actual drift,
not a fresh rebuild or rerun solely because the session changed.


## Final Backend delivery —2026-11-26

The owner subsequently authorized the last part14-D. All342 accepted sources
match publication code0373c17. Ordinary push preserved existing private main and
Git identity. CI45878651697 passed every step,635 tests/mode,1436 journey checks,
oracle10/local evaluation/strict audit/schema. The full [FINAL](reports/FINAL.md)
and [handoff](HANDOFF.md) deliver all required scope, tools, deviations, baseline
169→635 and future06/07 obligations. Independent final-report check found no
material issue. Closing metadata changes documentation/evidence only; its own
CI, live main and clean worktree are checked at delivery. Backend05 is complete
within the approved isolated scope. Stop before05-ux-ui/06 and await owner
assignment. After06/before final07 readiness, real-assistant approval/integration/
evaluation remains required; no production, provider or commercial activation.


## NEED-001 — catalog card image follow-up, 2026-11-27

Owner explicitly approved a product card image in the catalog list for home,
search and category cards, including the simplest existing-image implementation,
absence/publication/permission handling, contracts/examples/docs and the reference
BACKEND-NEEDS.md result. Independent review, scoped commit/push and CI follow-up
are explicitly authorized. No campaign system, variants, design or frontend.
Start: clean main8346dff568b5b12cd9c96a915bab118556c32f8c (635 tests/mode).

Reading: CODE-STYLE, current PROGRESS/HANDOFF/FRONTEND-CONTRACT, architecture
02-access-and-security,03-data-model,05-files-and-storage,12-search-ai-i18n-pwa,
13-frontend-contract (affected sections), idea/decisions and existing image
amendments in ARCHITECTURE-CHANGES. This additive post-delivery change does not
reopen the completed01–14 full-system review or start UX/UI.

Implementation/acceptance checkpoints:
1. Reuse existing normalized public images: read-only nullable `card_image` with
   `{position, labels, url}`; first READY catalog-purpose linked image ordered by
   position/pk. No image gives null. Parent publication/category/sector and public
   image endpoint checks remain authoritative; no private previews/storage keys.
   Select metadata in the parent's SQL snapshot, bounded queries, no migration,
   new dependency, resized asset or independently managed cover flag.
2. Regression tests: image order/absence, non-ready/wrong-purpose/private/unlinked
   exclusions, publication changes and old URL/ETag revocation, same-statement
   snapshot safety and fixed list query count; detail/comparison compatibility.
   Update strict OpenAPI/Postman examples and connected curl/worker checks;
   measure affected catalog/search/comparison C1/C5 against existing400ms target.
3. Implementer full ten-command gate plus affected actual HTTP/worker/benchmark
   flow. One independent reviewer starts with fork_turns:none, reads sources,
   scope/diff and the exact Backend §6.4 protocol, runs its own full gate and
   affected real-server/Postman/benchmark checks, audits the draft report. Main
   agent builds/fixes; reviewer writes tests/review evidence only. One reviewer
   suffices for this small shared-serializer/query extension. Avoid simultaneous
   measured/heavy test windows. No periodic whole-reference audit is due.
4. Close findings, record actual verification and NEED-001/handoff result, scoped
   ordinary main commit/push to existing private origin and monitor CI. Stop
   before design/Frontend. Historical FINAL/C4 runs stay clearly historical;
   current follow-up report/contract supersedes their source-count checkpoint.

Reports: reports/need-001.md, reviews/need-001-review-1.md;
evidence: reports/need-001-evidence/, reviews/need-001-review-1-evidence/.


NEED-001 local acceptance: implementer finalgate-02 PASS10/10/639 per mode,
runtime76 checks/4 targets; fresh-context reviewer
`/root/need001_independent_review` PASS with own10-command gate/639 per mode,
Gunicorn80/4 and runserver80, unchanged342 source hashes, strict audit/schema
and cleanup. RNEED-01 report interview notes closed; no material finding remains.
Initial stripped-Host URL failures remain failed evidence; only test proxy Host
was corrected, with returned-URL download validation. Current report/publication
record owns the remaining scoped commit/push/CI and UX/UI receipt.


NEED-001 publication/delivery: ordinary main code0930b0a and
[CI46049275855](https://github.com/MohammedAMohsen/Rentiva/actions/runs/46049275855) passed639 tests/mode and all14 journeys/1444
checks plus oracle/local evaluation/strict audit/schema. NEED-001 reference row
and the UX/UI contract/handoff are updated;02/03 remain unapproved. Closing
metadata is documentation/evidence only; its own CI/live main/clean status is
checked at delivery. Stop before design/Frontend and await owner assignment.
