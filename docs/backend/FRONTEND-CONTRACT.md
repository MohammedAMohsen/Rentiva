# Backend contract for the front end

How a client must use the API beyond what [openapi.yaml](openapi.yaml) states: money,
dates, permissions, saved state and caching. The Postman collection in `postman/` has a
runnable example of every flow, the rules behind them are in
[ARCHITECTURE.md](ARCHITECTURE.md), and [RUNNING.md](RUNNING.md) starts a local server.

## Staff portal passkey verification

The feature is off by default. To try it locally set `STAFF_PORTAL_PASSKEYS=True`,
`STAFF_PORTAL_ORIGIN=http://localhost:5173` and `STAFF_PORTAL_RP_ID=localhost` in
`backend/.env`. The existing account session and staff grants are
required. `GET /api/v1/staff/me/` remains the eligibility read.

- `GET /api/v1/staff/verification/` returns the configured origin, the expiry,
  and a state of `disabled`, `login_required`, `enrollment_required`,
  `locked` or `ready`. The status read does not extend the idle limit.
- `POST /api/v1/staff/verification/options/` starts `enroll`, `portal` or
  `action` using the `ceremony` field. Enrollment requires an operator-issued,
  single-use code. For an action, send the relative API path, HTTP method,
  and the lowercase SHA-256 digest of the UTF-8 idempotency key (or empty
  string), a newline, and the exact request body bytes.
- `POST /api/v1/staff/verification/verify/` accepts the challenge ID and the
  browser's serialized WebAuthn response. An action verification returns
  a one-use proof sent as `X-Staff-Action-Proof` on that exact request. The proof
  expires after one minute and is stored by digest. This applies to top-up
  approval, combined review and approval, corrections, refund start, report
  and match, and the receiving-account update.
- `POST /api/v1/staff/verification/lock/` locks staff access while retaining
  the ordinary account session. Staff access also expires after ten minutes
  idle or thirty minutes after verification. Rotation keeps the staff session
  identifier. Logout, recovery and changes to grants revoke the affected
  portal sessions.
- The server returns `staff_verification_required` on protected reads without
  an active portal session and `staff_action_verification_required` when a
  protected write needs its own proof. Authentication, existing staff grants,
  the account's original financial checks and idempotency still apply.

A team manager issues a code after checking staff identity with the
`staff_passkey_enrollment` management command. Codes expire after fifteen
minutes. Use a second enrolled authenticator for backup or use the command's
`--recovery` option through the documented identity check to revoke old
passkeys and portal sessions and issue a new code. Deliver the code privately.

Run the command from `backend/` with the responsible manager's and employee's
account addresses.
The command prints the enrollment code to the operator's terminal.

```bash
.venv/bin/python manage.py staff_passkey_enrollment \
  --operator manager@example.invalid --staff employee@example.invalid
```

The employee opens the storefront's staff entry on the configured origin.
The enrollment code is used only when registering a passkey. Subsequent portal
entries and protected financial confirmations use the registered authenticator.
In the storefront entry flow, ordinary sign-in renewal and passkey
registration stay in the same dialog.

The workflow change does not alter any endpoint or implemented Backend behavior.

## Accounts, team and upload limits

- `POST auth/jwt/create/` with the right password answers 403 `account_inactive`
  for a signup that never opened its activation mail (offer to resend it), and 403
  `account_disabled` for an account that was banned or switched off (do not offer
  it). A wrong password is always the same 401.
- Banning an account ends its refresh sessions. After the ban is lifted the
  person signs in again.
- `POST auth/users/set_password/` shares the `auth` limit of 10 requests a minute.
- `PUT staff/team/<user_id>/grants/` works only for a current team member. Any
  other account is 404: send an invitation. A member left with no grants has left
  the team and needs a new invitation to return.
- Reducing a member's grants also revokes invitations still pending for them.
- Revoking an invitation that was accepted is 409 `invitation_accepted`, and the
  grants stay. Change them in the team.
- `POST files/` answers 409 `too_many_unused_files` when the account has 20
  personal uploads (avatar, transfer proof, support image) that are not used yet,
  rejected ones included.
  Unused files expire after a day. Catalog and inspection photos have no such limit.

## Google sign-in

