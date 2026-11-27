# Backend architecture decisions and amendments

Updated 2026-11-27. The approved reference architecture remains read-only. Record only owner-approved amendments here; draft implementation choices stay in [BUILD-PLAN.md](BUILD-PLAN.md).

## Existing owner-approved account amendment — A-01R

Source: [ACCOUNT-REVIEW.md](../starter/ACCOUNT-REVIEW.md) and [ADAPTATION-PLAN.md](../../ADAPTATION-PLAN.md). Accepted on 2026-11-07 before stage 05 preparation; this entry carries that decision forward and grants no new authorization.

- The customer avatar is optional, owner-only initially, through the unified private-file validation/storage/lifecycle in 05 slice 01. A new migration follows accounts 0007. Public profiles, people search, cover/social/identity fields and default-image seeding stay removed.
- Retain JPEG/PNG/WebP decoding, 10 MiB/50M-pixel outer ceilings, EXIF removal and a 512 px WebP derivative. Linking requires owner, avatar purpose and ready state. Failed replacement preserves the old reference; removal restores the null/fallback contract. Current authorization controls every private download; cleanup is reference/retention aware.
- Frontend stage 06 provides the neutral bundled fallback, authenticated blob loading, select/preview/replace/remove, error/loading/logout behavior and private cache exclusions. The avatar is not identity proof or an agreement snapshot.

## Existing owner-approved agreement/account-field review

The same accepted review keeps account contact/preferences and optional organization name, selects personal/organization per agreement, and snapshots reviewed organization/contact values in the quote/booking. It creates no permanent company account type, tenant, team wallet or shared access. Customer address/locality, organization website and extra legal/billing fields remain deferred until a specific need is approved. Changes to the saved profile do not rewrite earlier agreements.

## Stage 05 record

Preparation introduced no architecture amendment. The subsequent approval below settles the slice division, initial API/lifecycle settings and prerequisite scheduling. Slice 01 implements that scope; later business policies remain open in BUILD-PLAN.md.

## 2026-11-08 — Stage 05 plan and initial settings approved

The owner approved both planning files, the 14-slice division, advancing event persistence to topups in 04, and initial slice-01 settings: download reference 5 minutes; quarantine/unlinked-avatar grace 24 hours; single-use email-bound staff invitation 24 hours; upload scope 10/min. The owner also authorized independent-review subagents across all 05 slices/sessions and instructed starting 01, including A-01R. These approvals do not select HQ operating policy/providers or authorize Git publication/deployment.

The later 2026-11-08 follow-up authorizes automatic Git commit/push after every successful stage 05 slice; BUILD-PLAN.md and PROGRESS.md preserve that continuing instruction. It also confirms that material architecture proposals are raised with recommendations, approved by the owner and scheduled in their owning slice before implementation. This is a workflow clarification, not a product architecture change. Slice 01 has no pending architecture proposal; deployment/providers remain separate.

## 2026-11-09 — Slice 02 accepted and slice 03 settings approved

The owner accepted the slice 02 handoff and authorized slice 03. The following values apply to development, tests and project presentation in isolated environments. Production O-01 values remain open.

| Setting | Approved value |
|---|---|
| Headquarters time and storage | `Asia/Gaza` for local dates and windows, UTC for stored instants |
| Money | One HQ currency, `USD` with minor-unit exponent `2`, shared by prices, quotes and the future wallet |
| Operating week | Sunday–Thursday 09:00–18:00, pickup 09:00–12:00, return due 16:00, Friday and Saturday closed |
| Synthetic holiday | 2026-11-18 |
| Rental limits | 1–14 inclusive calendar days. Latest return is HQ local today + 60 days inclusive if open. |
| Quote feasibility | At most 10,000 assignment attempts or 250 ms, whichever comes first |
| Guest cart expiry | 7 days from the last edit |
| Quote expiry | 15 minutes from creation |

