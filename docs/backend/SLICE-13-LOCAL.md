# Slice13 local portal and content checks

Run from `backend/` with the existing `.venv` and local development connection:

```bash
.venv/bin/python scripts/verify_slice13.py --functional-only --output /tmp/rentiva13-functional/runtime.json
.venv/bin/python scripts/verify_slice13.py --output /tmp/rentiva13-measured/runtime.json
```

The verifier creates its own unique PostgreSQL database, Redis, Nginx, three-worker
Gunicorn and Celery process. It executes the exact Slice13 Postman requests with
curl, tests a development runserver and ar/en worker messages, seeds500 accounts,
300 models/1500 units/30 packages,5000 bookings,20000 ledger movements and100
conversations/10000 messages. Functional mode skips timing only. It removes its
DB/processes/storage; sanitized JSON and service logs remain beside the output.
No provider/deployment/system service or ordinary development DB mutation occurs.

For manual Postman, follow [slice12's explicit disposable DB creation/account and
Redis setup/cleanup](SLICE-12-LOCAL.md#manual-server-preparation), using the printed
`rentiva_s12_manual_<12-hex>` name unchanged in every terminal. Do not enable the
assistant or run its evaluation seed for this slice. Use synthetic activated
customer, operations and manager accounts from the linked slice01 account setup.
Bootstrap the manager once with `bootstrap_manager --email <synthetic-email>`.
Then, in that same disposable DB, publish the local calendar:

```bash
.venv/bin/python manage.py migrate
.venv/bin/python manage.py publish_demo_calendar <synthetic-manager-email> --isolated
.venv/bin/python manage.py runserver --noreload 127.0.0.1:8000
```

Start the local worker separately with the same exported DB/storage/Redis settings:

```bash
.venv/bin/celery -A config worker --pool=solo --loglevel=WARNING
```

Import both `postman/Rentiva*.json` files. Use normal login/cookie/CSRF for each
account; store access values locally in the corresponding environment placeholders:
`customer_token`, `operations_token`, `access_token` for the settings manager,
and `reports_token` for an account explicitly granted `reports.view` plus
`finance.export` through the existing team grants route. Grants are replaced as
a list; preserve the roles intended for that synthetic account. Manager status
alone is not finance/export authority. Choose `preferred_language=en` in each
synthetic profile for exact English error examples. No token or password is saved
in the repository.

Select the **Slice13** folder. Set `report_start_date`/`report_end_date` to current
HQ dates (defaults are a historical example), and `guide_slug` to a model you
publish using the existing Slice02 catalog flow. Every request has a success or primary refusal example; successful requests also
carry executable refusal examples with their changed originalRequest. The verifier
executes every saved example, including those secondary requests. populated counts/amounts depend on your fixture, not fixed demo
balances. The automated verifier begins with empty reports/dashboard and checks
those documented empty examples before seeding history for measurement.

1. Read own dashboard/current staff capabilities; customer sees only own resources.
2. Read operations/finance aggregates, refuse customer/reversed dates and verify
   an empty2000-date range. Finance rows represent signed ledger movements.
3. Export CSV with both grants; operations-only export403. Check saved export audit
   through authorized local Django shell/Admin maintenance, without exposing it
   through a new public route.
4. Publish the explicitly synthetic bilingual pages using settings manager token.
   This preserves currency/calendar, closes commercial operations as the existing
   settings publisher does, and does not approve production privacy/legal text.
5. Read HQ/list/privacy; draft404. Read public snapshot and existing guide. Snapshot
   has no price/live availability; all other JSON routes are no-store.
6. Anonymous dashboard401. Swap accounts and refetch; counts/resources must switch,
   and support/notification reads never become display receipts by opening a summary.

These local services show application behavior. Stage06 owns actual browser
logout/cache/RTL/accessibility/offline screens. Stop every local process before
the linked guarded DROP command; it refuses the normal DB and unrelated names.
