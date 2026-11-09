# Slice 02 independent review, round 1

**Result — غير ناجح.** Reviewer `/root/slice02_reviewer` independently reviewed the scoped working tree against `593152f96546075f99cc549b04f7d8971e1abf6b`. This round precedes the preview, ranking, typed filter and package retry repairs.

## Findings

| ID | Severity | Location | Failure and repair |
|---|---|---|---|
| R02-01 | Error | `apps/files/views.py`, file detail and private download, and `apps/catalog/images.py`, public download | An editor can upload a draft image but cannot preview its normalized derivative before publishing. File detail only exposes metadata, private download is avatar-only and the public route correctly refuses unlinked or unpublished images. Add an owner-scoped ready preview that rechecks the catalog grant, uses an expiring reference and returns private/no-store. |
| R02-02 | Error | `apps/catalog/queries.py`, `search_models` | The relevance fallback gave category/brand, tag and specification matches the same rank. A tag-only result with slug `a-second` could precede a brand match with slug `z-first`, contrary to Architecture 12. Rank name/taxonomy matches ahead of tag/spec-only matches. |
| R02-03 | Error | `apps/catalog/services.py`, `save_package` | An identical retried package PUT inserted a new current version after a lost response. Reuse the current revision when translated content and the ordered component list match. |
| R02-04 | Error | `apps/catalog/validation.py` and `queries.py`, specification write and filter | A decimal entered as `2.50` stored the canonical `2.5` but the equivalent filter returned no rows. Canonicalize numeric filters by specification type and keep text/enum matching separate. |

## Checks

- Read Backend §6.4 verbatim, the idea and accepted decisions, the account review, code style, architecture changes, the slice scope and the approved access, models, files, rental, search, infrastructure, frontend and traceability documents and ADRs. Checked tracked and untracked implementation, the new migrations and the report and Postman draft.
- Inspected the anonymous, customer, staff and administrator permission boundaries, current-grant checks, model-first unit locks, sector tree lock, immutable versions, private upload lifecycle and history protection. Verified that booking, wallet, provider and assistant behavior are outside this slice.
- Ran [all ten inherited checks](../reports/slice-02-evidence/review-1-gate/results.json) using a separate PostgreSQL 18.6 database. Both Django modes found 235 tests. The default mode passed with the two inherited Axes skips and the enabled mode passed all tests. Both deploy checks, strict OpenAPI, dependency consistency and strict vulnerability audit passed.
- Independently ran [the runtime verifier](../reports/slice-02-evidence/review-1-runtime.json) with real local PostgreSQL, Redis, Celery, Nginx and three Gunicorn workers. It exercised 33 Postman requests through curl and passed 66 assertions. The lab database was removed. Search p95 was 28.65 ms at concurrency 1 and 66.66 ms at 5. Comparison p95 was 27.49 ms at 1 and 75.17 ms at 5. These passed measurements do not close the findings above.
