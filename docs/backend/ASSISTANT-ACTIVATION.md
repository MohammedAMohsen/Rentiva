# Assistant activation handoff

Slice 12 implements the `assistant-local-v1` contract with a local deterministic
simulator. The application can test this boundary and develop the stage 06 UI
without choosing a provider, installing an SDK or possessing a key. No external
client or model-selection path exists; a key alone cannot activate one.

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
budget; a session ID alone grants no access. Guest/account contexts never merge.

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
telemetry while retaining unlinked necessary budget aggregates. Guest cookies
expire at 47 hours; guest/IP quota rows and ended session identifiers have a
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

The owner scheduled integration **after completion of 06-frontend and before
final documentation/readiness approval and publication in 07-launch**. Backend14
and the 06 handoff must carry this unfinished checkpoint. Local acceptance cannot
close it. At that point:

1. Select/approve the provider, model/settings, current costs and spending limits,
   account/region access, current data/retention terms and exact dependencies.
   Recheck primary provider documentation and obtain the owner's access/cost
   approval before any external connection, even a free synthetic trial.
2. Implement the replacement adapter explicitly. Future configuration placeholders
   such as `ASSISTANT_PROVIDER=<approved-provider>`,
   `ASSISTANT_MODEL=<approved-model>` and
   `ASSISTANT_PROVIDER_SECRET=<secret-reference>` describe requirements only:
   they are not active settings in slice 12. Add explicit enable/disable controls,
   secret handling and validated timeout/schema/tool/error/usage contracts.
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
