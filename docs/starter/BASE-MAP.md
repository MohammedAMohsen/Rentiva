# DjangoStarter dependency map

This is the historical source map recorded before adaptation. Current Rentiva behavior and differences are in [FINAL.md](FINAL.md) and the root README; removed profile fields below describe the read-only original source.

This map records the source read for stage 04 on 2026-11-07. Source files were copied unchanged from the commit recorded in [BASELINE.json](BASELINE.json). The accepted product design is in the [architecture index](../../../../../Rentiva/03-architecture/output/README.md).

## Identity and permissions

| Component | Dependencies and callers | Regression guard |
|---|---|---|
| `User.email`, `CaseInsensitiveUserManager`, `Lower(email)` constraint | Signup, Google, login, password-reset lookup, migrations 0005–0006 | `EmailIsCaseInsensitiveTests`, `DuplicateEmailIsNamedClearlyTests` |
| `create_user_with_unique_username` | Both signup and Google; uses savepoints to retry username collisions | `UsernameGenerationTests`, `SignupUsesTheSharedUserServiceTests` |
| `is_active`, `is_banned`, `User.save` | Login serializer, activation validation, Google, admin ban/unban actions | `InactiveAccountLoginTests`, `ABannedAccountStaysBannedTests`, `BanningIsEnforcedOnSaveTests`, `UnbanRestoresOnlyWhatTheBanTookTests` |
| `pending_email`, `pending_email_set_at` | Change and confirmation serializers, services, token generator, two mail tasks, cleanup schedule | `ChangeEmailIsGuardedTests`, `EmailChangeFlowTests`, `ConfirmEmailChangeTests`, `StalePendingEmailTests` |
| JWT rotation, blacklist and password hash check | Login/refresh/logout, password changes, `revoke_all_tokens` after email confirmation | `SessionsEndWhenCredentialsChangeTests`, `LogoutBelongsToTheCallerTests`, `LogoutTests` |
| Separate activation and email-change tokens | `emails.build_user_token`, Djoser adapters, activation and confirmation serializers | `TokensAreNotInterchangeableTests`, `ActivationLinkIsSingleUseTests`, `DjoserEmailRoutesAreClosedTests` |
| Optional Google | Timeout transport, audience verification, verified email, unusable password, ban protection | `GoogleSignInTests`, `SetNewPasswordGuardTests` |

## Profile and uploaded images

- `Profile.user` is created by `signals.create_profile` imported in `AccountsConfig.ready`. `/profile/me/` repairs a missing row. `backfill_profiles` supports imported rows. `CustomUserSerializer.get_avatar` also handles a missing profile.
- `avatar` appears in the model, private/public serializers, `CustomUserSerializer`, `clear_avatar` handling, image validation, both admin profile forms, `seed_media_defaults`, the shipped default asset and image tests.
- `cover` appears in the model, private/public serializers, `clear_cover` handling, `validate_avatar_cover`, admin inline, seed command, defaultCover asset and profile-picture tests. Removing it requires changing all these references and adding a new migration.
- `bio` is bounded by `BIO_MAX_LENGTH` and tested by `BioIsBoundedTests` and `RequestBodySizeIsEnforcedTests`. The latter also guards the whole JSON body ceiling and must keep an equivalent request-body regression when a profile field changes.
- `birth_date` is private in the source. `location`, `website`, `github`, `linkedin` and `is_identity_verified` appear in profile serializers/admin. The badge is read-only to the owner. Historical migrations remain intact during any profile adaptation.
- Image validation caps uploads at 10 MiB and 50 million pixels, limits decoded formats, strips EXIF and converts to WebP. The API serializer invokes it. An admin or direct model save bypasses this route, so future private-evidence handling must enforce the accepted file lifecycle separately.
- `django-cleanup` removes replaced uploads while preserving default files. Future evidence files need the retention lifecycle in the accepted design, rather than automatic deletion when a reference changes.

## API and settings

- `config.urls` mounts app endpoints inside `/api/<version>/`; health and schema precede that prefix. Mail-generating auth endpoints use the strict scope. Djoser direct email-reset routes are disabled.
- `config.exceptions` preserves field errors, adds a machine code to flat errors and hides unexpected server details. `NoIndexApiMiddleware` applies to API/admin. `spa.py` is optional and keeps the HTML shell revalidated.
- `settings.py` defaults to authenticated access, a 15-minute access token and 30-day refresh, password length 10, proxy count 1, auth 10/minute, anon 120/minute, user 300/minute and search 20/minute. Production guards and the final test override block are coupled to the security tests.
- `AXES_ENABLED` alters apps, middleware and auth backends at import time. Its real lockout tests run in the second, enabled test pass.
- PostgreSQL is the persistence backend. Redis databases separate cache, broker and results. Cache errors are ignored to keep requests alive, with Nginx providing the independent rate limit. `health.py` still reports a failed cache probe as degraded.

## Mail, scheduling and operations

- Five message builders render text plus HTML through six template files. Shared `FRONTEND_PATHS` feed both Djoser and the link builders. Tests protect the same links in both formats.
- Djoser adapters and account services schedule tasks through `transaction.on_commit`; mail tasks receive IDs and retry transient failures. This source has no durable transactional delivery record. Rentiva's domain delivery design belongs to stage 05.
- Both existing periodic account-cleanup jobs must survive schedule additions. The source worker runs Beat with `-B`. The accepted independent dispatch timer is a later Rentiva service.
- Nginx, systemd units, deploy and backup scripts are templates. They include rate limits, process hardening and an off-server backup workflow. Deployment currently checks health and can revert code when Redis is down. Stage 04 will add the accepted readiness contract after plan approval; stage 07 owns the deploy-script behavior and rehearsal.

## Baseline boundaries

The source contains 124 test methods. The default run intentionally skips the two real Axes lockout cases, and the enabled run executes them. Actual results belong in [BASELINE.md](BASELINE.md) when the full gate completes. Copy/setup authorization permits a new local development database and private configuration. Git initialization, commits, remote publication and deployment remain separate authorizations.