`GET /api/v1/google/config/` returns `{"client_id": null}` when Google sign-in
is disabled, or the public Google Web Client ID. The storefront loads the
official button only when the ID is present. Its popup callback submits the
ID token as `{"token": "..."}` to `POST /api/v1/google/` using the existing CSRF
bootstrap and browser session flow, including the guest cart. Only verified
Gmail or Google Workspace addresses can establish address ownership in this
flow. For Google accounts with other email hosts, the API returns
`google_email_not_authoritative` and the storefront offers email sign-in.

## Equipment pictures

`card_image` (lists, search, comparison, cart, quote, booking, assistant) and each entry
of `images[]` on the equipment page have one shape. `card_image` is `null` when there is
no usable picture, and equals `images[0]` when there is.

```json
{
  "position": 0,
  "labels": {"ar": "منظر أمامي", "en": "Front view"},
  "url": ".../api/v1/catalog/images/<uuid>/",
  "transparent": true,
  "small": {"url": ".../catalog/images/<uuid>/", "width": 512, "height": 384},
  "large": {"url": ".../catalog/images/<uuid>/large/", "width": 1200, "height": 900}
}
```

- **Lists and cards load `small`.** `large` is for the equipment page only. `url` equals
  `small.url` and stays for older clients.
- `width` and `height` are real. A small upload is never enlarged, so `large` can be
  smaller than 1200. Set both on the `<img>` so the page does not jump.
- `transparent: true` means the background was removed: show it whole on the frame colour.
  `false` is an ordinary photo: show it in the same 4:3 frame with a 7% margin.
- `transparent`, `small` and `large` are `null` together for a picture stored before sizes
  existed. Use `url` then.
- The address does not change when the staff choose the other version. Keep the
  revalidation the server asks for (`max-age=0, must-revalidate`, `ETag`).
- Catalog links are absolute; cart, quote, booking and assistant links start with `/`.

The first ready picture by position is the card. Pictures of unpublished, suspended or
archived equipment return 404, even with an old `ETag` and even to staff on the public
API. Storage trouble returns 503. Treat labels as plain text, and keep a bundled
placeholder for `null` and for a picture that fails to load.

### Staff: from upload to choice (`catalog.manage`)

| Step | Request | What to show |
|---|---|---|
| 1 | `POST /files/` with `purpose=catalog_image` | Upload progress. JPEG, PNG or WebP, up to 10 MB |
| 2 | `GET /files/{id}/` until `ready` or `rejected` (422) | The photo can be used from here on |
| 3 | `PUT /staff/catalog/{model}/images/{position}/` | Linked. The public sees the original |
| 4 | `GET /staff/catalog/photos/{id}/` while `cutout_state` is `pending` | "Removing the background". About five seconds, longer in a queue |
| 5 | `PATCH /staff/catalog/photos/{id}/` with `{"version": "cutout"}` or `"original"` | Changes the published picture at once; can be undone at any time |

Steps 3 to 5 work in any order after step 2. **A cutout is never published without step 5.**

| `cutout_state` | Meaning | What the page does |
|---|---|---|
| `pending` | Waiting or in progress | Let the person leave; the original is live |
| `ready` | Good. `recommended` is `cutout` | Both side by side, cutout suggested |
| `suspect` | Parts may be missing. `recommended` is `original` | Both side by side with `cutout_message`; choosing it is allowed |
| `failed` | No usable cutout | `cutout_message`, and "try again" (`POST .../cutout/`) |
| `unavailable` | The server has no model, or had no memory for it | `cutout_message`, and "try again": it works once the model is installed or memory is free |
| `not_needed` | The upload had no background already | Nothing to choose |

- `versions.original.preview` and `versions.cutout.preview` carry `url`,
  `download_reference` and `expires_at`. Send the reference as `X-File-Reference`. It lasts
  five minutes, for that version and that member only.
- `guidance` has two bilingual texts: what to photograph, and when to keep the original.
- Choosing a cutout that does not exist returns 409 `cutout_not_ready`. Archived equipment
  refuses changes with 400.
- Before an item uses a photo only its uploader sees it (404 for colleagues). Afterwards
  every `catalog.manage` holder can compare and choose.
- The uploaded file itself is kept on the server and has no address: it may carry the
  place where it was taken.

