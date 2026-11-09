# Slice 03 local and Postman guide

Use an isolated database and test accounts. The approved headquarters calendar and currency are published explicitly. The commercial flags stay closed.

## Automated HTTP exercise and worker

From the project root with the existing environment, PostgreSQL, Redis, Nginx and curl:

```bash
backend/.venv/bin/python backend/scripts/verify_slice03.py --output /tmp/rentiva-slice03.json
```

The verifier uses the documented local database connection settings and requires permission to create its own disposable database. It seeds synthetic data and credentials, calls each Slice 03 Postman request through curl with a fresh cookie jar, queues cleanup on a real worker and checks the final PostgreSQL rows. It deletes its disposable database after the run. Add `--functional-only` to skip the timed measurements.

## Manual HTTP flow

1. Start PostgreSQL, Redis, Django and the Celery worker using the [slice 01 local commands](SLICE-01-LOCAL.md#try-the-api-manually). Point `DB_NAME` at an isolated database before migrating. The migration role must be able to install the trusted PostgreSQL extension `btree_gist` or have it provisioned in that database.
2. Use a fresh manager with `settings.manage`, an operator, and two activated test customers. Run Slice 02 requests 01–21 to create the published Alpha 7, Alpha 70 and Photo Kit. Repeat 21 with asset number `TEST-ALPHA-2` and the same first model. Use exactly two eligible Alpha 7 units and leave the two catalog entries published. Use the 100/500 minor-unit Alpha 7 price in Slice 02.
3. In `backend/`, activate the existing virtual environment and publish the preview configuration with `python manage.py publish_demo_calendar <manager-email> --isolated`. Set `cart_account_date` and `cart_guest_date` to two distinct future Sunday–Thursday dates in the local horizon, excluding the fixture holiday on 2026-11-18.
4. Import the collection and environment from `postman/`. Start with a fresh cookie jar. Set the activated customer's token as `customer_token`, the second customer's token as `other_customer_token`, and the first customer's test credentials as `cart_customer_email` and `cart_customer_password`.
5. Run 01–06 in order. Request 04 refuses the guest edit without CSRF. Copy `csrfToken` from 05 into `csrf_token`; keep the same hostname and cookie jar. Request 06 saves a package with its optional component removed.
6. Run 07 and copy `access` into `customer_token`. Run 08 and save `revision` as `cart_revision`, `lines[0].id` as `account_line_id`, `merges[0].id` as `merge_id`, and `merges[0].guest.lines[0].id` as `guest_line_id`.
7. Run 09–11. The old revision returns 409. The current selection merges both choices using the guest dates. Repeat the same request with the original revision and selection in 11. Only then update `cart_revision` from the response.
8. Run 12 and copy `quote_id`. Request 13 returns 404 for the second customer. Request 14 returns the saved owner quote. Request 15 saves a request for three units. Update `cart_revision` from 15. Request 16 refuses the quote and preserves the three-unit choice.

The supplied Postman success examples show relevant fields. Repeat the sequence with a fresh customer and cookie jar. The expiry task can be dispatched with `celery -A config call apps.rentals.tasks.cleanup_guest_carts` against the same disposable environment, with the real worker running.

`GET /cart/?merge_page=2` reads the next page when `next_merge_page` is present. The server can retain up to 100 distinct cart lines. If automatic merging would exceed that bound, it keeps both choices pending for the owner to review. A retry of the same merge succeeds at its resulting revision and returns a current-preview conflict after another edit.

In a dated preview, `verified_quantity` is the requested amount when it fits. On refusal it is a smaller amount that passed the same search, if the solver could establish one within the budget. Capacity stays subject to verification at confirmation in slice 05.

To try registration with an existing guest cart, start with a fresh cookie jar and run 05–06. Send the Slice 01 signup request with the current `X-CSRFToken`. Open the activation link from the local mail worker in a separate browser or cookie jar. Sign in there and read `GET /api/v1/cart/` with the new account's Bearer token. The owner sees the guest choices that were bound at signup.
