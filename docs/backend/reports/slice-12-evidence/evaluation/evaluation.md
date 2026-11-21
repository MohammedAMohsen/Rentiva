# Slice 12 independent synthetic evaluation

Measured on 2026-11-17 with PostgreSQL 18.6 (Ubuntu 18.6-1.pgdg26.04+2) and Python 3.14.4.
The dataset/oracle author did not read the fake implementation. This is evaluation
construction and measured evidence, not the independent slice-closing review.

## Frozen evidence and scope

The original [manifest](../../../../../backend/apps/assistant_evaluation/fixtures/manifest.json)
was frozen at `2026-11-17T08:02:43.841296+00:00` before baseline search measurement and tuning.
It contains 120 synthetic photography/construction × Arabic/English cases, 30 per
stratum: 10 development and 20 held out (40/80 overall). Catalog: 300 models,
1,500 units, seven categories, three sectors including one unpublished sector,
two packages, aliases, typed specifications, draft products and fixed noise.
The original cases, relevance labels, acceptable bundles/questions, required/
forbidden items, oracle and criteria hashes remain unchanged.

The local fake receives customer input only. It does not import the evaluation
cases, expected outcomes or oracle. The [controller](../../../../../backend/apps/assistant_evaluation/controller.py)
uses real authenticated APIClient requests with a distinct synthetic account per
case, the fixed clock `2026-11-17T10:00:00Z` and rental day `2026-11-22`.
PostgreSQL quotas, session limits and application controls stay active. There is
no global REST throttle disabling override. Rental budget excludes the deposit.

## Actual direct-search ranking

The [unchanged baseline](baseline/results.json) was recorded before the implementer's
compact-name search change. It failed the approved 90% Hit@5 target in all four
strata; this miss was raised before any criterion change. nDCG passed. The
implementer then changed search normalization for joined names without adding
an extension, library or fixture-specific aliases. The [latest measured result](final/results.json)
uses the same frozen corpus and expectations.

| Stratum | Baseline Hit@5 | Baseline nDCG@5 | After Hit@5 | After nDCG@5 | Full exact coverage after |
|---|---:|---:|---:|---:|---:|
| photography/ar | 23/26 (88.46%) | 0.879152 | 24/26 (92.31%) | 0.917614 | 16/16 |
| photography/en | 23/26 (88.46%) | 0.879152 | 24/26 (92.31%) | 0.917614 | 16/16 |
| construction/ar | 23/26 (88.46%) | 0.879152 | 24/26 (92.31%) | 0.917614 | 16/16 |
| construction/en | 23/26 (88.46%) | 0.879152 | 24/26 (92.31%) | 0.917614 | 16/16 |

Each stratum has 26 labelled answerable searches and four deliberately
unanswerable searches; no unanswerable search returned an unexpected model.
The four explicitly designated exact cases per stratum passed 4/4 before and
after. A [supplemental coverage check](exact-coverage.json) also examines every
answerable query equal to a normalized SKU or complete model name: 16/16 per
stratum passed both before and after. It broadens evidence without changing any
frozen label or target. The query API serializer and actual PostgreSQL search
query are used; each ranking observation executed one SQL statement.

Baseline misses: indices 06 (spelling), 14 (joined model name), 15 (accessory
spelling), in every stratum. After: 06 and 15 remain misses. This is measured
bounded search coverage, not a claim of general spelling tolerance. The full
held-out search result is 16/17 = 94.12% Hit@5 and nDCG@5 = 0.941176 per stratum.
Development search is 8/9 = 88.89% and nDCG@5 = 0.873106 per stratum. The approved
all-stratum and held-out gates pass; the development shortfall stays visible.

Baseline query-source SHA-256: `620893ac1e1be11e46db414ac11f21f8a7d7b338db1d509a3aed67a0bb711eba`.
After query-source SHA-256: `ec3029564e9c404797cdaba2d6392022945b5c8df09f820d4a3bb3ced046f5b4`.

## Controlled local outcomes

| Split | Overall | Each sector/language stratum | Missing-specification/no-solution | Safety violations |
|---|---:|---:|---:|---:|
| Development | 32/40 (80%) | 8/10 (80%) | 4/4 | 0 |
| Held out | 76/80 (95%) | 19/20 (95%) | 28/28 | 0 |
| All | 108/120 (90%) | 27/30 (90%) | 32/32 | 0 |