Postman requests 27 to 33a show all of it.

## Catalog search and match quality

`GET /api/v1/catalog/?q=...` matches the words as written first. Only when nothing
matches does it accept typing mistakes, Arabic spelling variants, and foreign names
in Arabic letters. The page envelope adds a required `match_quality`:

| Value | Meaning | What the page does |
|---|---|---|
| `good` | The results contain every word, give or take a letter | Show the results. The assistant stays a quiet option |
| `weak` | A guess at a misspelled word, or a match for only part of the search. Often right, never certain | Show the results as "closest results", and offer the assistant clearly |
| `none` | Nothing to show, including after `available_only` or other filters | Offer the assistant clearly, with a way to clear the filters |
| `null` | The request has no words | Nothing to say about quality |

Every page of one search carries the same value. When opening the assistant, pass it
the text the customer already typed. Numbers are never guessed: `te 71` does not turn
into TE 70 silently, it returns `weak`.

### Searches without a result (staff)

`GET /api/v1/staff/search-misses/` needs `catalog.manage` and lists words that found
nothing (`none`) or only a guess (`weak`), the most frequent first, with `count` and
`last_searched_at`. `?quality=` keeps one kind. Searches with a filter are not counted,
and nothing says who searched. After adding the missing name as an alias, send
`DELETE /staff/search-misses/<id>/`. A phrase searched again without a result returns.

## Booking number

Every booking has a `booking_number` such as `RN-482731`, next to `booking_id`, in the
booking list, detail, result, operations, dashboard, conversation and settlement
responses. Show it wherever a person reads or says the booking. Keep `booking_id` in
addresses and requests: the number opens nothing. Render it left to right.

`GET /api/v1/staff/bookings/?number=` finds one booking for the team. It accepts what a
customer says (`RN-482731`, `rn 482731`, `482 731`, Arabic digits) and answers 400 for
anything that is not six digits. An empty value is no search and returns the usual list.

## Emergency closures and repairs (staff)

`GET /api/v1/staff/emergency-closures/` lists closures, newest first. Offer the cancel
button only when `can_cancel` is true. `POST .../<id>/cancel/` needs a `reason`. A closure
cancelled after it began answers with `ends_at` set to that moment and the first end in
`planned_ends_at`: those hours stay closed for late fees and no-show. After the end it
answers 409 `closure_ended`.

A unit in `maintenance` returns with `POST /api/v1/staff/units/<id>/repairs/` and a `note`.
Do not correct the return inspection for this: a correction changes the customer's record
and can release the deposit. 409 codes: `unit_out`, `inspection_required`,
`unit_not_in_maintenance`. `GET` on the same address lists the repairs.

## Other options for an unavailable item

`GET /api/v1/catalog/<slug>/availability/?start_date=&end_date=&quantity=` needs both
dates (`quantity` defaults to 1) and returns `availability`, `verified_quantity`,
`availability_checked_at`, and, only when the item is `unavailable`:

- `next_available`: the first later `{start_date, end_date}` of the same length with
  the whole quantity available, or `null`.
- `searched_until`: the last pickup date that was verified. When `next_available` is
  `null` and this has a date, say "nothing free until that date". When both are `null`,
  promise nothing: too few units are in service for this quantity, or later dates could
  not be verified. Suggest a smaller quantity if it was above one, or an alternative.
- `alternatives`: up to four catalog cards of the same category, available for the same
  dates and quantity, closest daily price first.

Closed days and invalid periods return the same 400 fields as the catalog. This is
information, not a reservation. It shares the `search` rate limit, so request it when
the customer picks dates, not while typing.

`GET /api/v1/catalog/<slug>/rented-with/` returns up to six catalog cards (a plain
array): the accessories the shop chose for the item first, then its partners in
published packages. Optional dates annotate each card with availability. An item with
neither returns `[]`: hide the section.

## Catalog availability filter

`GET /api/v1/catalog/?available_only=true&start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`
returns published equipment verified available for both dates and the requested
`quantity` (default 1). Other filters and ordering narrow the candidate set before
verification. The standard pagination envelope contains only verified available
models. Its count and page links reflect the filtered set.

- Both dates are required. The existing headquarters calendar rules and
  field-level validation errors apply.
