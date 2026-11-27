# Backend verification

`backend/scripts/verify_backend.py` runs the existing project/CI checks and saves
actual outputs with source fingerprints. It identifies the actor as the
implementer. Its PASS is not an independent review, performance proof, deployment
approval or completed Backend handoff.

From the repository root, with the existing local environment:

```bash
backend/.venv/bin/python backend/scripts/verify_backend.py --phase all --output /tmp/rentiva-backend-verification
```

The output directory must not exist. Use a fresh path per attempt; preserve
failures separately. `--phase gate` runs the ten-command gate only;
`--phase journeys` runs functional01–14 plus the frozen local oracle/evaluation.
Default `all` runs them sequentially, stopping at the first failure.

The existing Python/PostgreSQL/Redis/Nginx/curl/gettext, Ruff and pip-audit setup
is required, with a local role allowed to create disposable databases. Only the
`rentiva_db` connection (or `ci` within GitHub Actions) and a local host/socket
are accepted. Strict pip-audit requires public PyPI/network access; it has no
vulnerability exclusions and does not update requirements.

## Evidence and isolation

- Root `results.json` is the canonical acceptance record: all requested commands
  must exit0 with identical source fingerprints before/after. The root record is
  written at completion. During execution, inspect `gate/results.json` or
  `journeys/results.json`; `running` identifies the active command. Phase copies
  show the same final result after completion;
  an interrupted or incomplete run is not acceptance.
- `gate/` holds the ten actual outputs and strict generated `openapi.yml`.
  Tests use a unique `test_rentiva_s14_gate_*` database, explicit AxesFalse/True
  subprocesses and unchanged test behavior. The wrapper checks the unique name
  was absent, then verifies removal and cleans only that name if tests left it.
  No ordinary database is seeded or migrated; migration drift/history checks
  read existing local metadata.
- `journeys/` contains each command output and `sliceXX/runtime.json` with its
  service logs. Each verifier owns its disposable database/services; its passed
  status and database-removal flag are required.14 uses `--through lifecycle`,
  including actual same-booking Redis outage/recovery. This functional phase
  does not assert measured p95 targets.
- `journeys/oracle.txt` and `journeys/evaluation/` record local oracle tests and
  frozen simulator outcomes. They do not establish real-provider quality,
  latency, retention or billing.
- Known secret environment values and JWT-shaped strings are redacted from
  wrapper outputs; the full environment is never saved. Existing journey scripts
  retain their own log-privacy handling.

Gate commands match README/CI: compilemessages, Ruff, migration drift, both full
modes, both production-settings checks, pip check, strict OpenAPI and strict
audit. Only the disposable test name/private path and existing mode/host flags
are overridden. No skip, security suppression or audit exclusion is added.

Counts in the command table are observed results. Runtime assertions are not
Django test counts, and neither quantity is a coverage percentage. Describe
inherited skips and failure-injection logs separately. Current status and
remaining audit/performance/independent-review duties are in
[PROGRESS](PROGRESS.md), [slice14](reports/slice-14.md) and the
[connected journey guide](SLICE-14-LOCAL.md).

