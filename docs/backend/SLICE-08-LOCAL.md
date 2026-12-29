# Slice 08 isolated settlements

Use synthetic data and a disposable database. The verifier creates its own
PostgreSQL database, Redis, Gunicorn, Nginx, Celery and private file directory,
executes all 20 Postman requests with curl, checks the actual deadline worker,
then removes the database. It never changes `rentiva_dev`.

From `backend/`, with the existing local development connection and a role
with CREATEDB:

```bash
.venv/bin/python scripts/verify_slice08.py --functional-only --output /tmp/rentiva-slice08.json
```

Omit `--functional-only` for the 20 warm-up/100-request benchmarks at concurrency
1 and 5, on the shared 300-model/1,500-unit/5,000-booking/20,000-ledger fixture.
The fixture has 11 settlement cases, including the two-revision disputed case. No email provider is called. The real file worker normalizes a synthetic
photo before the claim is published.

## Manual Postman flow

1. Follow [slice 05 local setup](SLICE-05-LOCAL.md) using a fresh local database
   named `rentiva_slice08_manual`. Give Django and Celery the same temporary
   `PRIVATE_MEDIA_ROOT`, local Redis, `ISOLATED_TOPUPS=True` and
   `ISOLATED_INSPECTION_PHOTOS=True`.

   ```bash
   .venv/bin/python manage.py migrate
   .venv/bin/python manage.py runserver
   .venv/bin/celery -A config worker --pool=solo --loglevel=WARNING
   ```

   Run the server and worker in separate terminals. Import both files under
   `postman/`. Tokens and download references belong only in your local
   environment; repository values remain empty.
2. In `PYTHONPATH="$PWD/scripts" .venv/bin/python manage.py shell`, create the
   fixture below. It stages a synthetic handover and damaged return at their
   saved times. This is fixture setup, not a production time-changing API.

   ```python
   from django.db import connection, transaction
   from rest_framework_simplejwt.tokens import AccessToken
   from apps.rentals.booking_fixtures import customer_fixture, fund_wallet, set_booking_gate
   from apps.rentals.inspection_photos import link_inspection_photos
   from apps.rentals.models import Booking, Unit
   from apps.rentals.test_capacity import make_model
   from apps.wallet.settlement_fixtures import inspected_booking
   from apps.wallet.test_fixtures import account, receipt
   from apps.files.services import create_upload

   assert connection.settings_dict["NAME"] == "rentiva_slice08_manual"
   owner, other = customer_fixture("claim-owner"), customer_fixture("claim-other")
   owner.first_name, owner.last_name = "Rental", "Customer"
   owner.save()
   ops, finance = account("claim-ops", "operations"), account("claim-finance", "finance")
   manager = account("claim-manager", "settings.manage")
   set_booking_gate(manager, True)
   model = make_model("claim-camera")
   model.prices.all().update(daily_minor=20, deposit_minor=100)
   unit = Unit.objects.create(model=model, asset_no="claim-camera")
   fund_wallet(owner, finance, 50)
   fund_wallet(owner, finance, 70)
   booking, allocation, inspection = inspected_booking(owner, ops, model, unit)
   photo = create_upload(ops, receipt("Synthetic damage"), "inspection_photo", booking_id=booking.booking_id)
   ```

   Wait for `photo.refresh_from_db()` to show `state == "ready"`. Then link it:

   ```python
   with transaction.atomic():
       locked = Booking.objects.select_for_update().get(pk=booking.booking_id)
       link_inspection_photos(ops, locked, inspection, [photo.public_id])
   ```

   Set `settlement_booking_id`, `settlement_allocation_id`, and
   `settlement_photo_id` from these objects. Set `customer_token`,
   `other_customer_token`, `booking_operations_token`, and `finance_token`
   using `str(AccessToken.for_user(the_account))` locally.
3. Run folder **Slice 08** in order. After request 01, copy `case_id`, `id`, and
   `lines[0].id` to `settlement_case_id`, `settlement_revision_s1`, and
   `settlement_line_s1`. After 05 copy the dispute ID to
   `settlement_dispute_s1`. After 06 copy the S2 revision/line IDs to their
   `_s2` variables. After 10 save `settlement_dispute_s2`.
4. S1 releases 70 and retains 30. S2 requests 70 but retains only the same 30;
   its independent assessment is 40. Read S1 and D1 from both the owner and
   finance history endpoints. The old S1 decision fails. The current decision
   also fails before its own deadline.
5. After 13 copy `download_reference` to `settlement_photo_reference`; request
   14 uses that value in `X-File-Reference`. The other account cannot download.
6. For request 16, either wait until the saved exclusive deadline, or **only
   on this disposable fixture** stage the clock in the same local shell:

   ```python
   from django.db.models import F
   from apps.wallet.models import SettlementRevision
   from apps.wallet.tasks import scan_settlement_deadlines
   from verify_slice08 import stage_decision_fixture
   current = SettlementRevision.objects.get(case__allocation=allocation, case__current_revision=F("pk"))
   stage_decision_fixture(current)
   scan_settlement_deadlines.delay()
   ```

   The helper refuses databases outside `rentiva_slice08_*`. The worker only
   sets `review_due`. It cannot debit the wallet or resolve an objection.
   Requests 16–17 record/recover the same human decision: collect the remaining
   30 once, leave independent 20 due, and keep the released 70 available.

## Reading the response

`held_minor` and `independent_minor` are publication snapshots.
`current_held_minor`, `collected_minor` and `independent` show the current case
position. Every line, dispute, decision and movement identifies its revision.
`dispute_reviews` includes the original objections carried into the current
review. Evidence IDs use the existing private inspection-reference/download
routes; each download rechecks current authorization.

Finance may provide `inspection_id` explicitly to use the original damage
record after a later clear inspection restores physical readiness. It must
belong to the same returned allocation; the current clear record alone cannot
support a new damage charge. The reason explains the reviewed repair cost.

A material revision starts a fresh full window. The API conservatively gives
every newly published revision a new window. The publication day is excluded;
`deadline_exclusive_at` is midnight after the third local workday, so an
objection after business hours on that day remains valid. External mail failure
does not delay an inbox notice committed with the revision.

A case covers one returned allocation. A later clear inspection cannot bypass
its financial review. Operational closure and an independent outstanding amount
remain separate. Independent collection, external refunds and final account
closure belong to their reviewed workflows; no automatic collection is enabled.