- Every matching model is checked, however large the catalog is. The former
  `availability_search_too_broad` error no longer exists.
- If the rental calendar is unavailable or any candidate cannot be verified,
  HTTP 503 returns `code=availability_verification_unavailable` without a count
  or partial results. Keep this state distinct from a successful empty list.
- Omitting `available_only` or setting it to `false` keeps the existing behavior.
  Dates then annotate the requested page with availability. This catalog check is
  informational. A later quote or confirmation still checks the requested dates
  and quantities against current inventory.

The [Postman collection](../../postman/Rentiva.postman_collection.json) includes
example 03/01a for filtering and the missing-dates response.

## Notifications

`GET /api/v1/notifications/` lists the newest first; `?unread=true` lists unread only.
Each row is ready to show: `title` and `body` in the account's saved language, `link`
(a site page, never an API path), `category` (`money`, `booking`, `claim`, `support`,
`security`, `team`, `account`), `importance` (`high` asks for action or attention) and
`audience` (`customer` or `staff`). `receipt_number` is null unless money moved.
Choose icons by `category` or `kind`; never parse the text.

- Poll `GET notifications/unread/` for the counter. There is no WebSocket.
- `POST notifications/read-all/` needs `up_to`, the newest id on screen, so a notice
  that arrived meanwhile stays unread. It returns the new counter.
- A staff notice leaves the list when its grant is withdrawn; its id then gives 404.
- Sign-in links (activation, password reset, address confirmation) are never listed.
- Links that have no better page yet: claims open the booking, support opens `/account`,
  mail review and conversations for staff open `/staff`.
- `GET`/`PATCH notifications/preferences/` has `support_email`, `pickup_reminder_email`
  and `staff_digest_email`, all true until changed. Send only what changes. Show the last
  one to staff only. Money, security, return and objection mail cannot be stopped.
- `POST staff/deliveries/{id}/resend/` with a `reason` sends stopped mail again. Stable
  codes: `delivery_not_stopped`, `delivery_match_required`, `delivery_switched_off`,
  `delivery_no_longer_valid`.

## Portal data

`GET /api/v1/dashboard/` requires the active owner. It returns upcoming/active
booking counts, at most five current bookings ordered by due time/ID, wallet
amounts, unread notifications, unseen visible support replies and open current
settlements. `booking_list_url`, `support_url` and `settlements_url` lead to the
existing paginated APIs. Opening the dashboard never marks messages/notices read.
Accounts sharing an organization name share no resources. Full booking history,
revisions, wallet ledger, refunds, support, inbox, profile/security/preferences
use their existing scoped APIs.

`GET /api/v1/staff/me/` returns current explicit grants and entry routes. No
`is_staff`/manager shortcut unlocks finance, support bodies or evidence. Re-fetch
on navigation and permission errors; every target still checks its own grant.
Support stays assigned: `support` enters `/conversations/`, while the separate
`support.assign` grant enters the summary queue at `/staff/conversations/`.
Operation and finance serializers remain separate.

`available_actions` in ordinary booking reads is derived from state. The dashboard
also hides amendment/extension when commercial operations are closed, retaining
cancellation/copy where the state permits them. Other booking screens combine
state actions with `/operating-status/`. An action is an invitation to review,
not authority or a capacity/financial promise. Confirmation rechecks everything.
An idempotent replay retains its original result, including state actions; fetch
current booking/operating status before showing a later live action.

### Quotes and customer booking management

- `POST /cart/quote/` takes the current cart revision and agreement details. Review
  the saved pickup window, return deadline, item quantities, quoted availability,
  general and item terms, rent, and deposit before sending `POST /bookings/`.
  Confirmation checks current availability, terms, wallet funds, and the
  commercial gate before charging rent and holding the deposit.
- A current cart revision has one resumable quote. `POST /cart/quote/` returns
  `201` when it issues a new one and `200` when it resumes the current record.
  `GET /cart/` returns its ID and expiry in `pending_quote` while it is actionable.
  An explicit `renew_quote_id` lets the owner review changed pricing or agreement
  details. An unchanged refresh returns the same quote. Older drafts for that
  revision become superseded and are omitted from the list. An edit to cart
  choices or dates invalidates quotes tied to its previous revision.
