# Local logo color update — 2026-12-05

Owner-approved UX-BRAND-003 recolors the existing 03A — Balanced mark; shape,
wordmark paths, proportions, safe space, asset names and API contracts are preserved.
Reference: `/home/mohammed/MyFiles/Rentiva/02-brand/_ABOUT.md`.
Detailed evidence: `/home/mohammed/MyFiles/Rentiva/02-brand/history/2026-12-05/logo-color-v1/admin-update/REPORT.md`.

- Light: name/top/left `#19243B`; right face `#FF592E`.
- Dark: name/top/left `#E6ECF1`; right face `#FF754C`.
- Reference display surfaces: `#F7F9FE` and `#0C1120`.
- `backend/apps/notifications/static/brand/rentiva-logo-light.png` is an exact
  copy of reference `02-brand/logo/png/rentiva-logo-light-transparent.png`:
  SHA256 `24cab442b443f3e734dd3c59781e830c40eefd170b644702249b7739190e4319`, transparent RGBA 2400×760.
- Public URL remains `/static/brand/rentiva-logo-light.png`. The HTTPS override,
  160px image width, Rentiva alt text, site-name fallback and ar/en directions
  remain unchanged. Existing account, staff-invitation and notification builders
  all use this shared template. No template/settings behavior was changed.
- 88 relevant Django tests passed on disposable PostgreSQL 18, including the
  requested `DeliveryTests.test_arabic_and_english_mail_share_the_approved_logo_and_authorized_link`
  and three new `BrandEmailContractTests`; Django check, findstatic and Ruff passed.
- 101 asset/geometry/path checks passed in the reference; native 16/32px icons,
  maskable crops and synthetic Arabic/English mail were inspected locally.

The verification above completed locally before Git publication. The owner
subsequently authorized commit/push on 2026-12-05. No deployment or real mail
was performed, and no production or development database was changed. Existing
Backend closure and historical source hashes describe their original revisions;
this follow-up does not rewrite that evidence or reopen a completed slice.

## Workflow supersession — 2026-12-07

The owner retained the 03A logo while retiring the separate design workflow.
Stage06 may recolor the logo consistently with its new prototype direction,
including reference assets and the existing mail consumer. Geometry, dimensions,
transparent formats and the public mail/static contract remain preserved.
