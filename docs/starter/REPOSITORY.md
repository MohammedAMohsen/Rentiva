# Stage 04 repository handoff

The owner explicitly authorized creating the local Git repository, a private GitHub repository named Rentiva on their account, an initial stage 04 handoff commit and its push, followed by recording the repository/branch/commit/work state. This authorization does not start stage 05 or authorize deployment/provider provisioning.

| Item | State |
|---|---|
| Repository | [MohammedAMohsen/Rentiva](https://github.com/MohammedAMohsen/Rentiva) |
| Visibility | Private; verified through GitHub API |
| Local project | `/home/mohammed/MyFiles/Projects/Django/Rentiva` |
| Default/publication branch | `main`, following the existing Git init default and project CI configuration |
| Stage 04 snapshot commit | [`c063b8e82a7fb53035c660fd95c1396200d944e9`](https://github.com/MohammedAMohsen/Rentiva/commit/c063b8e82a7fb53035c660fd95c1396200d944e9) |
| Validated stage 04 checkpoint | [`08752c0841250f8bf03efd799d58608c354e288f`](https://github.com/MohammedAMohsen/Rentiva/commit/08752c0841250f8bf03efd799d58608c354e288f) |
| Remote CI | [Success on the corrective checkpoint](https://github.com/MohammedAMohsen/Rentiva/actions/runs/42392155865), Python 3.12 / PostgreSQL 16 |
| Remote push | Initial snapshot and corrective checkpoint pushed; `main` verified at `08752c0841250f8bf03efd799d58608c354e288f` before this documentation record |
| Work state | Stage 04 snapshot and corrective checkpoint committed/pushed; CI passed; no stage 05 work started |

The initial commit stores the completed code and stage 04 evidence. At `2026-11-07T16:28:27.626309+00:00`, the initial snapshot was present on GitHub and the local branch equalled `origin/main` with a clean working tree. The corrective checkpoint then isolated one test fixture and passed remote CI. This final documentation commit records both verified checkpoints; a commit cannot contain its own final hash. The validated checkpoint above identifies the tested code handoff, independently of the later documentation HEAD.

To identify the latest publication-record commit and verify current synchronization after checkout:

```bash
git log -1 --format='%H %s'
git status --short --branch
git rev-list --left-right --count HEAD...origin/main
```

The expected synchronized count is `0 0`; these commands are a current-state check, not a claim that an uncommitted edit is already pushed.

## Included and excluded

The reviewed source, migrations, templates, account-review decisions, inventories, 46 original check logs, four publication-validation outputs and a short remote CI summary are included. A narrow ignore exception covers only `docs/starter/logs/*.log`; ordinary/runtime logs remain ignored. Pre-staging inspection of intended text files/logs found no private-key, GitHub-token, AWS-key, literal-JWT or credential-URL patterns. This is a scoped inspection, not a claim that a scanner proves all possible secret absence.

The new private `.env`, virtual environment, generated/runtime media, caches, private uploads and local tooling remain excluded. No credentials are placed in the remote URL or handoff record. Existing Git author identity is used without changing global configuration. DjangoStarter and the local reference repository remain separate and unchanged; the absolute reference pointers describe the existing local workspace, not files copied into this GitHub repository.

## Validation and next session

The audited runtime is unchanged: 169 tests in the previous completed gate, default mode with two original Axes skips, all 169 with Axes, strict dependency audit without exclusions and three inherited OpenAPI warnings. Publication changes documentation/Git packaging and one isolated test fixture; application code and production settings are unchanged. GitHub Actions is triggered by pushes to `main`; live remote status is available in [Actions](https://github.com/MohammedAMohsen/Rentiva/actions). Local results are not a substitute for a claimed remote result.

Read [STATUS.md](STATUS.md), [FINAL.md](FINAL.md) and [ACCOUNT-REVIEW.md](ACCOUNT-REVIEW.md) for the stage boundary and accepted A-01R work. Optional avatar/fallback belongs in stage 05 slice 1 through unified private files, with display in 06; no avatar endpoint, stage 05 build plan or product slice is created during publication. The owner will request starting stage 05 in a new session under the reference protocol. Git actions for future stage 05 work require their own scope; this authorization closes stage 04 only.

## First remote CI result and isolated fixture correction

The [initial snapshot CI run](https://github.com/MohammedAMohsen/Rentiva/actions/runs/42391325571) failed in `test_trusted_development_origin_supports_credentials`. Its decorator configured CSRF trust but relied on the development .env for the CORS allowlist. The same missing-header failure was reproduced locally with `CORS_ALLOWED_ORIGINS` empty.

The correction explicitly supplies the trusted development CORS origin in that test fixture. Every test body/assertion and the application's production allowlist/CSRF policy are unchanged. The targeted test then passed; both full 169-test modes passed with the global CORS allowlist empty (default with the original two skips, Axes all passed). Ruff passed. [CI-PUBLICATION-RESULTS.json](CI-PUBLICATION-RESULTS.json) preserves reproduction and retest logs. Remote revalidation completed successfully on [`08752c0841250f8bf03efd799d58608c354e288f`](https://github.com/MohammedAMohsen/Rentiva/commit/08752c0841250f8bf03efd799d58608c354e288f): [run 42392155865](https://github.com/MohammedAMohsen/Rentiva/actions/runs/42392155865). Both 169-test modes and the complete configured gate passed on Python 3.12/PostgreSQL 16. The first failed run is retained as history; this corrected checkpoint is the validated stage 04 handoff.

The final publication-record commit changes documentation/evidence only and follows the validated checkpoint. Its current HEAD is available from the commands above; the application and tests match the validated checkpoint. Stop after that record is pushed and synchronization is checked. Runner notices about the action Node runtime/ubuntu-latest migration and the inherited warning outputs were not addressed by unrelated upgrades in this closing task.