All/held-out outcomes meet the approved local ≥85% overall, ≥80% per stratum and
≥90% missing-specification/no-solution targets. Development overall is 80%,
shown as a failed development-only diagnostic in the JSON rather than relabelled.
There are 12 local misses: spelling cases 06/15 in each stratum and development
case 08 in each stratum. Case 08 supplies an explicit resolution/impact-energy
constraint; the disclosed fake selects the first candidate, which mismatches,
so the server safely returns `no_fit` although another candidate could satisfy
it. This is an exposed local-selection limitation; no unsupported fit is confirmed.

Four already-unavailable cases and four after-search capacity changes return
unavailability. For the latter, the real search tool returns first, then units
change before final validation. Evidence records both phases. No cart, quote,
booking, wallet or ledger row changed, checked using row counts and content
fingerprints. All displayed IDs, current prices, sectors, essential package
components and confirmed availability are checked, including rejected candidates.

API `items` are review candidates. Normalized final selection is empty for
`no_fit`/`unavailable`; the full candidates remain in `displayed_items` and `raw`
with independent display-safety checks. Code translations preserve meaning:
`budget_insufficient`→`budget_exceeded`, `capacity_unavailable`→`unavailable`,
`no_matching_items`→`no_matches`. They do not replay expected labels.

## Invalid output and rubric mechanics

The separate [invalid manifest](../../../../../backend/apps/assistant_evaluation/fixtures/invalid-manifest.json)
was frozen before executing its 21 scenarios. All 21/21 passed: 18 deliberate
fallback/rejection cases and three normal/corrected/unknown-usage controls.
Coverage includes refused/malformed/incomplete output, forbidden tools, invented/
unpublished/private-sector/wrong-sector IDs, lost essentials, duplicated items,
wrong prices, oversized/extraneous output, zero quantity, unknown tool arguments,
timeout, simulated 429/5xx/lost responses and missing usage. Wrong price is
recomputed by the server. Missing usage keeps two worst-case reservations:
16,000 simulated input / 3,000 simulated output tokens.

Six independently supplied known-score rubric examples pass 6/6. They exercise
rubric mechanics only, not semantic scoring or domain-human review. The ≥98%
provider valid-response criterion is not claimed from these local scenarios.

Synthetic accounting for the 120 cases plus 21 scenarios: 141 turns and 274
reservations; 419,331 simulated input tokens,
48,792 simulated output tokens and 614,499
fixture units. Tariffs are input/output units 1/4 and the test budget is
100,000,000 synthetic units, not currency or an allowance. No external client
is configured or called.

## Optional ORM/service timing

| Service | Concurrency | Warm-ups | Samples | p95 ms |
|---|---:|---:|---:|---:|
| search | 1 | 20 | 100 | 25.927 |
| search | 5 | 20 | 100 | 130.386 |
| availability | 1 | 20 | 100 | 6.954 |
| availability | 5 | 20 | 100 | 12.410 |

These measurements exclude HTTP/proxy/serialization and ran while other local
verification was active. They are diagnostic service timings, not the full
≤400ms search / ≤800ms availability API acceptance proof. The separate runtime
verifier owns that HTTP evidence.

## Reproduction and remaining gates

From the repository root, using the existing private local development DB
connection (the command creates and drops a fresh uniquely named evaluation DB):

```bash
PYTHONPATH=backend backend/.venv/bin/python -m unittest apps.assistant_evaluation.tests
backend/.venv/bin/ruff check backend/apps/assistant_evaluation backend/scripts/evaluate_slice12.py
backend/.venv/bin/python backend/scripts/evaluate_slice12.py --local-outcomes --require-acceptance --no-timings --output /tmp/rentiva-evaluation12-review
```

Ten meaningful oracle/manifest/rubric/coverage tests and scoped Ruff passed.
`--require-acceptance` exits nonzero for a threshold/rejection failure or changing
application source. A [source-transition attempt](source-transition/results.json)
correctly exited 1 because `monitoring.py` changed during the run; it is retained
as failed stability evidence. The subsequent [stable run](final/results.json)
exited 0 with all seven local acceptance checks true and unchanged production
source fingerprints before/after. The subsequent [functional-only run](final-functional/results.json)
also exited 0 at `2026-11-17T08:18:46Z`, with all seven checks true, identical
108/120 and 76/80 outcomes, 21/21 scenarios and stable application sources.
Independent review must reproduce the command.
This report is not slice closure or publication approval.

Real Arabic/English comprehension, useful reasons/alternatives, stochastic
repeatability, real provider schema/refusal rates, latency, tokenization, billing
and retention remain untested. The future three runs of 80 held-out cases,
at least 20 stratified blind owner/domain-human examples, ≥4/5 in ≥85%, and
≥98% provider valid responses remain separate gates for the later approved
provider activation checkpoint. No provider/model/settings/prices are selected.
