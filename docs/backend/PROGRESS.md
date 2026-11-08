# Stage 05 progress

Updated 2026-11-08.

## Checkpoint

The owner approved [CODE-STYLE.md](CODE-STYLE.md), [BUILD-PLAN.md](BUILD-PLAN.md), all 14 slices, the earlier topup event foundation and initial slice-01 policy values on 2026-11-08. **Slice 01 is complete and published, including A-01R, with a clean local gate, independent pass and successful GitHub CI. Stop before 02; the owner will begin it in a new session.** The owner explicitly requested resuming after the five-hour session limit. No slice 02 work has started.

Entry repository was clean `main` at `66aca8d0332da2dd6417b6407fce5e7f58373350`, equal to `origin/main` and the live remote main ref at that checkpoint. The initial completed slice was local/uncommitted under the earlier Git restriction. The owner's follow-up on 2026-11-08 authorizes publication now and automatically after every successful stage 05 slice. Code checkpoint `2b9dc6ddcb19df47df5ac3a0f684e51afce34c94` was pushed and passed GitHub CI; see [PUBLICATION.md](PUBLICATION.md) for immutable evidence and the following metadata-commit convention. Stage 04 documents remain the historical handoff. No deployment or live-provider activation ran.

The [entry gate](BASELINE.md) passed all nine commands with 169 tests in both modes. Preparation link/security/index checks remain historical evidence. The [final slice gate](reports/slice-01-evidence/gate-accepted-final-results.json) passed all ten commands and discovered **219 tests** in both modes: default OK with the original two Axes skips, enabled mode all OK. Ruff, migration drift, both deploy checks, strict OpenAPI, pip check and strict audit pass without exclusions. The initial PyPI timeout is preserved; the complete retry used longer network timeouts and `--strict`, without skipping dependency resolution. [Resumed runtime](reports/slice-01-evidence/runtime-resumed.json) passed 25 functional checks with real isolated PostgreSQL/Redis/Celery/Nginx and removed its database. See the [slice report](reports/slice-01.md) for complete evidence and current review status.

## Implemented versus planned

| Product area | State |
|---|---|
| Account/session/private contact, language preference, generic storage boundary/ready | Implemented in 04; rechecked by the entry gate |
| Optional avatar A-01R, private avatar files, staff grants/invitations | Complete in 01; independent pass; other file purposes remain disabled |
| Operating versions/current reference and default-closed flags | Implemented in 01; full commercial action guards wait for 04–07 |
| Public catalog/search/compare, units, packages | Not started; 02 |
| Guest/account cart, merge, calendar and quotes | Not started; 03 |
| Wallet, topups, source ledger | Not started; 04 |
| Customer/phone confirmation and reviewed organization/contact snapshots | Not started; 05 |
| Revisions/cancellation/no-show | Not started; 06 |
| Preparation/handover/return/extension | Not started; 07 |
| Settlements, disputes and independent remainder | Not started; 08 |
| External refunds/reconciliation/final closure | Not started; 09; closure also needs O-02 |
| Support/receipts/internal notes | Not started; 10 |
| Durable notifications/channels/recovery | Not started; foundation 04–05, complete 11 |
| Assistant | Not started; 12 |
| Portal/report/language/cache-contract completion | Not started; distributed reads then 13 |
| Whole journey/final Backend handoff | Not started; 14 |

## Governing rules

| Rule | Current proof and remaining scope |
|---|---|
| §8.1 capacity | Not built; 03/05/07 |
| §8.2 atomic decisions | File rollback/link preservation and grant/configuration races tested in 01; financial atomicity waits for 04–09 |
| §8.3 source-backed money | Not built; 04–09 |
| §8.4 immutable agreements | Operating history preserved by `test_operating_version_publication_keeps_prior_version_and_refuses_opening`; agreements wait for 03/05–07 |
| §8.5 privacy and access | `test_other_customer_and_staff_cannot_read_or_link_the_file`, `test_download_needs_current_link_auth_reference_and_unchanged_bytes`, `test_grant_is_not_cached_in_an_existing_session`, and both grant-revocation races in `accounts/test_concurrency.py`; future resource matrices remain with their slices |
| §8.6 server authority | File owner/purpose/state and staff grants are server checked; `test_customer_cannot_grant_self_and_manager_cannot_expand_self` and `test_pending_wrong_purpose_and_expired_files_preserve_old_avatar`; future price/capacity/assistant decisions not built |
| §8.7 durable outcomes | Committed pending file/invitation rows and ID-only worker recovery tested; notification Event/Delivery starts in 04, complete channel recovery in 11 |
| §8.8 isolated operation | Closed flags/version checks, disposable runtime and existing readiness tests established; full A13 journey/A15 commercial writes/A16 outage proof remain ahead |