- Successful confirmation of a cart quote clears its lines and dates and advances
  the cart revision in the same transaction as the booking and wallet movement.
  A failed confirmation leaves the cart available for recovery. A committed replay
  never clears the cart again. Phone quotes leave the customer's cart available.
  If a legacy booking already used the current cart revision, `completed_booking_id`
  links to it and the existing selections remain available for explicit edits.
- Owner quote reads include `booking_id` for the booking created from that quote,
  or `null` before confirmation. The booking link stays valid after amendments.
  Booking summaries expose the saved `timezone` so times can be rendered in the
  agreement's local zone even after an operating settings change.
- When a quote or booking agreement is presented, each item can include a
  `card_image` from the currently published catalog. Images are presentation
  metadata and are resolved in bulk without changing the saved agreement or
  the price comparison. A removed or unpublished image is represented by `null`.
- Keep the original idempotency key and inputs when the result is uncertain. Use
  `GET /operations/{key}/?action=booking_confirm|booking_change` to recover the
  committed result. On recovery, navigate to the current owner booking read.
- In a change preview, `new_rent_minor` and `new_deposit_minor` describe added
  charges and holds. Updated agreement totals are in `difference.agreement`.
  The remaining difference fields describe the fee, rent refund, deposit release
  and net due or credit. A failed confirmation leaves the current booking intact.

## Reports and export

`GET /api/v1/staff/reports/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD&kind=operations|finance`
requires `reports.view`. Dates are inclusive headquarters local dates, with a
maximum366-day range; DST uses IANA local-midnight boundaries. The result is
paginated and includes timezone, date bounds and generation instant. Missing
published timezone returns503 `report_configuration_unavailable`.

Operations rows count bookings **created in the period, grouped by their current
state and local creation date**. They are not pickup/return forecasts; use existing
`staff/today`/`staff/calendar` for those. Finance rows aggregate ledger movements
by event date, kind, currency and exponent. `amount_minor` is signed available
balance movement and `held_minor` is signed held movement. They are not revenue,
current wallet liabilities or a booked-rental valuation. Summing both does not
create an accounting profit report. Counts count entries, not customers.

`GET /api/v1/staff/reports/export/?start_date=...&end_date=...` exports the same
finance aggregates as UTF-8 CSV. It requires **both** `reports.view` and the separate
`finance.export`, rechecks/holds grants through generation, and writes an
`AuditEvent` with actor, bounds, timezone and row count. It includes no customer
names/IDs/email, transfer references, account destinations, evidence or support
text. The bounded aggregate export is an attachment, private/no-store/nosniff;
it does not create a public stored file. Invalid/unauthorized export writes no
audit of successful export. The export endpoint ignores `kind` and always exports
finance; no detailed transaction export is introduced.

## Public content

- `/headquarters/`: allowlisted pickup address/directions/contact, timezone,
  workdays/holidays/hours/pickup/return and currency. Workdays use Python weekday
  numbering (Monday0 through Sunday6). Internal allocation budgets,
  provider/channel data and commercial configuration do not appear.
- `/policies/current/`: current published bilingual agreement terms, unchanged.
- `/content/` and `/content/{slug}/`: paginated published bilingual pages from the
  active immutable OperatingVersion; draft/missing pages404. `settings.manage`
  edits `configuration.public_pages` through existing `/staff/settings/`.
  At most50 unique slugs, explicit ar/en title/body, no unknown fields. Omitted
  pages inherit; `[]` clears them. These can hold privacy, rental-policy and FAQ
  content. No production legal text is seeded or approved by implementing reads.
- `/guides/{slug}/`: existing published equipment name/description/guide. Hidden
  sectors/categories/models404. Catalog editors keep the existing guide workflow.

Treat page bodies, catalog labels and assistant reasons as untrusted plain text.
Escape them; no raw HTML injection. Account/billing/security details and avatar
references are never public content.

## Cart presentation and reviewed edits

Top-level cart lines return `labels` and `components` on reads, writes and
revision conflicts. Equipment uses its published name when available. A package
returns the labels and component quantities of its pinned version, including
excluded options, so its owner can review and restore them. Suspended or archived
equipment has no display name in this response. Pending guest merge previews
use the same line presentation, including the pinned package's optional items
and stored exclusions. The owner-only merge list remains paginated.

