# Backend traceability — completed Stage05

Initial audit2026-11-24; current evidence updated2026-11-26. The read-only [idea](/home/mohammed/MyFiles/Rentiva/01-idea/Rentiva-Idea-Prompt.md),
[decisions](/home/mohammed/MyFiles/Rentiva/01-idea/DECISIONS.md),
[architecture matrices](/home/mohammed/MyFiles/Rentiva/03-architecture/output/16-traceability.md)
and approved amendments in [ARCHITECTURE-CHANGES](ARCHITECTURE-CHANGES.md) govern.
[BUILD-PLAN](BUILD-PLAN.md) retains the detailed accepted policy text. The read
manifest is [reading.json](reports/slice-14-evidence/part-c2/reading.json).

This is the implementation/evidence index; [FINAL](reports/FINAL.md) records
Stage05 delivery and [review](reviews/slice-14-review-1.md) owns independent
judgment. Historical C1 ran633 tests per Axes mode and1436 assertions. Current
independent execution passed635 tests per mode,1436 journey assertions and99
measured targets on342 stable source hashes, plus manual/runserver checks. Test
names below exist in current source; full modules were executed. Historical
reports remain historical. C4 final independent document audit/verdict is PASS;
D code publication and CI passed. [Publication](PUBLICATION.md#slice14) preserves
actual evidence. Stop before05-ux-ui/06; later-stage obligations remain open.

## NEED-001 post-delivery follow-up —2026-11-27

Owner-approved catalog-card projection is additive to the completed01–14 scope.
Current evidence and independent judgment belong to [need-001](reports/need-001.md)
and [its review](reviews/need-001-review-1.md); the original342-source checkpoint
above remains historical. Tests cover eligible order/null, parent visibility,
fixed page query count and concurrent suspension; the existing real-image test
also compares list/gallery and old-URL revocation. Postman30a/30b/33a exercise the
current contract; no new campaign, variant, browser or launch claim is made.

## Current workflow addendum —2026-11-26

IndependentR14-02 identified the later reference workflow update:
[reference README](/home/mohammed/MyFiles/Rentiva/README.md#طريقة-العمل) and
[05-ux-ui index](/home/mohammed/MyFiles/Rentiva/05-ux-ui/README.md) insert UX/UI
between Backend and06. Identity/design decisions are05-ux-ui;06 requires approved
section00, explicit owner assignment and green immutable `releases/<section>/vN/`
packages with verified approval/checksums. See [handoff](HANDOFF.md#design-and-implementation-order).
The feature/API and later06 browser/07 deployment responsibilities below remain;
this index neither starts design nor authorizes06. The owner subsequently
authorized D; code publication and CI passed. Stop before05-ux-ui/06. Original
C2/C1 evidence is historical, not a new gate.

## Corrections verified during14-C3/C4

- Catalog public/staff money output now uses the existing decimal-string field,
  retaining numeric staff-input compatibility and model bounds. Regression:
  `apps.catalog.tests.CatalogTests.test_catalog_and_staff_price_outputs_use_decimal_strings`.
  Public list/detail/comparison, staff reads, preferred string input and invalid
  negative/overflow/fractional values are checked; schema/Postman follow the fix.
- Operations closure risk uses a same-statement Exists guard for an empty table.
  `apps.rentals.test_operations.BookingOperationsTests.test_risk_query_sees_new_pickup_and_return_closures_without_extra_reads`
  proves new pickup/return closures are visible and removal resets the flag with
  one query, without a cached authority read. Existing operations/financial tests
  retain the broader state/locking rules.
- Affected modules passed39 tests per Axes mode. The current local full test runs
  passed635 per mode; the two added cases are behavior regressions, not a coverage
  percentage. Current99 measured targets and independent1436 journeys/manual/
  runserver are in [verification](VERIFICATION.md#current-continuation-through-c4-2026-11-26).
  Independent gate/audit and final C4 verdict passed. Do not infer stage closure
  or D authorization.

## Product features

Paths in this table are relative to `backend/apps/`; API examples share `/api/v1/`.
OpenAPI, rather than illustrative architecture routes, defines exact request fields.
“Implemented” means the Backend contract within approved isolated policy, not a
working browser, live institution or production SLA.

| Idea/reference requirement | Backend status and owning code | Test/runtime evidence and remaining boundary |
|---|---|---|
| §7.1/§9a sectors, models, brands, images, specifications, aliases, search, filters, comparison | Implemented: `catalog/models.py`, `queries.py`, `services.py`, `images.py`; `/catalog/`, `/catalog/compare/` | `catalog/tests.py`, `tests_review.py`; journey02 and frozen12 search evaluation. Search spelling misses remain disclosed in evaluation. |
| §7.2–3/§9b task, package, owned equipment, compatibility, alternatives | Local contract implemented: `assistant/adapter.py`, `tools.py`, `services.py`; essential `catalog.PackageComponent` | `assistant/tests.py`, `test_accounting.py`, `test_concurrency.py`, oracle/evaluation12. Real language/usefulness/repeatability/cost remains the after06 gate. |
| §7.4/§9c guest/account cart, dated choices, explicit conflicting merge, quote | Implemented: `rentals/cart.py`, `cart_cookie.py`, `quotes.py`, `calendar.py`, `availability.py` | `test_cart.py`, `test_capacity.py`; journeys03/14-A. Failure preserves choices; cart/quote are not reservations. |
| §7.5/§9f activation, phone, personal/organization agreement, security | Implemented: `accounts/views.py`, `services.py`; `rentals/quotes.py`, `booking.py` snapshot reviewed contact | Account/security/booking tests;14-A activates, merges and books without avatar; later profile edit preserves organization snapshot. No tenancy/company wallet. |
| A-01R optional private avatar | Backend implemented: `accounts/serializers.py`, `files/services.py` | Account/file tests and journey01/14. Choose/preview/blob/fallback/logout/cache tests belong to06. |
| §9d inclusive local days, work calendar, price vs occupancy, inspection buffer | Implemented: `rentals/calendar.py`, `availability.py`, `quotes.py`; immutable operating/price versions | Calendar/capacity tests and journeys03/05–07; local USD/Asia/Gaza policy only. |
| §7.6/§11 proof, matching, duplicate transfer, approval/reject/correction | Implemented: `wallet/services.py`, `ledger.py`, `files/transfer_images.py` | Wallet/concurrency/review tests, journeys04/14-A. Synthetic manual identity, no bank connection. |
| §7.7/IDEA-07 customer confirmation including phone quote | Implemented: `rentals/booking.py`; `/staff/quotes/`, `/bookings/` | `test_booking.py`; journeys05/14. Staff prepare a quote, owner confirms; no chat/employee financial shortcut. |
| §7.8/§9e amendment, cancellation, company inability, saved first cancelled day, no-show | Implemented: `changes.py`, `change_plan.py`, `cancellation.py`, `wallet/booking_adjustments.py` | `test_changes.py`, `test_cancellation.py`; journeys06/14-B1. Essential-component loss refunds the whole booking; failed change retains original. |
| §9g/IDEA-02/09 physical units, maintenance, preparation without harming other commitments | Implemented: `rentals/operations.py`, `services.py`, range constraint | `test_capacity.py`, `test_operations.py`, `tests_review.py`; journeys07/14-B1. Same-model alternative requires capacity check; changed model requires reviewed agreement. |
| §7.9/IDEA-08 pickup name/code, acknowledgment, extension | Implemented: `rentals/pickup.py`, `extension.py` | `test_operations.py`;07/14-B1. Visual ID event only when required, no ID image/number collection. |
| §7.10/§11 unit return, inspection, partial release, late grace and closure union | Implemented: `returns.py`, `inspection_photos.py`, `wallet/settlement_calculation.py` | Operations/settlement tests;07/08/14-B1. Early return has no automatic rent refund. |
| §11/ARCH-OWNER-01 S1/D1/S2/D2, new deadline, human decision, independent remainder | Implemented: `wallet/settlements.py`, `settlement_money.py`, `settlement_models.py` | `test_settlements.py`, `test_settlement_concurrency.py`, `tests_review_settlements.py`;08/14-B2. Timer flags review only; released money is never recaptured automatically. |
| §7.11/ARCH-OWNER-02 source-backed funds and external refund | Implemented: `wallet/ledger.py`, `refunds.py`, `refund_processing.py` | `test_refunds.py`, `test_refund_concurrency.py`;09/14-B2. Unknown keeps frozen attempt/hold until matching; real transfer/channel approval remains later. |
| §9f closure/minimization/history | Implemented within S09-D2/D3: `accounts/closure.py`, `support/retention.py`, file/refund retention | Closure/concurrency/review tests and09. Protected history remains; production retention is unapproved. |
| §9f–g customer/staff portals, old booking choices, reporting/export | Implemented: `accounts/portal.py`, `reports.py`, `rentals/booking_views.py`, `changes.py` | `test_portals.py`, `tests_review_portals.py`, schema tests;06/07/13. Financial aggregates are movements, not profit. Export requires both grants and audit. |
| §7.11/§9h linked support, assignment, internal notes, explicit display, reconnect | Implemented: `support/access.py`, `services.py`, `reads.py`, `attachments.py` | Support tests/concurrency/review,10/14-B3. GET/inbox read never creates message display receipt; polling, no WebSocket dependency. |
| §9i notice/email/reminder, security templates, unknown acceptance/recovery | Implemented local channels: `notifications/dispatch.py`, `eligibility.py`, `reminders.py`, `security.py` | Notifications recovery/security/support/review tests,11/14. Independent PG scanner, six bounded attempts for proven failures only. Accepted ≠ mailbox arrival; Push/live channels remain later. |
| §9 ar/en, HQ/directions/hours, policies/FAQ/guides, privacy reads | Backend implemented: `config/languages.py`, `catalog/content_views.py`, `accounts/operating.py` |13 tests and runtime. Content is explicit published text; no production legal text is invented. Layout/empty/error/accessibility states remain06. |
| §12 PWA/offline/public cache projection | Backend headers/projection implemented: `catalog/content_serializers.py`, `content_views.py`, private middleware |13 snapshot/isolation tests. Browser/SW/install/RTL/private-state/cache-upgrade tests remain06; positive allowlist in [contract](FRONTEND-CONTRACT.md). |
| §11–12 commercial gate, independent booking when AI/Redis fails | Implemented: locked operating state and domain services; `config/readiness.py` | A13/A15/A16 below;14 connected real outage. Site publication/commercial opening remain separate. |
| Infrastructure deployment/restore | Explicitly incomplete in05 | A17 and [07 obligations](HANDOFF.md#stage07-launch-obligations) require actual deployment-script changes and staging/restore rehearsals. |

## Eight governing rules and acceptance cases

All test paths below start at `backend/apps/`. C1's [results](reports/slice-14-evidence/part-c1/attempt-01/results.json)
and [journey summary](reports/slice-14-evidence/part-c1/journey-summary.json) supply
current execution, including default's two inherited Axes skips. Runtime assertions
and Django test counts are different measures, neither a coverage percentage.

| Rule | Acceptance | Named current test / actual runtime |
|---|---|---|
|1 capacity and non-overlap|A1|`rentals/test_booking.py::test_last_unit_is_committed_once`; real PostgreSQL connections.|
|1 capacity and non-overlap|A2|`rentals/test_capacity.py::test_a2_fixing_a_prevents_the_connected_demand_b_preserves_it`, `test_concurrent_overlap_is_rejected_but_history_and_adjacency_are_allowed`; `test_operations.py::test_a2_preparation_preserves_the_other_booking`.|
|2 one transaction|A3|`rentals/test_booking.py::test_a3_failing_after_rent_and_before_deposit_restores_sources`; rolls back booking/rent/deposit/source/notice.|
|2 one transaction|A4|`test_booking.py::test_last_balance_is_committed_once_for_distinct_models`; `test_changes.py::test_failed_change_preserves_booking_capacity_ledger_and_operation_key`; connected14-B1 failed commit.|
|3 documented money|A5|`wallet/test_concurrency.py::test_a5_two_wallets_cannot_credit_one_verified_transfer`; different proof bytes cannot create two credits.|
|3 documented money|A6|`wallet/test_refunds.py::test_a6_two_sources_one_complete_other_unknown_never_resends`; concurrent send/match tests;14-B2 unknown/new-key recovery.|
|3 documented money|A7|`rentals/test_changes.py::test_two_sources_are_restored_to_the_original_allocations_while_closed`; cancellation boundary tests.|
|4 preserved agreement|A8|`test_changes.py::test_added_days_use_current_price_and_late_cancel_uses_first_saved_day`; `test_operations.py::test_partial_return_releases_one_slot_and_extension_preserves_old_terms`;14 original quote after price/profile edit.|
|5 private resources|A9|`accounts/test_concurrency.py::test_revocation_winning_first_refuses_waiting_action`; catalog/file/booking/wallet/support isolation suites;14 other-owner404 and unauthorized approval.|
|6 server decisions|A10 local only|`assistant/tests.py::test_current_price_replaces_fake_price`, `test_invented_unpublished_and_wrong_sector_items_are_rejected`, `test_capacity_is_rechecked_after_fake_work`, `test_fake_failures_fall_back_without_cart_or_money_side_effect`;14 unavailable assistant still books. Real-provider part remains open.|
|7 durable truthful notifications|A11|`notifications/test_recovery.py::test_lost_enqueue_and_lost_queue_are_recovered_without_spending_channel_budget`, `test_started_lease_expiry_is_unknown_and_not_permission_to_send_again`;11 real worker death/recovery and14 scanner recovery.|
|7 truthful display and reply|A12|`support/tests.py::test_fetch_does_not_acknowledge_and_first_display_is_stable`, `test_notice_read_does_not_mean_message_display`;10/14-B3 background fetch/reply replay/cursor recovery.|
|8 isolated operation|A13|Guarded disposable DB/service runners; actual source/cleanup manifests in C1; no ordinary development seeding or external provider/transfer. Browser private cache portion is06.|
|3 versioned settlement money|A14|`wallet/test_settlements.py::test_a14_versions_sources_and_repeated_current_decision`, `test_a14_released_funds_spent_on_another_booking_stay_spent`;14 S1/D1/S2/D2 and uncollected independent50.|
|8 locked commercial gate|A15|`rentals/test_booking.py::test_closed_or_missing_gate_rejects_both_sources_and_internal_entry`; `wallet/tests.py::test_gate_blocks_new_obligations_with_no_rows_and_serves_existing_topup`; races in accounts/wallet;14 closes at new obligations and replay.|
|7 durable event,8 safe degradation|A16|C1 `journeys/slice14/runtime.json`: real Redis stopped during original topup approval/booking confirmation, ready200/health503, independent scanner/worker recovery, no duplicate financial effect;11 tests started/unknown recovery too.|
|Deployment boundary|A17 **07 pending**|No05 deployment/rollback verdict.07 must separate web/ready, dependency health and worker status, rehearse restore/recovery and review inherited deploy script.|
|Accepted account amendment|A-01R|Journey01/file tests and14 avatar-free organization booking prove Backend side;06 renders authenticated blob/fallback and tests session/cache cleanup.|

## Decisions, deviations and open scope

Approved amendments: A-01R; per-agreement organization/contact; stage04 cookie
refresh/CSRF and closure guard; advancing durable event persistence to04; isolated
O-01/proof/pickup policies; cancellation's first cancelled saved day; S09-D1–D3,
S10-D1–D4, S11-D1–D4 and amended **local-only** S12-D1–D5. Their dated approval
sources and limits remain in the owning logs; this matrix grants no extra approval.
Current owning services implement those boundaries. No new product-policy or
architecture deviation was identified by this implementer audit; C4 must check
that independently and may identify defects.

Conceptual `Model`/`Hold`/operation-intent names in the architecture map to current
`EquipmentModel`, source `FundAllocation`/ledger holds and the action-specific
operation records. Do not generate APIs from conceptual diagrams. Booking revision
history is `/bookings/{booking_id}/revisions/`; the original full agreement is
available via its saved `/quotes/{quote_id}/`. There is no booking
`/revisions/1/` detail route. Settlement revision detail is a separate existing API.

O-01–O-05 are resolved only for their approved isolated scope. Production HQ,
institution/reference scope, evidence/retention/backups, live storage/mail,
commercial opening, Push and real-assistant selection/cost remain later decisions.
No marketplace, delivery service, multi-company tenancy, shared organization
wallet, automatic claim decision or transfer between users is added.
