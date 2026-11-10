# Slice 04 local and Postman guide

Use synthetic receipts and transfers on a disposable database. Amounts are strings of USD cents. The synthetic receiving institution is `rentiva-test` and the receiving account is `usd-test-account`. A reference is a case-sensitive string. Leading zeroes are significant, and surrounding spaces are rejected.

## Automated exercise

From the project root with the documented local PostgreSQL settings and the existing environment, Redis, Nginx and curl:

```bash
backend/.venv/bin/python backend/scripts/verify_slice04.py --output /tmp/rentiva-slice04.json
```

The verifier creates its own PostgreSQL database, local Redis process and private storage root. It calls the 28 requests in the Slice 04 Postman folder via curl, checks response fields, and waits for the real Celery worker to verify each receipt. It then shuts down its own Redis and checks that an approval and its replay succeed with one committed credit and one pending email delivery. No email is sent. The verifier removes the database and terminates its own processes. Use `--functional-only` for the same flow without measurements.

## Manual setup

1. Create a fresh local database named `rentiva_slice04_manual`. From `backend/`, export `DB_NAME=rentiva_slice04_manual` and `ISOLATED_TOPUPS=True` in each Django and worker terminal. Set distinct temporary `MEDIA_ROOT` and `PRIVATE_MEDIA_ROOT` directories. Use the [local Redis, server and worker commands](SLICE-01-LOCAL.md#try-the-api-manually). The migration role needs permission to install the inherited `btree_gist` extension or an isolated database with it already provisioned.
2. Open `.venv/bin/python manage.py shell` in the same environment. Check the database name before seeding. The fixture starts with the gate closed.

   ```python
   from django.db import connection
   from rest_framework_simplejwt.tokens import AccessToken
   from apps.wallet.test_fixtures import account, set_operating

   assert connection.settings_dict["NAME"] == "rentiva_slice04_manual"
   customer = account("wallet-customer")
   other = account("wallet-other")
   finance = account("wallet-finance", "finance")
   support = account("wallet-support", "support")
   set_operating(finance, False)
   ```

3. Import the collection and local environment in Postman. Use one hostname throughout. Evaluate `str(AccessToken.for_user(customer))`, `str(AccessToken.for_user(other))`, `str(AccessToken.for_user(finance))` and `str(AccessToken.for_user(support))` in the isolated shell. Paste each only into its local token variable in Postman. Supply two different synthetic receipt images. For example, the fixture's `receipt("Test receipt")` returns a generated PNG upload whose bytes can be saved to a temporary file. Keep references and populated tokens out of exported collections and logs.

## Postman sequence

- Run 01–04. In 02, choose the first receipt and copy the returned `id` into `transfer_proof_id`. Poll 03 until ready. Request 04 refuses a new top-up with `409 commercial_operations_disabled`. Run `set_operating(finance, True)` in the verified disposable shell before 05.
- Run 05–09. Copy `id` from 05 to `topup_id`. Close the disposable fixture with `set_operating(finance, False)` before 06. Replay 06 returns the committed request. Reopen the disposable fixture before continuing. The other customer receives 404 in 07. The finance queue is separately authorized.
- Run 10–14. Copy `proof.download_reference` from 10 and 12 to the owner and finance reference variables. The downloads in 11 and 13 return private PNGs. Request 14 shows that the support token cannot reuse the finance reference. Refresh the descriptor after five minutes.
- Run 15–19. Copy `review.id` from 15 to `mismatched_review_id`. Request 16 refuses approval. Request 17 records the finance operator's attestation of the customer's clarification and uses the prior review ID. Copy the new `review.id` to `verified_review_id`. Approval and its replay show the verified `12300` cents while preserving the original requested `12500` cents.
- Run 20–22. The original credit appears once in the ledger. The correction reverses the amount available in its original source, and the example wallet returns to zero. To see a partial correction, use the hold scenario in `apps/wallet/tests.py`.
- Run 23–28 with the second receipt and customer. Copy the file ID from 23 into `reject_proof_id`, then poll 24. Copy the case ID from 25 to `reject_topup_id`. The second customer can read the rejection reason and receives no credit. Request 28 shows that support cannot approve a top-up.

Existing cases can be matched, rejected, approved or corrected after the fixture gate is closed again. Transfer proofs stay in private storage. The worker retains unlinked or rejected uploads for up to the approved 24-hour grace plus the cleanup schedule, and linked evidence for at least 30 days from closing review. An open case or unresolved correction remainder prevents deletion. A purged file no longer downloads, and its verified transfer identity remains available to prevent a second credit. If a disposable backup is taken, apply the approved seven-day retention to that backup.

Response examples show the relevant fields. Use the stable error code when the message is localized.
