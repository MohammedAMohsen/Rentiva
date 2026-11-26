# Slice14 connected journey and manual Postman guide

14-A ends at confirmed booking.14-B continues that same booking through the
physical lifecycle, claims/refund and linked support, with actual Redis recovery.
The complete regression gate/journeys passed locally in14-C1.14-C2 supplies
the consolidated manual setup/contracts. Performance and independent whole-system
acceptance are recorded in the current PROGRESS/VERIFICATION and independent
review; C4 final document verdict is PASS. D publication and code CI passed;
[FINAL](reports/FINAL.md) records Backend closure within the isolated scope.
This reproducibility guide itself is not deployment or next-stage authorization.
Do not start06.

## Reproduce14-A

Use the existing local virtual environment, PostgreSQL role with disposable-DB
creation rights, Redis, Nginx and curl. From the repository root:

```bash
backend/.venv/bin/python backend/scripts/verify_slice14.py --functional-only --output /tmp/rentiva14-a/runtime.json
```

The verifier requires the documented local connection (`rentiva_db`, or `ci` in
GitHub Actions). It creates a uniquely named `rentiva_slice14_*` database and runs
migrations there. It never seeds the ordinary development database. A dedicated
Redis port, Nginx proxy, Gunicorn with three workers, Celery worker and temporary
private files are started and removed by the existing isolated runner. A failed
attempt remains `not_passed`; inspect its checks and cleanup flag. No provider,
real transfer, external email or operational deployment is involved.

The command currently requires `--functional-only`: no14-A latency acceptance
is claimed. It forces local assistant availability off, verifies its503 fallback,
and completes ordinary booking afterward. The real-assistant activation gate
remains after06 and before07 final documentation/readiness.

## Postman sequence and captures

The collection's **Slice 14 A — Connected booking journey** folder has43 requests.
The automated command executes them in order through curl, using the same saved
request bodies and expected response fields. All private/live responses must be
`no-store`. The local environment contains empty `journey_*` placeholders only;
never save real access, passwords, CSRF or activation references in Git.

