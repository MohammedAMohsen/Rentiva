# Stage 05 progress

Updated 2026-11-27.

## Current checkpoint — NEED-001 delivered, 2026-11-27

The owner approved catalog card images in the list plus contracts, Postman,
documentation, NEED-001 and independent reviewed Git publication/CI. Baseline
at entry was clean main8346dff; Backend01–14 below remains historical acceptance.
Plan/acceptance: [NEED-001](BUILD-PLAN.md#need-001--catalog-card-image-follow-up-2026-11-27).
Reuse the public image pipeline with a nullable card projection in the same SQL
snapshot. No campaign/variants, design or frontend scope. Implementation and both implementer ten-command gates passed639 tests/mode;
final gate-02 strict audit/schema and342 stable source hashes PASS. Actual
Postman/worker/image runtime-03 passed76 checks and all4 search/comparison
C1/C5 targets on900 images (p95 C5=110.41/135.30ms, target400ms). Initial
URL mismatch/diagnostic failures are preserved; fixed only the test Nginx Host
authority and added returned-URL download checks. Fresh independent reviewer
/root/need001_independent_review issued PASS: own gate10/10/639 per Axes mode,
Gunicorn80 checks/4 targets and runserver80 checks,342 unchanged source hashes,
strict audit/schema and cleanup verified. RNEED-01 documentation finding closed;
no critical/error/quality remains. [Review](reviews/need-001-review-1.md).
Code0930b0ae3953d686c7e211e86e4dd561d5db9029 was pushed normally to private main.
Initial SSH DNS failure resolved on ordinary retry; Git identity/config unchanged.
All342 committed sources match accepted gates/review. [Code CI46049275855](https://github.com/MohammedAMohsen/Rentiva/actions/runs/46049275855)
passed every step:639 tests/mode,1444 journey checks across01–14,oracle10,local
evaluation and strict audit/schema. [Actual summary](reports/need-001-evidence/github-code-ci-summary.json).
The following documentation-only closing commit records successful code CI; its
own CI/live main/clean worktree are checked at delivery. Current Git/Actions
own that closing SHA/result. NEED-001 is implemented, reviewed and delivered;
UX/UI receives the nullable card contract/Postman examples and fallback cases.
NEED-002/003 remain unapproved. STOP before design/Frontend; await owner assignment.

## Historical checkpoint —14-D Backend delivered, 2026-11-26

Owner explicitly authorized the last part after C3/C4 PASS. Final reports and
scoped ordinary publication are complete at code0373c17ee43dfb1fdaa47ab97cb29afa1836eec8.
The existing private repository/main and Git identity were preserved. All342
reviewed source/config/contract hashes match worktree/index/committed tree.
[Code CI45878651697](https://github.com/MohammedAMohsen/Rentiva/actions/runs/45878651697)
passed every step:635 tests per Axes mode,1436 journey checks across01–14,
oracle10, local evaluation and strict audit/schema. Actual results/logs are in
[part-d](reports/slice-14-evidence/part-d/github-code-ci-summary.json).

[FINAL](reports/FINAL.md) records169→635 tests/mode, independent whole-system
PASS,99 local measured targets, all handoff contracts and later-stage obligations.
Independent review also checked the final report; no material finding remains.
The following documentation-only closing commit records the successful code CI;
its own CI, live main and clean worktree are verified at delivery. Use current Git
and Actions for that closing metadata SHA/result, not the earlier code SHA.
No heavy accepted local tests were replayed merely for a new session.

**STOP before05-ux-ui/06.** Await owner assignment. No production deployment,
real provider/spend, live financial channel or commercial activation occurred.
Real-assistant integration/evaluation remains after completion06 and before final
07 documentation/readiness approval, with separate provider/settings/cost approval.

## Historical checkpoint — C3/C4 PASS before D, 2026-11-26

The owner resumed the usage-limit pause. All342 saved source/config/contract
hashes and baseline13 HEAD6ca28fc still match. The original fresh-context reviewer
completed the remaining document/evidence audit and issued **PASS for C4 and the
whole Backend01–14 within the approved isolated scope**. Both findings are closed:
R14-01 catalog money output types, R14-02 the05-ux-ui/06 handoff prerequisite.
No critical/error/quality finding remains. [Independent report](reviews/slice-14-review-1.md),
[verdict](reviews/slice-14-review-1-evidence/verdict.json).

Independent execution: gate10/10,635 tests per Axes mode (two inherited default
Axes skips/zero enabled), strict schema/audit PASS;1436 journey assertions,
oracle10/7-of-7 local evaluation,99 measured targets, manual112/374 and runserver
112/433. All342 tested source hashes still match. Resumption read/closed reports
only; no accepted heavy checks were replayed. Failed implementer audit attempts
remain failed; independent strict audit passed using documented command-local
positive PyPI DNS caching, unchanged TLS/pins/resolution/check scope.

[Closure checkpoint](reports/slice-14-evidence/part-c4/checkpoint.json) seals source,
report and current documents. Historical pause/failures remain preserved below.
Only **14-D** remains: final slice/FINAL reports, scoped publication, CI and final
live-ref/worktree delivery. **STOP until the owner explicitly resumes D.** No
FINAL marker,14 commit/push/new CI, design,06, provider activation or deployment.
After Backend delivery:05-ux-ui owns design;06 requires approved00/green immutable
releases and owner assignment. Browser/PWA/avatar checks remain06, A17/deployment/
restore remain07. Real assistant is required after06 and before07 final readiness,
with later provider/model/cost approval, real evaluation and owner website review.

Resume D lightly from this checkpoint: Git/current report/plan/architecture changes,
342 hashes and the actual independent verdict; preserve all partial14 files.
Do not repeat accepted gates/journeys/benchmarks/reference reading solely for a
session boundary. Reassess checks only for actual changes/failure/new concern.

## Historical owner pause —2026-11-26

The owner explicitly stopped this session because their usage limit ended.
Do not start any new check/review/publication. Independent current gate completed
PASS10/10,635 tests per Axes mode (default two inherited skips/enabled zero),
strict schema/audit PASS; source342 matches independent journeys/benchmarks.
Independent journeys1436, manual112/374, runserver112/433 and93+6 measured targets
passed. The reviewer was finishing final source/schema/cleanup/document audit and
its report; **do not assume final C4 verdict/closure until its saved pause state
and report are read**. Reviewer has been asked to save/close all owned processes.

[Pause checkpoint](reports/slice-14-evidence/part-c4/pause.json),
[source hashes](reports/slice-14-evidence/part-c4/pause-source-sha256.json),
[review report](reviews/slice-14-review-1.md),
[reviewer pause](reviews/slice-14-review-1-checkpoint.md). Reviewer confirms all
owned jobs/services have ended. Read-only PG and/tmp checks found zero remaining
verification databases/scratch directories; see pause-cleanup.json.
Preserve all work/failures and the
local failed pip-audit attempts; the final independent strict audit really passed
with a reviewed temporary positive DNS cache, unchanged TLS/pins/check scope.
No D/FINAL/commit/push/CI publication/design/06. Resume lightly, compare hashes,
verify reviewer cleanup/pause state, then finish only pending C4 final audit/report.
Do not replay accepted gates/journeys/benchmarks merely because the chat stopped.

## Historical continuation — C3/C4 verification, before owner pause

Latest owner instruction: continue through independent C4 acceptance/fixes and
**do not start D**. No final report marker, commit/push/CI publication or06 work.
All342 C3a source hashes matched at entry. Current task: profile actual07
Gunicorn authenticated HTTP, resolve400ms p95 with evidence, finish remaining
C3 measurements, then fresh independent whole-system acceptance and fixes.
A fresh reviewer (`slice14_fresh_review`, forked with no inherited context) is
reading/auditing independently; heavy reviewer runs wait until implementer
benchmarks finish. The first all-context reviewer declined independence and
produced no verdict/changes. Authenticated HTTP/SQL profiling found repeated
closure subplans across5000 bookings. A same-statement Exists guard now skips
those checks only when no closures exist; a regression proves newly added
pickup/return closures remain visible with one query. Independent findingR14-01
also corrected public/staff catalog money output to decimal strings, preserving
legacy numeric staff input and0..2147483647 bounds. Strict OpenAPI and16 saved
Postman price values were updated. Affected39-test modules passed in both Axes
modes; current stable-source benchmark is `part-c3/attempt-04` (02,03,07–13).
Attempt03 was cancelled before benchmark results after Ruff caught a missing
import in the new test; fixed before39-test acceptance and preserved separately.
Current measured proof now passes99 targets:93 core plus6 supplement. Selected
unaffected01/04/05/06 use their26 actual attempt01 measurements;02/03/07–13 use
67 fresh stable-source attempt04 measurements. Supplement01 passes6/12 checks,
including full-fixture avatar link/clear and240 settlement publications. C5 p95:
avatar link42.44ms/clear41.53ms versus250; settlement321.78ms versus1000. Actual
single upload→worker-ready observed389.94ms (includes polling), download16.6ms;
client decode22.999ms, not browser/worker CPU or p95 proof. Full current gate runs
in `part-c3/gate-after-fixes`; C3/C4 closure awaits its result and independent work.
Summary: `part-c3/measurement-summary-current.json`. R14-02 also carries the
current05-ux-ui intermediate stage/approved release prerequisites into handoff.
Do not start design/06 or D. All source remains frozen during verification.

Current gate update:635 tests per Axes mode passed (default two inherited skips,
enabled zero), plus the other eight checks except strict audit. Last pip-audit
failed dependency resolution for pinnedPillow13, not a reported vulnerability;
raw `gate-after-fixes/gate/pip-audit.txt` remains a failure. Official PyPI JSON
confirms13.0.0/Python>=3.11/cp314 Linux wheels. Strict same-pins audit recheck
with scoped official index/no pip cache failed at vulnerability lookup with
EAI_AGAIN forpypi.org (`part-c3/audit-recheck-01`); it is NOT PASS. A later read-only
DNS/HTTPS probe resolved both PyPI hosts and current metadata, confirming an
intermittent external transport issue. No exclusion, pin or scope reduction.
A command-local positive DNS cache helper (`part-c3/audit_dns_cache.py`) was
prepared and independently reviewed: it caches only fresh OS-resolved public
PyPI addresses, keeps URL/SNI/CA verification/strict resolution unchanged, expires
after900s per process and writes no system/account configuration. The reviewer
will run its full gate with this transparent transport after benchmarks; no
parent duplicate audit will interfere or be repeated if that current source's
independent strict audit passes. The failed local attempts remain failed.

Independent journeys01–14 passed1436 assertions plus oracle10/local evaluation,
manual112/374 and runserver112/433, on342 stable sources. Independent measured
01–13/supplement now run sequentially; no other heavy gate/test/benchmark overlaps.
Independent full gate/strict audit and final review verdict remain pending.
Raw verify_backend actor text is statically implementer; the independent review
records actual separate actor/execution and does not treat that tool tag as a
review verdict. No D/FINAL/commit/push/design/06 work.
 Preserve all
prior attempts, source/user work and incomplete evidence. No new policy blocker.

## Historical checkpoint —14-C3a partial performance, 2026-11-26

The owner authorized continuation; all340 C2 hashes matched at entry. Preserve
all previous14 work and failures. **C3 has NOT passed.** A guarded reusable
`backend/scripts/benchmark_backend.py` ran14 focused query tests per Axes mode
(no skips; repeated in both attempts), then measured01–06: all36 route/concurrency
p95 targets passed. Raw p50/p95, actual domain-specific fixtures, versions and
commands are in [measurement summary](reports/slice-14-evidence/part-c3/measurement-summary.json).
These are local Gunicorn timings (functional requests use Nginx), with real PG,
20 warmups/100 samples/C1-C5, unchanged throttles and lock waits included. They do
not establish the full final fixture on every earlier slice or production SLAs.

**Open performance defect:**07 `staff today` C5 p95=468.5ms versus400ms. EXPLAIN
in one isolated fixture found four unchanged request queries and lower SQL cost
after ANALYZE; no JIT was observed. Only07's benchmark now ANALYZEs its fresh bulk
fixture, matching08's approach; no app/index/cache/JIT/target change. The second
measured attempt still missed: C1 p95=174.0ms, C5=447.73ms. Thus planner statistics
are insufficient to explain/fix the complete authenticated Gunicorn cost. Keep
both failures; **no third blind retry**, target relaxation or false closure.
Backend §8.1's two-serious-attempt stop applies while the full cause is unresolved.
The first diagnostic also omitted07's existing isolated photo flag; it failed
before SQL, was corrected and preserved. The corrected diagnostic passed64
functional checks; its single before/after request is not a p95 acceptance run.

Ruff and CLI guard checks pass. New supplemental `benchmark_slice14.py` prepares
final-full-fixture avatar link/clear and settlement-publication measurement, but
has **not run**; do not count its six planned measurements or pipeline timings.
08–13 were not measured because fail-fast stopped07. C1's633-test/mode gate and
1436 journeys remain prior actual evidence; not repeated or relabeled as C3.
All342 current source fingerprints are saved; versus C2, only07's benchmark
statistics changed and two benchmark scripts were added. No product apps/config/
API/dependency/migration/policy changes. All runtime/test DBs and scratch paths
were removed; read-only catalog check confirms it. No exposed JWT/HTTP500 found;
04/05 contain deliberate outage tracebacks, and07's benchmark failure stays open.
Lock sampling observed no waits in its recorded windows; it can miss short waits
and is not an exact per-request breakdown. All HTTP times include waits.

[Checkpoint](reports/slice-14-evidence/part-c3/checkpoint.json),
[diagnosis](reports/slice-14-evidence/part-c3/operations-diagnosis.json),
[verification guide](VERIFICATION.md). **STOP until owner continuation.** Next:
light restart, compare342 hashes; instrument actual authenticated07 Gunicorn
query/serialization/worker-queue cost and resolve the400ms miss with evidence,
then remeasure07, continue08–13, run the supplemental benchmark and seal C3.
Do not replay01–06/C1/reference reading merely because the session stopped;
assess source changes before appropriate rechecks. Three sections remain:
unfinished C3, fresh independent whole-system C4/fixes/rechecks, then D final
reports/scoped publication/CI/delivery. No FINAL,14 commit/push/new CI, provider
activation or06 work. Real assistant remains after06 and before07 final readiness.

## Historical checkpoint —14-C2 locally verified, 2026-11-24

The owner requested continuation and the remaining-section count. All339 C1
source fingerprints matched at entry and still match: only a new manual fixture
helper was added outside that manifest. Preserve all existing14 work/evidence.
No product apps/config/dependency/migration/API or approved policy changed.

Completed the whole idea/decisions/architecture/ADRs/Backend-prompt/code-style
reading, accepted policy sections and all01–14 reports. The read manifest records
exact inputs; the implementer found no new unapproved product/architecture
deviation or owner decision blocking C3. This is not C4's independent verdict.

[TRACEABILITY](TRACEABILITY.md) now maps **every product feature, the eight
governing rules and A1–A17** to current owning code, named tests and C1 execution.
Accounts/files/catalog/cart/quotes/booking/ledger/operations/settlement/refund/
support/notifications and13 read contracts are implemented within isolated scope.
Assistant language/real-model quality is partial (fake only); browser/PWA/RTL/
private-cache/avatar rendering remains06; A17/production/restore remains07.
[HANDOFF](HANDOFF.md) consolidates app/API/setup pointers and those obligations,
including the real assistant **after06 and before07 final documentation/readiness**
with later provider/model/cost approval, actual integration/evaluation and owner
website review. OpenAPI165 paths/204 operations matches C1 semantically.

The [manual guide](SLICE-14-LOCAL.md#manual-postman-setup) now starts a persistent
interactive **disposable** stack via `backend/scripts/manual_slice14.py`, with
named guarded fixture controls, private temporary environment/images and cleanup.
Implementer reproduction passed112 saved Postman requests and367 checks through
curl, including Redis outage/recovery, ready/health, refusals, deadline worker and
cleanup. This is not GUI Postman/browser or independent evidence. Two earlier
external-driver metadata failures remain recorded; no product was changed to pass.
Attempt03 passed HTTP but its console exposed a result-consumer cleanup error
after Redis shutdown. The helper now releases task handles/collects results before
stopping recovered Redis; accepted attempt04 re-ran112/367 with no console
traceback (only the deliberate inactive-token warning). Earlier03 is not closure
acceptance. Full Ruff and scoped whitespace checks pass. Existing339 hashes are unchanged;
C1's633-test/mode gate and1436 journeys remain their actual prior evidence, not a
new run or independent review. C2 audited links/test names/schema/empty committed
Postman secrets and live PostgreSQL cleanup; evidence is under
[part-c2](reports/slice-14-evidence/part-c2/checkpoint.json).

**STOP until the owner requests continuation. Three main sections remain:**
14-C3 measured performance/query proof;14-C4 fresh independent whole-system §6.4
review, fixes and appropriate rechecks until PASS;14-D final reports/scoped
publication/CI/Backend delivery. Review fixes may require loops inside C4.
No FINAL marker,14 commit/push/new CI, provider activation or06 work occurred.

Next C3: §11 light restart, inspect Git and current report/plan/architecture log,
then compare all340 saved fingerprints in `part-c2/checkpoint-source-sha256.json`.
Preserve partial14 files and failed attempts. Do not repeat all reference reading
or C1 gates solely because the session stopped. Collect fresh measured query/p50/
p95/C1-C5 evidence using approved fixed fixtures/targets and existing isolated
runners, keeping throttles and failures visible. Final independent review remains
C4; never convert functional-only checks or older measured results into C3 proof.

## Historical checkpoint —14-C1 locally verified, 2026-11-24

The owner authorized continuation; all33814-B fingerprints matched before edits.
The implementer completed the ten-command gate plus all01–14 functional journeys,
oracle and frozen local evaluation on339 stable source/config/contract hashes.
All26 commands exited0. Both full test modes passed633 tests (two inherited Axes
skips only in default mode); all14 journeys passed1436 assertions, with every
disposable database removed. Oracle10 and all7 frozen local acceptance checks
passed:108/120 overall and76/80 heldout; this is not real-provider quality proof.
Strict pip-audit found no known vulnerabilities. Strict OpenAPI generated165
paths/204 operations and is semantically identical to the accepted13 schema.
Post-run PostgreSQL reads found zero remaining gate/journey/evaluation databases.

New reusable runner:
`backend/scripts/verify_backend.py --phase all --output <new-output-directory>`.
Accepted evidence: [checkpoint](reports/slice-14-evidence/part-c1/checkpoint.json),
[all results](reports/slice-14-evidence/part-c1/attempt-01/results.json),
[journeys](reports/slice-14-evidence/part-c1/journey-summary.json),
[cleanup](reports/slice-14-evidence/part-c1/cleanup.json),
[runner guide](VERIFICATION.md). Product apps/config/dependencies remain
unchanged. Tests use a unique disposable TEST database; journeys keep their own
disposable databases/services. No development seeding, provider or deployment.

**STOP until the owner requests continuation.** Next14-C2: light restart from this
checkpoint, plan/report/architecture-change log and Git; compare all339 fingerprints
in `part-c1/attempt-01/results.json` before editing. Preserve all partial14 work and
evidence. Do not rerun this accepted gate merely because the chat stopped; assess
actual source changes before choosing rechecks. Complete whole-reference/decision/
report reading and traceability/final manual/OpenAPI/setup handoff in14-C2; measured
query/latency proof in14-C3; fresh independent whole-system §6.4 review and closure
fixes in14-C4.14-D publication/CI follows successful acceptance. No independent14
verdict, FINAL marker, commit/push, provider activation or06 work has occurred.

## Historical checkpoint —14-B locally verified, 2026-11-24

The owner said to continue. The315 saved14-A source fingerprints matched before
editing; all local14-A work and failed-attempt evidence are preserved.14-B completed
the same registered customer's booking through changes/physical operations,
claims/refund and linked support, with Redis stopped during its original topup
approval/confirmation and recovered through the real scanner/worker.

Final connected run:112 Postman requests/430 checks, exit0; all338 source hashes
stable before/after. Booking-only mode regression:43 requests/176 checks, exit0.
Ruff passed across backend; JSON/examples/environment/CI YAML and scoped diff
checks passed. PostgreSQL catalog inspection confirmed zero `rentiva_slice14_*`
databases remain, including the failed serialization attempt. No product
apps/config/requirements changed. Expected Redis/cache errors during the injected
outage are classified separately; final logs contain no HTTP500 or exposed JWT.
Evidence: [checkpoint](reports/slice-14-evidence/part-b/checkpoint.json),
[final verification](reports/slice-14-evidence/part-b/final/verification.json),
[audit](reports/slice-14-evidence/part-b/local-audit.json),
[cleanup](reports/slice-14-evidence/part-b/cleanup.json).

Run: `backend/.venv/bin/python backend/scripts/verify_slice14.py --functional-only --through lifecycle --output <fresh-output>/runtime.json`.
Implementation: `backend/scripts/verify_slice14_lifecycle.py` plus the mode switch
in14's existing verifier; Postman folders14-B1/B2/B3. Attempt evidence is under
`reports/slice-14-evidence/part-b/`; failed attempts are not acceptance. No product
policy/provider/dependency/migration change. No commit/push or independent14 verdict.

**STOP until the owner requests continuation.** Next is14-C: light restart from
this current checkpoint, bounded plan/report/local guide and architecture-change
log, inspect Git, then compare `part-b/final/source-after.json` fingerprints.
Preserve all partial14 work/evidence. Complete whole-reference/decision/report
reading, final traceability/manual handoff/OpenAPI, query/performance acceptance,
full gate and fresh independent whole-system §6.4 review. Reuse the checked
connected verifier; do not replace it with separate seeded journeys or count
prior checkpoints as current final gates.14-D publication/CI remains after all
acceptance; do not create `reports/FINAL.md` prematurely and do not start06.

## Historical checkpoint — slice14-A locally verified, 2026-11-23

The owner accepted13 and authorized14, requesting bounded parts and an explicit
stop after each completed checkpoint until they say to continue. Entry was clean
`main` `6ca28fcd67caef4b67f2254e50e16e62c7c9f710`; live main matched and closing
[CI45230534079](https://github.com/MohammedAMohsen/Rentiva/actions/runs/45230534079)
succeeded. [Start](slice-14-start.json), [bounded plan](BUILD-PLAN.md#slice14-bounded-execution--2026-11-23).

14-A completed the connected guest-to-booking journey locally:43 Postman requests,
176 checks; shared-curl regression04 passed65 checks. Ruff passed across backend;
old Postman folders are unchanged and runtime sources under apps/config are
unchanged from baseline. All five created databases (three failed fixture attempts,
accepted14-A and regression04) were removed. [Evidence/checkpoint](reports/slice-14-evidence/part-a/checkpoint.json).
No independent14 verdict, final gate/latency acceptance, commit/push or06 work.

**Resume only after the owner requests continuation.** Read this checkpoint,
[slice14](reports/slice-14.md), [local guide](SLICE-14-LOCAL.md), the bounded plan
and architecture-change log; inspect Git and compare the saved source fingerprints
before editing. Preserve all local files and failed-attempt evidence. Do not rerun
completed13 reviews or rebuild14-A merely because this chat stopped.14-B extends
the existing connected verifier/Postman journey through the same booking; it must
not substitute separate seed-only slice journeys for a connected lifecycle proof.
The temporary runtime database is intentionally gone; reproduce with a fresh one.

14-B continues the same lifecycle/recovery journey;
14-C owns the complete final reference/traceability audit, handoff/full gate and
fresh independent whole-system review;14-D owns successful-slice publication/CI.
There is no slice14 or stage05 closure claim yet. Do not start06.

Existing isolated money/delivery/settings decisions remain unchanged. The real
assistant remains after06 completion and before07 final documentation/readiness,
subject to provider/model/cost approval, actual integration/evaluation and the
owner's website review. A17/live deployment and production policies remain07.

## Historical slice13 published checkpoint — accepted by owner2026-11-23

The owner accepted12 and explicitly started13, then resumed both usage-limit
interruptions. HEAD at entry was `4c16f0d`; all task edits were preserved.
Implementation, final local gates and both independent reviews are complete.
Code `cde2a0678ba03947a1eec2b353c9e4524720648e` is published to private main;
[CI45227945884](https://github.com/MohammedAMohsen/Rentiva/actions/runs/45227945884)
passed both633-test modes, all13 journeys/1006 checks, oracle10 and local evaluation.
The following documentation-only closing commit records publication; its own
CI/live ref and clean worktree are verified at delivery. Stop before14; the next
slice still needs the owner's instruction.

- Three independent ten-command gates passed633 tests per Axes mode, with only
  two inherited default skips. Strict schema/audit and deployment checks passed;
  no new dependency, migration, skip or security suppression.
- System01–13 journeys passed1006 checks; oracle10 and local evaluation7/7 passed
  (108/120 overall,76/80 held out). Source continuity is explicit for runs begun
  before final catalog/annotation repairs; every final runtime and gate is sealed.
- Sequential measured13: implementer119 checks/8 targets; slice reviewer119/8;
  system reviewer152/8. All29 examples from17 Postman requests ran; runserver and
  actual Celery exercised ar/en. Service/serialization queries stayed8→8 while
  history grew to5000 bookings and20000 ledger entries. Temporary runtime DBs and
  services were removed. No development DB seeding, provider or deployment.
- Independent slice review and additional full-system review both **PASS**.
  All four R13 and four SYS13 findings are closed; no critical/error/quality
  finding remains. Old failed/interrupted/source-drift attempts stay non-acceptance.

Reports: [slice13](reports/slice-13.md), [independent slice review](reviews/slice-13-review-1.md),
[additional system review](reviews/system-after-slice-13-review.md).
Final evidence is under `reports/slice-13-evidence/resumed-2026-11-23/closure-final/`
and the independent reviewers' final directories named in the report.

### Product trace after13

| Area | Backend status / next boundary |
|---|---|
| Accounts, private avatar, grants and closure |01/09 complete; browser blob/fallback/logout stays06. |
| Published catalog, search, packages and cart/quotes |02/03/12 complete locally; no model-provider quality claim. |
| Atomic booking, revisions, wallet/source funding and refunds |04–09 complete under approved isolated policies; live channels remain separate. |
| Preparation, handover, partial return, inspection and settlement |07–09 complete; human financial decisions and original allocations preserved. |
| Assigned support, visible receipts, inbox and durable recovery |10/11 complete with isolated channels; live delivery/Push remain later decisions. |
| Read-only assistant and privacy/quota/evaluation |12 local fake complete; actual provider after06 and before07 final documentation/readiness, separately approved. |
| Portal/report/content/language/cache contract |13 complete;06 implements actual screens/RTL/SW/PWA and session-cache lifecycle. |
| Final Backend journey/contract handoff |14 not started; owner continuation required after this delivery. |
| Launch/recovery/commercial opening |07 remains unexecuted, including A17 and approved operating/provider/retention policies. |

The eight governing-rule evidence owners remain the named booking/capacity,
ledger/source/revision, permission/private-file, assistant-validation,
support-receipt/notification-recovery and isolated-commercial-gate suites, rerun
in633-test gates and1006 journeys. The system review lists exact rule/test links.
No new product deviation or owner policy decision was introduced in13.

## Historical slice12 closure checkpoint

The owner resumed the safe pause with “أكمل الشريحة12 من نقطة التوقف”.
Implementation and the required independent slice and periodic01–12 reviews
are complete locally. Both verdicts are **PASS**, with four distinct errors and
two quality findings fixed and independently verified; none remain open.
No production source changed during closure:301 gate hashes and the saved
handoff patch match. The final seal covers315 source/config/contract files.

- Implementer and both independent ten-command gates passed:605 tests per Axes
  mode, two inherited default skips only. Strict schema/audit and all checks passed.
- Periodic reviewer passed903/903 functional checks across01–12. Slice12's
  implementer journey passed104 checks; both independent measured runtimes
  passed360 checks and5 performance targets each, with30 categories.
- System p95 search85.24/202.70ms, availability85.08/236.19ms (C1/C5), booking
  during two slow fake calls266.53ms. Slice reviewer:91.94/209.88,98.45/193.46,
  booking315.19ms;120/120 overlapping lease checks, query counts1/10 stable.
- Frozen local evaluation passed7/7 acceptance:108/120 outcomes,76/80 held out.
  These deterministic fixtures do not establish real-model quality.
- Both reviewers verified runserver/Celery/18 Postman requests:68 checks each.
  System continuation independently executed the exact manual CREATE/migrate/
  seed/DROP guide and rejected the normal DB. Its injected HTTP lock refused
  at20.034s without writes. Temporary DBs/processes/Redis were removed.
- Interrupted/failed attempts remain explicitly preserved, never counted as pass.
  The normal development DB is untouched.

Code `c4cfb7bd427b72194404350223c999bcc8858358` was committed and pushed
normally to private main; the remote ref and315 committed source hashes match.
[CI44913563470](https://github.com/MohammedAMohsen/Rentiva/actions/runs/44913563470)
passed605 tests per mode,903 journey checks,10 oracle tests and local evaluation,
plus every schema/audit/security step. The five saved handoff edits are included
in this first successful12 commit. [Publication](PUBLICATION.md#slice-12-current-session).
The documentation-only closing commit records this result without changing315
sealed sources; its own CI/live ref are checked before final delivery using
current main/Actions. No source gate is repeated just for Markdown changes.
Stop before13 for owner review; do not start the next slice automatically.

Report: [slice12](reports/slice-12.md); final independent
[slice review4](reviews/slice-12-review-4.md) and
[periodic review](reviews/system-after-slice-12-review.md).
Evidence: `reports/slice-12-evidence/closure-local/`, `reviewer-final/`,
`reviewer-closure-audit.json`, `system-reviewer-final/`, `system-reviewer-closure/`.
S12-D1–D5 remain local-only: no provider/SDK/key/spend or deployment.
Real integration and website testing remain after06 completion and before07
final documentation/readiness, after later provider/model/cost approval.

## Historical product trace after local12 — superseded by13 above

This is the latest implementation map; older matrices below are dated historical
checkpoints. Final gates, both independent reviews and code publication/CI are complete; closing metadata is checked against live main/Actions at delivery.

| Product area | Current owning slice and remaining boundary |
|---|---|
| Accounts, private optional avatar, staff grants, isolated closure | 01/09 implemented; browser avatar/fallback/cache lifecycle stays06. |
| Published multi-sector catalog, direct search, comparison and packages | 02/03 implemented;12 adds joined-name matching and measured frozen search coverage. Public content completion stays13. |
| Guest/account cart, reviewed quotes, customer/phone confirmation | 03/05 implemented; suggestions apply only through the same explicit customer cart API. |
| Wallet, source-backed funding/corrections, refunds and reconciliation | 04–09 implemented locally; no live financial channel or commercial opening is implied. |
| Booking changes, cancellation/no-show, operations and returns | 05–07 implemented with immutable revisions, source effects and physical-unit checks. |
| Settlements, disputes and uncovered remainder | 08–09 implemented under isolated approved policy; human decisions remain required. |
| Assigned support, private attachments, polling and actual-display receipts | 10 implemented; internal notes remain invisible to customers. |
| Inbox/preferences, durable delivery attempts, reminders and independent recovery | 11 implemented; local fake channels only, real channels/operations remain later decisions. |
| Assistant tools, quotas/accounting/privacy, validation and fallback | 12 implemented and independently reviewed locally; private main code CI passed. Frozen local fixtures do not prove real model language/quality/billing/retention. |
| Complete portal/report/content/language/frontend cache contract | Partial through12; completion13 remains unstarted. |
| Full integrated backend journey and stage06 handoff | 14 remains unstarted after13 and the required periodic review. |
| Actual frontend/browser/PWA and launch/recovery | 06/07 unexecuted here; A17 belongs07. Real assistant integration is after06/before07 final documentation/readiness, separately approved. |

| Governing rule / acceptance | Current evidence owners |
|---|---|
| Capacity and atomic effects (A1–A4) | rentals booking/capacity/operations/concurrency tests and isolated booking journeys; no assistant write tool. |
| Source-backed money and saved agreements (A5–A8/A14) | wallet/refund/settlement and rental revision tests; all previous journeys remain regression gates. |
| Isolation (A9) | per-resource tests across accounts/files/rentals/wallet/support/notifications plus assistant two-account/guest/shared-device tests. |
| Server decision / assistant independence (A10) | assistant tests and frozen independent oracle: IDs/specifications/essential components/current price/capacity, failures and no domain mutation; ordinary booking under slow local fake. |
| Committed notices, real-view receipts and recovery (A11/A12/A16) | support receipt tests, notifications dispatch/reminder tests and real Redis/worker/scanner journeys10/11. |
| Isolated testing and commercial gate (A13/A15) | default-off isolated flags and existing server commercial-gate tests/journeys. No provider/deployment is part of local12. |
| Deployment readiness/recovery (A17) | explicitly unexecuted stage07 obligation. |

Remaining order is13, the periodic review after13/before14, then14/06/07. There
is no identified new owner policy decision for local12; its confirmed deadline
and benchmark/CI findings are implementation/verification repairs, not changed
S12-D1–D5 criteria. The real-provider gate stays open.

## Historical preparation checkpoint — before the authorized start

The owner **accepted closure of slice 11 on 2026-11-16** and approved the amended
[S12-D1–D5](BUILD-PLAN.md#slice-12-decisions-approved-on-2026-11-16--local-only)
for **local-fake implementation and testing only**. The external trial and USD 10
budget were expressly not approved; no external-provider connection or paid use
is authorized, including a free/synthetic smoke test. Provider/model/settings/
prices remain for later evaluation and independent approval. Local usage limits,
privacy and evaluation cases are approved; do not ask for these decisions again.
The [approval record](ARCHITECTURE-CHANGES.md#2026-11-16--local-only-slice-12-decisions-approved-and-handoff-prepared)
and [slice 12 handoff](#slice-12-handoff) are ready. Stop before implementation;
wait for the owner's new-session start instruction.

The owner also approved the [real-assistant activation checkpoint](BUILD-PLAN.md#real-assistant-activation-checkpoint-after-stage-06):
after completing06-frontend and before final documentation/readiness approval in
07-launch. Slice12 must prepare the replaceable adapter interface and activation
requirements; provider/model/settings/prices/access/cost approval, real integration,
tests and the owner's website review happen at that later checkpoint. No current
external trial or budget is authorized by scheduling it.

Preparation changes only BUILD-PLAN.md, PROGRESS.md, ARCHITECTURE-CHANGES.md,
PUBLICATION.md and the post-closure local tool card in reports/slice-11.md.
Preserve all five local unstaged/uncommitted edits and include them in the
**first successful slice 12 publication** under the standing gate/review/CI
workflow; no standalone handoff commit/push. HEAD remains closing main `9b655fa`.
No 12 start snapshot, code, migration, API contract, environment configuration,
package installation, test suite, provider call or deployment has been made.

Preparation verification on 2026-11-16: `git diff --check` passed, all new local
link targets/anchors resolved, and all60 reviewed source hashes remained equal
to the slice11 manifest. Only the five expected documentation files differ;
the index is empty and no12 start JSON exists. Live main and closing CI were
rechecked at `9b655fa`/success. No application test suite was rerun for this
documentation-only handoff.

### Accepted slice 11 closure evidence

Slice 11 is complete locally and independently reviewed **passed** under the
approved isolated S11-D1–D4. Both ten-command gates passed with 519 tests per mode
(two inherited default Axes skips only). The final local runtime passed 118 checks
and 12 performance targets; the independent runtime passed 138 (118 baseline +20
support) and 12 targets. All15 findings are closed. Source hashes 60/60 and the four
approved handoff edits were reverified unchanged after the owner resumed the task.

The [report](reports/slice-11.md), [independent review](reviews/slice-11-review-1.md)
and [source manifest](reports/slice-11-evidence/final-source-sha256.json) are ready.
Code checkpoint `ffd0d3a3988cbba06090e54df6d72e1bd7ffeba2` was pushed normally
to private main; live remote ref and all60 reviewed source files match.
[CI43889880717](https://github.com/MohammedAMohsen/Rentiva/actions/runs/43889880717)
passed on that exact code checkpoint: both519-test modes, strict audit/schema and
all11 isolated runtime journeys (799 executed checks). Publication evidence is in
[PUBLICATION.md](PUBLICATION.md#slice-11-current-session). The following closing
metadata commit records those results without changing the reviewed source; its
SHA is `9b655fa8f5b48467ffb494d6c3f219f2fa6508c6`;
[closing CI43891984632](https://github.com/MohammedAMohsen/Rentiva/actions/runs/43891984632)
passed on that SHA. The remote ref and clean worktree were verified before the
owner accepted closure. Stop before 12 pending policy approval and a new-session
start instruction; no deployment, live
provider, service installation or commercial opening.

### Historical preparation checkpoint

The owner accepted closure of slice 10 and explicitly approved the detailed
[isolated S11-D1–D4 policies](BUILD-PLAN.md#slice-11-decisions-approved-on-2026-11-14)
on 2026-11-14. Their [approval record](ARCHITECTURE-CHANGES.md#2026-11-14--isolated-slice-11-policies-approved-and-handoff-prepared)
and [new-session handoff](#slice-11-handoff) are ready. No identified isolated
policy prerequisite remains unresolved; do not request these approvals again.
Implementation requires the owner's new-session start instruction.

Preparation began from clean local/live main
`539bb00e08d1f66a5062aae5cf32af4f6a186f17`; the live ref and
[successful closing CI](https://github.com/MohammedAMohsen/Rentiva/actions/runs/43588273369)
were reverified. Only BUILD-PLAN.md, PROGRESS.md, ARCHITECTURE-CHANGES.md and
PUBLICATION.md are changed locally, unstaged/uncommitted. Preserve them and include
them in the first successful slice 11 publication as explicitly instructed.
No standalone handoff commit/push. No 11 start snapshot, implementation,
migration, test run, provider activation or deployment has been made. Stop here.

### Slice 10 closure evidence

Slice 10 started 2026-11-13 under the owner's explicit instruction and approved
S10-D1–D4. [Start snapshot](slice-10-start.json) preserves HEAD/live main `559bb86`,
passing closing CI and the four local handoff diffs. On 2026-11-14 the owner
requested continuing after the session limit. The 33-file source manifest and
starting patch were reverified unchanged. The replacement independent reviewer
`/root/slice10_review_resumed` continues the evidence from `/root/slice10_review`.
Its latest isolated runtime passed 93 checks and ten performance measurements;
the implementer's latest runtime passed 93 checks. Both removed their disposable
databases and retained clean full service logs. The final local ten-command gate
passed with 460 tests in each mode (two inherited default Axes skips only) and
no source drift. The independent gate also passed all ten commands and both
460-test modes. Both [slice review](reviews/slice-10-review-2.md) and the separate
[post-10 system review](reviews/system-after-slice-10-review.md) passed; all twelve
findings are closed. Code checkpoint `2a8e75661fdf6eb056ef77e1d26615d38831ed01`
was pushed normally to private main; the live ref and all 33 committed source
hashes matched. [CI run 43587502834](https://github.com/MohammedAMohsen/Rentiva/actions/runs/43587502834)
passed: both 460-test modes, strict audit/schema and all ten isolated journeys
(693 checks). [Publication evidence](PUBLICATION.md#slice-10-current-session)
records the code checkpoint and the following documentation-only closing commit.
Slice 10 is complete/published; stop before 11 for owner review and an explicit
continuation instruction.

The earlier resource wait and auto-review refusal are historical: the owner
explicitly replied “استأنف الفحوص الآن”, authorizing the resumed checks. The shared
helper's cleanup/log-retention correction has now passed all ten saved runtime
journeys (693 checks); the latest 10 run also includes both final privacy guards.
Failed and interrupted attempts remain preserved as non-acceptance evidence.

### Accepted history before 10

The owner accepted closure of slice 09 on 2026-11-13. It passed the complete local gate,
[independent review](reviews/slice-09-review-2.md)
and [third periodic system review](#third-periodic-system-review-after-slice-09).
Both local/independent test modes found 421 tests; default retains two inherited
Axes skips. Each final 09 runtime passed 153 checks and 12 performance measurements;
the independent prior 01–08 journeys passed 447 checks. Six findings are closed.
The [47-file final manifest](reports/slice-09-evidence/reviewer/final/final-source-sha256.json)
matched the index and committed source at `7447af5`, pushed to private main.
[GitHub CI](https://github.com/MohammedAMohsen/Rentiva/actions/runs/43405173720)
passed on that code checkpoint: both 421-test modes, strict audit/schema and all
nine isolated HTTP/worker journeys. [Publication evidence](PUBLICATION.md#slice-09)
records the code checkpoint and following documentation-only closing commit.
At this preparation entry, local/live main matched
`559bb86a4cd2f9429116c1c84d1a2d96b1b1d0a1`, with clean Git before these four
documentation edits and [successful closing CI](https://github.com/MohammedAMohsen/Rentiva/actions/runs/43406399007),
reverified on 2026-11-13. The previous four approved handoff edits are preserved
in [the 09 start snapshot](slice-09-start.json) and published with 09.

The owner then approved the complete isolated S10-D1–D4 policies and requested
the [slice 10 handoff](#slice-10-handoff), explicitly stopping before implementation.
No identified isolated 10 policy prerequisite remains unresolved. The current
four handoff/approval edits stay local/uncommitted for the first successful 10
publication. Slice 10 is not started and needs the owner's new-session start instruction.

The owner accepted closure of slice 08 on 2026-11-13 and requested a policy review and new-session handoff, explicitly stopping before 09 implementation. Slice 08 code is published at `b6b19d4`; closing metadata `9a7f788ac11ed1f682852c707bae8af48113ba66` matched the clean local and live remote main during this preparation. Its [closing CI](https://github.com/MohammedAMohsen/Rentiva/actions/runs/43208089269) was rechecked as successful. The ten-command local gate and [independent review](reviews/slice-08-review-1.md) passed with 376 tests per mode (two inherited default skips); local/independent runtime passed 65 checks and six performance measurements. [Publication](PUBLICATION.md#slice-08) preserves the evidence. The owner subsequently approved the full detailed [S09-D1/D2/D3 policies](BUILD-PLAN.md#slice-09-decisions-approved-on-2026-11-13) for the isolated environment only, recorded in [ARCHITECTURE-CHANGES.md](ARCHITECTURE-CHANGES.md#2026-11-13--slice-08-accepted-and-isolated-slice-09-policies-approved). This earlier handoff boundary has now been superseded by the owner's explicit 09 start instruction.

The owner accepted slice 04 and authorized slice 05 on 2026-11-10. Slice 04 is published at `dc4bd28`; the local gate, independent review and [GitHub CI](https://github.com/MohammedAMohsen/Rentiva/actions/runs/42777491162) passed. The code checkpoint includes the local O-02 handoff and implements isolated USD wallets and manual top-ups. See the [slice report](reports/slice-04.md) and [publication](PUBLICATION.md#slice-04).

The owner accepted closure of slice 05 and authorized slice 06 on 2026-11-10. Slice 05 is published at `a5aef78`. Local, independent and [GitHub CI](https://github.com/MohammedAMohsen/Rentiva/actions/runs/42791411601) checks passed. The owner approved 10 confirmation requests per minute per account. The [start snapshot](slice-05-start.json), [slice report](reports/slice-05.md), [independent review](reviews/slice-05-review-1.md) and [publication record](PUBLICATION.md#slice-05) preserve the evidence.

Slice 06 began from [clean local and live main](slice-06-start.json) at `14b75bc` after the §11 light restart. The owner clarified [the saved day used for the cancellation fee](ARCHITECTURE-CHANGES.md#2026-11-10--slice-05-accepted-and-saved-cancellation-day-clarified). Reviewed changes, cancellation and no-show passed the [local gate](reports/slice-06-evidence/gate.json), [independent review](reviews/slice-06-review-2.md) and [second periodic system review](#second-periodic-system-review-after-slice-06). The [slice report](reports/slice-06.md) gives the checks and the handoff to 07.

Slice 06 was published at `72b6199` and passed [GitHub CI](https://github.com/MohammedAMohsen/Rentiva/actions/runs/42871844822). See the [publication record](PUBLICATION.md#slice-06). The owner accepted closure and authorized slice 07 on 2026-11-10.

Slice 07 began with the §11 light restart from [clean local and live main](slice-07-start.json) at `489e7fd`, with [passing GitHub CI](https://github.com/MohammedAMohsen/Rentiva/actions/runs/42872707597) on the closing documentation commit. The owner approved the [pickup-code and isolated inspection-evidence policies](ARCHITECTURE-CHANGES.md#2026-11-10--slice-06-accepted-and-slice-07-pickup-and-evidence-policies-approved). Implementation follows the [slice plan](BUILD-PLAN.md#07--preparation-handover-and-partial-returns).

The owner requested resuming the interrupted slice on 2026-11-11. All work was preserved. The resumed review fixed stale condition acknowledgment after a physical return or inventory change and removed timestamp ordering from inspection revision selection. The final [local gate](reports/slice-07-evidence/gate.json) found 351 tests per mode, [runtime](reports/slice-07-evidence/runtime.json) passed 64 checks, and the [independent review](reviews/slice-07-review-1.md) passed with the same test counts and a restored slice-06 booking.

The owner explicitly authorized commit/push of 07 and its CI records in that session. Slice 07 is published at `2fd5477`, with passing [GitHub CI](https://github.com/MohammedAMohsen/Rentiva/actions/runs/42985180319) for both test modes and all seven isolated runtime exercises. The [publication record](PUBLICATION.md#slice-07) preserves the initial commit, the follow-up that included the omitted reviewed quote validation, and the verified source hashes. The owner subsequently accepted 07 and authorized 08 as recorded above.

The owner accepted closure of slice 03 on 2026-11-09 after publication. The full local gate, independent and periodic reviews, and [GitHub CI](https://github.com/MohammedAMohsen/Rentiva/actions/runs/42655612177) passed. Code checkpoint `6efd84d` matched the live remote ref. See [publication](PUBLICATION.md#slice-03) and the [slice report](reports/slice-03.md). The owner authorized slice 04 on 2026-11-10 and asked to publish the local O-02 handoff edits with the successful slice.

The owner accepted the published slice 02 and authorized slice 03 on 2026-11-09. [Slice 03 entry](slice-03-start.json) records the clean local and live remote `main` checkpoint.

The owner accepted slice 01 and authorized slice 02 on 2026-11-09. The worktree was clean and the local and live remote `main` matched `593152f` at [slice 02 entry](slice-02-start.json). Slice 02 passed the complete local gate and independent review, then published to private `main` with successful GitHub CI. See its [report](reports/slice-02.md) for the 241-test modes, 34-request runtime and review results. [PUBLICATION.md](PUBLICATION.md) tracks the remote checkpoint.

The owner approved [CODE-STYLE.md](CODE-STYLE.md), [BUILD-PLAN.md](BUILD-PLAN.md), all 14 slices, the earlier topup event foundation and initial slice-01 policy values on 2026-11-08. **Slice 01 is complete and published, including A-01R, with a clean local gate, independent pass and successful GitHub CI.**

Entry repository was clean `main` at `66aca8d0332da2dd6417b6407fce5e7f58373350`, equal to `origin/main` and the live remote main ref at that checkpoint. The initial completed slice was local/uncommitted under the earlier Git restriction. The owner's follow-up on 2026-11-08 authorizes publication now and automatically after every successful stage 05 slice. Code checkpoint `2b9dc6ddcb19df47df5ac3a0f684e51afce34c94` was pushed and passed GitHub CI; see [PUBLICATION.md](PUBLICATION.md) for immutable evidence and the following metadata-commit convention. Stage 04 documents remain the historical handoff. No deployment or live-provider activation ran.

The [entry gate](BASELINE.md) passed all nine commands with 169 tests in both modes. Preparation link/security/index checks remain historical evidence. The [final slice gate](reports/slice-01-evidence/gate-accepted-final-results.json) passed all ten commands and discovered **219 tests** in both modes: default OK with the original two Axes skips, enabled mode all OK. Ruff, migration drift, both deploy checks, strict OpenAPI, pip check and strict audit pass without exclusions. The initial PyPI timeout is preserved; the complete retry used longer network timeouts and `--strict`, without skipping dependency resolution. [Resumed runtime](reports/slice-01-evidence/runtime-resumed.json) passed 25 functional checks with real isolated PostgreSQL/Redis/Celery/Nginx and removed its database. See the [slice report](reports/slice-01.md) for complete evidence and current review status.

## Slice 12 handoff

- **Accepted checkpoint:** the owner accepted 11 on 2026-11-16. Code `ffd0d3a`
  and closing documentation `9b655fa` are published; closing
  [CI43891984632](https://github.com/MohammedAMohsen/Rentiva/actions/runs/43891984632)
  succeeded. The [11 report](reports/slice-11.md) and
  [independent review](reviews/slice-11-review-1.md) passed; all 15 findings are
  closed. Baseline: 519 tests/mode (two inherited default Axes skips only), both
  ten-command gates, local runtime118/12 measurements and independent138/12;
  code CI passed all 11 journeys (799 executed checks). The 60-file source
  manifest remains unchanged by this preparation. Do not restart 11 or repeat
  its completed reviews; a periodic full-system review is due **after 12**, then
  after13/before14. This handoff does not claim 12 has been implemented or passed.
- **Approved scope:** read the full amended
  [S12-D1–D5](BUILD-PLAN.md#slice-12-decisions-approved-on-2026-11-16--local-only)
  and approval record, not this summary alone. Build a provider-neutral adapter,
  deterministic controllable fake, read-only catalog/compatibility/price/
  availability tools and isolated task sessions. Route:
  `/api/v1/assistant/suggestions/`; existing catalog/cart/quote/booking routes
  remain independent. Only the customer's explicit ordinary cart request applies
  a suggestion. No financial/support/private-evidence tools or invented safety
  advice. Missing compatibility facts require clarification, not confirmed fit.
- **Limits/privacy:** guest3/min and10/day plus20/day per short-lived HMAC IP
  key; account5/min and50/day; one in-flight turn/principal and two globally;
  session30-minute idle/two-hour absolute/10-turn maximum; two fake rounds/four
  read tools per turn;8,000 input/1,500 output tokens per simulated round and
  40,000/8,000 per session. Turn deadline20s, simulated-round limit8s within it,
  no automatic retries. Use atomic PostgreSQL counters and synthetic budget units,
  with conservative reservations for missing/unknown fake usage. No USD tariff
  or external spending allowance. Minimal structured task context only, no raw
  transcript; purge expired context within one hour and clear on end/logout/
  closure. Guest/IP keys≤48h, redacted telemetry30 days; closure removes identity
  associations. Preserve the full plan's backup/restore/minimization safeguards.
- **Local-only boundary:** no external connection, key request/use, provider
  account/configuration change, paid/free trial, chosen model, vendor settings or
  prices. The old named candidate and USD2/day/USD10 proposals are not approved.
  A future provider is a replaceable integration boundary only; even an existing
  key cannot enable external mode. No new dependency is approved. SDK/framework/
  tokenizer/eval service/`pg_trgm` additions need an exact card and separate
  approval. Measure PostgreSQL ranking/aliases before proposing an extension.
- **Activation preparation and later checkpoint:** during local12, deliver the
  adapter contracts/replacement interface and activation requirements in the
  slice's local/API documentation and report: future configuration/secret
  placeholders, tool/data permissions, quota/usage/error contracts, fallback and
  disable/recovery behavior, and the untested provider/browser matrix. No live
  implementation is claimed by this preparation. The owner scheduled real
  activation **after06-frontend completion, before07-launch final documentation
  and readiness approval**. At that point select/approve provider, model/settings
  and cost, implement the integration, run real-provider/browser tests and obtain
  the owner's review from the actual website. Close findings and update final
  documents before website readiness/publication. Carry this required checkpoint through
  Backend14 and06's handoff into07; local12 acceptance cannot close it. Full
  requirements are in the [approved checkpoint](BUILD-PLAN.md#real-assistant-activation-checkpoint-after-stage-06).
- **Light restart/reading:** use Backend §11 at
  `/home/mohammed/MyFiles/Rentiva/05-backend/BACKEND-PROMPT.md`: this progress,
  BUILD-PLAN.md and the current reading set, ARCHITECTURE-CHANGES.md, README,
  CODE-STYLE.md, report11/review and its amended local tool card. The common reading
  set remains `01-idea/`, the accepted account review and architecture
  `02-access-and-security.md`, `03-data-model.md`, `13-frontend-contract.md`,
  `16-traceability.md`. Slice-specific reference reads:
  `06-rental-and-availability.md`, `12-search-ai-i18n-pwa.md`,
  `14-infrastructure.md` and `adr/ADR-008-search-and-assistant.md` under the
  read-only `/home/mohammed/MyFiles/Rentiva/03-architecture/output/`.
  No periodic full reread is due at this start; perform the full scheduled review
  after completing12.
- **Source starting points:** `backend/apps/catalog/queries.py`/`validation.py`
  for normalized published search/ranking, aliases/specifications/accessory and
  essential-package data in its models/services; `rentals/availability.py`,
  `quotes.py` and `cart.py` for current date/price/capacity and explicit customer
  application. Assistant read tools must not create a cart/quote or mutate money
  as a side effect of estimation. Read account authentication/logout/closure and
  guest-cart isolation before adding task identity/cleanup. Existing grants,
  commercial gates, quote expiry/revisions and confirmation locks remain binding.
  Inspect current URLs/settings/OpenAPI and CI/scripts rather than assuming an
  assistant already exists; exact implementation APIs/migrations belong in12.
- **Local acceptance and evidence:** anonymous/two-customer/shared-device tests;
  fabricated/private/unpublished IDs, untrusted task/catalog text, missing/wrong
  specifications, essential-component loss, wrong prices and stale capacity;
  concurrent quota/session resets, fake token/cost reservations and unknown usage;
  simulated refusal/incomplete output/429/5xx/timeout/accounting outage; ordinary
  booking under slow/failed fake calls. Freeze120 cases (photography/construction
  ×ar/en,30 each),40 development/80 held out; use independent expected outcomes.
  Measure actual PostgreSQL direct-search ranking and local query/p95 targets;
  label fixture success, fake usage/cost and injected delays explicitly. Do not
  describe these as evidence of real model language comprehension, useful
  suggestions, latency, cost or provider retention. Keep those gates visibly
  untested for the future separately approved provider stage.
- **Runtime/review/publication:** after the actual start, run the full current
  ten-command gate in both Axes modes with at least the inherited519 tests plus
  meaningful additions, strict schema/audit and the appropriate real isolated
  server/proxy/Postman/runtime journeys. Preserve the11 delivery/worker/scanner
  and A16 recovery regression checks; do not use a live channel. Reviewers are
  independently authorized across sessions and do not edit production code.
  Obtain a complete §6.4 slice pass and the distinct full-system review due after12.
  Then publish scoped code/tests/docs/evidence and these five saved handoff edits
  to existing private main, verify remote and completed CI, deliver and stop
  before13. No automatic provider activation or deployment.
- **Git/start boundary:** current local/last verified live main is
  `9b655fa8f5b48467ffb494d6c3f219f2fa6508c6`, with successful closing CI.
  These five documentation edits are expected authorized work, not a dirty-source
  defect; do not discard or separately commit them. At the actual authorized
  start recheck Git/live main/CI and preserve the scoped handoff patch in the
  normal slice-start evidence. Create `slice-12-start.json` only immediately
  before authorized implementation, not during this preparation. No identified
  local policy blocker remains; raise any new material decision before dependent
  code. External selection/activation is deferred and does not block the local
  slice. Stop here until the new-session instruction.

## Slice 11 handoff

- **Accepted checkpoint:** the owner accepted 10. Code `2a8e756`, closing metadata
  `539bb00`, both published with successful CI. The [10 report](reports/slice-10.md),
  [independent review](reviews/slice-10-review-2.md) and
  [post-10 system review](reviews/system-after-slice-10-review.md) passed. Baseline:
  460 tests in each mode, two inherited default Axes skips only; ten-command local
  and independent gates; 693 runtime checks across 01–10 and ten final support
  performance measurements. All twelve findings are closed. Do not restart 10 or
  repeat its completed periodic review; the next scheduled full reviews are after
  12 and after 13 before 14. This handoff is not evidence that 11 passed.
- **Approved policy:** read [S11-D1–D4 in full](BUILD-PLAN.md#slice-11-decisions-approved-on-2026-11-14)
  and the approval record, not this summary alone. Pickup once at −24 actual hours;
  return at −24/−2 hours after handover for outstanding units; objection reminder
  at 09:00 Asia/Gaza on the saved final objection date. No backdated bursts;
  cancel obsolete revisions and suppress expired actions. Existing S10-D3/D4 and
  source/closure/privacy policies remain binding.
- **Channel/recovery summary:** local account notices, locmem unit mail, private
  file mailbox and a controllable provider fake whose acceptance survives loss of
  the app's result transaction. No new package/account/live SMTP/paid service;
  Push remains deferred. Six send attempts maximum for proven temporary
  non-acceptance, with gaps of 1, 5 and 15 minutes, then 1 and 6 hours after the
  previous failure.
  Scan every 60 seconds, batch 100, queue lease 120 seconds, send lease 60 seconds,
  I/O timeout 10 seconds, scoped to delivery. Queue loss before sending does not
  consume send attempts. Unknown acceptance requires matching, not a timeout-based
  resend; not-found alone is insufficient. A distinct review grant, reason,
  evidence and audit are required. Retain minimal metadata for the isolated DB
  lifetime, without message bodies/tokens/attachments in attempt/audit logs.
- **Light restart/reading:** Backend prompt §11 at
  `/home/mohammed/MyFiles/Rentiva/05-backend/BACKEND-PROMPT.md`; this file,
  BUILD-PLAN.md, ARCHITECTURE-CHANGES.md, README and CODE-STYLE.md. Under the
  read-only reference `03-architecture/output/`, read `07-states-and-concurrency.md`,
  `08-support.md`, `09-notifications.md`, `14-infrastructure.md`, ADR-002 and
  ADR-007; use ADR-005 for private-resource boundaries. Read the 10 report/reviews
  and its scanner/unknown-acceptance concept card before choosing implementation.
- **Existing source/target:** extend `backend/apps/notifications/` Event,
  Notification and pending Delivery, rather than replacing the foundation or
  historical identifiers. Read its models/services/views, `support/services.py`
  eligibility/grouping, current account mail/closure/access paths, rental revision/
  handover/return/extension tasks and settlement revision/deadline paths. Complete
  planned attempts, leases, dispatch/reconciliation, preferences, translated
  templates and revision-aware reminders. Keep the base Beat jobs. The independent
  PostgreSQL scanner and its unactivated timer/service templates have no financial
  action authority. Exact APIs, migrations and tool versions belong in the actual
  implementation report/OpenAPI/Postman; no new dependency is approved here.
- **Acceptance:** full inherited gate in both Axes modes, meaningful new tests and
  current source coverage. A11 must cover lost post-commit enqueue, lost queued
  task, duplicate worker/scanner, death before/after acceptance, bounded known
  failures, unknown/matching/no-matching, stale lease/late result and current
  review authority with two-account/grant isolation. Use real PostgreSQL races.
  Recheck message display, optional preference, closed identity and security-token
  validity; optional opt-outs cannot mute service/security notices. Test short
  booking, partial return, amendment/extension, overdue recovery and S1→S2 reminder
  invalidation without changing financial deadlines or repeating effects.
- **Runtime/review/delivery:** exercise documented Postman requests via actual HTTP,
  runserver, Nginx/Gunicorn, real Redis/Celery and the independent scanner, with
  the synthetic local mailbox/provider. Preserve full sanitized logs and actual
  counts/query measurements/p95 results. A16 requires a real isolated broker/worker
  outage with Nginx: ready stays healthy, dependency health degrades, authorized
  booking/topup and inbox intent commit, then recover delivery without repeated
  money/booking effects. Eager tests alone do not prove it. Never stop shared Redis
  or foreign-project processes. Obtain an independent complete §6.4 pass; reviewers
  do not write production code. Successful 11 publication follows the standing
  private-main scoped commit/push, remote-ref and completed-CI verification, then
  stops before 12 for owner review.
- **Next-session Git boundary:** the current four documentation edits are expected
  owner-authorized work. Preserve all of them and include them with the first
  successful 11 publication; no standalone preparation commit/push. At the actual
  authorized start, recheck Git/live main/closing CI and capture the scoped start
  snapshot/diff including these edits. Do not create `slice-11-start.json` now.
  The 33-file slice-10 source manifest remains unchanged during this preparation.
  No implementation/test/migration/API contract or environment configuration has
  changed and no test suite was rerun for this documentation-only handoff.
- **Remaining decisions/boundary:** identified isolated O-04/O-05 prerequisites for
  11 are approved. Production schedules/provider contracts/retention and AI/storage
  budgets remain with 12/stage 07 as applicable. Raise material new decisions before
  dependent code; do not ask again for S11-D1–D4. No deployment, service installation,
  live channel, Push activation or commercial opening. **Stop before 11; await the
  owner's start instruction in a new session.**

## Slice 10 handoff

Historical preparation; the current-session owner start instruction supersedes its implementation stop. Policies and saved documentation boundaries remain binding.

- **Accepted checkpoint:** the owner accepted closure of 09. Code `7447af5`,
  closing metadata `559bb86`, both published with successful CI. The complete
  [09 report](reports/slice-09.md), [independent review](reviews/slice-09-review-2.md)
  and [post-09 system review](#third-periodic-system-review-after-slice-09) remain
  the accepted baseline: 421 tests per mode, two inherited default Axes skips,
  153 runtime checks/12 performance measurements and 447 independent prior-journey
  checks. Do not repeat completed implementation or treat this handoff as a 10 pass.
- **Approved policies:** [S10-D1–D4 in full](BUILD-PLAN.md#slice-10-decisions-approved-on-2026-11-13),
  with their [owner-approval record](ARCHITECTURE-CHANGES.md#2026-11-13--slice-09-accepted-and-isolated-slice-10-policies-approved).
  Static JPEG/PNG/WebP only, 5 MiB/20 million pixels each, three per message;
  24-hour rejected/unlinked expiry and 30-day linked-attachment retention after
  latest final closure/review, with the approved preservation holds. Text and
  assignment/receipt history live for the isolated database, subject to the
  approved minimization at account closure. Support hours are Sunday–Thursday
  09:00–18:00 Asia/Gaza with current isolated holidays and independent settings.
  Site notice is immediate; ordinary optional email is due after 15 actual
  minutes if unseen, important optional email immediately, respecting the current
  preference. Group nearby replies and deduplicate; full channel sending/recovery
  remains 11. Read the full approved wording before coding; this is only a summary.
- **Reading:** Backend prompt §11 light restart; this file, BUILD-PLAN.md and
  ARCHITECTURE-CHANGES.md; README/CODE-STYLE; architecture `05-files-and-storage.md`,
  `08-support.md`, `09-notifications.md` and ADR-005/007. Read 09 report/review and
  the current account access/closure, private-file, event/notification source before
  extending it. Use source paths under the application; references remain read-only.
- **Scope and starting points:** build the planned `support` app for conversation
  creation/context, assignment/history, visible replies, protected team notes,
  close/reopen, message attachments and actual-view receipts. Reuse
  `accounts/access.py`, `accounts/closure.py`, the operating configuration,
  `files/{models,services,views}.py` and `notifications/{models,services}.py`.
  Preserve source-backed financial boundaries and current grants. A linked top-up
  is summary-only for support; financial evidence requires independent permission.
  Opaque polling cursors are already explained in report 09; no WebSocket/package
  is proposed. Do not build the full 11 dispatcher in this slice.
- **Acceptance:** inherited full gate, named isolation/visibility tests and real
  PostgreSQL races; atomic idempotent send/link/notice and no partial message on
  failed attachment; cursor/receipt checks after reassignment or grant revocation;
  list/background fetch and notification reads do not imply actual message display;
  reconnect retrieves every missed visible batch without leaking internal notes,
  identifiers or attachments. Test file limits/expiry, reopened and financial holds,
  account-closure minimization and owner/staff races against new obligations.
  Verify outside-hours acceptance/next opening and the ordinary/important due-time,
  preference/read/closed account intent contracts without claiming live mail.
- **Delivery and review:** use the existing 10 plan for ordered Postman requests,
  actual isolated HTTP/worker checks, query counts and p95 method. Retain the 421-test
  baseline and add meaningful new tests. Obtain an independent complete §6.4 pass.
  **A further full-system review is due after 10**, when architecture group 6 closes,
  in addition to the completed post-09 review; the independent reviewer checks the
  whole system. Update the feature/rule/remaining/deviation trace and report it.
  Successful publication uses the standing scoped private-main commit/push,
  remote-ref and completed-CI verification, then stops before 11 for owner review.
- **Remaining boundaries:** isolated O-02/O-04 support prerequisites are approved;
  do not ask for them again. Production evidence/retention/support hours, live
  channels/providers and remaining reminder timings keep their owning decisions.
  Raise a newly found material policy/architecture change before its dependent code.
  No deployment, service installation, provider activation or commercial opening.
- **Next-session Git boundary:** preparation started from clean local/live
  `559bb86a4cd2f9429116c1c84d1a2d96b1b1d0a1`, with closing CI success reverified.
  Only BUILD-PLAN.md, PROGRESS.md, ARCHITECTURE-CHANGES.md and PUBLICATION.md are
  changed locally by this handoff. The owner explicitly instructed preserving
  them and including them with the **first successful slice 10 publication**;
  no standalone handoff commit/push now. At the actual authorized start, verify
  Git/live CI again and capture the scoped starting snapshot/diff including these
  edits. Do not create `slice-10-start.json` until that point. No code, migration,
  test or API contract has been changed and no test suite rerun for this preparation.
  **Stop here; implementation waits for the owner's start instruction in a new session.**

## Slice 09 handoff

Historical preparation on 2026-11-13, before the owner's subsequent explicit start instruction. The policies remain binding; the current implementation checkpoint is above and the post-09 periodic review is below.

- **Settled:** IDEA-05/ADR-003 source-backed oldest-eligible refunds; per-part holds and durable attempt references; no blind resend or release of unknown outcomes; explicit fresh customer consent after a destination change; no negative balance, hidden collection or transfer between users. Refund/closure work does not activate commercial operations. Keep the approved isolated HQ/calendar and existing evidence policies.
- **Approved on 2026-11-13:** S09-D1 (verified original-payee/alternative destination), S09-D2 (closure eligibility, minimization and later independent registration), S09-D3 (isolated history/evidence/backup retention), in the full unchanged detailed wording in the slice 09 plan. The decision log records the actual owner approval; do not ask for the same approval again. No identified isolated 09 policy prerequisite remains unresolved. Production channel/jurisdiction/retention are still separate; support files/schedules and live providers remain with their owning slices. Raise any newly discovered material change before its dependent code.
- **Reading:** Backend prompt §11 light restart; this progress file, plan and architecture-change log; architecture 04/05/07/11/14 and ADR-002/003/005; current README/CODE-STYLE, 08 report/review, and relevant wallet/accounts/files source. The full-system review is due **after 09**, including the independent reviewer, not replaced by the per-slice review.
- **Source starting points:** `wallet/models.py` (FundingSource, VerifiedTransfer, Hold, FundAllocation), `wallet/ledger.py` and existing reconciliation; `wallet/settlements.py`/`settlement_money.py` for original-source corrections and independent balances; `accounts/views.py` (`DELETE /auth/users/me/` currently validates the password then returns the closure guard), `accounts/models.py`/access/auth/session flows; private-file cleanup, proof retention and inspection-photo holds. A verified receiving account is not a verified refund destination. Current auth distinguishes inactive/banned accounts, not a completed closure. Pending notification deliveries are normal until 11 and must not become a permanent closure blocker.
- **Acceptance:** Existing plan checks apply. In particular: (1) A6 with two sources, one completed part and one unknown; (2) one effect under replay, concurrent send and reconciliation; (3) no spend of held refund and release only proven-unsent parts to the original source; (4) unavailable/unverified destination and changed destination/consent, including a change after an attempt starts; (5) finance/export isolation and revoked grants; (6) ledger/source/hold reconciliation and original-allocation corrections; (7) closure blockers including independent claim/correction remainder and unknown refund; (8) current password/Google-only password prerequisite; (9) real PostgreSQL closure versus new obligations through both owner and staff paths; (10) immediate session revocation, old activation/reset/Google token refusal, and no cross-access from a new account with the old email; (11) selective minimization without cascading history deletion, evidence expiry and open-refund preservation holds; (12) existing-fund refunds while commercial opening is disabled. Final test names and outcomes belong in the actual 09 report.
- **Delivery:** Postman ordered preview/request/process/unknown-match/reject/replay and blocked/successful closure, real isolated HTTP/worker checks, bounded reads/performance, full gate, independent complete-protocol pass, and the scheduled full-system review. Preserve standing Stage 05 publication authorization after a successful authorized slice and stop before 10. No source/migration/test file was changed and no tests were rerun for this documentation-only preparation.
- **Next-session Git boundary:** At preparation entry, local/live main were clean `9a7f788`. This handoff and approval modify only BUILD-PLAN.md, PROGRESS.md, PUBLICATION.md and ARCHITECTURE-CHANGES.md locally; no commit or push was made. The owner explicitly instructed including these four changes with the first successful 09 publication under the standing scoped commit/push procedure, after the full gate and independent/periodic reviews. Do not discard them or create a separate handoff commit now. Verify Git/live CI anew, preserve and record the scoped starting documentation diff, and capture the actual start snapshot immediately before authorized 09 coding. Policy approval is complete; implementation still waits for the owner's start instruction in the new session. Stop here now.

## Slice 04 handoff

- The owner approved the [isolated O-02 transfer proof and synthetic matching rules](ARCHITECTURE-CHANGES.md#2026-11-09--slice-03-accepted-and-slice-04-proof-policy-approved). Use the approved HQ USD configuration. Live-channel selection and retention await the collection institution and its requirements.
- The [slice 04 start snapshot](slice-04-start.json) records the live remote and the five approved O-02 handoff edits. This slice follows Backend §11's light restart and the [slice 04 reading set and acceptance checks](BUILD-PLAN.md#04--wallet-ledger-and-manual-topups).
- Before this documentation update, the local worktree was clean at `89f400f` and matched `origin/main`. The [publication record](PUBLICATION.md#slice-03) preserves the verified code and metadata checkpoints. This handoff changes documentation locally.

## Implemented versus planned

| Product area | State |
|---|---|
| Account/session/private contact, language preference, generic storage boundary/ready | Implemented in 04; rechecked by the entry gate |
| Optional avatar A-01R, private avatar files, staff grants/invitations | Complete in 01. Slice 02 adds catalog images through the same pipeline. Evidence purposes wait for their owning slices. |
| Operating versions/current reference and default-closed flags | Implemented in 01; full commercial action guards wait for 04–07 |
| Public catalog/search/compare, units, packages | Complete in 02, with independent review and GitHub CI |
| Guest/account cart, merge, calendar and quotes | Complete and published in 03; full local, independent, periodic and CI checks passed |
| Wallet, topups, source ledger | Implemented in 04 and published. Isolated proof, current finance grant, one verified credit, source allocations, holds and correction remainder. The [local gate](reports/slice-04-evidence/gate/results.json) and [independent review](reviews/slice-04-review-1.md) passed. |
| Customer/phone confirmation and reviewed organization/contact snapshots | Complete and published in 05. Local gate, runtime, independent review and CI passed. |
| Revisions/cancellation/no-show | Complete and published in 06, including review/commit, company inability and copy at current prices; see the [local guide](SLICE-06-LOCAL.md). |
| Preparation/handover/return/extension | Complete and published in 07 with local, independent and GitHub CI passes. See the [report](reports/slice-07.md) for the physical workflow, source-backed per-unit release, extension and risk list. |
| Settlements, disputes and independent remainder | Complete and published in 08 at `b6b19d4`; full local gate, independent review, local/independent runtime and GitHub CI passed. Versioned claims, source-bound releases/charges/refunds and separate remainders. |
| External refunds/reconciliation/final closure | Implemented in 09 under isolated S09-D1/D2/D3: source-backed preview/holds, frozen attempts/matching, financial reports/export and password-protected closure/minimization. Final gate/review/publication recorded in the report. Production O-02 remains open. |
| Support/receipts/internal notes | Complete and published in 10 under isolated S10-D1–D4; both gates/reviews and CI passed. Accepted by the owner on 2026-11-14. |
| Durable notifications/channels/recovery | 04 commits top-up result, inbox and pending email intent together. Booking reuses them in 05. Dispatch and recovery follow in 11. |
| Assistant | Not started; 12 |
| Portal/report/language/cache-contract completion | Not started; distributed reads then 13 |
| Whole journey/final Backend handoff | Not started; 14 |

## Governing rules

The current rule/test map is in the [full-system review after slice 10](#full-system-review-after-slice-10), which passed. Earlier reviews retain their historical scope. The next full reviews remain due after 12 and after 13 before 14.

## Decisions, blockers and next action

- A-01R/account review is settled; it is carried into slice 01 and 06 frontend work. See [ARCHITECTURE-CHANGES.md](ARCHITECTURE-CHANGES.md).
- The 14 slices and earlier topup event foundation were approved on 2026-11-08; no product rule was changed.
- First-slice values/tool cards are approved: download references 5 minutes, orphan/quarantine grace 24 hours, staff invitations 24 hours and upload 10/min. O-01–O-05 remain open in their unresolved parts; the plan lists the slices they block.
- Prior checkpoint: [slice 01](reports/slice-01.md) is published and GitHub CI passed. `/root/slice01_reviewer` produced rounds 1–2 and four reproducing tests; after the interrupted session `/root/slice01_review_resumed` independently reran the 219-test modes, strict audit, real worker/proxy and all 19 Postman paths through curl. [Round 3 passed](reviews/slice-01-review-3.md), with all seven prior findings closed (four errors, three quality; none critical/open). Sources match its 94-file hash manifest. Start reference and preparation hashes are in `slice-01-start.json`.
- The owner approved the [slice 03 configuration and tool card](ARCHITECTURE-CHANGES.md#2026-11-09--slice-02-accepted-and-slice-03-settings-approved) and accepted the published slice. The [slice 04 handoff](#slice-04-handoff) records the next approved scope. Open production and later-slice choices remain in the [build plan](BUILD-PLAN.md#choices-needed-before-their-dependent-work).
- Slice 02 updates the backend CI runner and Node-based actions, keeps the inherited checks and adds the real catalog exercise. The slice report records the chosen versions.

## Persistent independent review authorization — restart instructions

The owner explicitly authorizes subagents for independent review of **every stage 05 slice**, continuing across new sessions and replacement agents. Do not ask for the same authorization again. Choose count/distribution according to the slice, with at least one complete-protocol reviewer. Confirm the actual reviewers can read sources, run commands/tests and write review reports; report tool/access failures accurately. Each slice report identifies every review agent, what they reviewed, actual checks and result. Reviewers may add reproducing tests but never edit production code. If independent review cannot run, notify the owner and arrange a separate session; do not claim completion. Preserve full-system reviews after 03/06/09/12, after 10, and after 13 before 14.

## Persistent publication authorization — restart instructions

The owner's 2026-11-08 follow-up explicitly authorizes committing and pushing **each successful stage 05 slice** directly to the existing private `MohammedAMohsen/Rentiva` `main`, continuing across sessions/agents. This supersedes earlier local-only/no-publication instructions. After the full gate, independent pass and any due comprehensive review, publish only that slice's work, verify remote/CI and report the result without asking again. Preserve identity/history/unrelated work; no force push. Stop before the next slice until the owner requests it. See BUILD-PLAN.md for the complete procedure and PUBLICATION.md for actual publication evidence.

Material architecture proposals still need the owner's decision before implementation; record the recommendation, approval and owning slice in the existing plan/decision log. The [slice 02 tool card](reports/slice-02.md#proposed-tool-for-slice-03) documents the approved slice 03 exclusion constraint and its isolated checks. The approval for isolated 04 evidence and matching is recorded in the decision log. Remaining O-02, O-04 and O-05 choices belong to their owning slices and live operation requires separate approval.

## First periodic system review after slice 03

Compared the product and acceptance matrices with the implemented routes, tests and pending owning slices. The independent review checks this same boundary.

| Product trace | Verified implementation boundary |
|---|---|
| Identity, language, private files, team and grant revocation | Account/session and staff foundations from 04 starter and slices 01–02. A-01R display in frontend stage 06 and booking without an avatar in slice 05 remain scheduled. |
| Published equipment, packages, search and comparison | Slice 02 publishes and archives catalog data and manages unit state and maintenance. Slice 03 adds dated inventory checks. Guided compatibility and AI remain in 12. |
| Cart, local time, agreements | Slice 03 implements guest and account choices, conflict review, organization/contact selection, inclusive local billing and non-binding quote snapshots. Booking review consumption, price segments and confirmation remain in 05–07. |
| Capacity | A2 has a two-unit feasibility fixture and a real exclusion-constraint race. Actual preparation and inspection, A1 final-unit confirmation, changes and late returns remain in 05–07. |
| Money and policy lifecycle | The quote copies policy terms and shows cancellation and late-rate rules. Source ledger, topup review, holds, policy transitions, settlements, refunds and closure remain in 04–09, including A3–A8 and A14. |
| Portals, support and notices | Private account/settings/catalog reads exist. Assignment, receipts, reports and durable delivery remain in 04–05 and 10–13, including A11–A12. |
| Isolation and operation | A9 coverage grows with each private resource. A13 has isolated local fixtures and an HTTP path. A15 commercial opening proof, A16 committed action under Redis outage and A17 deployment rehearsal remain with their owning slices/stage. PWA integration remains in 06 frontend. |

Cart limits preserve both sources in pending review when an automatic merge would exceed 100 retained lines. Exact replay returns the same merged state while its revision remains current. Later edits return a conflict and a refreshed preview. These bounds and the staged capacity UUID references are implementation details within the approved design. The booking reference becomes a foreign key when slice 05 introduces `Booking`.

## Slice 05 verification

The booking slice covers the capacity and balance races in `test_last_unit_is_committed_once` and `test_last_balance_is_committed_once_for_distinct_models`. `test_a3_failing_after_rent_and_before_deposit_restores_sources` and `test_failure_after_wallet_rolls_back_every_write_and_key_can_retry` verify atomicity at two failure points. The reviewed snapshot and source links are covered by `test_confirm_funds_oldest_first_and_keeps_the_reviewed_agreement`. `test_retry_lookup_conflict_and_private_reads` and `test_phone_quote_is_owner_only_and_staff_never_confirms_it` verify recovery and resource isolation. `test_changed_price_policy_or_expired_quote_requires_review` covers server authority over revised terms. The real [Postman and outage exercise](reports/slice-05-evidence/functional-final.json) checks both confirmation sources while closed, then the committed booking and durable notice during Redis downtime.

## Second periodic system review after slice 06

The [product and acceptance matrices](/home/mohammed/MyFiles/Rentiva/03-architecture/output/16-traceability.md) were traced against the six delivered slices and the remaining plan. These entries describe the Backend checkpoint, including which parts still need proof with their real workflows.

| Product area | State and remaining owner |
|---|---|
| Identity, language preference, private avatar/files, staff access | Account/contact/preferences, optional organization name and private avatar are implemented. Staff grants and resource scoping apply to booking, topup and file actions. Inspection/support evidence enters with 07/10; avatar/cache interaction remains in frontend stage 06. |
| Catalog, sector navigation, specifications, price history, packages and comparison | Published/archived catalog, direct search and compare, model history and packages are implemented. Task suggestions and guided compatibility remain in 12. |
| Cart, dates, HQ calendar and quote | Guest/account cart, explicit merge conflict review, immutable customer/phone quote and separate billing and occupancy periods are implemented. Production calendar values remain O-01. |
| Wallet and agreement lifecycle | Manual synthetic USD topup, original-source ledger, confirmation, reviewed revision, cancellation, company inability and no-show are implemented. External refund and final reconciliation remain 09. Live collection and production evidence retention remain O-02. |
| Capacity, preparation, handover and return | Confirmation and amendments check concurrent availability and preserve active commitments. Physical assignment/replacement, pickup code and acknowledgment, extension after pickup, partial return and inspections remain 07. |
| Late/damage settlement and dispute | No automated early-return refund exists. Per-unit late charges, versioned disputes, finance decisions and independent remainder remain 08, after 07 supplies the physical records. |
| Customer/staff portals, reports and saved choice copy | Owner booking list/detail/revisions, wallet and inbox exist. Copy reuses saved equipment identities and uses current prices in a fresh cart. Operations day/calendar and reports remain 07/13. |
| Support, notices and delivery | Durable event, inbox and channel intent are committed with monetary outcomes. Support, read receipts and assignment remain 10. Reminders, dispatch and channel recovery remain 11. |
| Assistant, public pages, languages and offline/cache behavior | Direct catalog/booking paths have no AI dependency. Assistant evaluation remains 12; API/report and language contract remains 13. Frontend pages, RTL, logout/cache and PWA behavior remain in frontend stage 06. |
| Isolation, readiness and release | Disposable HTTP/worker and database checks exercise 01–06. Commercial flags remain closed by default. The full isolated journey belongs to 14 and the deployment/recovery rehearsal (A17) to launch stage 07. |

| Backend rule | Representative evidence through 06 |
|---|---|
| §8.1 capacity | `test_last_unit_is_committed_once`, `test_same_model_can_keep_short_occupancy_and_add_a_longer_occupancy`, `test_capacity_change_after_preview_leaves_original_active`; actual A/B preparation remains 07. |
| §8.2 atomic decisions | `test_a3_failing_after_rent_and_before_deposit_restores_sources`, `test_failed_change_preserves_booking_capacity_ledger_and_operation_key`, `test_refund_and_revision_roll_back_if_deposit_release_fails`, `test_cancellation_winning_the_lock_produces_one_financial_effect`. The handover-side contender is simulated until 07. |
| §8.3 source-backed money | `test_a5_two_wallets_cannot_credit_one_verified_transfer`, `test_two_sources_are_restored_to_the_original_allocations_while_closed`, `test_topup_keeps_headroom_for_cancelling_an_open_booking`; A6/A14 remain 09/08. |
| §8.4 immutable agreements | `test_confirm_funds_oldest_first_and_keeps_the_reviewed_agreement`, `test_added_days_use_current_price_and_late_cancel_uses_first_saved_day`. Post-handover extension remains 07. |
| §8.5 privacy and access | `test_finance_roles_and_download_reference_are_rechecked`, `test_preview_and_commit_are_owner_scoped`, `test_company_inability_checks_current_grant_and_returns_full_amount`. Support note and receipt isolation remain 10. |
| §8.6 server authority | `test_changed_price_policy_or_expired_quote_requires_review`, `test_fee_boundary_crossed_requires_review`, `test_same_day_new_commitment_is_refused_after_saved_pickup_window`. AI output verification remains 12. |
| §8.7 durable outcomes | The 05 isolated funded confirmation with Redis stopped, plus `test_no_show_uses_local_close_and_is_idempotent_without_an_actor` and the 06 real worker requeue, verify persistent outcome/intent and no duplicate financial effect. Full dispatch recovery remains 11. |
| §8.8 isolated operation | 02 public browsing while closed, 04 top-up refusal, 05 both confirmation refusals and `test_date_move_reprices_and_requires_commercial_gate`; 06 also allows funded reductions while closed. Full isolated journey remains 14. |

The next order remains 07 physical operations, 08 settlements/disputes, 09 external refunds and closure, 10 support, 11 delivery recovery, 12 assistant, 13 portal/contract, and 14 full journey. The first cancelled saved day is the only new policy clarification in 06. Refund headroom is a wallet-owned projection under the existing wallet lock; 07 must release it at actual handover. The revised agreements and durable notice remain in the original transaction boundary. O-01–O-05 remain open only where listed in the [plan](BUILD-PLAN.md#choices-needed-before-their-dependent-work).

## Slice 07 verification

| Rule | Verification added in 07 |
|---|---|
| §8.1 capacity | `test_a2_preparation_preserves_the_other_booking`, the maintenance/swap and confirmation/swap races, and the confirmation/extension race protect connected commitments. |
| §8.2 atomic outcomes | The actual handover races against cancellation and no-show retain one state and financial result. `test_pickup_isolated_visual_id_and_no_partial_effect` checks refusal before a partial handover. |
| §8.3 source-backed money | Per-slot return and clear inspection release the original deposit portions. `test_late_return_keeps_only_affected_deposit_for_review` preserves the deposit for the affected late unit. Runtime reconciles the wallet. |
| §8.4 saved versions | Extension preserves retained price segments. The independent frozen-clock inspection test follows the supersedes chain. Repeated preparation invalidates the earlier acknowledgment even with a frozen clock. |
| §8.5 privacy | Owner/other-customer/staff tests cover operations reads, photo scope, permission revocation and removal of team notes from owner responses. |
| §8.6 server authority | Pickup expiry, replay and failure counters are checked by the service. Preparation captures the unit condition version and refuses a stale acknowledgment after return, inspection or inventory changes. |
| §8.7 durable outcomes | Return replay identifies the existing physical record. The real Celery scan creates one late issue on repeat, and domain outcomes retain their notification intent. |
| §8.8 isolation | The isolated operations verifier uses disposable PostgreSQL, Redis, private files and worker mail. Inspection-photo uploads require the default-disabled isolated setting. |

The [slice report](reports/slice-07.md) records the full gate, runtime and measured performance. Slice 08 builds versioned settlement, objection and financial decision over these saved physical records.

## Slice 08 verification

| Rule | Verification added in 08 |
|---|---|
| §8.1 capacity | Settlements do not allocate units or restore physical readiness. `test_partial_return_settlement_cannot_spend_another_units_deposit` follows a partial return without changing the other allocation. |
| §8.2 atomic outcomes | `test_publication_is_atomic_when_notification_fails` proves rollback. Three real PostgreSQL lock races cover a new revision versus a stale decision, a decision before revision, and repeated current decision. |
| §8.3 source-backed money | A14 covers S1/D1/S2/D2 and spent released funds. Reduced assessments refund original collected allocations. A separate record holds the amount beyond the unit's remaining deposit; no other unit, booking or new top-up funds it. The headroom test preserves later settlement refunds at the bigint limit. |
| §8.4 saved versions | Previous revisions, line facts, calendar version, evidence and original disputes remain readable. A new revision receives a complete local three-workday window; explicit ancestor resolutions are required. |
| §8.5 privacy | Owner, finance, operations and revoked-grant tests cover current/history reads, operation recovery and private evidence downloads. Foreign inspections and all-clear damage claims are refused. |
| §8.6 server authority | Hour/24-hour boundaries and closure union are computed from saved rental facts. The current revision and deadline are reread under the booking lock. The scanner flags human review without deciding or debiting. |
| §8.7 durable outcomes | Publication commits details, evidence references, inbox notification and delivery intent together. Operation keys recover committed publication, dispute and decision results without repeating financial movements. |
| §8.8 isolation | Both implementer and independent reviewer exercised the 20-request Postman flow and real worker in disposable PostgreSQL/Redis/Nginx environments: 65 functional checks each. The local guide confines deadline staging to disposable fixture databases. |

See the [slice 08 report](reports/slice-08.md) for current gate/review/publication status. Slice 09 owns external refund, reconciliation and closure; approved closure/retention and refund-destination policies are required before their dependent work.


## Third periodic system review after slice 09

Read again on 2026-11-13: the complete `01-idea/`, all 26 architecture/ADR files,
Backend prompt and `CODE-STYLE.md`. Compared both architecture traceability
matrices with current source, routes, migrations, tests and the remaining plan.
The independent reviewer examines the complete implemented system, including
prior account/file/catalog/capacity/booking/operation/settlement foundations.
Its actual result and commands are linked from the slice 09 report.

| Product trace from the idea/matrix | Current Backend state; remaining owner |
|---|---|
| Multi-sector store, model/specification/price history, packages, direct search and comparison | Implemented 02–03. Public guidance/policy/privacy/FAQ completion remains 13; frontend pages/RTL are stage 06. |
| Account, activation, contact, optional organization/avatar, preferences and staff grants | Implemented 01 and starter adaptation. Isolated protected closure/minimization added 09; avatar fallback/display and browser cache lifecycle remain stage 06. |
| Guest/account cart, conflict-aware merge, dates/calendar, customer/phone quote and explicit agreement | Implemented 03/05. Drafts do not reserve money/capacity; closure removes unused contact/draft choices. Production HQ values remain O-01. |
| Source ledger, manual topup, correction, deposit, source returns and external refund | Implemented 04–09 with synthetic USD only. Refund source eligibility, unavailable destinations, fresh consent, held funds, sent/unknown matching and financial export are implemented. Live channel/retention remain owning launch decisions. |
| Atomic confirmation, immutable price segments, reviewed changes, cancellation, no-show, company inability and choice copy | Implemented 05–06; extension after handover implemented 07. Fees use the owner's saved first cancelled day; early return does not imply automatic rent refund. |
| Unit capacity/preparation, pickup code, handover, partial return, inspection, maintenance/risk and activity | Implemented 03/05/07. Customer-visible facts remain separate from team notes. Physical readiness remains independent of financial dispute state. |
| Late/damage/missing settlement, revision history, disputes, human decision and independent remainder | Implemented 08. Uncovered money is followed independently; no hidden recapture or negative wallet. 09 extends evidence holds through related open cases/latest review. No collection workflow is claimed for an independent debt. |
| Customer/staff portal data, calendars and financial reports | Partial: owner bookings/wallet/inbox, operations day/calendar and financial refund report exist. Remaining dashboard/report/content/language reads and exports belong to 13. |
| Support, contextual attachments, assignment, polling, internal notes and displayed-message receipts | Not started; 10. Isolated S10-D1–D4 were subsequently approved on 2026-11-13; the local handoff is ready, implementation awaits a new-session start instruction. |
| Durable outcome notices, channel preferences, reminders, dispatch and recovery | Partial: Event/Notification/Delivery intents commit with domain outcomes since 04. Full delivery attempts/scanner, reminders, channel matching, support notifications and preference audit remain 10–11. |
| Assistant, compatibility guidance, measured suggestions, quotas/cost and fallback | Not started; 12. Ordinary catalog/cart/booking works independently. No AI provider or financial AI tool is enabled. |
| Arabic/English and PWA/cache contract | Partial: account preferences and base translated mail/private no-store exist. Whole API/template language audit and frontend contract remain 13; actual Service Worker/offline/logout/RTL behavior belongs to stage 06. |
| Isolation, commercial opening, readiness, restore and complete journey | Disposable database/files/Redis/worker/proxy exercised through 09; all isolated feature flags default off. Full integrated journey and final contract remain 14. A17 deployment/restore rehearsal remains launch stage 07. No production restore or backup execution is claimed here. |

| Governing rule | Representative current proof and remaining boundary |
|---|---|
| §8.1 capacity | `test_last_unit_is_committed_once`, `test_a2_preparation_preserves_the_other_booking`, allocation exclusion and swap/extension races; settlements/refunds do not allocate units. |
| §8.2 atomicity/concurrency | Booking/change rollback tests, settlement publication rollback and revision/decision races, `test_two_previews_cannot_hold_the_same_last_money`, refund start/match races, closure-versus-owner/staff obligation tests. |
| §8.3 original-source money | A5 duplicate-transfer test, original-allocation cancellation/release/correction, A14 S1/S2/D1/D2, `test_a6_two_sources_one_complete_other_unknown_never_resends`, same-key matching and source reconciliation. |
| §8.4 immutable agreements/history | Reviewed quote/contact/policy and saved price segment tests; versioned inspection/settlement/dispute records; frozen refund destination and closed account protected history tests. |
| §8.5 access/privacy | Two-owner, unauthorized/revoked finance, private evidence and export grant tests across delivered apps; `test_stale_identity_and_google_cannot_reopen_closed_account`, closure minimization/revocation and reviewer placeholder collision tests. Support boundaries remain 10. |
| §8.6 server authority | Saved price/deadline/fee checks, unchanged/expired refund preview refusal, same original-payee verification and unavailable-destination refusal, preview JSON/OpenAPI contract tests, and current-password closure recheck. AI output authority remains 12. |
| §8.7 durable result/recovery | Atomic event/inbox/delivery intent; repeated operation lookup and worker no-show/inspection/settlement scans. Real refund worker flags an abandoned attempt unknown once without moving money. Full channel delivery/reconciliation remains 11; A16 is not closed wholesale. |
| §8.8 isolated operation | Public reads while closed, A15 topup/confirmation refusal and refund on existing money while closed; disposable PostgreSQL/Redis/Nginx/Gunicorn/Celery verifier. Full A13 journey remains 14; A17 remains stage 07. |

**Remaining order:** 10 support/receipts under approved isolated S10-D1–D4; 11 channel/reminder/recovery;
12 assistant/search evaluation; 13 portal/content/language/cache contract; 14 whole journey
and final Backend handoff. Then stage 06 frontend and stage 07 launch by separate authorization.

**Deviations and corrections:** the independent review found closure placeholder collisions,
missing original-proof preservation for open financial cases, a reconciliation N+1,
and missing required fields in the refund-preview OpenAPI contract.
They were corrected with reproducing tests; the proof-cleanup/revision lock race is also
covered. Source eligibility and closed identity rules follow the approved D1/D2/D3.
The earlier approved 04 event foundation remains the sole scheduling advancement.
No new dependency, unapproved product/architecture deviation or production policy is adopted.
Seven-day isolated backup retention and replaying later closure records before restored
access are documented; no backup was created by this slice. Full operational restore proof
remains required before launch, and this record does not mark it passed.

## Full-system review after slice 10

The additional group-6 review passed, separately from the accepted post-09 review.
Independent reviewer `/root/slice10_review` read the complete idea/decisions,
architecture/ADRs, Backend prompt and code style. After the session limit,
`/root/slice10_review_resumed` reread the full reference and continued review on
2026-11-14. Its own gate passed all ten commands and both 460-test modes against
the unchanged 33-file source manifest (baseline 421). The latest runtime passed
93 checks and ten performance targets; the saved ten helper-final journeys total
693 checks. Evidence ownership is distinguished in the two final review reports.

| Feature/trace group | Current implemented scope and remaining work |
|---|---|
| Private account, grants, invitations and optional avatar | Implemented 01; isolated closure/minimization 09, support responsibilities/history 10. Frontend avatar/fallback remains 06. |
| Public sectors/categories/brands/models/specifications/packages/direct search | Implemented 02. Measured multilingual/error-search/assistant evaluation remains 12; portal/content reads 13. |
| Guest/account cart, explicit merge, dates, availability and quote snapshot | Implemented 03. Quotes remain nonbinding; original-source/immutable-agreement checks remain in the regression suite. |
| Source ledger, manual funding, matching and correction | Implemented 04. Real transfer channel and production evidence policy remain unconfigured. |
| Atomic cart/phone quote confirmation | Implemented 05. Owner confirmation remains the sole commercial commitment path. |
| Change/cancel/no-show | Implemented 06; source-backed refund and unchanged original on failure are preserved. |
| Preparation, pickup, physical returns/inspection and extensions | Implemented 07. Customer-visible facts and team notes remain separate; physical readiness does not follow financial timers. |
| Versioned settlement, disputes and independent remainder | Implemented 08; unknown refunds/source holds 09. Human decisions remain explicit; no negative wallet/hidden collection. |
| External refund/reconciliation/account closure | Implemented 09 under isolated policies. Closure preserves necessary source/case history and rejects unresolved obligations. |
| Assigned support, contextual images, internal notes, polling and actual-display receipts | Implemented and independently reviewed 10 under S10-D1–D4. A12 covers list/background unread, explicit display and idempotent reply. |
| Event/inbox/delivery intent, preferences and support hours | Atomic intent through 10. Full channel attempts/scanner/reconciliation, reminders, Push and provider integration remain 11. A11/A16 are partial. |
| Assistant, compatibility and quality/budget evaluation | 12, not started. Ordinary search/cart/booking remains independent. |
| Portal/report/content/language/frontend cache contract | Existing domain reads are partial. Complete 13; actual frontend/PWA/RTL and browser cache behavior remains 06. |
| Full journey and release operation | A13/Backend handoff 14; A17 deployment/restore drills 07. No deployment/commercial activation is claimed. |

| Governing rule | Existing evidence and added 10 coverage |
|---|---|
| §8.1 capacity/no overlapping allocation | `rentals/test_capacity.py`, booking/change/operations concurrency suites; prior 01–09 runtime journeys rerun independently. |
| §8.2 one transaction | Booking/change/top-up/refund suites; `support/tests.py::test_attachment_atomicity_and_three_limit` and rollback test; `support/test_concurrency.py` replay. |
| §8.3 documented money | Wallet ledger/top-up/settlement/refund and review suites remain; support context exposes state only and creates no financial action. |
| §8.4 immutable agreement | Booking/change/operations/settlement snapshot and revision tests remain; support context cannot rewrite the agreement. |
| §8.5 private customer data | Accounts/files/catalog/rentals/wallet isolation suites plus support route/attachment/cursor/receipt and reassignment/revocation tests. |
| §8.6 server authority/customer confirmation | Booking quote/account/permission checks, A15 gate and phone confirmation tests remain; support actions cannot confirm bookings or move money. AI read-only tools remain12. |
| §8.7 notice after commit/true display | Atomic support reply/notice/intent and rollback/replay tests; notification reads stay separate, first receipt survives two windows. Full external dispatch 11. |
| §8.8 isolated operation | Closed-commercial-gate A15 and all disposable runtime journeys remain; no real money/provider/deployment. A16 channel recovery 11, whole journey 14, A17 stage 07. |

No new product/architecture decision was needed for 10. All twelve review findings
are closed, including protected correction evidence, closed-account privacy and
current authorization for linked-file metadata. No unapproved deviation remains.
Remaining order: 11 delivery/reminder/recovery, 12 assistant,
13 portal/language/cache contract, 14 full journey/handoff, then separately authorized
frontend 06 and launch 07. Production evidence/support schedules, remaining reminder
values and providers retain their owning decisions.

## Slice 11 verification

- A11: durable result/intent, lost post-commit signal and queued task, duplicate
  worker/scanner, six bounded attempts for proven rejection, unknown/matching and
  worker exit before/after independent acceptance. PostgreSQL fencing and current
  authority/privacy have real lock races and unchanged source evidence.
- A16: real isolated Redis outage with Nginx, ready200/health503, committed booking
  and top-up credit, then notification recovery without repeated financial effect.
- Account/security and support: atomic mutation/intent, revalidated proofs, closure
  snapshot minimization, current optional preference/display, grouped mail and
  private links. Both gates retain all prior financial/capacity/access regressions.
- Reminders: saved revision/future instants, partial return, extension, S1→S2 and
  objection invalidation, useful outage catch-up and one late-issue notice. No
  notification scanner changes domain deadlines or performs financial actions.

Remaining order is 12 assistant,13 portal/language/cache contract,14 complete
journey and Backend handoff; full system reviews after 12 and after 13 before 14.
Frontend 06 and launch 07 remain separately authorized stages; A17 belongs to07.
The owner-approved real-assistant checkpoint is after06 completion and before07
final documentation/readiness approval: provider/model/cost approval, actual
integration/evaluation and the owner's website review remain required then.
Slice12 prepares its adapter/activation documentation locally and leaves these
external gates explicitly unexecuted for the06/07 handoff.