The owner approved PostgreSQL `btree_gist` under the [slice 02 tool card](reports/slice-02.md#postgresql-btree_gist-and-exclusion-constraints), subject to its isolated version, privilege, constraint, restore and rollback checks. This implements the existing ADR-001 decision. The demo configuration does not grant authority for commercial commitments.

## 2026-11-09 — Slice 03 accepted and slice 04 proof policy approved

The owner accepted closure of slice 03 and approved the following O-02 values and matching rules for slice 04 in isolated development, tests and project presentation. Read USD with minor-unit exponent 2 from the approved headquarters configuration. Use synthetic transfers and evidence.

| Setting | Approved value |
|---|---|
| Transfer proof | One static JPEG, PNG or WebP image per top-up request. Limit uploads to 5 MiB and 20 megapixels. Verify the actual format by decoding the image, strip EXIF and keep the reference and amount readable in the normalized copy. PDF awaits an approved inspection path. |
| Access | The proof owner and finance staff authorized for the resource may download it. Recheck the current permission on each download. |
| Temporary proof | Use a 24-hour expiry for rejected or unlinked uploads. Remove raw bytes after the normalized copy is durably stored and verified. |
| Linked proof | Retain for 30 days from final closure of the request or its latest related review. Suspend deletion during open matching, dispute or correction. Use a 7-day retention window for isolated backups if used. |
| Synthetic transfer identity | Enforce database uniqueness on the receiving institution, receiving account identifier and verified transfer reference across all customers. Preserve leading zeros and apply only documented channel normalization. Keep the verified identity for the lifetime of the isolated database, including after proof removal or credit reversal. |

Finance obtains the trusted reference from the receiving institution's record and matches the receiving account, currency and amount. Use amount, date and file checksum as corroborating details. An ambiguous transfer identity or an amount mismatch leaves the request in `needs_matching` until resolved. Confirm one verified identity and one wallet credit in the same transaction. Prove this in A5 with concurrent submissions from two accounts using different proof images for the same synthetic transfer.

The live channel and retention policy await the collection institution and its requirements. Before commercial use, confirm the operating jurisdiction, the channel's authoritative reference and uniqueness scope, the supported proof formats and sizes, original-file requirements, and retention for proof, verified-transfer records and backups. Other O-02 evidence categories and account closure remain with their owning slices. The owner will initiate slice 04 in a new session.

## 2026-11-10 — Slice 04 accepted and booking confirmation throttle approved

The owner accepted the published slice 04, authorized slice 05 and approved 10 booking confirmation requests per minute per authenticated account. Use a DRF scope for `POST /bookings/` across cart and phone quotes. Retain independent Nginx controls and the existing database-backed result lookup. This approval does not open commercial operations.

## 2026-11-10 — Slice 05 accepted and saved cancellation day clarified

The owner accepted closure of slice 05 and authorized slice 06. For late cancellation or no-show, use the saved price of the **first cancelled local day for each affected unit**, capped at the rent paid for that unit's cancelled days. For two cancelled days priced 40 and 60 in that order, the fee is 40. Attribute the fee to the oldest original allocations of the cancelled rent and restore the rest to its original sources. The exact 24-hour boundary, company inability without a fee and the separate late-return rule remain as approved.

## 2026-11-10 — Slice 06 accepted and slice 07 pickup and evidence policies approved

The owner accepted closure of slice 06 and authorized slice 07. The booking owner issues an eight-digit pickup code in their authenticated account after preparation. It is single use and expires after 30 minutes. Store only its digest. Issuing another code invalidates the previous one. Five failed checks for the booking in 15 minutes block further attempts until the window elapses. Issuing a new code does not reset that counter.

The owner approved the following O-02 settings for isolated development, tests and presentation. Accept up to four static JPEG, PNG or WebP photos per unit per handover or inspection record, with a ceiling of 5 MiB and 20 megapixels per image. Verify decoded content and strip EXIF. Clean rejected or unlinked uploads after 24 hours. Retain linked photos for 30 days from the later of operational closure or the latest claim or review closure. Suspend deletion for an open claim or review. The booking owner and authorized operations or finance staff can download within their current resource scope. Production evidence policy remains open.

The owner also approved suspending automated no-show when a recorded emergency closure overlaps any part of the saved pickup window. Show the affected booking to operations for review. If pickup cannot be completed, operations use the existing company-inability action with its full refund and no fee.

## 2026-11-13 — Slice 08 accepted and isolated slice 09 policies approved

The owner accepted closure of slice 08, then explicitly approved **S09-D1, S09-D2 and S09-D3 in the full detailed wording recorded in the plan**, for the isolated environment only. Source: the owner's instruction beginning “أعتمد S09-D1 وS09-D2 وS09-D3 بالصيغ التفصيلية المسجلة في الخطة، للبيئة المعزولة فقط.” The [complete approved text](BUILD-PLAN.md#slice-09-decisions-approved-on-2026-11-13) is the normative policy; the following table is a summary, not a replacement or an expansion.

| Decision | Approved isolated policy |
|---|---|
| S09-D1 — refund destination | Synthetic manual USD channel; finance verifies the original payer destination separately from the company's receiving account. Oldest eligible source first, masked versioned preview and customer consent. A verified alternative is for the same original payee and requires fresh consent. No added fee, arbitrary third-party redirect, or second send/release of an unknown part before matching. No new file category, live channel or provider integration. |
| S09-D2 — account closure | Current-password proof, zero balances/holds and resolved rental/refund/claim/correction obligations. No automatic cancellation, payout, debt forgiveness or history deletion. Atomically recheck owner/staff races, revoke sessions, prevent reactivation, minimize live profile data and retain protected history. Later registration with the former email creates a separate account. Pending delivery intents alone do not block closure; staff responsibilities require team management first. |
| S09-D3 — retention | Immediate minimization at successful closure; retain minimal identity, immutable agreements and necessary financial/audit/idempotency history for the isolated database's lifetime. Keep the existing 24-hour temporary-file and 30-day linked-evidence clocks, with open-review/refund/unknown/independent-claim preservation holds; closure does not shorten or restart those clocks. Isolated backups, if used, keep seven days and restoration reapplies minimization before access. |

These approvals settle the identified isolated destination/closure/retention prerequisites for 09. Production O-02, jurisdiction/live institutions and providers remain open; support evidence and schedules retain their owning slices. No deployment, live transfer or commercial opening is authorized.

The owner explicitly instructed recording the approval and updating the next-session handoff, **then stopping before implementation**. Policy approval is not a start instruction. Keep BUILD-PLAN.md, PROGRESS.md, PUBLICATION.md and this decision log local/uncommitted now; preserve and include all four requested handoff changes with the **first successful slice 09 publication** under the existing full-gate, independent-review, periodic-system-review and scoped commit/push procedure. Do not publish a separate handoff commit now. Capture the actual scoped implementation baseline only when the owner starts 09 in the new session.


## 2026-11-13 — slice 09 implementation within approved isolated policies

Implemented the approved S09-D1/D2/D3 using existing apps/transactions: versioned
verified original-payee destinations (including unavailable status), customer
preview/consent, source holds, one frozen manual attempt and explicit outcome
matching. Added finance-scoped reconciliation/report/export and protected
password-confirmed closure after atomic obligation checks. Closed identities use
non-personal unique placeholders; stale identity saves cannot reactivate them.
Evidence cleanup follows original source allocations, open financial cases and
the latest related closure/review, with Booking → Wallet → File ordering.
No new dependency, live channel, production retention rule or commercial opening.
The periodic post-09 trace and remaining 10–14/stage 06/07 work are in PROGRESS.md.

## 2026-11-13 — Slice 09 accepted and isolated slice 10 policies approved

The owner explicitly accepted closure of slice 09, then approved **S10-D1,
S10-D2, S10-D3 and S10-D4 in the proposed wording for isolated development,
tests and presentation**. Source: the owner's instruction beginning “أعتمد
S10-D1 وS10-D2 وS10-D3 وS10-D4 بالصيغة المقترحة للتطوير والاختبار والعرض
المعزول.” The [complete approved policy](BUILD-PLAN.md#slice-10-decisions-approved-on-2026-11-13)
is normative; this table summarizes it without extending the approval.

| Decision | Approved isolated policy |
|---|---|
| S10-D1 — attachments | Static JPEG/PNG/WebP, 5 MiB and 20,000,000 pixels per image, three per message; decoded-content validation, EXIF removal and a processed private copy. PDF/Office/archive/audio/video deferred. Current participant/team visibility applies; support receives only the permitted top-up summary, not independent finance-proof access. |
| S10-D2 — retention | Rejected/unlinked uploads 24 hours; linked attachments while open, then 30 days from latest final closure/review, with reopening and related matching/unknown-refund/dispute/independent-claim/documented holds suspending deletion. Text/assignment/receipt history lasts for the isolated database, subject to removal of unnecessary general-support content at account closure and protection of necessary cases/history under S09-D2/D3. Existing financial evidence clocks and seven-day isolated backups remain. |
| S10-D3 — hours | Sunday–Thursday 09:00–18:00, Asia/Gaza, current isolated holidays, separate support configuration. Messages accepted outside hours with the next opening shown; no response-time SLA. |
| S10-D4 — optional email | Site notice at visible-reply commit; ordinary optional email after 15 actual minutes if not displayed and current preference permits; important reply due immediately, still respecting preference. Group nearby replies, deduplicate, and recheck message display/preference/closed identity before sending. No sensitive text/attachments in email. 10 persists/tests the intent; dispatch/recovery stays with 11. |

No production support/retention policy, provider, deployment or commercial opening
is approved. The identified isolated 10 support policy prerequisites are resolved;
remaining reminder timings and live-provider decisions keep their owning slices.

The owner instructed recording approval and preparing the next-session handoff,
**then stopping before implementing 10**. Preserve the local edits to
BUILD-PLAN.md, PROGRESS.md, ARCHITECTURE-CHANGES.md and PUBLICATION.md and include
them with the first successful slice 10 publication under the existing complete
gate, independent/full-system-review and scoped commit/push procedure. No separate
handoff commit/push is authorized now. Approval of these policies is not the new
session's start instruction; do not create its implementation baseline yet.

## 2026-11-13 — slice 10 authorized implementation

The owner explicitly requested starting 10 in the application, preserving the four
local handoff edits and applying S10-D1–D4, with independent and post-10 full-system
reviews. No new policy prerequisite was found before coding. Documented preservation
release records a new review time; assignment may be resolved after customer closure,
and assigned staff can read protected history without creating new content. These
implement the approved retention/access contract. Channel dispatch/recovery remains 11.

## 2026-11-14 — slice 10 accepted; slice 11 policy review only

The owner explicitly accepted closure of 10, then requested recommendations for
the remaining isolated O-04/O-05 reminder, channel, retry and unknown-result
matching choices. The owner instructed preparing the new-session handoff **after
approval**, and stopping before implementing 11. The then-proposed
[S11-D1–D4](BUILD-PLAN.md#slice-11-decisions-approved-on-2026-11-14) were unapproved
at that checkpoint; the following entry records the subsequent owner approval.
Existing S10-D3/D4 and ADR-007 remain binding. No new package,
live provider, deployment or commercial-opening decision has been adopted.

## 2026-11-14 — isolated slice 11 policies approved and handoff prepared

The owner explicitly approved **S11-D1, S11-D2, S11-D3 and S11-D4 in their
detailed plan wording for the isolated environment only**. Source: the instruction
beginning “أعتمد S11-D1 وS11-D2 وS11-D3 وS11-D4 بالصيغ التفصيلية المسجلة في
الخطة، للإعداد المعزول فقط.” The [full approved wording](BUILD-PLAN.md#slice-11-decisions-approved-on-2026-11-14)
is normative; the summary below does not extend it.

| Decision | Approved isolated policy |
|---|---|
| S11-D1 — reminders | Pickup at −24 actual hours; return at −24/−2 hours after handover for outstanding units; objection reminder at 09:00 Asia/Gaza on the saved last objection date. Saved/current revision, useful catch-up only, no backdated bursts; invalidate superseded/cancelled/expired reminders without changing domain or financial deadlines. |
| S11-D2 — channels | Account notices plus local unit/file mail and a controllable provider fake with independent acceptance evidence. Arabic fallback/current language, service/security independent of optional opt-outs, existing support display/preference checks. No new package, paid/live channel, provider account or Push. |
| S11-D3 — retry/recovery | Six total attempts for proven temporary pre-acceptance failure; retry gaps of 1, 5 and 15 minutes, then 1 and 6 hours. Independent scan 60 seconds/batch 100; queue lease 120 seconds, send lease 60 seconds, I/O timeout 10 seconds, scoped to delivery. Permanent/exhausted failures need review; started unknown attempts never automatically resend. |
| S11-D4 — matching/review | Stable immutable logical-send key, authoritative same-attempt matching, accepted distinct from inbox delivery, no blind unknown resend and no not-found/time-expiry proof. Separate review grant, reason/evidence/audit; minimal metadata for the isolated DB lifetime and no body/token/attachment in attempt/audit logs. |

The owner requested recording this approval and preparing the
[new-session handoff](PROGRESS.md#slice-11-handoff), preserving all four local
documentation updates for the **first successful slice 11 publication**, then
stopping before implementation. Do not request these approvals again; new material
policy changes still need an owner decision. The policies resolve the identified
isolated O-04/O-05 prerequisites, not production/provider/AI/storage choices.
No standalone handoff commit/push, implementation baseline, code, migration or
test run is authorized by this preparation. Start 11 only on the owner's new-session
instruction; standing independent-review and successful-slice publication rules
remain unchanged. No provider activation, service installation or deployment.

## 2026-11-16 — slice 11 authorized implementation under S11-D1–D4

The owner explicitly started slice 11 after the §11 light restart and instructed
preserving the four local approved handoff edits. The existing Event/Notification/
Delivery identities are retained. Attempts, queue fencing, PostgreSQL retry clocks,
reconciliation and revision-aware reminders implement the approved isolated policies.
The separate `notifications.review` grant is the S11-D4 review boundary; it grants
no support content, financial evidence or recipient-address access. No new package,
provider, Push, production retention or financial/domain deadline policy is adopted.

Security intents now commit with account mutations. Existing password/token/ban
guards are revalidated after identity locks; a shared identity lock orders security
snapshot creation against closure minimization. These close demonstrated atomicity,
stale-proof and privacy races rather than changing the accepted account policies.
The approved PNG is bundled unchanged for the shared ar/en email wrapper; HTTPS
hosting and service/timer installation remain stage 07. Full gates and independent
review remain required before publication; no deployment/commercial opening occurs.

## 2026-11-16 — slice 11 accepted; assistant policy proposals only

The owner explicitly said “أعتمد إغلاق الشريحة 11.” and requested recommendations
on the assistant's provider/integration, limits/cost, transmitted data/retention,
quality criteria, fake-versus-provider verification and dependencies. The owner
requested preparing the new-session handoff **after approval**, then stopping
before implementing 12. Closing main `9b655fa` and its successful CI were verified
at delivery; slice 11's reviewed implementation remains unchanged.

[The earlier S12-D1–D5 proposals, subsequently amended below](BUILD-PLAN.md#slice-12-decisions-approved-on-2026-11-16--local-only)
were pending at that checkpoint: a local fake and bounded REST adapter with OpenAI Luna as
an external candidate; atomic isolated budgets; minimized short-lived task data;
stratified, held-out quality evaluation; and an explicit paid-synthetic-trial
decision. At that pre-approval checkpoint no new policy had been approved.
ADR-008's read-only scope and ordinary explicit cart application stayed approved.
The following approval amends the proposals without adopting a named provider,
paid trial, provider-account change, production data policy or deployment.

## 2026-11-16 — local-only slice 12 decisions approved and handoff prepared

The owner explicitly approved S12-D1–D5 **with an amended local-fake-only scope**.
Source: “أعتمد مقترحات S12-D1 إلى S12-D5 مع تعديل نطاقها ليكون التنفيذ
والاختبار بالمحاكي المحلي فقط حاليًا.” The owner also stated that the external
trial and USD 10 budget are not approved and that every external-provider
connection or paid use needs independent later approval. The [full amended plan](BUILD-PLAN.md#slice-12-decisions-approved-on-2026-11-16--local-only)
is normative; this summary does not restore any earlier proposal.

| Decision | Approved local scope |
|---|---|
| S12-D1 — integration | Provider-neutral adapter/contracts and deterministic controllable fake; read-only allowlisted tools and current server validation. No selected model/provider/settings/prices, live client or key-based auto-activation. Ordinary explicit customer cart application remains. |
| S12-D2 — limits | Approved guest/account/session/concurrency/token/deadline limits, atomic PostgreSQL counters and simulated cost reservations in synthetic fixture units. No external spend; neither USD2/day nor USD10 is an allowance. Real tariffs/tokenization/billing are deferred. |
| S12-D3 — privacy | Minimal local structured context, no raw transcript/private business data, 30-minute idle/two-hour absolute expiry and purge within one hour; immediate end/logout/closure cleanup; quota keys≤48h and redacted telemetry30 days with minimization/backup safeguards. No accepted external retention terms or customer-data egress. |
| S12-D4 — evaluation | 120 synthetic photography/construction ×ar/en cases,40 development/80 held out; actual direct-search ranking and local safety/validation/controlled outcomes. Distinguish these from untested real model language understanding, useful suggestions, repeatability, latency and cost. Future semantic evaluation remains a separate gate. |
| S12-D5 — boundaries | Local/CI/real isolated application runtime with the fake only. No external trial, paid/free provider smoke test, key request/use or provider-account change. No new package/SDK/framework/tokenizer/eval service/extension; any later addition and provider access need their own card/approval. |

The owner requested fixing the accepted closure of11, recording these amended
decisions and preparing the [12 handoff](PROGRESS.md#slice-12-handoff), preserving
all local updates for the **first successful slice12 publication**, then stopping
before implementation. The five local files are BUILD-PLAN.md, PROGRESS.md,
ARCHITECTURE-CHANGES.md, PUBLICATION.md and the post-closure local tool card in
reports/slice-11.md. No standalone handoff commit/push or implementation baseline
is created. Start12 only on the new-session instruction; no identified local
policy prerequisite remains unresolved and these approvals need no repetition.
Standing independent review, full-system review after12 and successful-slice
publication/remote/CI verification remain required. No code, migration, provider
activation, service installation, deployment or commercial opening occurs here.

## 2026-11-16 — real assistant activation scheduled after frontend

The owner explicitly approved real-assistant activation after completion of
06-frontend and before final documentation and deployment-readiness approval in
07-launch, to test it from the actual website. Source: the instruction beginning
“أعتمد موعد تفعيل المساعد الحقيقي بعد اكتمال مرحلة 06-frontend”. The
[scheduled checkpoint and requirements](BUILD-PLAN.md#real-assistant-activation-checkpoint-after-stage-06)
are normative and carried in the [slice12 handoff](PROGRESS.md#slice-12-handoff).

Local12 prepares the provider-neutral integration boundary and documentation of
future activation/configuration/data/usage/fallback/testing requirements. It stays
fake-only. At the later checkpoint, select provider/model/settings and approve
cost/access, implement the actual connection, run integration and browser tests,
obtain the owner's website review, close findings and update final documentation
before07 readiness approval/website publication. Carry the gate through Backend14 and
06's handoff into07; local fake success does not discharge it.

No vendor/model/pricing, API key, external connection, spending limit or new
dependency is approved now. S12-D1–D5 and the saved five-file handoff/publication
boundary remain unchanged. This preparation does not start12 or modify either
read-only reference-stage prompt.


## 2026-11-17 — slice12 local implementation and resumed verification

The owner explicitly started12 and resumed it after the usage-limit interruption.
Implementation follows amended S12-D1–D5; no new product policy, dependency,
provider/model/tariff or external data access is approved. The five saved handoff
edits are preserved in the starting snapshot and scoped publication.

Independent verification identified accounting lock waits outside the full turn
deadline and an incomplete benchmark taxonomy. The implementation now starts
one absolute20-second deadline before admission/shared-device cleanup, bounds
SQL/tool/finalization work by the remaining time and retains tighter rental SQL
budgets. Runtime-only synthetic categories are completed to30 without touching
the frozen evaluation oracle/catalog. CI adds12 runtime and the independent local
evaluation. These repair the approved acceptance criteria; they do not relax them.

The required real-provider checkpoint remains after06 completion and before07
final documentation/readiness approval. [ASSISTANT-ACTIVATION.md](ASSISTANT-ACTIVATION.md)
records the replaceable contract, future configuration placeholders, data/usage/
error/recovery requirements and unexecuted real-provider/browser/human-review
matrix. Local12 acceptance cannot close that later gate or authorize spending.

## 2026-11-22 — slice12 accepted and slice13 started

The owner accepted closure12 and explicitly authorized13 after the §11 light
restart, with independent13 and additional full-system review before14. Existing
`reports.view`/`finance.export`, account language, isolated currency/timezone and
private/no-store boundaries apply. No product policy, provider, dependency or
production configuration is newly approved. Implementation choices and acceptance
are in BUILD-PLAN.md; the reference architecture remains unchanged/read-only.

## 2026-11-23 — slice13 verified within the approved read contract

Owner dashboard, aggregate reports/audited export, public content/HQ/guides,
locale display and explicit public cache projection follow the accepted plan.
Existing reports.view/finance.export and resource permissions are preserved.
No new model/dependency/migration/product policy/provider is introduced. Independent
slice and additional01–13 reviews passed; all findings were repaired. Verification
repairs include UTC quota-bucket fencing in12's harness and HQ-local populated
report probes in13's harness; product quota and money policies did not change.
The real-assistant gate after06/before07 and A17 remain later obligations.

## 2026-11-23 — slice13 accepted; bounded slice14 authorized

The owner accepted13 and requested the §11 light restart and14 implementation,
final journey, independent full-system review and Backend handoff, stopping
before06. The latest instruction requires small completed parts with a safe stop
until the owner requests continuation. BUILD-PLAN records14-A/B/C/D and the
baseline; this is execution scheduling, with no architecture/product policy change.
Existing isolated decisions and the after06/before07 real-assistant checkpoint
remain in force. Partial14-A cannot close14 or stage05.

## 2026-11-24 — slice14-C2 contract/manual audit checkpoint

Whole reference/accepted-decision/report audit and feature/rule/A1–A17 index are
recorded in TRACEABILITY.md. HANDOFF.md carries06/07 responsibilities and the
mandatory after06/before07 real-assistant gate. The interactive manual fixture
uses existing local tools and guarded throwaway state; no public API, new
production configuration, dependency or policy is adopted. A result-consumer
cleanup defect in that new helper was repaired and the complete manual journey
re-run. C3 measured performance, C4 independent review and D publication remain;
this execution record does not approve a new architecture amendment or start06.


## 2026-11-26 — slice14-C3a partial measurement and diagnostic stop

The owner continued the bounded work.14 query tests/mode and36 measured01–06
targets passed;07 staff-today C5 remains above400ms after two serious attempts.
An EXPLAIN diagnostic justified ANALYZE of07's fresh bulk benchmark fixture but
that alone did not resolve the miss. No product query/index/cache/JIT/target/
throttle, policy, dependency, API or migration is changed or newly approved.
Two benchmark helpers are local verification tooling; the supplemental avatar/
settlement helper is not runtime-validated yet. Backend §8.1 diagnostic stop and
the owner's small-checkpoint preference apply. C3 remains open, followed by C4
independent review and D delivery; no stage06/provider/publication activity.


## 2026-11-26 — continuation through C4, before D

The owner explicitly authorized completing C3 and independent C4, stopping before
D. A fresh no-context reviewer found R14-01: catalog public/staff money outputs
were numeric despite the approved decimal-string contract. They now reuse the
existing MinorUnitsField; numeric staff input remains accepted and model0..2^31-1
bounds remain. Schema/Postman/tests follow the correction. This closes an existing
contract gap; no new currency, pricing policy, dependency or migration.

Authenticated HTTP/EXPLAIN diagnosis found repeated emergency-closure subplans.
A same-statement Exists guard in scheduled_bookings skips them for an empty table
without a separate/cached read; a regression checks new pickup/return closures.
The actual measured07 day/calendar C5 p95 now349.68/263.19ms against400ms; final
C3/C4 acceptance still requires remaining runs. No permissions/throttles weakened.

R14-02 carries the current reference workflow into the handoff:05-ux-ui follows
Backend and owns identity/design;06 requires approved00, explicit owner assignment
and green immutable releases with verified approval/checksums. No design,06,
provider or07 operational work has started. The after06/before07 real-assistant
gate remains required. This records the reference amendment, not a new proposal.


## 2026-11-26 — C3/C4 accepted locally; owner defers D

The original fresh-context independent reviewer resumed the paused final audit
on342 unchanged tested hashes and issued PASS for Backend01–14. R14-01 money
representation and R14-02 workflow handoff are closed.635 tests per Axes mode,
1436 journeys and99 measured targets plus manual/runserver evidence remain the
actual saved runs; no heavy replay occurred solely for resumption. No new policy,
architecture, dependency, migration, provider or operational approval is added.
OnlyD final reports/publication/CI/delivery remains and is explicitly unstarted.
C4 success authorizes neither design/06 nor production/commercial activation.


## 2026-11-26 — Stage05 final delivery and authorized publication

The owner subsequently authorized14-D, superseding the historical stop beforeD.
Final reports/handoff and code publication are complete. Code0373c17 preserves
all342 accepted source hashes; CI45878651697 passed635 tests per Axes mode,
1436 journey assertions, oracle10/local evaluation and strict audit/schema.
See [FINAL](reports/FINAL.md). Closing metadata changes documentation/evidence only and is
verified against live main/CI at delivery. No new architecture, dependency,
migration or operating policy is introduced. Stop before05-ux-ui/06; deployment,
real-provider/spend and commercial activation remain outside this delivery.


## 2026-11-27 — owner-approved NEED-001 catalog card image

Owner explicitly approved a card image in catalog-list responses for home,
search and categories, using the simplest existing-image contract and respecting
absence/publication/permissions. It is an additive nullable read-only projection
of the first eligible image by current image order; existing detail/gallery,
verified-file pipeline, publication checks and cache policy remain authoritative.
No migration, dependency, original/preview exposure, image variant, campaign or
product variant is introduced. The owner requested contracts/examples/docs,
BACKEND-NEEDS.md result, independent review and normal commit/push/CI, followed
by UX/UI handoff only; stop before design and frontend.
