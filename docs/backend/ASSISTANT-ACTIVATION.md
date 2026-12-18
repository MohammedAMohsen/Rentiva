# Assistant activation handoff

## Groq chat in Frontend slice 02

The owner selected Groq Free for the local provider trial on 2026-12-13.
Create a key in [Groq Console](https://console.groq.com/keys) and save it as
`GROQ_API_KEY` in the Git-ignored `backend/.env`. The operator keeps the Groq
account on Free. Rentiva does not inspect or change the provider's billing plan.
Run `bash backend/scripts/preview_storefront.sh --groq` from the product root.
The launcher uses the isolated PostgreSQL preview and sends only the selected
provider credential to Django. The regular preview keeps live providers disabled.

Groq receives minimized briefs and up to five published search candidates, or
the bounded public components of the requested package. The server calls
`qwen/qwen3.8-27b` through the Chat Completions API and requests strict structured
output. Rentiva owns all catalog reads, price and availability checks, and
explicit cart requests. The live contract is `assistant-catalog-v1` with
`mode=groq`. Groq enforces the account's Free plan limits. One assistant turn
uses up to two provider requests. Rentiva applies its account and session quotas
outside the isolated Groq preview. The local preview skips the minute, day,
session turn, and accumulated session token quotas. Execution deadlines and
session ownership apply in both environments. A provider throttle uses the
existing busy state. Testing uses synthetic rental briefs and data.

### Local conversation review, 2026-12-17

The API remains `assistant-catalog-v1`. See the [web review and replay
cases](../frontend/reports/assistant-preview.md). The accounts launcher uses the
simulator by default. Add `--groq` after `--accounts` to use the live provider on
8042 with the accounts preview data. The two previews keep separate databases.
Never submit personal data to the external preview.

A mounted chat sends `task` and at most four earlier successful user requests
in reverse order (600 characters shared). It prioritizes recent corrections and
keeps the project opener when space permits. A previous clarification can be
sent as `previous_question`. The provider sees a redacted brief, recent validated
model IDs/quantities, bounded vocabulary from up to 16 published categories,
up to five public exact name/SKU references, and, if needed, a second turn
with bounded published choices (names, daily minor rates, category, or kit
components). It receives no guest/session or account identifiers. The 6,000
byte transport bound trims optional vocabulary/history first. Redaction is
not anonymization. No raw prompts or provider responses are logged by this
flow. The Groq session retains validated model/quantity pairs and category
exclusions, including across the owned execution lease, without persisting
a transcript. Dates, budget, query and compatibility facts are resent by the
UI. New tasks clear the old options, exclusions, history and selection. A
failed send keeps an editable draft. Identity changes unmount the chat.

Groq identifies intent, queries, units and exclusions. Its second response
can select only IDs from the current candidate set. Neither round can supply
display prose, prices, tools, cart writes or policy decisions. Django renders
localized guidance and validates sector, publication, whole kit multiples,
explicit compatibility facts, availability and costs. Explicit store questions
use published page links. The application can refresh a selection without a
second generation. Alternative search stays in the same category and cheaper
search requires a strictly lower published daily rate. A missing price is
not a zero rate. A related package is a separate review link. The amount
shown for individual items never quotes that package.

For open live music and interview projects, Django can resolve an unqualified
title locally or use a structured Groq intent. A scoped search takes one priced
published candidate per role in daily-rate order and applies the usual review
checks. This is a starting selection, with no claim about coverage, accessory
inclusion or venue suitability. A short venue or audience reply can reuse a
validated selection. The pending question supplies conversational context only.
An unambiguous ownership correction can narrow the selection by category.
The session storage format is unchanged. Suggestions and session-end requests require an authenticated account.

Use paired ISO dates and a clearly labelled total rental budget, or the
rental details form. A single labelled pickup or return can amend an existing
period. An ambiguous endpoint requires clarification. Changes extracted from
the newest message take precedence over the preceding form snapshot and are
shown in the next review. The client sends the resulting fields on subsequent
turns. Read [the response additions](FRONTEND-CONTRACT.md#assistant-preview)
before implementing another client. Relative dates, unstructured specification
claims and conversions are not evidence of a verified fit.

The preview changes do not enable production. Account terms, billing/retention,
provider quality evaluation and the separate production gate below remain open.

When quotas are enabled in a loopback storefront preview, the IP counter is scoped
per browser to separate observers and smoke tests.
The response identifies minute versus daily application limits in `limit_window`
when it returns `assistant_quota`. Session limits have separate machine codes.

[Groq Free limits](https://console.groq.com/docs/rate-limits) ·
[Structured output](https://console.groq.com/docs/structured-outputs) ·
[Data controls](https://console.groq.com/docs/your-data).

## Claude chat in Frontend slice 02

Rentiva renders the chat in `/assistant` and sends each bounded brief to Django.
The storefront also offers a floating chat. The dock and full page use the same
mounted conversation for in-app navigation, with no browser storage of messages.
When Claude is enabled, the server uses Anthropic Messages with
`claude-haiku-5-5` to identify search terms, ask supported clarifying questions,
and select from the published candidates returned by Rentiva. The server
rechecks the model, dates, availability, rental price and deposit. Applying a
selection is still a separate explicit cart write.
Live responses use `assistant-catalog-v1` with `mode=claude`. A successful
recommendation may include a bounded plain-text `reply` alongside the verified
item data.

Configure a Developer API key from [Claude Console](https://platform.claude.com/docs/en/get-api-key)
as `ANTHROPIC_API_KEY` in the server environment. Set
`CLAUDE_ASSISTANT_ENABLED=True` and `CLAUDE_ASSISTANT_DAILY_USD_CENTS` to the approved
positive daily limit. The isolated simulator and Claude cannot run together.
The credential remains on the server and is passed to the bounded HTTPS
subprocess in its input pipe. The integration makes requests only to the
[Anthropic Messages API](https://platform.claude.com/docs/en/api/messages/create).
Model terms and applicable retention remain subject to the account's
[data controls](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention).

The local review launcher accepts `bash backend/scripts/preview_storefront.sh --claude DAILY_USD_CENTS`
once the owner has approved an external trial and saved the key in
`backend/.env`. Replace `DAILY_USD_CENTS` with the approved amount in US cents.
It loads only the key from that file and continues to use the isolated preview
database. Perform the first external smoke check with synthetic rental
descriptions. Test credentials, billing, response quality, latency and actual
usage before approval of a wider rollout. The regular launcher keeps external
requests disabled.

Claude turns reserve usage before each request using the documented
[short-context text rates](https://platform.claude.com/docs/en/about-claude/pricing)
and reconcile when authoritative token counts are available. The application
budget is an admission limit calculated from those rates. Account billing and
token overhead still need verification in the approved external trial.

## Historical Backend slice 12 handoff

Slice 12 implements the `assistant-local-v1` contract with a local deterministic
simulator. The application can test this boundary and develop the stage 06 UI
without network access. The live Claude configuration above was added during
Frontend slice 02. A key alone still does not activate the integration.

## Current replacement boundary

`apps/assistant/adapter.py::complete(context, results, round_number, timeout)`
returns `(response, usage)`. A response contains either bounded `tool_calls`, a
final `result`, or a refusal. Usage is authoritative local-fake input/output
units or `None`; absent/unknown usage retains the worst-case reservation. The
implementation reserves 8,000 input/1,500 output units before each attempted
round. UTF-8 byte counts include the local instructions, schema version, context
and tool results; they are conservative synthetic bounds, not vendor tokens.

Only `search`, `package`, `compatibility` and `estimate` are accepted read tools.
They use published catalog facts, current dates/prices/capacity and bounded
selections. No SQL, HTTP, files, support, finance or booking mutation is exposed.
The final server pass rejects invented/private/wrong-sector IDs, duplicate or
invalid quantities and missing essential package components. It replaces any
fake price with current server prices. Compatibility confirms only explicitly
supplied specification facts; absent facts remain unknown and unit conversion
is not inferred. Matching facts do not constitute general operating/safety
advice. Provider reasons are not accepted as instructions or approved guidance.

A turn has at most two simulated rounds and four read-tool operations, including
final compatibility/estimate checks. Each round receives at most eight seconds
inside a 20-second turn deadline, with no automatic retry. PostgreSQL protects
quotas, one in-flight turn per principal, two globally and the synthetic daily
budget. Cancellation clears context immediately but keeps an ongoing execution
lease until completion or deadline; it does not refund unknown usage.

## Frontend 06 contract

POST `/api/v1/assistant/suggestions/` accepts a bounded task, optional search
query/sector/package, language, paired dates, paired budget/currency and owned or
required equipment specification facts. The caller resends the complete brief
structured context on each turn. An owned `session_id` continues the local task
budget; a session ID alone grants no access. The assistant requires an account for suggestions and session-end requests. Guest carts remain supported.

Responses distinguish `suggested`, `clarification`, `no_fit`, `unavailable` and
`fallback`, with machine codes, questions and limitations. `items` are review
candidates: a no-fit/unavailable response may retain a complete rejected package
to explain its cost/capacity. It must not be presented as a valid solution. Budget
compares rental cost only; deposit is separate. Without dates, availability is
`not_checked` and totals cannot be confirmed. With dates, availability is an
observation at `checked_at`, never a reservation or a later confirmation.

The UI renders all task/catalog/provider text as plain text, clears private
state on session end/logout/account changes and excludes assistant context from
shared/PWA/offline caches. Quota, missing configuration and accounting failure
responses include a direct-search fallback. Errors preserve ordinary cart
choices. POST `/assistant/sessions/end/` clears the current owned context.
Only an explicit ordinary PATCH `/cart/` applies chosen candidates using the
current cart revision. Quote and booking confirmation retain all existing checks.
No browser UI, live-provider behavior or actual website experience is established
by the backend's local checks.

## Data, cleanup and recovery

Outgoing local context contains only minimized task/query, language, dates,
budget/currency, equipment facts and necessary published tool results. Structured
private identity/domain fields are refused. Free text can still contain personal
information after redaction; it is not anonymous. No raw transcript or provider
response is persisted. Telemetry contains redacted status, local time, schema,
scenario and simulated units. Silk ignores assistant requests; exception
monitoring strips assistant request data and exception values.

Access expires at 30 idle minutes/two hours absolute, at most ten turns per task.
End/logout/closure clears context immediately; closure unlinks identity from
telemetry while retaining unlinked necessary budget aggregates. Legacy guest/IP quota rows and ended session identifiers have a
47-hour cleanup threshold, and telemetry 29 days 23 hours. These give the
10-minute sweep headroom below the approved 48-hour/30-day ceilings. Context
expiry is checked on access; physical purge relies on the scheduled worker or
`python manage.py purge_assistant_data`. Restore procedures must run this command
before exposing restored data, keep external calls disabled, exclude context
from isolated backups where possible and retain backups at most seven days.
Actual production backup/restore verification remains stage 07 work.

To disable locally set `ISOLATED_ASSISTANT=False`; search/cart/booking continue.
A fresh valid local task can resume after configuration/quota recovery; an ended
session is never silently reopened. Unknown reservations remain charged until
authoritative local evidence is reconciled. Local recovery proves this contract
only, not a future provider's acceptance, billing or deletion behavior.

## Required real-provider checkpoint

The original plan put the real-provider integration after stage 06. Work on
the Claude integration moved into slice 02 at the owner's direction. Before
external trial and eventual production acceptance, apply the applicable
checks below:

1. Select/approve the provider, model/settings, current costs and spending limits,
   account/region access, current data/retention terms and exact dependencies.
   Recheck primary provider documentation and obtain the owner's access/cost
   approval before any external connection, even a free synthetic trial.
2. Verify the explicitly configured adapter, its secret handling, and the
   timeout, schema, error, tool and usage contracts. Record the effective model
   and current regional and account availability.
3. Verify real tokenization/context accounting, reservation/unknown-outcome
   reconciliation, approved tariffs/billing/budgets, refusal/partial/429/5xx/
   network failure handling and rollback/disable recovery. Recheck permitted
   outgoing fields and actual account retention eligibility. A non-storage flag
   or a successful request does not establish provider deletion.
4. Reproduce frozen search/safety/application checks, then evaluate real language
   and recommendation quality: three runs of 80 held-out cases, independently
   reproduced, and at least 20 stratified blind owner/domain-human examples.
   Keep schema validity ≥98% and explanation rubric ≥4/5 in ≥85% as untested
   semantic/provider gates. Measure real latency, repeats, usage and billed cost;
   do not substitute fixture success, injected delays or agent self-scores.
5. Test the actual website in Arabic/English/RTL, on small screens and keyboard,
   including loading/empty/clarification/refusal/quota/fallback, session switches,
   explicit cart application, changed price/capacity and normal booking during
   provider failure. Obtain the owner's website review, close findings, update
   final documentation and then seek stage 07 readiness/publication approval.

No provider/model/tariff, external retention terms, external trial or expenditure
is approved by S12-D1–D5. See [the full amended plan](BUILD-PLAN.md#slice-12-decisions-approved-on-2026-11-16--local-only)
and [scheduled checkpoint](BUILD-PLAN.md#real-assistant-activation-checkpoint-after-stage-06).