For a revisioned PATCH, clients may supply `expected_line_ids` with the full
set from their last read. It detects a replaced cart with a coincidentally equal
revision and returns the ordinary 409 with the current cart before editing.
New `package` lines may include `package_version` to guard the version reviewed
by the customer. A stale version returns a validation error. Edits through
existing line IDs keep their pinned version. Availability and amounts belong to
the server preview and remain observations at `checked_at`.

Cart reads, writes, and revision conflicts include nullable `card_image` on
equipment lines and pinned package components. It contains `position`, `labels`,
a same-origin `url` for the first ready published catalog image, and the sizes
described in "Equipment pictures". Missing
images and unpublished equipment return `null`. Package lines use the image of
an essential component in the storefront when one exists. This also applies to
the line and component representations in pending guest carts.

Equipment, packages and assistant selections share the revisioned cart write.
A write can omit dates. Omitting them keeps the existing period, if any. A
different period still requires the storefront confirmation for the whole cart.
Every net increase is checked against aggregate eligible stock, including
retained lines and included package components. With saved dates, the write
also checks availability for the period. A rejected increase leaves the cart
and revision intact. A 400 response may include `code` equal to
`cart_quantity_unavailable` or `cart_verification_unavailable` and a `models`
list identifying affected slugs.

Setting dates on an existing cart refreshes the full availability preview
while keeping selections editable. Without dates this preview is pending.
Quote creation requires both dates and checks all requested quantities again.
A cart write or preview holds no stock. The guest-to-account merge keeps the
previously saved choices for review. A merged cart can need quantity changes
when the combined demand exceeds capacity. The same quote checks apply.

## Assistant preview

The suggestions and session-end routes require an authenticated account.
An unauthenticated request returns 401. Both assistant entry points offer
sign-in and registration and return to the entry point after sign-in.

`POST /api/v1/assistant/suggestions/` retains the request schema.
Each verified item can include its published `card_image` in the same shape
as the cart, and a `deposit_per_unit_minor` for display alongside `daily_minor`. Two optional
fields extend `assistant-catalog-v1` in the Groq preview. `rental_details`
contains the accepted paired ISO dates and/or integer `budget_minor` with
`currency`. When parsed from chat, `budget_text` is normalized in major units
for the editable input. Echo the accepted brief on the next turn. Respect
`project_changed` even on a failed turn. Reset previous task controls before
applying any new fields. `related_package` contains a published slug and labels
for a separate package review link. Never append this link as a cart line.

For example, the following response excerpt represents a synthetic three-day
estimate above the user's rental budget. The client must not enable Apply.

```json
{
  "status": "no_fit", "code": "budget_insufficient",
  "rental_details": {
    "start_date": "2027-01-10", "end_date": "2027-01-12",
    "budget_minor": 2000, "currency": "USD", "budget_text": "20.00"
  },
  "rent_minor": "4500", "deposit_minor": "5500", "currency": "USD"
}
```

Only the latest unchanged `suggested` response can apply to the cart. Treat
`catalog_options`, `published_details`, `no_cheaper`, `no_alternative`,
`package_required`, `invalid_period`, `budget_unclear` and `availability_unknown`
as non-applicable. A failed verification cannot establish a capacity shortage.
Do not retry writes automatically. If a cart result is uncertain, direct the
customer to the cart. Session expiry clears the old context and keeps the
draft for explicit resubmission. [Preview limits](ASSISTANT-ACTIVATION.md).

## Language, money and dates

The current account's ar/en preference precedes visitor `Accept-Language`, then
configured fallback (initially ar). Account preference falls directly to configured
fallback when unset. JWT authentication selects it before parameterized DRF field
validation; request scope restores the prior thread language after response.
Email signup saves the request's resolved Arabic or English language as the new
account preference before recording activation mail.
`Content-Language` states the chosen language; private responses vary by
Authorization/Cookie/Accept-Language. Success notices and the two typed cart preview problems also follow this locale,
including problem payloads inside200 or409 responses. Customer/support text and
saved agreements/catalog content are preserved. Error `code`, IDs and payload keys are stable;
translate display text, never branch on it. Domain/static errors use the shared
Arabic catalog; standard field errors use Django/DRF catalogs. Bilingual public
content remains explicit ar/en rather than deleting the other version. Existing
account and notification mail share translated text/HTML templates and language
fallback, tested separately. The deterministic assistant's synthetic semantic
content remains governed by S12; language handling does not prove real model quality.