Concrete foundation cases also include `ReviewFileFailureTests.test_rolled_back_upload_is_removed_after_grace`, `test_transient_source_read_error_remains_retryable`, `test_cleanup_waiting_for_link_preserves_the_committed_reference`, `test_link_waiting_for_cleanup_cannot_reuse_the_deleted_file`, `test_public_status_is_closed_when_configuration_missing_or_incomplete` and `test_commercial_close_winning_first_is_read_after_wait`. These establish the slice-01 parts of A9/A13/A15 and A-01R, not future booking/money acceptance. A17 belongs to launch stage 07.

After each slice record actual feature status and concrete test names/evidence for the affected governing rules. Full idea/system reviews: after 03/06/09/12, after 10 when architecture group 6 closes, and after 13 before final 14.

## Decisions, blockers and next action

- A-01R/account review is settled; it is carried into slice 01 and 06 frontend work. See [ARCHITECTURE-CHANGES.md](ARCHITECTURE-CHANGES.md).
- The 14 slices and earlier topup event foundation were approved on 2026-11-08; no product rule was changed.
- First-slice values/tool cards are approved: download references 5 minutes, orphan/quarantine grace 24 hours, staff invitations 24 hours and upload 10/min. O-01–O-05 remain open only in their unresolved parts; the plan lists the slices they block. No HQ timezone/currency/retention/provider was inferred.
- Current action: **stop before 02** for the owner's new session; [slice 01](reports/slice-01.md) is published and GitHub CI passed. `/root/slice01_reviewer` produced rounds 1–2 and four reproducing tests; after the interrupted session `/root/slice01_review_resumed` independently reran the 219-test modes, strict audit, real worker/proxy and all 19 Postman paths through curl. [Round 3 passed](reviews/slice-01-review-3.md), with all seven prior findings closed (four errors, three quality; none critical/open). Sources match its 94-file hash manifest. No later slice implementation is authorized in this session. Start reference and preparation hashes are in `slice-01-start.json`.
- Next owner-authorized work would be slice 02 catalog/units/direct search; no new tool is currently proposed. Full-system reviews remain after 03/06/09/12, after 10 and after 13 before 14. O-01–O-05 and future A15/A16/A17 proof remain with their responsible slices/stage.
- Non-blocking CI maintenance is scheduled for 02 preparation in BUILD-PLAN.md: GitHub reports the inherited checkout/setup-python Node20 deprecation and ubuntu-latest transition. Both publication CI runs passed; these platform notices do not require an architecture decision or block 02. Review/validate supported workflow updates in their own scope rather than changing tested product code during publication.

## Persistent independent review authorization — restart instructions

The owner explicitly authorizes subagents for independent review of **every stage 05 slice**, continuing across new sessions and replacement agents. Do not ask for the same authorization again. Choose count/distribution according to the slice, with at least one complete-protocol reviewer. Confirm the actual reviewers can read sources, run commands/tests and write review reports; report tool/access failures accurately. Each slice report identifies every review agent, what they reviewed, actual checks and result. Reviewers may add reproducing tests but never edit production code. If independent review cannot run, notify the owner and arrange a separate session; do not claim completion. Preserve full-system reviews after 03/06/09/12, after 10, and after 13 before 14.

## Persistent publication authorization — restart instructions

The owner's 2026-11-08 follow-up explicitly authorizes committing and pushing **each successful stage 05 slice** directly to the existing private `MohammedAMohsen/Rentiva` `main`, continuing across sessions/agents. This supersedes earlier local-only/no-publication instructions. After the full gate, independent pass and any due comprehensive review, publish only that slice's work, verify remote/CI and report the result without asking again. Preserve identity/history/unrelated work; no force push. Stop before the next slice until the owner requests it. See BUILD-PLAN.md for the complete procedure and PUBLICATION.md for actual publication evidence.

Material architecture proposals still need the owner's decision before implementation; record the recommendation, approval and owning slice in the existing plan/decision log. No new architecture approval or tool approval is required to start the planned slice 02. O-01 is needed before 03/calendar/quotes, O-02 and financial-channel choices before 04/evidence, and the remaining O-04/O-05 choices before their later channels/providers. Do not infer these policies or open commercial operations.
