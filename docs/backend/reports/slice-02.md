# Slice 02 — Published catalog, inventory and direct search

Implemented on 2026-11-09. Starting ref and live remote match are in [slice-02-start.json](../slice-02-start.json).

## What was built

- A bilingual catalog with sector/category trees, brands, tags, typed specifications, aliases, related accessories, guides and worker-normalized images. Search and comparison only read published models in visible categories/sectors. Public package reads hide a package if any component becomes private.
- Catalog writes use `catalog.manage`, operations writes use `operations`, and pickup and terms use `settings.manage`. Changing prices, packages or public terms retains old versions. Unit maintenance blocks use UTC timestamp ranges and preserve cancellation history.
- The public image route verifies the normalized derivative and current link and publication before serving it. Its ETag requires revalidation. Avatar downloads keep their existing authorization and private cache policy.

## Decisions and values

A sector row serializes category tree edits. Catalog writers that touch multiple models take them in ascending ID order. Unit and maintenance writes take the model lock before the unit. Price versions use minor units and the catalog leaves currency null until O-01. Dated availability remains `not_checked` until slice 03. Staff and public pages use the inherited size of ten. Comparison accepts two to ten distinct models. Search and comparison reuse the existing 20/min scope. Catalog image decoding reuses the approved image limits, and the private preview uses the existing five-minute signed-reference lifetime.

Public model details, comparison and packages each read publication and related content in one SQL statement. No database extension is needed for the slice. Direct search uses normalized keys and explicit aliases. `pg_trgm` remains subject to measured need and approval.

## Start code review

Read `apps/catalog/queries.py` for public visibility and search, `apps/catalog/services.py` for catalog writes, `apps/rentals/services.py` for unit locking and `apps/catalog/images.py` for the image boundary. The versioning implementation is in `apps/accounts/operating.py`. [OpenAPI](../openapi.yaml) describes the API.

## Try Postman

Follow the [local guide](../SLICE-02-LOCAL.md) for the isolated environment and the 34 ordered requests. The guide includes success, repeated operations, refused access, invalid images and archive behavior.

## Verification

The [final local gate](slice-02-evidence/gate-accepted/results.json) passed all ten steps on Python 3.14.4 and PostgreSQL 18.6 using a non-superuser database owner. Test discovery increased from 219 to 241. The default run had the two inherited Axes skips, and the Axes-enabled run passed all 241. Ruff, message compilation, migration drift, both deploy checks, strict OpenAPI, dependency consistency and the strict audit passed. The [development migration](slice-02-evidence/development-migrate.txt) ran on the isolated database.

The [final runtime evidence](slice-02-evidence/runtime.json) records 68 assertions across 34 curl requests using PostgreSQL, Gunicorn, Nginx, Redis and a real Celery worker. The disposable database was removed. The benchmark adds 3 sectors, 30 categories, 300 models, 1,500 units and 30 packages. Each route used 20 warmups and 100 measured requests. Test accounts rotated within the existing 20/min search scope. Search used two DB queries, including pagination count. Comparison used one statement.

| Route | Concurrent requests | p50 ms | p95 ms |
|---|---:|---:|---:|
| catalog-search | 1 | 28.06 | 35.16 |
| catalog-search | 5 | 63.47 | 83.67 |
| catalog-compare | 1 | 34.71 | 41.12 |
| catalog-compare | 5 | 91.90 | 184.42 |

The local p95 target is 400 ms. The evidence includes the PostgreSQL query plan for the search fixture.

The backend CI job now uses Ubuntu 24.04, `actions/checkout@v7.0.1` and `actions/setup-python@v6`. The workflow retains the prior functional exercise, adds the slice 02 curl/worker exercise and runs the audit with `--strict`. [Runner image transition](https://github.com/actions/runner-images/issues/14748) · [Checkout releases](https://github.com/actions/checkout/releases) · [Setup Python releases](https://github.com/actions/setup-python/releases)

The code checkpoint `c346761` passed all GitHub checks, including the two 241-test modes and both real-runtime exercises. [GitHub Actions](https://github.com/MohammedAMohsen/Rentiva/actions/runs/42582633617) · [Publication evidence](../PUBLICATION.md)

## Interview questions

- **How can two valid-looking parent edits create a cycle?** Each editor can see the old tree unless the writes serialize. The second edit takes the sector lock and checks the committed ancestry before changing the parent.
- **How does an older quote eventually keep its price?** A new price creates a separate version under the model lock. A future quote can reference that version and copy the amounts it shows.
- **Why does archiving a model affect a package?** Its current version can refer to that model. A public package is only meaningful when every component is published, while the staff record and prior revisions stay available.

## Reviewer and next slice

Reviewer `/root/slice02_reviewer` ran the complete Backend §6.4 protocol. [Round 1](../reviews/slice-02-review-1.md) and [round 2](../reviews/slice-02-review-2.md) recorded seven findings. [Round 3 passed](../reviews/slice-02-review-3.md) with all findings closed. The reviewer independently ran both 241-test modes, the ten-check gate, all 34 curl requests and the inherited slice 01 real runtime. The [source manifest](slice-02-evidence/review-3-source-sha256.txt) verifies the reviewed source, workflow and contracts.

Slice 03 owns cart merge, quotes and dated capacity. Review O-01 before building its dependent policy. The next slice starts only after the owner requests it.

## Proposed tool for slice 03

### PostgreSQL `btree_gist` and exclusion constraints

- **Version and license.** Candidate versions are `btree_gist` 1.8 with local PostgreSQL 18.6 and 1.7 with the PostgreSQL 16 CI line. It is distributed under the [PostgreSQL License](https://www.postgresql.org/about/licence/). Confirm the available version on each actual target before the slice 03 migration. [PostgreSQL 18 extension reference](https://www.postgresql.org/docs/18/btree-gist.html) · [PostgreSQL 16 extension control file](https://github.com/postgres/postgres/blob/REL_16_STABLE/contrib/btree_gist/btree_gist.control)
- **Purpose.** The approved ADR-001 requires PostgreSQL to refuse two overlapping active allocations of the same physical unit. A multicolumn GiST exclusion constraint combines equality for the unit's integer ID with overlap for the built-in `tstzrange`. The unit blocks added in 02 already use native range storage. They need no extension. [Range constraint reference](https://www.postgresql.org/docs/18/rangetypes.html#RANGETYPES-CONSTRAINT)
- **Why the database enforces it.** A plain uniqueness constraint catches repeated values, while a read-before-write overlap check can race. The model lock and feasibility check still protect decisions across several units and confirmed demands.
- **Review before use.** Inspect the proposed Django 6.0.8 `BtreeGistExtension` and `ExclusionConstraint` migrations in order. Confirm the extension's available version and the isolated migration role's database `CREATE` permission. Exercise concurrent overlap, adjacent periods, inactive history and dump/restore into a second disposable database. Check that migration rollback never removes an extension owned by another feature. [Django PostgreSQL migration operations](https://docs.djangoproject.com/en/6.0/ref/contrib/postgres/operations/)
- **Rentiva example.** Unit A can have `[09:00, 10:00)` followed by `[10:00, 11:00)`. A second active allocation of A beginning at 09:30 conflicts. To assess a longer proposed rental before assigning an asset, check the total demands first, then look for one compatible unit across the whole interval. Two units alternating maintenance can pass the quantity check while failing that assignment. The reviewed O-01 horizon and work budget bound the search.

Adoption belongs to slice 03 after owner approval. No extension was created for slice 02.