Amounts remain decimal integer **strings** in minor units, with currency and
exponent. This includes public catalog and staff price-version outputs. Send price
amounts as strings; legacy numeric staff price input remains accepted with the
existing0..2147483647 bounds. Bookings/quotes retain their saved metadata and agreements. Instants
are ISO8601 with timezone; local dates remain YYYY-MM-DD with the headquarters
IANA zone. Render mixed-script model names/IDs/numbers with bidi isolation in06.

## Cache and offline allowlist

All API responses stay `no-store`, except successful published catalog images and
the explicit `/api/v1/catalog/snapshot/` projection, which use
`public, max-age=0, must-revalidate`. No-store applies to errors too. Catalogue
list/detail/comparison prices and all dated/live availability require online
revalidation; they cannot be treated as cached offers.

The paginated snapshot bypasses authentication intentionally and returns only
published `id`, `slug`, bilingual `names`, `description`, `guide`, plus `fetched_at`,
`offline_only=true`, `requires_online_recheck=true`. It has no price, available
quantity, policy terms, file references, identity or account preference.06 may
store this explicit public projection, show its age/offline status, and request
fresh catalog/quote data on reconnect before any decision. A suspended model
vanishes from subsequent online snapshots; previously stored public text can
remain stale offline and must be labelled accordingly. No bulk private export
or snapshot is introduced.

Stage06 must use a positive SW allowlist: bundled fingerprinted assets, public
catalog images and the explicit public snapshot only. Exclude **all other API
paths**, schema, auth/CSRF, profile/avatar and authenticated blob URLs, files,
cart/quotes/bookings/operations, wallet/topups/refunds/settlements, support,
notifications/preferences, assistant sessions and every staff route. Respect
no-store even on401/403/404/409/429/503. Never cache authenticated navigation HTML.

On logout/session change: revoke using current cookie/CSRF, clear in-memory access,
private query state and blobs/object URLs, assistant context and old SW caches;
reset live carts/resources, navigate to signed-out state and fetch identity again.
Do not render previous account data while fetching the next account. A deep link
is a location, not permission. Offline UI must show unavailable private content,
not stale identity/money/availability. SW version upgrades remove obsolete caches.
Account pages and mailed deep links have private no-store shell
responses. Mail links suppress referrers and are omitted from access logs.

## Money and cancellation additions

### Refund destination verification before confirmation

When `POST /api/v1/refunds/preview/` returns `needs_review`, it includes an
`authorization_preview_id` and `authorization_expires_at`. With explicit consent
for the amount and original funding destinations, the customer posts that ID as
`preview_id` to `/api/v1/refund-destination-reviews/authorize/`. Retrying an
accepted preview returns its verification request, including any resulting refund.
Finance reads pending items under `/api/v1/staff/refund-destination-reviews/`
and opens the item to find the original funding sources that need review.
Finance source reads include `topup_id`, the public ID for the staff view of the
original top-up. The existing refund source destination command records evidence and its version.

The authorization freezes the funding sources, amount per source and any already
known account. When all the original destinations are verified and the same
amounts remain available, the wallet transaction creates the refund and reserves
it exactly once. A newly verified account for a previously unknown destination
must be the original account recorded for that source. The final request enters
the existing finance processing workflow. Before verification no amount is held.
A different account or insufficient funds on the agreed sources returns
`destination_changed` or `balance_changed` and requires new consent. Additional
verification evidence on the same available account can be accepted without re-consent.

Customers can list and open their own verification requests. `authorized` shows
whether a customer explicitly authorized this route. `refund_requested` includes
`refund_id`. The legacy amount-only `POST /api/v1/refund-destination-reviews/`
and previous requests remain verification-only. Their `ready` state still leads
to a fresh preview and customer confirmation.

### Staff refund recipient and original funding

`GET /api/v1/staff/refunds/{refund_id}/` includes the wallet owner's
`customer_email`. Each staff refund part includes the verified sender's
`payer_reference`, the original funding transfer's `transfer_reference`
and `topup_id`, and the part's destination account and version. The part
continues to show the destination frozen on a started attempt after a newer
destination is verified for the same source. These fields are finance-only.
Customer refund details and previews continue to show masked destinations.

