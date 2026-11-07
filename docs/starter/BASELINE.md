# Unmodified copy baseline

Recorded on 2026-11-07. **The original unmodified baseline gate failed at dependency audit.** Its command data, logs and inventory are retained as comparison evidence. The owner subsequently authorized scoped security remediation, whose full gate passed. See [current status](STATUS.md), [post-remediation results](SECURITY-RESULTS.json) and [the change record](../../CHANGES-FROM-STARTER.md). The original failed findings below are historical, not the current audit result.

## Source and setup

- [BASELINE.json](BASELINE.json) records the source commit, all 71 copied source-file hashes, installed package versions and the failed-gate status.
- The new project is at `/home/mohammed/MyFiles/Projects/Django/Rentiva`. It has its own `backend/.venv` and private `backend/.env`.
- Local development choices are `rentiva_db`, peer authentication and eager tasks. The secret was generated directly into the new file, with mode 0600.
- The local environment is Python 3.14.4 and PostgreSQL 18.6. The source CI uses Python 3.12 and PostgreSQL 16. Local results do not establish a run on that CI matrix.
- `rentiva_db` was created after checking both it and `test_rentiva_db` were absent. Migrations and default-media seeding succeeded. The local Redis probe returned `PONG`.
- Runtime packages match the source pins. Ruff and pip-audit were installed as CI tools in the new environment.
- The quiet dependency install was restarted by the agent with diagnostic output and the same download cache. An initially misplaced new virtual environment was moved and rebuilt inside the project, and its empty temporary parent removed.

## Actual command results

Commands and nonsecret overrides are preserved in [BASELINE-RESULTS.json](BASELINE-RESULTS.json).

| Check | Exit code | Duration in seconds | Log |
|---|---:|---:|---|
| pip-check | 0 | 0.71 | [Output](logs/pip-check.log) |
| migrate | 0 | 2.6 | [Output](logs/migrate.log) |
| seed-media | 0 | 1.45 | [Output](logs/seed-media.log) |
| ruff | 0 | 0.07 | [Output](logs/ruff.log) |
| migration-drift | 0 | 1.45 | [Output](logs/migration-drift.log) |
| tests-default | 0 | 8.88 | [Output](logs/tests-default.log) |
| tests-axes | 0 | 9.23 | [Output](logs/tests-axes.log) |
| deploy-check | 0 | 1.32 | [Output](logs/deploy-check.log) |
| deploy-check-axes | 0 | 1.35 | [Output](logs/deploy-check-axes.log) |
| dependency-audit | 1 | 353.1 | [Output](logs/dependency-audit.log) |

The default test run reported `Ran 124 tests ... OK (skipped=2)`. With `AXES_ENABLED=True`, all 124 passed. Both deployment checks returned exit code 0 with three `drf_spectacular.W001` warnings about accepting JWT and Bearer header formats. No additional warning suppression was introduced.

## Dependency findings

`pip-audit` reported **44 known vulnerability records in three packages**, with the five exact source-CI exclusions already applied. This is an audit result, not an exploitability assessment of every finding in the product.

| Installed package | Audit records | Fix version reported by the audit |
|---|---:|---|
| djangorestframework 3.17.2 | 3 | 3.18.2 |
| Pillow 12.3.0 | 39 | 13.0.0 |
| social-auth-core 4.9.1 | 2 | 5.0.2 and 6.2.0 respectively |

The raw finding identifiers are in the [audit log](logs/dependency-audit.log). Source-CI exclusions remain limited to CVE-2026-57175 through CVE-2026-57179.

The installed dependency metadata shows `djoser 2.3.3 → social-auth-app-django >=5,<6` and `social-auth-app-django 5.9.0 → social-auth-core >=4.8.3,<5`. Pinning social-auth-core 6.2.0 directly would conflict with this installed chain. The project's Google flow uses its own verified-ID-token implementation; the inherited social dependency still needs an explicit compatibility and reachability review.

## Decision requested and subsequently approved

The owner approved the following scoped security-remediation pass in this Rentiva copy on 2026-11-07, preserving protections and requiring another decision for a breaking change or scope expansion. Retain this failed baseline and its inventory as the original comparison point. The candidates below record the evidence available when the decision was requested; subsequent dependency evidence and actual changes belong in the change record.

1. Review and test DRF 3.18.3 as a candidate. The publisher documents the security fixes in 3.18.2 and a follow-up correction in 3.18.3. Recheck API/serializer compatibility before changing pins. [Publisher release notes](https://www.django-rest-framework.org/community/release-notes/#3183)
2. Review and test Pillow 13.0.0, including JPEG/PNG/WebP decoding, pixel ceilings, EXIF stripping and resizing. The publisher's release notes describe the security changes and removals. [Publisher release notes](https://pillow.readthedocs.io/en/stable/releasenotes/13.0.0.html)
3. Resolve the inherited social-auth constraints through a supported compatible dependency chain or a reviewed upstream correction. Djoser 2.3.4 still declares social-auth-app-django below 6, so a Djoser version bump alone is not a demonstrated solution. Any authentication-framework replacement or weakening of a protection needs a separate decision. [Djoser 2.3.4 dependency declaration](https://raw.githubusercontent.com/sunscrapers/djoser/2.3.4/pyproject.toml) · [social-auth-core 6.2.0 release](https://github.com/python-social-auth/social-core/releases/tag/6.2.0)
4. Recheck dependency compatibility and licenses, preserve the security tests, and rerun the complete gate with the corrected pins. New exclusions require a documented assessment and owner decision. When the gate passes, prepare `ADAPTATION-PLAN.md` and stop at its approval checkpoint.

The alternative is to retain the copy at this checkpoint while waiting for a compatible upstream fix. The recommended path is the scoped remediation pass because the current dependency gate has a concrete failure and the proposed major updates need compatibility evidence.

## Open decisions and scope

Product options O-01 through O-05 remain in the [approved architecture questions](../../../../../Rentiva/03-architecture/output/QUESTIONS.md#إعدادات-مفتوحة-للمراجعة). Database and interpreter choices above apply only to this local baseline. Adaptation approval, Git initialization, commits, external publication and deployment have separate checkpoints. [Dependency map](BASE-MAP.md) · [Stage status](STATUS.md)
