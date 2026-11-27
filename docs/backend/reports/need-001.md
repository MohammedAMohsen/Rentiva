# NEED-001 — catalog card image

Updated2026-11-27. **Delivered: implementation, verification, independent review, code publication and CI PASS.**
Owner approval: current message authorizes the list card image, simplest existing
image behavior, absence/publication/permissions, contracts/examples/docs and
BACKEND-NEEDS.md result, independent review and ordinary commit/push/CI.
Baseline:8346dff568b5b12cd9c96a915bab118556c32f8c; clean worktree at entry.

## What changed and why

Home/search/category cards can read nullable read-only `card_image` directly from
`GET /api/v1/catalog/`; no independent detail request for each card. A non-null
value reuses `{position, labels, url}` from the detail gallery. Choose the first
linked READY catalog-purpose image by ascending position/link id; no image gives
null. Detail/comparison inherit the additive field and keep their existing gallery.
The same SQL snapshot supplies parent visibility and image metadata. Public image
URLs retain current publication/link/purpose/state and verified-byte checks;
no private file metadata, preview/token/storage key is added. JSON remains
no-store and successful image responses require revalidation. UX/UI plans bundled
fallbacks for null and load errors; storage loss retains the existing503 response.

No migration, dependency, variant, campaign, new image size or cover flag.
Existing editor image order controls the card. Snapshot/offline projection and
booking/price/availability authority remain unchanged. Approved scope/reading/
acceptance and agent roles: [BUILD-PLAN](../BUILD-PLAN.md#need-001--catalog-card-image-follow-up-2026-11-27).

## Verification actually run

- Focused catalog suite:27 tests passed in isolated PostgreSQL, including new
  nullable/ordering/visibility/query-count and list publication-race coverage.
  Initial sandbox Unix-socket denial is preserved separately; it was not a pass.
- Initial complete ten-command gate:PASS10/10,639 tests per Axes mode (default2 inherited skips/enabled0), direct strict audit/schema PASS. Final refreshed gate-02 also PASS10/10 with639 tests/mode and strict audit/schema;342 source fingerprints match before/after.
- Initial actual Postman attempt and diagnostic reproduction failed30a solely because the local Nginx fixture stripped the disposable port from Host. Stored actual/expected URLs prove it. Both owned runtimes/databases were cleaned. The fixture now preserves $http_host; a check downloads the returned card URL without weakening example comparison. Rechecked runtime-03 PASS:76 assertions, including downloading the returned URL as verified WebP; owned database removed.
- Measured02 search/comparison C1/C5:all four PASS. Search p95=45.29/110.41ms; comparison71.32/135.30ms against400ms,20 warmups/100 samples each. API response timings only, not browser/image-download latency.
  Benchmark opts into900 normalized READY linked images,300 models/1500 units,
  3 sectors/30 categories/30 packages.400ms p95 target remains unchanged.
- Independent fresh-context §6.4 execution:/root/need001_independent_review passed its own10/10 gate (639 tests/mode, strict audit/schema), Gunicorn/Nginx/worker runtime80 checks/4 targets and runserver/Nginx/worker80 checks, with342 unchanged source hashes and owned DB cleanup. It also decoded the returned image URL as WEBP512×256. Independent p95 search C1/C5=48.44/138.59ms; comparison69.51/169.89ms. RNEED-01 (missing interview notes) was fixed and independently confirmed closed. Final independent judgment is PASS; no critical/error/quality finding remains. The report and verdict below record the actual source and scope.
- Ordinary main push published [code0930b0a](https://github.com/MohammedAMohsen/Rentiva/commit/0930b0ae3953d686c7e211e86e4dd561d5db9029). Initial transient SSH DNS failure succeeded on ordinary retry, without identity/config changes. All342 committed sources match accepted gates/review. [Code CI46049275855](https://github.com/MohammedAMohsen/Rentiva/actions/runs/46049275855) passed every step:639 tests per Axes mode,1444 checks across all14 journeys, oracle10/local evaluation, strict audit/schema. [Actual summary](need-001-evidence/github-code-ci-summary.json) and logs preserve the result. The following documentation-only closing commit records it; its own CI, live main and clean worktree are checked at delivery. Use current Git/Actions for that closing SHA/result.

Evidence: [implementer](need-001-evidence/), independent
[report](../reviews/need-001-review-1.md) and its evidence directory.
Historical full-system14 PASS/635 per mode/1436 assertions/99 targets describes
its frozen source; this follow-up records its own current source and results.

## UX/UI delivery contract

Use [FRONTEND-CONTRACT](../FRONTEND-CONTRACT.md#catalog-card-image--need-001),
[OpenAPI](../openapi.yaml), Postman requests30a/30b/33a and the
[manual flow](../SLICE-02-LOCAL.md#need-001-card-image-follow-up). Design fixtures
must represent a populated card, null, loading/image-load error, bilingual labels
and a model later hidden by publication. No per-card detail fetch or private
preview fallback. Existing frontend caching/image-revalidation rules apply.
No UX section becomes approved or started from this handoff alone.

The owner explicitly authorized updating only NEED-001 in
[/home/mohammed/MyFiles/Rentiva/05-ux-ui/BACKEND-NEEDS.md](/home/mohammed/MyFiles/Rentiva/05-ux-ui/BACKEND-NEEDS.md).
The reference lives outside this product repository; preserve NEED-002/003 and all
other reference files. Its initial note was unverified; current source confirms
that the list previously lacked images. Do not turn that historical note into a
claim that backend was previously defective or that campaigns/variants are approved.

## Review starting points and boundaries

`backend/apps/catalog/queries.py::model_image_data/model_cards/model_details`,
`serializers.py::PublicImageSerializer/CatalogModelSerializer`, catalog tests and
publication race, `backend/scripts/verify_slice02.py`, Postman and OpenAPI.
Tradeoff: the existing512px WebP derivative is reused; no new thumbnail asset is
created. Browser rendering/bandwidth is later06 work, not measured API latency.
Stop before design/Frontend; real provider and launch remain separately gated.


## Interview notes

1. How is the card image selected without exposing unpublished image metadata?
   `model_image_data()` filters linked READY catalog-purpose files, ordered by
   position/link id; `model_cards()` selects one JSON object in a correlated
   subquery within the same SQL statement as published parent visibility. An
   empty selection becomes null. Image download independently rechecks current
   publication/link/state and verified bytes, so an old URL grants no lasting access.
2. Why does the list stay at two SQL queries, and why reuse the existing image?
   Pagination uses count plus one page SELECT containing the image subquery;
   serialization builds the URL without fetching a relation per row. Tests cover
   one and ten populated cards. The existing512px normalized WebP already fits
   the approved image pipeline; this scope needs no extra derivative, upload
   purpose, cover flag, migration or dependency. Browser/image bandwidth remains
   later frontend verification, separate from the measured API response latency.
