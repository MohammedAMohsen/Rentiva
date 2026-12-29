# Slice 06 isolated booking changes

Use a disposable PostgreSQL database and local Redis. The fixture changes the commercial gate only in that database. The automated verifier creates and removes its database and its own Redis, Nginx, Gunicorn and Celery processes:

```bash
cd backend
.venv/bin/python scripts/verify_slice06.py --functional-only --output /tmp/rentiva-slice06.json
```

Use the local connection settings described in [slice 05](SLICE-05-LOCAL.md). For the verifier set `DB_NAME=rentiva_dev` with a local role that has `CREATEDB`; it creates a database with a generated name and leaves the configured database untouched. Omit `--functional-only` for timing measurements.

## Manual Postman fixture

1. Follow steps 1–2 in [the slice 05 guide](SLICE-05-LOCAL.md) using a different disposable database, such as `rentiva_slice06_manual`. Start the worker and Django; use their console mail settings.
2. In `.venv/bin/python manage.py shell`, create the bookings below. Use fresh synthetic accounts. Do not use this fixture against a shared or live database.

   ```python
   from django.db import connection
   from rest_framework_simplejwt.tokens import AccessToken
   from apps.rentals.booking import confirm_booking
   from apps.rentals.booking_fixtures import customer_fixture, fund_wallet, next_rental_day, set_booking_gate
   from apps.rentals.models import Unit
   from apps.rentals.quotes import create_phone_quote
   from apps.rentals.test_capacity import make_model
   from apps.wallet.test_fixtures import account

   assert connection.settings_dict["NAME"] == "rentiva_slice06_manual"
   owner = customer_fixture("changes-owner")
   other = customer_fixture("changes-other")
   operations = account("changes-ops", "operations")
   finance = account("changes-finance", "finance")
   manager = account("changes-manager", "settings.manage", "catalog.manage")
   item = make_model()
   Unit.objects.bulk_create(Unit(model=item, asset_no=f"change-{n}") for n in range(3))
   set_booking_gate(manager, True)
   fund_wallet(owner, finance, 320)
   fund_wallet(owner, finance, 2200)
   fund_wallet(other, finance, 1100)

   def book(customer, day, quantity, key):
       quote = create_phone_quote(
           operations, customer.pk, day, day,
           [{"model": item.slug, "quantity": quantity}], {"kind": "personal"},
       )
       return confirm_booking(customer, quote.public_id, quote.revision, key)[0]

   initial = book(owner, next_rental_day(), 2, "initial")
   unable = book(other, next_rental_day(7), 1, "unable")
   ```

3. Import the collection and environment. Set `customer_token`, `other_customer_token` and `booking_operations_token` locally from `str(AccessToken.for_user(user))`. Set `change_booking_id` from `initial.booking_id`, `change_company_booking_id` from `unable.booking_id`, `change_company_line_key` from `unable.lines.get().line_key` and `change_copy_day` from `next_rental_day(9)`. Keep tokens local.

## Postman sequence

1. Run 01–02. Copy the line key from 01 and preview ID from 02. The 200 minor-unit rent return divides into 120 and 80 across the original funding sources; 900 of deposit returns to its own source.
2. In the fixture shell run `set_booking_gate(manager, False)`, then run 03–06. The reduction still succeeds. Replay and lookup return revision 2; a second key for the same preview conflicts.
3. Reopen with `set_booking_gate(manager, True)`. Run 07, save its preview ID, then run 08. The balance is short by 780 and the agreement stays on revision 2. Requests 09 and 10 show the two committed timeline events and the other customer's 404.
4. Close the gate again. Run 11 and 12 to compare a refused company inability action with the authorized result. The result has no fee and no funding-source data in the staff response. Reopen the gate and run 13 to copy choices at current prices. If the cart already has choices, clear it explicitly or use a fresh fixture.
5. To try ordinary cancellation, post `{"revision":2,"action":"cancel"}` to the preview route. Review the fee and refunds, then use the resulting ID and a fresh key. A date move supplies both dates; an amendment with only `end_date` changes duration. `additions` accepts published model slugs and positive quantities.
6. To try the worker without waiting for a future fixture date, create `missed = book(owner, next_rental_day(12), 1, "no-show-fixture")` before ordinary cancellation or after adding sufficient synthetic funds. In this disposable database only, set the due marker with `Booking.objects.filter(pk=missed.booking_id).update(no_show_at=timezone.now())` after importing `Booking` and `django.utils.timezone`. Run `scan_booking_no_shows.delay()` from `apps.rentals.tasks`. The worker should mark the booking `no_show`, keep one saved day of rent, release its capacity and deposit, and record one pending notice. Requeue `close_booking_no_show.delay(str(missed.booking_id), 1)` to verify it has no second effect. The unit tests use the actual saved closing instant.

A preview uses the existing quote expiry. There is no early return refund or external payout in this slice. Copying keeps a package grouped if its current version can represent the saved equipment and quantities. Otherwise it copies the same equipment as individual choices when they fit; `copied_as_models` identifies that case. A 409 includes the current `cart` when the cart prevents copying. `booking_copy_unavailable` and `booking_copy_too_many_choices` leave the cart unchanged. A fresh cart quote uses current prices rather than the booking's saved prices.