14-C2 adds an interactive disposable Postman fixture in
`backend/scripts/manual_slice14.py`. Its [exact setup and controls](SLICE-14-LOCAL.md#manual-postman-setup)
keep services alive for manual requests and remove their owned database/files on
normal exit. A completed manual session is not an automated acceptance result.
The [handoff draft](HANDOFF.md) and [traceability index](TRACEABILITY.md) identify
the remaining C3 performance, C4 independent review and D publication gates.


## Historical partial performance checkpoint14-C3a

`backend/scripts/benchmark_backend.py` runs the existing measured01–13 journeys
sequentially, after14 focused query-growth/read tests in each Axes mode. This is
separate from the functional-only `verify_backend.py` gate. From the repository
root, with a fresh output directory:

```bash
backend/.venv/bin/python backend/scripts/benchmark_backend.py --output /tmp/rentiva-backend-benchmarks
```

The local connection/output guards, secret redaction and source manifests reuse
the verification runner. Tests have a unique disposable `test_rentiva_s14_queries_*`
DB. Each runtime has its own DB/services and must report PASS/database removed;
the wrapper fails at the first nonzero command, absent measurement or missed
approved p95. `--slices 7 8 9 10 11 12 13` deliberately selects a continuation or
scoped diagnosis; requested slice numbers are saved. A partial selection is not
full01–13 acceptance, and earlier failures must not be overwritten or hidden.

Each existing route uses20 warmups/100 samples at C1/C5;12's explicit slow-fake
stress has C1 ordinary bookings while two fake calls occupy other workers.
Actual per-run fixtures, hardware/load, Python/PostgreSQL versions and raw p50/
p95 targets remain in runtime.json. Earlier fixtures are domain-specific; do not
claim every route used the complete later fixture. Functional requests use Nginx;
timed benchmark routes use local Gunicorn directly. No throttle/security target
is weakened. All timings include lock waits; no wait time is subtracted. The
optional evidence sampler `reports/slice-14-evidence/part-c3/observe_locks.py`
reads pg_stat_activity at0.1s without saving SQL/users/credentials. It can miss
short waits, includes functional/setup phases, and is not per-request attribution.
Unit query-count scopes can use forced authentication/domain helpers; compare
like scopes rather than equating them to total authenticated HTTP SQL counts.

**The historical C3a result was NOT PASS.** [Attempt01](reports/slice-14-evidence/part-c3/attempt-01/results.json)
passed14 query tests/mode and36 measured targets01–06, then07 staff-today C5 missed
400ms at468.5ms. A diagnostic found four fixed request queries with lower count/
page SQL after ANALYZE of fresh bulk fixture inserts, without JIT. Only07's
benchmark now ANALYZEs that fixture, consistent with08. No app query/index/cache/
JIT/target change. [Attempt02](reports/slice-14-evidence/part-c3/attempt-02/results.json)
again passed14 tests/mode but07 still missed at447.73ms; C1 passed at174.0ms.
Both attempts have stable source hashes within their own run; their source
versions differ only by the documented fixture-statistics repair and the added
supplemental runner. Do not present attempt01 or their combination as full C3 PASS.

[Diagnosis](reports/slice-14-evidence/part-c3/operations-diagnosis.json) includes
raw EXPLAIN ANALYZE/BUFFERS in synthetic data. Its first standalone probe omitted
07's existing isolated-inspection flag and failed before profiling; the corrected
probe ran64 functional checks. A single diagnostic request is not a benchmark.
The owner requested bounded sessions; Backend §8.1 also requires stopping after
two serious attempts while the full cause remains unexplained. No third blind
repeat: first profile actual authenticated Gunicorn query/serialization/worker
queue cost and repair the cause, then remeasure07 at400ms and continue08–13.
Reuse01–06 evidence only where source changes justify it; do not silently select
a successful repeat from an unexplained distribution.

`backend/scripts/benchmark_slice14.py` is a prepared supplemental runner for
avatar link/clear and settlement publication at C1/C5 on the final full synthetic
fixture. It also records one real upload/worker-ready/private-download/client
image-decode pipeline with explicit polling/single-observation limits. It uses
40 avatar owners and24 synthetic finance accounts/240 distinct inspected bookings
within normal throttles. Only Ruff and two CLI refusal guards have run: **no
supplemental runtime/latency/pipeline acceptance exists yet**. After resolving07,
run it separately with a fresh output file:

```bash
backend/.venv/bin/python backend/scripts/benchmark_slice14.py --output /tmp/rentiva-backend-supplement/runtime.json
```

Preserve raw failures and inspect outputs/logs/cleanup before sealing C3. The
[checkpoint](reports/slice-14-evidence/part-c3/checkpoint.json) records342 source
hashes, five refusal guards, partial evidence and cleanup. No full C1 gate was
repeated for these tooling-only changes; its633/mode/1436 journeys remain prior
actual evidence. C4 independent whole-system acceptance, D publication and the
mandatory stop before06 remain in force.


## Current continuation through C4 —2026-11-26

At this historical checkpoint the owner authorized C3/C4 and a stop before D;
the later explicit D instruction superseded that stop for publication. The
[measurement summary](reports/slice-14-evidence/part-c3/measurement-summary-current.json)
records99 passed targets:26 unaffected01/04/05/06 from attempt01,67 updated02/03/
07–13 from stable-source attempt04, and6 from supplement01 on the complete later
fixture. Earlier failed07 attempts and cancelled03 remain preserved; none is a
PASS. The actual total includes93 main measurements, not99 distinct routes.

Authenticated HTTP profiling in `part-c3/http-profile-01` identified SQL/count/
page work and the prior EXPLAIN showed5000 repeated closure subplan checks. A
same-statement Exists guard skips empty-table closure checks; a new regression
proves pickup/return closures added after query construction are visible with one
query and disappear after removal. No cached empty read, permission/throttle/
target change.07 day C5 p95=349.68ms and calendar263.19ms against400ms. These are
local fixed-fixture results, not a production SLA or every populated-closure-history
latency claim; populated closure semantics are covered by tests.

IndependentR14-01 corrected catalog public/staff money output to strings using
the existing MinorUnitsField; legacy numeric staff input and0..2147483647 bounds
remain. OpenAPI/Postman and a string/bounds regression follow. Affected modules
passed39 tests per Axes mode without skips. Catalogue02/03 benchmarks were rerun
because this correction changes their output; other unchanged measurement scopes
remain their recorded prior results. R14-02 adds05-ux-ui/approved-release gates to
the handoff from the current reference; no design or06 implementation occurred.

Supplement01's full fixture includes the5000-history/20000-ledger/100-conversation/
10000-message baseline plus240 distinct inspected bookings/publications and40
avatar benchmark accounts/24 finance accounts within normal throttles. All six
C1/C5 targets pass. Its actual single upload/normalization/private download/client
decode measurements have polling/single-observation limits; no browser decode or
provider/production claim. No need to repeat a benchmark without a source change,
failed check or unresolved concern; preserve source/fixture continuity explicitly.

The refreshed implementer gate under `part-c3/gate-after-fixes` passed nine
checks including635 tests per Axes mode; strict audit failed resolver transport.
A separate official-index/no-pip-cache retry also failed temporary DNS resolution.
Both failures remain failures, not a completed implementer gate. The fresh
independent reviewer executed the full ten-command gate successfully under
[gate-01](reviews/slice-14-review-1-evidence/gate-01/results.json), with635 tests per
mode and strict audit exit0, plus1436 journey assertions/99 measured targets/
manual112/374/runserver112/433. All source fingerprints match342 current files.

The independently reviewed DNS wrapper caches only fresh OS-resolved public PyPI
addresses for900s per process inside a private temporary directory. Original
HTTPS URLs/SNI/CA verification, requirement pins, dependency resolution and strict
advisory scope remain unchanged; no system/account configuration is written.
[Transport](reviews/slice-14-review-1-evidence/gate-01/transport.json) records its
scope/hashes/addresses. It proves the actual strict audit, not stable system DNS.
The reviewer harness records its real actor; the generic implementer tool's fixed
actor text is not substituted for independent judgment. No tests/benchmarks were
repeated solely because of the pause. C4 final document audit/verdict is PASS in the independent report.
Current definitive state is [PROGRESS](PROGRESS.md). The following D closure
records the later owner-authorized publication; earlier failures remain failed.


The owner-resumed final document audit is complete: C4/Backend01–14 **PASS**, with
R14-01/R14-02 closed and no open critical/error/quality findings. See the actual
[independent report](reviews/slice-14-review-1.md) and
[verdict](reviews/slice-14-review-1-evidence/verdict.json). The pause/source and
current-document checks were read-only; no accepted heavy tests were replayed.
At the C4 checkpoint D was explicitly unstarted until owner continuation. The closure
[checkpoint](reports/slice-14-evidence/part-c4/checkpoint.json) records the unchanged
342 sources and distinguishes the documents read before judgment from factual
status updates after it. No production/provider/browser/launch result is inferred.


## D publication verified —2026-11-26

Owner authorized D after the above PASS. Code0373c17 preserved all342 reviewed
source hashes and passed [CI45878651697](https://github.com/MohammedAMohsen/Rentiva/actions/runs/45878651697)
without the local DNS wrapper:635 tests per Axes mode,1436 journey assertions,
oracle10, frozen local evaluation, strict audit and schema. See actual
[summary](reports/slice-14-evidence/part-d/github-code-ci-summary.json) and
[full log](reports/slice-14-evidence/part-d/github-code-ci-log.txt).
Independent performance remains the99 local targets above, not a shared-runner
latency claim. [FINAL](reports/FINAL.md) closes Backend within the approved scope.
The documentation-only closing commit's own CI/live ref/clean status is checked
at delivery. Stop before05-ux-ui/06; no production/provider activation.


## NEED-001 post-delivery verification —2026-11-27

The approved catalog-card projection has its own [report](reports/need-001.md),
[source/schema proof](reports/need-001-evidence/source-and-schema-check.json)
and fresh [independent review](reviews/need-001-review-1.md). Implementer final
gate-02 passed10/10,639 tests per Axes mode and strict audit/schema; runtime-03
passed76 checks and4 existing400ms targets on900 normalized linked images.
Initial sandbox connection denial and actual-URL failures remain separate failed
attempts. The only proxy change preserves Host/port in the disposable verifier,
not production. Current review/publication status belongs to PROGRESS/report;
the frozen slice14 checks above remain historical, not a rerun on this new source.


NEED-001 final acceptance: independent review PASS with own639-test/mode
gate and strict audit/schema, Gunicorn80 checks/4 targets and runserver80.
Code0930b0a passed [CI46049275855](https://github.com/MohammedAMohsen/Rentiva/actions/runs/46049275855) with639 tests/mode,
1444 assertions across01–14, oracle10/local evaluation/strict audit/schema.
The following metadata-only closing commit is checked against its own CI/live
main/clean worktree at delivery; no heavy local replay for documentation alone.
