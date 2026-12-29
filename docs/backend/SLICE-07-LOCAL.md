# Slice 07 isolated operations

Use a disposable PostgreSQL database and private media directory. Set
`ISOLATED_INSPECTION_PHOTOS=True` for the Django process and Celery worker when
testing synthetic inspection photos.

The verifier starts its own PostgreSQL database, Redis, Gunicorn, Nginx and
Celery worker, sends the collection requests with `curl` and removes the
database when it finishes. Use the local connection settings from
[slice 05](SLICE-05-LOCAL.md), with `DB_NAME=rentiva_dev` and a role that has
`CREATEDB`.

```bash
cd backend
.venv/bin/python scripts/verify_slice07.py --functional-only --output /tmp/rentiva-slice07.json
```

Omit `--functional-only` to measure the operations day and calendar routes.
The fixture retimes its saved pickup window around the current clock so the
physical pickup requests can run at any hour.

## Manual Postman flow

1. Follow the local database, worker and Django setup in the
   [slice 05 guide](SLICE-05-LOCAL.md). Use a fresh database named
   `rentiva_slice07_manual`, local Redis and a temporary private media root.
   Start both processes with `ISOLATED_INSPECTION_PHOTOS=True`.
2. Confirm a synthetic booking for two units of the same model. Set
   `operations_booking_id`, `operations_unit_a`, `operations_unit_b`,
   `operations_recipient`, and the three scoped tokens in
   `Rentiva-local.postman_environment.json`. For a ready fixture, run this
   in `PYTHONPATH="$PWD/scripts" .venv/bin/python manage.py shell` from `backend/`.

   ```python
   from django.db import connection
   from rest_framework_simplejwt.tokens import AccessToken
   from apps.rentals.booking_fixtures import customer_fixture, fund_wallet, next_rental_day, set_booking_gate
   from apps.rentals.models import Unit
   from apps.rentals.test_capacity import make_model
   from apps.wallet.test_fixtures import account
   from verify_slice06 import fixture_booking

   assert connection.settings_dict["NAME"] == "rentiva_slice07_manual"
   owner = customer_fixture("pickup-owner")
   owner.first_name, owner.last_name = "Rental", "Customer"
   owner.save(update_fields=["first_name", "last_name"])
   other = customer_fixture("pickup-other")
   ops = account("pickup-ops", "operations")
   finance = account("pickup-finance", "finance")
   manager = account("pickup-manager", "settings.manage")
   set_booking_gate(manager, True)
   model = make_model()
   units = [Unit.objects.create(model=model, asset_no=asset) for asset in ("A", "B")]
   fund_wallet(owner, finance, 6000)
   revision = fixture_booking(owner, ops, model, next_rental_day(), "manual-pickup", quantity=2)
   ```

   On the disposable database, import `stage_pickup_window` from
   `verify_slice07` and call it with `revision` to exercise immediate pickup.
   Use `revision.booking_id`, the two unit primary keys, and
   `revision.agreement["contact"]["name"]` for the variables. Issue the test
   tokens with `str(AccessToken.for_user(account))` in your local shell and keep
   them in the local environment. Choose an open extension day after the
   original due date, such as `next_rental_day(5)`, and a fresh
   `operations_extension_key`.
3. Import both files under `postman/`. Run folder **Slice 07** in order. Capture
   the slot IDs, upload a synthetic image, and wait for the file worker.
   Preparation refuses an assignment that conflicts with the protected
   schedule and may return a verified alternative.
4. Copy the owner operation response's `prepared_at`. Acknowledge the
   preparation, then submit the new code and saved recipient name as
   operations. Keep the code in the local environment's secret field. A
   replacement code invalidates the previous one. The booking counter allows
   five failed checks in 15 minutes, independently of reissue.
   A return, inspection or inventory change after preparation requires a new
   preparation and owner acknowledgment before a code or handover can succeed.
5. Record the first allocation's return twice. Inspect it with the recorded
   accessories and observe its deposit release. Preview and commit the
   extension for the outstanding allocation. Its rent and due date change
   together. The returned allocation keeps its original return record.
6. Open the private photo reference as the owner. Send the reference in
   `X-File-Reference` with the same authenticated account to download the
   normalized PNG. Confirm the other customer cannot open the booking or photo.

The photo policy applies in isolation. A clear inspection releases the original
deposit allocation only when the unit has no unresolved issue that requires
financial review. A return beyond the grace hour, after subtracting closure
overlaps, preserves that unit's deposit for slice 08. The closure and return
records provide the input for that slice's settlement.

For a legacy confirmed agreement with an empty contact name, send
`recipient_name` when issuing the code. This records the pickup recipient
without rewriting the saved agreement.
