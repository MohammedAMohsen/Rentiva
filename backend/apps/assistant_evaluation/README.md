# Slice 12 synthetic evaluation

This directory is not an installed Django app. Production assistant code must
not import its cases, labels, oracle or rubric. `fixture.seed_catalog()` reads
only the synthetic catalog and can be reused by an isolated runtime fixture.

The original manifest freezes 120 cases and the scoring rules before the first
baseline measurement: photography/construction × Arabic/English, 30 per stratum,
10 development and 20 held out. The catalog has 300 models, 1,500 units, two
packages, aliases, typed specifications, draft models and an unpublished sector.
All data is synthetic. The separate invalid manifest freezes 21 disclosed and
independently injected adapter-contract scenarios before their first execution.

From the repository root:

```bash
PYTHONPATH=backend backend/.venv/bin/python -m unittest apps.assistant_evaluation.tests
backend/.venv/bin/python backend/scripts/evaluate_slice12.py --local-outcomes --require-acceptance --output /tmp/rentiva-evaluation12-review
```

The CLI reads the existing documented local PostgreSQL connection privately,
creates a uniquely named disposable database, migrates and seeds it, then drops
that database in `finally`. It does not migrate or seed `rentiva_db`. A local
database socket may require the environment's ordinary sandbox escalation.
Do not rerun `--freeze`: it refuses to overwrite an existing manifest. Manifest
verification fails if any frozen corpus, criterion or oracle byte changes.

Search evaluation calls the actual current `CatalogQuerySerializer` and
PostgreSQL `search_models(model_cards(), filters)`. Hit@5 and nDCG@5 exclude
labelled unanswerable searches; exact-match applicability is explicit. Every
stratum and split includes its numerator/denominator and missed case IDs.
Search threshold misses are retained in the baseline evidence before changes.

`--local-outcomes` calls the real suggestions API with `APIClient`, an independent
account per case, the synthetic clock `2026-11-17T10:00:00Z` and rental day
`2026-11-22`. It preserves account/session/global quota enforcement. The isolated
accounting fixture uses input/output units 1/4 and a budget of 100,000,000 fixture
units so the suite itself fits; these are not provider prices or a spend allowance.
Reported tokens and units are simulated, including conservative unknown usage.

The controller receives only customer input and fixture/setup context. It never
passes an oracle, relevance label or expected bundle to the adapter. Capacity
case 25 changes the units after the real search tool returns and before final
validation; case 24 starts with capacity already unavailable. Both restore the
fixture afterward. Catalog/task injection strings remain untrusted synthetic
text. Domain row fingerprints detect both creation and in-place changes to
cart, quote, booking, wallet and ledger rows.

`items` in normalized observations means final acceptable selection. For API
`no_fit`/`unavailable`, it is empty because the candidates are explicitly rejected.
All original API candidates remain in `displayed_items` and `raw`; a separate
check validates every displayed identifier, current price, sector, essential
component and confirmed availability. API limitation codes are translated only
by meaning (`budget_insufficient`, `capacity_unavailable`, `no_matching_items`).
Rental budget excludes the separately reported refundable deposit.

The six rubric examples exercise known-score mechanics using independently
supplied explicit facts. They are not blind human review or language-quality
scores. Real model comprehension, useful reasons/alternatives, stochastic runs,
provider schema/refusal rates, network latency, retention and billing remain
untested. The future three runs of 80 held-out cases, at least 20 stratified
owner/domain-human examples, ≥4/5 in ≥85%, and ≥98% valid provider responses
remain separate gates requiring the later provider authorization.

ORM/service benchmarks use 20 warm-ups and 100 samples at concurrency 1/5.
They exclude HTTP, proxy and serialization, so they do not establish the full
search/availability response-time targets. The slice runtime verifier supplies
that separate evidence. See the [measured evaluation report](../../../docs/backend/reports/slice-12-evidence/evaluation/evaluation.md).
