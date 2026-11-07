# Stage 04 status

Updated on 2026-11-07.

## Current checkpoint

The original stage 04 implementation and audit are complete. **The owner approved ACCOUNT-REVIEW.md and all its recommendations**, explicitly including A-01R: optional customer avatar/fallback through the unified file system in 05 slice 1, with display in 06. The avatar and other future agreement changes are documented, not implemented. **The owner instructed stopping after this handoff update and will start 05 in a new session.** No domain application, stage 05 build plan or deployment has started. The owner subsequently authorized local Git initialization, a private GitHub repository and stage 04 commits/push; the initial snapshot is committed and pushed on main. See [REPOSITORY.md](REPOSITORY.md).

## Completed

- Architecture final approval, clean copy, fresh environment/secret and isolated local rentiva_db setup were recorded. Original failed baseline and its 71-file inventory remain intact.
- Authorized dependency repair passed strict audit without exclusions. DjangoStarter is unchanged at its original source commit.
- Private contact/preferences replaced the nine social/identity profile fields. Public people routes/photos/default seeding were removed. Historical migrations 0001–0006 remain; reviewed 0007 was applied only to the empty-profile local database.
- Password-protected closure refusal and Admin delete protection, private-root configuration, HttpOnly refresh/explicit CSRF transport, disabled initial Google, Arabic/English account email and generic PostgreSQL readiness were implemented.
- Prepared Rentiva template names, non-routable domain placeholders, catalog compilation, independent sensitive-route limits and private-path exclusions. Deployment health/rollback behavior remains for stage 07.
- Final full suite: 169 tests. Default OK with the original two Axes skips; enabled mode OK with all 169. Ruff, migration drift, both production checks, catalog compilation, pip check and strict audit pass. Development readiness smoke check passes. Both shell scripts pass bash -n.
- Original 124 tests minus 11 approved removed-feature methods plus 56 additions = 169. Removed methods are enumerated in RETIRED-TESTS.json. No authentication, image safety, ownership or revocation outcome was retired.
- Three inherited drf_spectacular.W001 warnings remain, with the original Axes warning suppression only. Failure-injection tests intentionally log some 503 responses.

- Email visual review passed 20 Chromium layouts across ar/en and 320/1024 pixels; an inherited visible template-comment bug was fixed and both complete suites passed again. Native email-client rendering remains untested.
- Subsequent review and its approval update are documentation-only. Approved: keep name/email/phone/language/theme and optional organization name; choose personal/organization per agreement and preserve the reviewed organization/contact snapshot in 05. Defer customer locality/full address, organization website and additional legal/billing fields until a concrete approved need exists. Use the unified private-file lifecycle for the optional avatar and its approved acceptance constraints; do not restore public profiles/media seeding or use a photo as identity proof.

## Evidence and limitations

[Change record](../../CHANGES-FROM-STARTER.md), [exact commands/results](ADAPTATION-RESULTS.json), [final inventory](FINAL-INVENTORY.json), [current API/setup](../../README.md) and [approved plan](../../ADAPTATION-PLAN.md).

Local tests used Python 3.14.4 / PostgreSQL 18.6; those local results do not claim a Python 3.12 / PostgreSQL 16 remote CI pass. Publication-triggered checks are visible in GitHub Actions. Private uploads/file authorization and commercial activation are future 05 work. A15/A16 real domain/outage behavior is not proved by base tests; deployment wiring/A17 remain 07. The current copy is not ready for deployment approval.

## Open items and next step

O-01 still needs HQ timezone/currency/calendar/limits; O-02 file types/limits, retention and final closure; later provider/phone-verification changes remain separate from approved O-03 initial choices. O-04 language fallback is Arabic with English support, but reminder/support times remain open. O-05 providers, budget/caps and retention remain open. Persistence stays UTC, not an inferred HQ timezone.

The account-review decision and sequencing are settled. The original review updates were documentation-only. Publication exposed a CORS test-fixture dependency on local .env; its explicit allowlist fixture was corrected without changing application policy or assertions. Both 169-test modes passed again with a globally empty CORS allowlist; GitHub revalidation also passed. A-01R must be implemented and tested in its approved future location. The owner explicitly chose to start 05 in a new session; do not start it during this handoff update. The current Git/GitHub authorization covers this stage 04 publication only; external providers, deployment and future stage 05 Git scope remain separate.

## Next-session handoff

When the owner requests starting 05, follow [the existing 05 entry/build-plan/review protocol](/home/mohammed/MyFiles/Rentiva/05-backend/BACKEND-PROMPT.md). Read this status, [the accepted account review](ACCOUNT-REVIEW.md), [the audited handoff](FINAL.md), the current code/inventory and the approved reference architecture. Carry A-01R into slice 1 alongside unified private files, permissions and the private account; carry avatar rendering/fallback into 06. Carry per-agreement organization/contact selection into its quote/booking slice. Keep migrations 0001–0007 intact and preserve all existing account/image security guards. The remaining O-01–O-05 values above are still open in their responsible stages. No new phase 05 artifact or code has been created in advance.

## Git/GitHub publication

- Private repository: [https://github.com/MohammedAMohsen/Rentiva](https://github.com/MohammedAMohsen/Rentiva); owner/privacy verified through GitHub API.
- Branch: `main`, tracking `origin/main`; existing author identity/default branch retained.
- Initial stage 04 snapshot: [`c063b8e82a7fb53035c660fd95c1396200d944e9`](https://github.com/MohammedAMohsen/Rentiva/commit/c063b8e82a7fb53035c660fd95c1396200d944e9). Push and remote SHA verified; the tree was clean and synchronized at the recorded checkpoint.
- Publication metadata is saved in a small following documentation commit. [REPOSITORY.md](REPOSITORY.md) distinguishes the initial snapshot from the current documentation HEAD and gives synchronization checks.
- No stage 05 implementation/build-plan work, deployment or provider provisioning has started. Stop after finalizing this publication record; the owner will begin 05 in a new session. GitHub Actions status is live in the repository; the prior 169-test result remains the local audited baseline.

Initial GitHub CI failed because the trusted-development CORS test omitted its own allowlist fixture. Only that fixture decorator changed; assertions/application settings are unchanged. Local reproduction and both corrected full runs are in [CI-PUBLICATION-RESULTS.json](CI-PUBLICATION-RESULTS.json). The initial commit remains in history; corrective checkpoint `08752c0841250f8bf03efd799d58608c354e288f` passed [GitHub CI](https://github.com/MohammedAMohsen/Rentiva/actions/runs/42392155865).

- Validated closing checkpoint: [`08752c0841250f8bf03efd799d58608c354e288f`](https://github.com/MohammedAMohsen/Rentiva/commit/08752c0841250f8bf03efd799d58608c354e288f). The full GitHub Actions workflow passed on Python 3.12 / PostgreSQL 16, including both 169-test modes. [REPOSITORY.md](REPOSITORY.md) pins both the initial archive and this corrected/validated checkpoint. The final publication-record commit is documentation/evidence only; after its push and synchronization check, stop.
