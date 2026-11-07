# Stage 04 plan

Dated 2026-11-07.

1. Record the owner's final architecture approval in the reference. Completed.
2. Read DjangoStarter and record its dependency map. Completed.
3. Create a clean copy, a fresh virtual environment and private development configuration. Completed, including dependency installation.
4. Create an isolated local development database, migrate the unmodified copy, seed its default assets and run the complete reference gate. Preserve command results and baseline hashes. Completed with a failed dependency-audit gate; all preceding checks passed.
5. Resolve the baseline security findings and rerun the gate. Completed under the owner's 2026-11-07 approval: all checks pass, including a strict audit without exclusions. Original failed baseline preserved; no breaking application-contract change or scope expansion was needed.
6. Write `ADAPTATION-PLAN.md` from the approved architecture, including explicit profile-field choices, affected tests, security effects and open decisions. Completed after the gate passed. Owner approved the plan and recommended A-01 through A-05 on 2026-11-07.
7. Completed: adapted the original approved batches, preserved meaningful guards, ran the full gate and reviewed all differences. The historical audit is in [FINAL.md](FINAL.md).
8. Completed handoff review: the owner approved [ACCOUNT-REVIEW.md](ACCOUNT-REVIEW.md), including A-01R optional avatar/fallback through the unified file system in 05 slice 1 and display in 06. Institution/contact/location recommendations are approved too. Current checkpoint: documentation updated, stop at the owner's request; 05 will start in a new session. No stage 05 build plan or product code has started.

Acceptance at the next checkpoint requires an unchanged DjangoStarter source, a complete explanation of Rentiva differences from the saved inventory, actual gate results, a reviewable adaptation plan, and explicit open choices. A successful gate is a prerequisite to adaptation.

9. Authorized closing step: create local Git and private MohammedAMohsen/Rentiva, save and push the stage 04 snapshot, commit its publication record and verify synchronization. The initial snapshot and CORS fixture correction are committed/pushed; the corrected checkpoint passed GitHub CI. This final publication-record commit closes documentation. No stage 05 implementation/build-plan work is included. See REPOSITORY.md.
