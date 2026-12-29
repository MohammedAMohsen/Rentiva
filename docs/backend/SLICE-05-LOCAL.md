# Slice 05 isolated booking exercise

Use PostgreSQL and disposable USD balances, a local Redis instance and the worker. The normal staff settings route keeps the commercial gate closed. The fixture below changes the gate only on the disposable database used for this exercise.

## Local setup

1. As the local PostgreSQL operator, create `rentiva_slice05_manual`, owned by a local migration role. From `backend/`, configure `DB_HOST`, `DB_PORT`, `DB_USER` and `DB_PASSWORD` for that isolated connection and run these commands. Use the same environment for the shell, server and worker.

   ```bash
   export DB_NAME=rentiva_slice05_manual
   export PRIVATE_MEDIA_ROOT=/tmp/rentiva-slice05-manual-private
   export REDIS_URL=redis://127.0.0.1:6395/0
   export ISOLATED_TOPUPS=true
   export DEBUG=True
   export EMAIL_USER=
   .venv/bin/python manage.py migrate --noinput
   ```

2. In separate terminals, start `redis-server --bind 127.0.0.1 --port 6395 --save '' --appendonly no`, `.venv/bin/celery -A config worker --pool=solo --loglevel=INFO` and `.venv/bin/python manage.py runserver 127.0.0.1:8000`. Keep `EMAIL_USER` empty with `DEBUG=True` so mail uses the console backend.
3. Run `.venv/bin/python manage.py shell` and seed the sample equipment and accounts.

   ```python
   from django.db import connection
   from rest_framework_simplejwt.tokens import AccessToken
   from apps.rentals.booking_fixtures import customer_fixture, next_rental_day, set_booking_gate
   from apps.rentals.models import Unit
   from apps.rentals.test_capacity import make_model
   from apps.wallet.test_fixtures import account

   assert connection.settings_dict['NAME'] == 'rentiva_slice05_manual'
   owner = customer_fixture('booking-customer')
   other = customer_fixture('booking-other')
   operations = account('booking-operations', 'operations')
   manager = account('booking-manager', 'settings.manage', 'catalog.manage')
   finance = account('booking-finance', 'finance')
   item = make_model()
   for number in range(3):
       Unit.objects.create(model=item, asset_no=f'booking-{number}')
   set_booking_gate(manager, False)
   ```

4. Import the repository's Postman collection and local environment. Use `str(AccessToken.for_user(user))` for the owner, other customer and operations accounts. Paste the values only into the local `customer_token`, `other_customer_token` and `booking_operations_token` variables. Set `booking_customer_id` to `owner.pk`, `booking_day` to `str(next_rental_day())`, and `booking_model` to `item.slug`. The seeded customer has a phone and an organization name. Each new logical confirmation needs its own key, including after changes to the quote ID or revision.

## Postman sequence

1. Run 01–07 with the gate closed. Copy `quote_id` from 01 into `booking_phone_quote`. Copy `quote_id` and `revision` from 06 into `booking_cart_quote` and `booking_cart_revision`. Both confirmation routes refuse new effects while closed.
2. Run `set_booking_gate(manager, True)` in the disposable shell. Request 08 reports the `1100` minor-unit shortfall. Run this block in the same shell to submit and approve a synthetic transfer for `5000` USD minor units. The worker verifies the receipt before submission.

   ```python
   from time import sleep
   from zoneinfo import ZoneInfo
   from django.utils import timezone
   from apps.wallet.services import approve_topup, match_transfer, submit_topup
   from apps.wallet.test_fixtures import match_values, upload_proof

   assert connection.settings_dict['NAME'] == 'rentiva_slice05_manual'
   proof = upload_proof(owner, text='Synthetic booking funds')
   for _ in range(60):
       proof.refresh_from_db()
       if proof.state != 'pending':
           break
       sleep(0.25)

   assert proof.state == 'ready'
   topup, _ = submit_topup(owner, proof.public_id, 5000, '0500001')
   values = match_values('0500001', 5000)
   values['transferred_on'] = timezone.now().astimezone(ZoneInfo('Asia/Gaza')).date()
   match_transfer(finance, topup.public_id, **values)
   approve_topup(finance, topup.public_id, topup.reviews.first().public_id)
   ```

   Request 09 confirms the cart quote. Copy `booking_id` into the local variable of the same name.
3. Run `set_booking_gate(manager, False)`. Requests 10–15 replay or read the committed result, check the owner list and inbox, and show the 404 for the other customer. In this fixture the inbox has the top-up approval and the booking confirmation.
4. Run `set_booking_gate(manager, True)` and request 16 to confirm the phone draft. Run 17 to prepare another draft and save its `quote_id` in `booking_stale_quote`. In the shell call `publish_price(manager, item.pk, 250, 900)` from `apps.catalog.services`. Request 18 shows the updated preview and asks for a fresh quote. Request 19 refuses the earlier cart key with different inputs.
5. Request 20 refuses the already consumed cart quote with a different key. In the shell import `update_unit` from `apps.rentals.services`, set `unit = item.units.order_by('pk').last()` and call `update_unit(operations, unit.pk, {'physical_state': Unit.State.MAINTENANCE})`. The two confirmed bookings use the remaining capacity. Request 21 refuses the third confirmation with `capacity_unavailable`. Restore the test unit with `update_unit(operations, unit.pk, {'physical_state': Unit.State.READY})`.

The success examples on requests 18 and 21 use `booking_refreshed_quote`. Prepare a fresh phone quote at the new price and copy its ID into that variable to try either example on its own.

The 15-minute quote window uses the approved isolated calendar. If it elapses during a manual review, issue a new quote and use a fresh confirmation key. Client-supplied keys accept 1–128 ASCII letters, digits, hyphens or underscores. An exact replay uses the original key and request values. The operation lookup requires `action=booking_confirm` and the original owner's token.

To run the disposable proxy/worker exercise from `backend/`, use a local PostgreSQL role with `CREATEDB`, set `DB_NAME=rentiva_dev` and run:

```bash
.venv/bin/python scripts/verify_slice05.py --functional-only --output /tmp/rentiva-slice05.json
```

The exercise creates its own database, starts its own Redis, Nginx and Celery processes, verifies the Postman requests via `curl`, stops that Redis instance to confirm and replay a funded booking, and removes the temporary database. Drop `--functional-only` to include the benchmarks. The booking flow persists email work for the later channel dispatcher.

The booking migration links demand and slot rows to a customer booking. On an older isolated database with manually seeded capacity placeholders, it stops before changing the schema. Use a fresh disposable database for those fixtures. Cart quotes and wallet records created by the earlier application are covered by the upgrade check.