For manual exploration use the [consolidated setup below](#manual-postman-setup).
It seeds the exact03 catalog/calendar fixture and distinct actors in a new
disposable database, starts the real services and keeps them alive while you
send requests. It never seeds the ordinary development database. Use the same
127.0.0.1 hostname throughout.

| Requests | Actions and values to copy |
|---|---|
|01–03|Fresh cookie jar; copy01 `csrfToken` to `journey_csrf`. Set fresh synthetic `journey_email/password`, `journey_account_day` and `journey_guest_day`. Save the guest selection and register.|
|04–09|04 is an automatic inactive-token negative probe; ordinary clients can instead verify that login before activation fails. Use the local activation link's uid/token in05. The automatic fixture generates a valid purpose-specific token locally; it does not prove mailbox delivery. Bootstrap CSRF in06, copy07 `access` into `journey_token`; inspect08's preserved cart, then add phone/organization in09.|
|10–13|Start a second fresh cookie jar at10. Copy CSRF again; save the conflicting package and log in. Login rotates CSRF; use the new cookie value for subsequent cookie-protected actions. From13 copy `revision` to both `journey_revision` and `journey_merge_revision`, `lines[0].id` to `journey_account_line`, and `merges[0]`'s id/guest line id to `journey_merge_id/journey_guest_line`.|
|14–17|Observe unresolved/stale refusal; explicitly retain both lines in the guest period. Copy16's resulting revision to `journey_revision` only. Keep the original `journey_merge_revision` for replay17. Combined Alpha7 demand must be2.|
|18–20|The disposable fixture gate must be open before18. Save18 `quote_id/revision` as `journey_quote_id/journey_quote_revision`. The other customer cannot read it; the unfunded owner cannot confirm it.|
|21–25|Choose a synthetic PNG as `synthetic_receipt_path`; save21 `id` as `journey_proof_id`. Poll22 until ready via the real worker. Close only the disposable gate before23; reopen it before24. Save24 `id` as `journey_topup_id`. Submission replay25 must recover that id.|
|26–32|Other-customer details are hidden and operations/support cannot approve. Set `journey_transfer_day` to today's HQ date. From29 copy `review.id` to `journey_review_id`. Approve twice; wallet is5000 available/0 held, with one credit.|
|33–37|Close only the disposable gate before33. Keep `journey_confirmation_key` fixed. Assistant34 is unavailable; reopen the fixture gate before35 and copy `booking_id` to `journey_booking_id`. Close again before36: the same request recovers the committed result. The other customer cannot read it.|
|38–42|Changing the current organization preserves the saved agreement's `Journey Studio`; the choices remain in the cart, and the second customer's wallet/list stay empty.|
|43|Reopen only the disposable fixture gate. Confirm the same quote under a new key; it must return409 `quote_consumed` and leave one booking and one financial effect.|

Commercial fixture switching is deliberately not a public API action. The
automatic verifier calls the existing `set_booking_gate` test helper against its
own throwaway database at the documented boundaries. Manual gate switching must
use that same helper only after checking the connection is disposable; no
production activation command is provided by this guide. The consolidated
manual setup below exposes only named fixture controls in the local terminal.

The verifier additionally checks committed PostgreSQL rows: one booking/credit/
rent/deposit movement, two quantity slots, no premature physical allocation,
source allocations totaling1200, wallet available3800/held1000, one confirmation
notice/delivery intent and successful source/ledger reconciliation. It ends before
physical handover; delivery intent alone is not channel acceptance or delivery.

## Reproduce the connected14-B journey

From the same repository root:

```bash
backend/.venv/bin/python backend/scripts/verify_slice14.py --functional-only --through lifecycle --output /tmp/rentiva14-b/runtime.json
```

This mode recreates14-A's data, then continues the **same** booking and funding
source. It executes112 saved Postman requests:43 in14-A,26 in14-B1,25 in14-B2
and18 in14-B3. It does not substitute separately seeded bookings for later phases.
The original booking-only command remains available and has its own regression.

Only the lifecycle mode enables the already-approved isolated photo/support/
refund/notification switches. Its private local notification provider/mailbox
lives in a temporary directory. Assistant accounting is disabled deliberately:
ordinary booking still succeeds after the503 fallback. No live provider or
financial transfer is called. Both commands still require `--functional-only`;
final latency/query acceptance remains14-C.

### Ordered fixture changes and captures

| Segment | Connected behavior and captures |
|---|---|
|14-A30–43 in lifecycle mode|Stop the verifier's loopback Redis before30. Finance approves the already worker-verified synthetic transfer and the owner confirms the same quote while Redis is down. Both durable delivery intents must remain pending with zero attempts; ready200/health503 distinguish technical readiness from dependency failure.|
|Before14-B1|Restart Redis on its original disposable port. Run `scan_deliveries` as a separate process; the real Celery worker obtains one independent fake-provider acceptance for each original topup/booking notice. A repeated scan leaves the ledger/booking counts unchanged.|
|14-B1 01–07|Publish current price150/deposit500 through the catalog service while the original100/day quote remains saved. Set `journey_amend_day` to the next open day after the existing return day and `journey_extend_day` to the next open day after that. Copy02 `preview_id` to `journey_change_preview`. Put the second unallocated unit into maintenance before03; the failed commit preserves the complete original and money. Restore that unit before05; commit and replay revision2.07 reads the saved original quote.|
|14-B1 08–17|Copy08 `slots[0/1].slot_id` to `journey_slot_a/b`; use the two fixture unit IDs as `journey_unit_a/b`. Upload one return-condition image in09 and capture `id` as `journey_condition_id`; poll10. The image remains unlinked until return inspection25. Retiming only the disposable current pickup window allows preparation/handover at any hour; the original revision is unchanged. Duplicate-unit preparation11 fails without allocation; prepare12, copy13 `prepared_at` to `journey_prepared_at`, copy15 `code` to `journey_pickup_code`, and map16 allocations to `journey_allocation_a/b` by slot ID.|
|14-B1 18–26|Return/replay/clear the first unit; only its500 deposit is released. Copy21 `preview_id` to `journey_extend_preview`, commit/replay extension3 for the outstanding unit only, then return the second unit and record damage with its now-linked image. Customer responses exclude team notes.|
|14-B2 01–09|Capture01 case/revision/line IDs as `journey_case_id`, `journey_claim_s1`, `journey_claim_line_s1`; capture02 dispute as `journey_dispute_s1`. S1 claims300 from500 remaining deposit. Capture03 S2/line IDs as `journey_claim_s2/journey_claim_line_s2`: claim700 retains only300 and follows400 independently. Stale decision04 fails; capture05 dispute as `journey_dispute_s2`. Premature decision06 fails. After both disputes, retime only the disposable S2 deadline and invoke the real deadline worker twice; review is flagged without a financial movement. Explicit human decision08 assesses350, collects300 and leaves50 independently due/uncollected;09 recovers it.|
|14-B2 10–25|Other-owner claim/evidence reads fail. Capture13 `results[0].source_id` as `journey_source_id`;14 verifies the original synthetic payer using a `test-` account identifier. Close only the disposable commercial gate before15. Capture15 `preview_id` as `journey_refund_preview`;16 captures request/part IDs as `journey_refund_id/journey_refund_part`.19 captures `attempt.send_reference` and `destination_id` as `journey_send_reference/journey_destination_id`. Unknown outcome20 keeps the hold;21 recovers the same attempt even with a new key and22 cannot release it blindly. Trusted synthetic matching23 completes100 once;24 replays that match. No actual money is sent.|
|14-B3 01–18|Capture01 `id` as `journey_conversation`. A separate `support.assign` actor (`journey_dispatcher_token`) assigns `journey_agent_id` to the same booking conversation. Capture03 question ID as `journey_question_id`; background fetch04 leaves it unread until receipt05. Capture06 `after` as `journey_support_after`. Capture07 reply ID as `journey_reply_id`; replay08 creates no duplicate. After an internal note,10 reconnects from the opaque cursor and returns only the visible reply.11 records actual display; customer access to internal notes13 is404, while assigned support14 can read them. Changed-key content15 conflicts; close/reopen and independent inbox reads finish the journey.|

Fixture retiming is guarded by the `rentiva_slice14_*` database-name check and
uses the same scoped pickup technique as07. No real operating configuration,
agreement or deadline is retimed. The command above is the reproducible automatic
112-request exercise; the manual setup below keeps the same fixture/services
available for individual Postman requests.

Accepted evidence must include source hashes before/after, actual requests/checks,
ledger reconciliation, cleanup and raw logs. Redis connection/cache errors and
the dependency-health503 during the injected outage are expected; they must be
distinguished from unexpected server failures. The inactive-token warning is
also deliberate. Do not describe outage logs as entirely error-free.

## Manual Postman setup

Prerequisites are the existing `backend/.venv`, local PostgreSQL connection in
`backend/.env` with disposable-database creation rights, Redis, Nginx and curl.
Do not change `.env`, migrate `rentiva_db` or start shared/system services.
From the repository root, keep this terminal open:

```bash
backend/.venv/bin/python backend/scripts/manual_slice14.py --output /tmp/rentiva14-manual-session-01.json
```

Use a fresh output filename each session. The helper uses the existing isolated
runner: migrate a unique `rentiva_slice14_manual_*` database, seed500 synthetic
accounts and the small03 catalog/calendar, bootstrap its initial manager once,
then start dedicated loopback Redis, Nginx, three Gunicorn workers and a real
solo Celery worker. Eager mode is false. Notification transport is the approved
local fake; mail is local only. Inspection/support/refund/topup switches apply
only to that throwaway connection; assistant availability stays off. No ASGI
server or Beat is required for this journey. The real deadline task and separate
`manage.py scan_deliveries` process are invoked at the named controls below.

Wait for the single JSON `manual_ready:true` line. It identifies a new directory
like `/tmp/rentiva14-manual-<random>/`, containing:

- `manual.postman_environment.json`: exact loopback URL, open dates, unit/agent
  IDs, synthetic owner email/password and separate role tokens.
- `synthetic.png`: the image to choose in the file picker for A21 and B1-09.
- `tokens.json`: replacement role tokens when needed. Access lifetime remains
  **15 minutes**; the helper does not weaken authentication settings.

The directory is0700 and credential files0600. Import the repository collection,
then **this temporary environment** into Postman; select it rather than the empty
committed environment. Clear cookies for this loopback host before A01. Clear
cookies again before A10 to represent a second guest device; retain environment
values already captured. The `journey_*` values in the tables above are copied
manually after each response. No Postman test/capture scripts were added.

Run the four folders A → B1 → B2 → B3 in order, using the following terminal
controls at their exact boundaries. Type the word and Enter in the helper
terminal; wait for `{"command":"…","result":"done"}`. A refusal means the
stage/precondition is wrong; do not skip it or change the product to bypass it.

| Boundary | Terminal control | Postman action |
|---|---|---|
|After A03 signup, before A04/05|`activate`|Open the temporary `activation.json` locally; copy its three named uid/activation/inactive-token values into this environment. A04 is the deliberate inactive-token refusal, then A05 activates through the real API. This generates a purpose-specific synthetic token, not a mailbox-delivery proof.|
|Before A18, A24, A35, A43|`open` each time|Open only this disposable commercial gate. A20 occurs before funding and must fail.|
|Before A23, A33, A36|`close` each time|New obligations fail; A36 recovers the existing confirmation despite closure.|
|Before A30 approval|`redis-stop`|After worker-ready A22, stop only this session's Redis. Finance approves A30/31 and the owner confirms A35 with the broker down. `GET <base_url>/api/ready/` stays200; `/api/health/` becomes503.|
|After A43, before B1-01|`redis-start`, then `scan`|Wait for each acknowledgment. The independent scanner feeds the real worker; repeat `scan` without duplicating money. Health returns200.|
|Before B1-01|`price`|Publish150/day while the original quote retains100/day. Precomputed amend/extend dates are already in the temporary environment.|
|After B1-02 preview, before B1-03|`block`|Make unitB unavailable. B1-03 fails and B1-04 reads the unchanged original.|
|Before B1-05|`unblock`|Retry the same reviewed change; B1-05 succeeds,06 replays it.|
|After B1-10 ready image, before B1-11|`pickup`|Retime only current revision2's pickup window for this lab hour. Original revision1 stays unchanged. Attempt duplicate assignment11, then prepare12 and capture slots/ack/code/allocations as above.|
|After B2-07, before B2-08|`deadline`|After S1/D1/S2/D2 and both stale/early refusals, retime only S2, invoke the actual deadline worker twice and verify it flags review without money. B2-08 remains the explicit human financial decision.|
|Before B2-15 refund preview|`close`|Existing source-backed refund works while new obligations are disabled. Follow unknown/proven-matching steps19–24 without a blind retry/release.|
|Any pause approaching15 minutes|`tokens`|Open `tokens.json` locally and copy only token values needed into the current environment; do not reimport/reset captured IDs. After activation this includes the owner token. These are lab-issued synthetic tokens; A07/A12 still exercise real login.|
|At completion|`status`, then `finish`|Status shows non-sensitive counts. Finish stops owned services and deletes this database, credentials, image and fake-provider directory.|

If the initial quote expires before A35, reopen this fixture and rerun **A18 only**
to obtain/copy a fresh quote ID/revision, then continue A35; do not repeat the
unfunded-confirmation A20 after funding. Do not replace a quote after it was
consumed. Amendment/extension previews also expire after15 minutes: if necessary
repeat the respective preview before an uncommitted action. For B1-02, restore
unitB before a fresh preview, then block it again for the intended failing commit.
A committed operation must be recovered using its saved key/input, not rebuilt.

Ctrl+C or stdin EOF also runs the existing runner's `finally` cleanup. A hard
process kill/power loss cannot guarantee cleanup; keep the printed unique name
and inspect its owned resources before removing anything. The sanitized session
report and service logs remain next to `--output`; `manual_only:true` and its
acceptance field distinguish “session ended” from an automated journey verdict.
Inspect `disposable_database_removed` after normal exit. Delete this session's
populated environment from Postman and its loopback cookies; never export or
commit them. Temporary credentials/files must not be copied into reports.

Implementer14-C2 validation ran this helper and all112 exact saved requests via
curl,367 checks including refused premature controls, real Redis outage/recovery,
ready/health and permissions/cleanup. [Accepted result](reports/slice-14-evidence/part-c2/manual-attempt-04/result.json).
The first two driver attempts lacked health-probe metadata. Attempt03 passed
requests but its log audit found a result-consumer cleanup error after Redis
shutdown; it is not final acceptance. The helper now releases task handles and
collects them while Redis is still available. Attempt04 re-ran all112 requests
and cleanup with no console traceback; earlier failures remain recorded. This is not Postman GUI/browser or
independent evidence. The C4 reviewer must try the written instructions itself.
