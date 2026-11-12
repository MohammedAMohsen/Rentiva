# Stage 05 progress

Updated 2026-11-12.

## Checkpoint

The owner accepted closure of slice 07 and authorized slice 08 on 2026-11-12. The §11 light restart read the plan, decisions and owning reading set. Local and live remote main were clean at `0c7f4b71bd7e40659b10e14f435bc0656a31c4d7`. [Slice 08 start](slice-08-start.json) records the boundary. Slice 08 is complete and published at `b6b19d4`. The ten-command local gate and [independent review](reviews/slice-08-review-1.md) passed: 376 tests per mode, with two inherited default skips. Both isolated runtime runs passed 65 checks and six performance measurements. [GitHub CI](https://github.com/MohammedAMohsen/Rentiva/actions/runs/43207006136) passed both test modes and all eight isolated runtime exercises. See the [publication record](PUBLICATION.md#slice-08). Stop before 09 for owner review.

The owner accepted slice 04 and authorized slice 05 on 2026-11-10. Slice 04 is published at `dc4bd28`; the local gate, independent review and [GitHub CI](https://github.com/MohammedAMohsen/Rentiva/actions/runs/42777491162) passed. The code checkpoint includes the local O-02 handoff and implements isolated USD wallets and manual top-ups. See the [slice report](reports/slice-04.md) and [publication](PUBLICATION.md#slice-04).

The owner accepted closure of slice 05 and authorized slice 06 on 2026-11-10. Slice 05 is published at `a5aef78`. Local, independent and [GitHub CI](https://github.com/MohammedAMohsen/Rentiva/actions/runs/42791411601) checks passed. The owner approved 10 confirmation requests per minute per account. The [start snapshot](slice-05-start.json), [slice report](reports/slice-05.md), [independent review](reviews/slice-05-review-1.md) and [publication record](PUBLICATION.md#slice-05) preserve the evidence.

Slice 06 began from [clean local and live main](slice-06-start.json) at `14b75bc` after the §11 light restart. The owner clarified [the saved day used for the cancellation fee](ARCHITECTURE-CHANGES.md#2026-11-10--slice-05-accepted-and-saved-cancellation-day-clarified). Reviewed changes, cancellation and no-show passed the [local gate](reports/slice-06-evidence/gate.json), [independent review](reviews/slice-06-review-2.md) and [second periodic system review](#second-periodic-system-review-after-slice-06). The [slice report](reports/slice-06.md) gives the checks and the handoff to 07.

Slice 06 was published at `72b6199` and passed [GitHub CI](https://github.com/MohammedAMohsen/Rentiva/actions/runs/42871844822). See the [publication record](PUBLICATION.md#slice-06). The owner accepted closure and authorized slice 07 on 2026-11-10.

Slice 07 began with the §11 light restart from [clean local and live main](slice-07-start.json) at `489e7fd`, with [passing GitHub CI](https://github.com/MohammedAMohsen/Rentiva/actions/runs/42872707597) on the closing documentation commit. The owner approved the [pickup-code and isolated inspection-evidence policies](ARCHITECTURE-CHANGES.md#2026-11-10--slice-06-accepted-and-slice-07-pickup-and-evidence-policies-approved). Implementation follows the [slice plan](BUILD-PLAN.md#07--preparation-handover-and-partial-returns).

The owner requested resuming the interrupted slice on 2026-11-11. All work was preserved. The resumed review fixed stale condition acknowledgment after a physical return or inventory change and removed timestamp ordering from inspection revision selection. The final [local gate](reports/slice-07-evidence/gate.json) found 351 tests per mode, [runtime](reports/slice-07-evidence/runtime.json) passed 64 checks, and the [independent review](reviews/slice-07-review-1.md) passed with the same test counts and a restored slice-06 booking.

The owner explicitly authorized commit/push of 07 and its CI records in that session. Slice 07 is published at `2fd5477`, with passing [GitHub CI](https://github.com/MohammedAMohsen/Rentiva/actions/runs/42985180319) for both test modes and all seven isolated runtime exercises. The [publication record](PUBLICATION.md#slice-07) preserves the initial commit, the follow-up that included the omitted reviewed quote validation, and the verified source hashes. The owner subsequently accepted 07 and authorized 08 as recorded above.

The owner accepted closure of slice 03 on 2026-11-09 after publication. The full local gate, independent and periodic reviews, and [GitHub CI](https://github.com/MohammedAMohsen/Rentiva/actions/runs/42655612177) passed. Code checkpoint `6efd84d` matched the live remote ref. See [publication](PUBLICATION.md#slice-03) and the [slice report](reports/slice-03.md). The owner authorized slice 04 on 2026-11-10 and asked to publish the local O-02 handoff edits with the successful slice.

The owner accepted the published slice 02 and authorized slice 03 on 2026-11-09. [Slice 03 entry](slice-03-start.json) records the clean local and live remote `main` checkpoint.

The owner accepted slice 01 and authorized slice 02 on 2026-11-09. The worktree was clean and the local and live remote `main` matched `593152f` at [slice 02 entry](slice-02-start.json). Slice 02 passed the complete local gate and independent review, then published to private `main` with successful GitHub CI. See its [report](reports/slice-02.md) for the 241-test modes, 34-request runtime and review results. [PUBLICATION.md](PUBLICATION.md) tracks the remote checkpoint.

The owner approved [CODE-STYLE.md](CODE-STYLE.md), [BUILD-PLAN.md](BUILD-PLAN.md), all 14 slices, the earlier topup event foundation and initial slice-01 policy values on 2026-11-08. **Slice 01 is complete and published, including A-01R, with a clean local gate, independent pass and successful GitHub CI.**

Entry repository was clean `main` at `66aca8d0332da2dd6417b6407fce5e7f58373350`, equal to `origin/main` and the live remote main ref at that checkpoint. The initial completed slice was local/uncommitted under the earlier Git restriction. The owner's follow-up on 2026-11-08 authorizes publication now and automatically after every successful stage 05 slice. Code checkpoint `2b9dc6ddcb19df47df5ac3a0f684e51afce34c94` was pushed and passed GitHub CI; see [PUBLICATION.md](PUBLICATION.md) for immutable evidence and the following metadata-commit convention. Stage 04 documents remain the historical handoff. No deployment or live-provider activation ran.

The [entry gate](BASELINE.md) passed all nine commands with 169 tests in both modes. Preparation link/security/index checks remain historical evidence. The [final slice gate](reports/slice-01-evidence/gate-accepted-final-results.json) passed all ten commands and discovered **219 tests** in both modes: default OK with the original two Axes skips, enabled mode all OK. Ruff, migration drift, both deploy checks, strict OpenAPI, pip check and strict audit pass without exclusions. The initial PyPI timeout is preserved; the complete retry used longer network timeouts and `--strict`, without skipping dependency resolution. [Resumed runtime](reports/slice-01-evidence/runtime-resumed.json) passed 25 functional checks with real isolated PostgreSQL/Redis/Celery/Nginx and removed its database. See the [slice report](reports/slice-01.md) for complete evidence and current review status.

## Slice 04 handoff

- The owner approved the [isolated O-02 transfer proof and synthetic matching rules](ARCHITECTURE-CHANGES.md#2026-11-09--slice-03-accepted-and-slice-04-proof-policy-approved). Use the approved HQ USD configuration. Live-channel selection and retention await the collection institution and its requirements.
- The [slice 04 start snapshot](slice-04-start.json) records the live remote and the five approved O-02 handoff edits. This slice follows Backend §11's light restart and the [slice 04 reading set and acceptance checks](BUILD-PLAN.md#04--wallet-ledger-and-manual-topups).
- Before this documentation update, the local worktree was clean at `89f400f` and matched `origin/main`. The [publication record](PUBLICATION.md#slice-03) preserves the verified code and metadata checkpoints. This handoff changes documentation locally.

## Implemented versus planned

| Product area | State |
|---|---|
| Account/session/private contact, language preference, generic storage boundary/ready | Implemented in 04; rechecked by the entry gate |
| Optional avatar A-01R, private avatar files, staff grants/invitations | Complete in 01. Slice 02 adds catalog images through the same pipeline. Evidence purposes wait for their owning slices. |
| Operating versions/current reference and default-closed flags | Implemented in 01; full commercial action guards wait for 04–07 |
| Public catalog/search/compare, units, packages | Complete in 02, with independent review and GitHub CI |
| Guest/account cart, merge, calendar and quotes | Complete and published in 03; full local, independent, periodic and CI checks passed |
| Wallet, topups, source ledger | Implemented in 04 and published. Isolated proof, current finance grant, one verified credit, source allocations, holds and correction remainder. The [local gate](reports/slice-04-evidence/gate/results.json) and [independent review](reviews/slice-04-review-1.md) passed. |
| Customer/phone confirmation and reviewed organization/contact snapshots | Complete and published in 05. Local gate, runtime, independent review and CI passed. |
| Revisions/cancellation/no-show | Complete and published in 06, including review/commit, company inability and copy at current prices; see the [local guide](SLICE-06-LOCAL.md). |
| Preparation/handover/return/extension | Complete and published in 07 with local, independent and GitHub CI passes. See the [report](reports/slice-07.md) for the physical workflow, source-backed per-unit release, extension and risk list. |
| Settlements, disputes and independent remainder | Complete and published in 08 at `b6b19d4`; full local gate, independent review, local/independent runtime and GitHub CI passed. Versioned claims, source-bound releases/charges/refunds and separate remainders. |
| External refunds/reconciliation/final closure | Not started; 09; closure also needs O-02 |
| Support/receipts/internal notes | Not started; 10 |
| Durable notifications/channels/recovery | 04 commits top-up result, inbox and pending email intent together. Booking reuses them in 05. Dispatch and recovery follow in 11. |
| Assistant | Not started; 12 |
| Portal/report/language/cache-contract completion | Not started; distributed reads then 13 |
| Whole journey/final Backend handoff | Not started; 14 |

## Governing rules

| Rule | Current proof and remaining scope |
|---|---|
| §8.1 capacity | Unit and maintenance lock order is covered by `test_maintenance_waits_for_model_and_rechecks_retired_unit`. Slice 03 adds `test_a2_fixing_a_prevents_the_connected_demand_b_preserves_it`, `test_existing_commitment_with_blocked_fixed_unit_closes_new_capacity` and `test_concurrent_overlap_is_rejected_but_history_and_adjacency_are_allowed`. Confirmation and preparation proof follow in 05/07. |
| §8.2 atomic decisions | Slice 01 tested file and grant/configuration races. Slice 02 adds `test_two_parent_edits_cannot_commit_a_cycle` and `test_two_price_publications_allocate_successive_versions`. Slice 03 adds `test_two_accounts_cannot_both_bind_one_guest_cart` and `test_merge_overflow_keeps_both_sources_until_owner_selects_lines`. Slice 04 adds `test_a5_two_wallets_cannot_credit_one_verified_transfer` and `test_failure_after_ledger_rolls_back_verified_identity_and_notice`. Booking and settlement atomicity continue in 05–09. |
| §8.3 source-backed money | 04 proves FIFO holds, same-source release, one verified top-up and source-capped correction. `test_reconciliation_detects_a_shift_between_sources_with_the_same_wallet_total` checks source-level agreement. Rent charges and external refunds follow in their owning slices. |
| §8.4 immutable agreements | Operating history passed in 01. Slice 02 adds `test_price_versions_immutable_ordered_and_repeated_request`, `test_identical_package_replacement_keeps_current_version` and `test_policy_and_pickup_versions_are_allowlisted_and_closed`. Slice 03 adds `test_quote_keeps_reviewed_pricing_contact_policy_and_package`. Booking revisions and retained price segments follow in 05–07. |
| §8.5 privacy and access | Slice 01 tested private avatar/grant revocation. Slice 02 adds `test_staff_resource_matrix_and_revocation`, `test_catalog_images_require_owner_purpose_current_publication_and_verified_bytes`, and `test_detail_cannot_read_image_linked_after_suspension`. Slice 03 adds `test_guest_cookie_is_private_digest_only_sliding_expiry_and_csrf` and owner-only quote and merge tests. Slice 04 adds `test_finance_roles_and_download_reference_are_rechecked` and owner wallet and case isolation. |
| §8.6 server authority | Slice 01 tested file purpose, grants and account ownership. Slice 02 adds `test_specifications_require_category_type_and_preserve_on_failure` and `test_category_validates_parent_scope_cycle_and_archive`. Slice 03 adds `test_quantity_from_package_and_single_model_share_capacity` and `test_database_timeout_does_not_abort_the_callers_transaction`. Confirmation and assistant proof follow. |
| §8.7 durable outcomes | Committed pending file/invitation rows and ID-only worker recovery tested; 04 writes Event, Notification and Delivery with each top-up result. The isolated HTTP verifier shuts down Redis and verifies one committed credit and one pending delivery. Channel recovery follows in 11. |
| §8.8 isolated operation | Closed flags and readiness from 01. Slice 02 adds a disposable PostgreSQL/Redis/Celery/Nginx Postman exercise for catalog, including public browsing while closed. Slice 03 exercises dated catalog and owner quotes with commercial flags closed, a real expiry worker and an isolated extension restore. Slice 04 proves A15 for top-ups, including rechecking a concurrent close and returning a committed replay after closing. A13 and the booking parts of A15/A16 continue later. |

Concrete foundation cases also include `ReviewFileFailureTests.test_rolled_back_upload_is_removed_after_grace`, `test_transient_source_read_error_remains_retryable`, `test_cleanup_waiting_for_link_preserves_the_committed_reference`, `test_link_waiting_for_cleanup_cannot_reuse_the_deleted_file`, `test_public_status_is_closed_when_configuration_missing_or_incomplete` and `test_commercial_close_winning_first_is_read_after_wait`. These establish the slice-01 parts of A9/A13/A15 and A-01R, not future booking/money acceptance. A17 belongs to launch stage 07.

After each slice record actual feature status and concrete test names/evidence for the affected governing rules. Full idea/system reviews: after 03/06/09/12, after 10 when architecture group 6 closes, and after 13 before final 14.

## Decisions, blockers and next action

- A-01R/account review is settled; it is carried into slice 01 and 06 frontend work. See [ARCHITECTURE-CHANGES.md](ARCHITECTURE-CHANGES.md).
- The 14 slices and earlier topup event foundation were approved on 2026-11-08; no product rule was changed.
- First-slice values/tool cards are approved: download references 5 minutes, orphan/quarantine grace 24 hours, staff invitations 24 hours and upload 10/min. O-01–O-05 remain open in their unresolved parts; the plan lists the slices they block.
- Prior checkpoint: [slice 01](reports/slice-01.md) is published and GitHub CI passed. `/root/slice01_reviewer` produced rounds 1–2 and four reproducing tests; after the interrupted session `/root/slice01_review_resumed` independently reran the 219-test modes, strict audit, real worker/proxy and all 19 Postman paths through curl. [Round 3 passed](reviews/slice-01-review-3.md), with all seven prior findings closed (four errors, three quality; none critical/open). Sources match its 94-file hash manifest. Start reference and preparation hashes are in `slice-01-start.json`.
- The owner approved the [slice 03 configuration and tool card](ARCHITECTURE-CHANGES.md#2026-11-09--slice-02-accepted-and-slice-03-settings-approved) and accepted the published slice. The [slice 04 handoff](#slice-04-handoff) records the next approved scope. Open production and later-slice choices remain in the [build plan](BUILD-PLAN.md#choices-needed-before-their-dependent-work).
- Slice 02 updates the backend CI runner and Node-based actions, keeps the inherited checks and adds the real catalog exercise. The slice report records the chosen versions.

## Persistent independent review authorization — restart instructions

The owner explicitly authorizes subagents for independent review of **every stage 05 slice**, continuing across new sessions and replacement agents. Do not ask for the same authorization again. Choose count/distribution according to the slice, with at least one complete-protocol reviewer. Confirm the actual reviewers can read sources, run commands/tests and write review reports; report tool/access failures accurately. Each slice report identifies every review agent, what they reviewed, actual checks and result. Reviewers may add reproducing tests but never edit production code. If independent review cannot run, notify the owner and arrange a separate session; do not claim completion. Preserve full-system reviews after 03/06/09/12, after 10, and after 13 before 14.

## Persistent publication authorization — restart instructions

The owner's 2026-11-08 follow-up explicitly authorizes committing and pushing **each successful stage 05 slice** directly to the existing private `MohammedAMohsen/Rentiva` `main`, continuing across sessions/agents. This supersedes earlier local-only/no-publication instructions. After the full gate, independent pass and any due comprehensive review, publish only that slice's work, verify remote/CI and report the result without asking again. Preserve identity/history/unrelated work; no force push. Stop before the next slice until the owner requests it. See BUILD-PLAN.md for the complete procedure and PUBLICATION.md for actual publication evidence.

Material architecture proposals still need the owner's decision before implementation; record the recommendation, approval and owning slice in the existing plan/decision log. The [slice 02 tool card](reports/slice-02.md#proposed-tool-for-slice-03) documents the approved slice 03 exclusion constraint and its isolated checks. The approval for isolated 04 evidence and matching is recorded in the decision log. Remaining O-02, O-04 and O-05 choices belong to their owning slices and live operation requires separate approval.

## First periodic system review after slice 03

Compared the product and acceptance matrices with the implemented routes, tests and pending owning slices. The independent review checks this same boundary.

| Product trace | Verified implementation boundary |
|---|---|
| Identity, language, private files, team and grant revocation | Account/session and staff foundations from 04 starter and slices 01–02. A-01R display in frontend stage 06 and booking without an avatar in slice 05 remain scheduled. |
| Published equipment, packages, search and comparison | Slice 02 publishes and archives catalog data and manages unit state and maintenance. Slice 03 adds dated inventory checks. Guided compatibility and AI remain in 12. |
| Cart, local time, agreements | Slice 03 implements guest and account choices, conflict review, organization/contact selection, inclusive local billing and non-binding quote snapshots. Booking review consumption, price segments and confirmation remain in 05–07. |
| Capacity | A2 has a two-unit feasibility fixture and a real exclusion-constraint race. Actual preparation and inspection, A1 final-unit confirmation, changes and late returns remain in 05–07. |
| Money and policy lifecycle | The quote copies policy terms and shows cancellation and late-rate rules. Source ledger, topup review, holds, policy transitions, settlements, refunds and closure remain in 04–09, including A3–A8 and A14. |
| Portals, support and notices | Private account/settings/catalog reads exist. Assignment, receipts, reports and durable delivery remain in 04–05 and 10–13, including A11–A12. |
| Isolation and operation | A9 coverage grows with each private resource. A13 has isolated local fixtures and an HTTP path. A15 commercial opening proof, A16 committed action under Redis outage and A17 deployment rehearsal remain with their owning slices/stage. PWA integration remains in 06 frontend. |

Cart limits preserve both sources in pending review when an automatic merge would exceed 100 retained lines. Exact replay returns the same merged state while its revision remains current. Later edits return a conflict and a refreshed preview. These bounds and the staged capacity UUID references are implementation details within the approved design. The booking reference becomes a foreign key when slice 05 introduces `Booking`.

## Slice 05 verification

The booking slice covers the capacity and balance races in `test_last_unit_is_committed_once` and `test_last_balance_is_committed_once_for_distinct_models`. `test_a3_failing_after_rent_and_before_deposit_restores_sources` and `test_failure_after_wallet_rolls_back_every_write_and_key_can_retry` verify atomicity at two failure points. The reviewed snapshot and source links are covered by `test_confirm_funds_oldest_first_and_keeps_the_reviewed_agreement`. `test_retry_lookup_conflict_and_private_reads` and `test_phone_quote_is_owner_only_and_staff_never_confirms_it` verify recovery and resource isolation. `test_changed_price_policy_or_expired_quote_requires_review` covers server authority over revised terms. The real [Postman and outage exercise](reports/slice-05-evidence/functional-final.json) checks both confirmation sources while closed, then the committed booking and durable notice during Redis downtime.

## Second periodic system review after slice 06

The [product and acceptance matrices](/home/mohammed/MyFiles/Rentiva/03-architecture/output/16-traceability.md) were traced against the six delivered slices and the remaining plan. These entries describe the Backend checkpoint, including which parts still need proof with their real workflows.

| Product area | State and remaining owner |
|---|---|
| Identity, language preference, private avatar/files, staff access | Account/contact/preferences, optional organization name and private avatar are implemented. Staff grants and resource scoping apply to booking, topup and file actions. Inspection/support evidence enters with 07/10; avatar/cache interaction remains in frontend stage 06. |
| Catalog, sector navigation, specifications, price history, packages and comparison | Published/archived catalog, direct search and compare, model history and packages are implemented. Task suggestions and guided compatibility remain in 12. |
| Cart, dates, HQ calendar and quote | Guest/account cart, explicit merge conflict review, immutable customer/phone quote and separate billing and occupancy periods are implemented. Production calendar values remain O-01. |
| Wallet and agreement lifecycle | Manual synthetic USD topup, original-source ledger, confirmation, reviewed revision, cancellation, company inability and no-show are implemented. External refund and final reconciliation remain 09. Live collection and production evidence retention remain O-02. |
| Capacity, preparation, handover and return | Confirmation and amendments check concurrent availability and preserve active commitments. Physical assignment/replacement, pickup code and acknowledgment, extension after pickup, partial return and inspections remain 07. |
| Late/damage settlement and dispute | No automated early-return refund exists. Per-unit late charges, versioned disputes, finance decisions and independent remainder remain 08, after 07 supplies the physical records. |
| Customer/staff portals, reports and saved choice copy | Owner booking list/detail/revisions, wallet and inbox exist. Copy reuses saved equipment identities and uses current prices in a fresh cart. Operations day/calendar and reports remain 07/13. |
| Support, notices and delivery | Durable event, inbox and channel intent are committed with monetary outcomes. Support, read receipts and assignment remain 10. Reminders, dispatch and channel recovery remain 11. |
| Assistant, public pages, languages and offline/cache behavior | Direct catalog/booking paths have no AI dependency. Assistant evaluation remains 12; API/report and language contract remains 13. Frontend pages, RTL, logout/cache and PWA behavior remain in frontend stage 06. |
| Isolation, readiness and release | Disposable HTTP/worker and database checks exercise 01–06. Commercial flags remain closed by default. The full isolated journey belongs to 14 and the deployment/recovery rehearsal (A17) to launch stage 07. |

| Backend rule | Representative evidence through 06 |
|---|---|
| §8.1 capacity | `test_last_unit_is_committed_once`, `test_same_model_can_keep_short_occupancy_and_add_a_longer_occupancy`, `test_capacity_change_after_preview_leaves_original_active`; actual A/B preparation remains 07. |
| §8.2 atomic decisions | `test_a3_failing_after_rent_and_before_deposit_restores_sources`, `test_failed_change_preserves_booking_capacity_ledger_and_operation_key`, `test_refund_and_revision_roll_back_if_deposit_release_fails`, `test_cancellation_winning_the_lock_produces_one_financial_effect`. The handover-side contender is simulated until 07. |
| §8.3 source-backed money | `test_a5_two_wallets_cannot_credit_one_verified_transfer`, `test_two_sources_are_restored_to_the_original_allocations_while_closed`, `test_topup_keeps_headroom_for_cancelling_an_open_booking`; A6/A14 remain 09/08. |
| §8.4 immutable agreements | `test_confirm_funds_oldest_first_and_keeps_the_reviewed_agreement`, `test_added_days_use_current_price_and_late_cancel_uses_first_saved_day`. Post-handover extension remains 07. |
| §8.5 privacy and access | `test_finance_roles_and_download_reference_are_rechecked`, `test_preview_and_commit_are_owner_scoped`, `test_company_inability_checks_current_grant_and_returns_full_amount`. Support note and receipt isolation remain 10. |
| §8.6 server authority | `test_changed_price_policy_or_expired_quote_requires_review`, `test_fee_boundary_crossed_requires_review`, `test_same_day_new_commitment_is_refused_after_saved_pickup_window`. AI output verification remains 12. |
| §8.7 durable outcomes | The 05 isolated funded confirmation with Redis stopped, plus `test_no_show_uses_local_close_and_is_idempotent_without_an_actor` and the 06 real worker requeue, verify persistent outcome/intent and no duplicate financial effect. Full dispatch recovery remains 11. |
| §8.8 isolated operation | 02 public browsing while closed, 04 top-up refusal, 05 both confirmation refusals and `test_date_move_reprices_and_requires_commercial_gate`; 06 also allows funded reductions while closed. Full isolated journey remains 14. |

The next order remains 07 physical operations, 08 settlements/disputes, 09 external refunds and closure, 10 support, 11 delivery recovery, 12 assistant, 13 portal/contract, and 14 full journey. The first cancelled saved day is the only new policy clarification in 06. Refund headroom is a wallet-owned projection under the existing wallet lock; 07 must release it at actual handover. The revised agreements and durable notice remain in the original transaction boundary. O-01–O-05 remain open only where listed in the [plan](BUILD-PLAN.md#choices-needed-before-their-dependent-work).

## Slice 07 verification

| Rule | Verification added in 07 |
|---|---|
| §8.1 capacity | `test_a2_preparation_preserves_the_other_booking`, the maintenance/swap and confirmation/swap races, and the confirmation/extension race protect connected commitments. |
| §8.2 atomic outcomes | The actual handover races against cancellation and no-show retain one state and financial result. `test_pickup_isolated_visual_id_and_no_partial_effect` checks refusal before a partial handover. |
| §8.3 source-backed money | Per-slot return and clear inspection release the original deposit portions. `test_late_return_keeps_only_affected_deposit_for_review` preserves the deposit for the affected late unit. Runtime reconciles the wallet. |
| §8.4 saved versions | Extension preserves retained price segments. The independent frozen-clock inspection test follows the supersedes chain. Repeated preparation invalidates the earlier acknowledgment even with a frozen clock. |
| §8.5 privacy | Owner/other-customer/staff tests cover operations reads, photo scope, permission revocation and removal of team notes from owner responses. |
| §8.6 server authority | Pickup expiry, replay and failure counters are checked by the service. Preparation captures the unit condition version and refuses a stale acknowledgment after return, inspection or inventory changes. |
| §8.7 durable outcomes | Return replay identifies the existing physical record. The real Celery scan creates one late issue on repeat, and domain outcomes retain their notification intent. |
| §8.8 isolation | The isolated operations verifier uses disposable PostgreSQL, Redis, private files and worker mail. Inspection-photo uploads require the default-disabled isolated setting. |

The [slice report](reports/slice-07.md) records the full gate, runtime and measured performance. Slice 08 builds versioned settlement, objection and financial decision over these saved physical records.

## Slice 08 verification

| Rule | Verification added in 08 |
|---|---|
| §8.1 capacity | Settlements do not allocate units or restore physical readiness. `test_partial_return_settlement_cannot_spend_another_units_deposit` follows a partial return without changing the other allocation. |
| §8.2 atomic outcomes | `test_publication_is_atomic_when_notification_fails` proves rollback. Three real PostgreSQL lock races cover a new revision versus a stale decision, a decision before revision, and repeated current decision. |
| §8.3 source-backed money | A14 covers S1/D1/S2/D2 and spent released funds. Reduced assessments refund original collected allocations. A separate record holds the amount beyond the unit's remaining deposit; no other unit, booking or new top-up funds it. The headroom test preserves later settlement refunds at the bigint limit. |
| §8.4 saved versions | Previous revisions, line facts, calendar version, evidence and original disputes remain readable. A new revision receives a complete local three-workday window; explicit ancestor resolutions are required. |
| §8.5 privacy | Owner, finance, operations and revoked-grant tests cover current/history reads, operation recovery and private evidence downloads. Foreign inspections and all-clear damage claims are refused. |
| §8.6 server authority | Hour/24-hour boundaries and closure union are computed from saved rental facts. The current revision and deadline are reread under the booking lock. The scanner flags human review without deciding or debiting. |
| §8.7 durable outcomes | Publication commits details, evidence references, inbox notification and delivery intent together. Operation keys recover committed publication, dispute and decision results without repeating financial movements. |
| §8.8 isolation | Both implementer and independent reviewer exercised the 20-request Postman flow and real worker in disposable PostgreSQL/Redis/Nginx environments: 65 functional checks each. The local guide confines deadline staging to disposable fixture databases. |

See the [slice 08 report](reports/slice-08.md) for current gate/review/publication status. Slice 09 owns external refund, reconciliation and closure; approved closure/retention and refund-destination policies are required before their dependent work.