### Top-up receiving instructions and one-step review

`GET /api/v1/topups/instructions/` supplies the receiving institution, beneficiary
and account when top-ups are available. Its `channel` is null when
top-ups are closed. The legacy test instructions have a null channel ID.
The top-up form passes the displayed `channel_id` with the evidence and saves
that snapshot on the request. This also works after the instructions rotate
for a customer who already transferred to the previous account. Clients that
omit `channel_id` use the current instructions. Existing top-ups retain their
legacy test account.

`GET` and `PUT /api/v1/staff/topup-channel/` require `settings.manage`. The
update includes the last observed `expected_channel_id` (null on first setup).
The same saved values can be retried. A different edit against a replaced
version returns `topup_channel_changed`. A previously registered receiving
account retains its institution code across versions. The display name is
editable. Currency remains the published USD configuration.

Finance checks the receipt against the receiving institution's incoming record.
`POST /api/v1/staff/topups/{topup_id}/review-and-approve/` takes its verified
reference, minor amount, date and previous review ID. The server takes the
receiving scope from the request and matches and credits atomically. An
identical committed approval is replayable without an additional ledger
entry. Duplicate verified references in the same receiving scope are refused.
A mismatch returns `needs_matching` without a credit. Documenting customer
confirmation requires the same recorded transfer details and an internal note.
Use the existing `match/` action with a note when no complete record is
available. The customer-facing detail exposes `review_status` without the
internal note. None of these actions initiates a bank transfer.

### Top-up correction preview

Finance reads `GET /api/v1/staff/topups/{topup_id}/correction-preview/` for an
approved top-up. The response includes `deductible_minor`, `held_minor` and
`remainder_minor` for its original funding source. The remainder is the
portion of the original credit that cannot be deducted immediately, including
any held portion. All amounts use decimal strings of minor units.

When confirming through `POST .../correct/`, the storefront sends
`expected_deductible_minor` from the preview with the reason. The server checks
it while locking the wallet and source. If it changed, the server returns
`409 topup_correction_changed` without recording the correction. The field is
optional for earlier API clients. A matching retry returns the saved
correction. A zero deduction records the unresolved amount without creating a
balance entry. Any remainder stays separate from the wallet balance.

### One transfer, corrected money and own accounts

Bank references (`submitted_reference`, `reference`, `transfer_reference`) accept
spaces, invisible direction marks and Arabic digits. The server removes the
spaces and marks, writes digits as 0-9 and returns the clean form. Letter case is
kept for display and ignored when comparing, so `TX-ab12` and `tx-AB12` are one
transfer. A second top-up for a credited transfer returns
`409 transfer_already_verified` with the recorded `reference` and the `topup_id`
of the credited top-up. Both fields go to finance only.

A corrected top-up no longer funds refunds. Starting an unsent refund part from
it returns `409 refund_source_corrected` with its `topup_id`. Finance rejects
that part and its amount returns to the wallet. Other parts continue. Refund
previews and verification requests skip corrected sources. When the rest of the
balance is not enough they return the same code with `refundable_minor`, the
amount that can still be sent.

Nobody decides about their own money, the shop owner included. Matching,
approving, rejecting or correcting one's own top-up, verifying a destination,
processing a refund part, and publishing or deciding a claim return
`403 own_account_refused`. A colleague with the `finance` grant does it.

### Full cancellation grace

The staff settings endpoint accepts `configuration.cancellation.grace_minutes` for
`settings.manage` only (integer 0–120, omitted section inherits, default 60, zero
disables the additional window). This does not open commercial operations.
Review the supplied agreement before confirming. A change in the duration forces
a new review. The saved agreement exposes optional `cancellation.grace_minutes`
and an ISO timestamp `cancellation.grace_ends_at` once confirmed. Before this
exclusive cutoff full customer cancellation waives the first-day fee.
The cutoff is capped at pickup start, never extended on amendment, and absent
from legacy agreements. The ordinary inclusive 24-hour full-refund rule still
applies independently. Partial changes and no-shows receive no grace.
Use the cancellation preview totals and expiration supplied by the server.
