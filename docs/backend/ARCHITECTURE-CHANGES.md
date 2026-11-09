# Backend architecture decisions and amendments

Updated 2026-11-09. The approved reference architecture remains read-only. Record only owner-approved amendments here; draft implementation choices stay in [BUILD-PLAN.md](BUILD-PLAN.md).

## Existing owner-approved account amendment — A-01R

Source: [ACCOUNT-REVIEW.md](../starter/ACCOUNT-REVIEW.md) and [ADAPTATION-PLAN.md](../../ADAPTATION-PLAN.md). Accepted on 2026-11-07 before stage 05 preparation; this entry carries that decision forward and grants no new authorization.

- The customer avatar is optional, owner-only initially, through the unified private-file validation/storage/lifecycle in 05 slice 01. A new migration follows accounts 0007. Public profiles, people search, cover/social/identity fields and default-image seeding stay removed.
- Retain JPEG/PNG/WebP decoding, 10 MiB/50M-pixel outer ceilings, EXIF removal and a 512 px WebP derivative. Linking requires owner, avatar purpose and ready state. Failed replacement preserves the old reference; removal restores the null/fallback contract. Current authorization controls every private download; cleanup is reference/retention aware.
- Frontend stage 06 provides the neutral bundled fallback, authenticated blob loading, select/preview/replace/remove, error/loading/logout behavior and private cache exclusions. The avatar is not identity proof or an agreement snapshot.

## Existing owner-approved agreement/account-field review

The same accepted review keeps account contact/preferences and optional organization name, selects personal/organization per agreement, and snapshots reviewed organization/contact values in the quote/booking. It creates no permanent company account type, tenant, team wallet or shared access. Customer address/locality, organization website and extra legal/billing fields remain deferred until a specific need is approved. Changes to the saved profile do not rewrite earlier agreements.

## Stage 05 record

Preparation introduced no architecture amendment. The subsequent approval below settles the slice division, initial API/lifecycle settings and prerequisite scheduling. Slice 01 implements that scope; later business policies remain open in BUILD-PLAN.md.

## 2026-11-08 — Stage 05 plan and initial settings approved

The owner approved both planning files, the 14-slice division, advancing event persistence to topups in 04, and initial slice-01 settings: download reference 5 minutes; quarantine/unlinked-avatar grace 24 hours; single-use email-bound staff invitation 24 hours; upload scope 10/min. The owner also authorized independent-review subagents across all 05 slices/sessions and instructed starting 01, including A-01R. These approvals do not select HQ operating policy/providers or authorize Git publication/deployment.

The later 2026-11-08 follow-up authorizes automatic Git commit/push after every successful stage 05 slice; BUILD-PLAN.md and PROGRESS.md preserve that continuing instruction. It also confirms that material architecture proposals are raised with recommendations, approved by the owner and scheduled in their owning slice before implementation. This is a workflow clarification, not a product architecture change. Slice 01 has no pending architecture proposal; deployment/providers remain separate.

## 2026-11-09 — Slice 02 accepted and slice 03 settings approved

The owner accepted the slice 02 handoff and authorized slice 03. The following values apply to development, tests and project presentation in isolated environments. Production O-01 values remain open.

| Setting | Approved value |
|---|---|
| Headquarters time and storage | `Asia/Gaza` for local dates and windows, UTC for stored instants |
| Money | One HQ currency, `USD` with minor-unit exponent `2`, shared by prices, quotes and the future wallet |
| Operating week | Sunday–Thursday 09:00–18:00, pickup 09:00–12:00, return due 16:00, Friday and Saturday closed |
| Synthetic holiday | 2026-11-18 |
| Rental limits | 1–14 inclusive calendar days. Latest return is HQ local today + 60 days inclusive if open. |
| Quote feasibility | At most 10,000 assignment attempts or 250 ms, whichever comes first |
| Guest cart expiry | 7 days from the last edit |
| Quote expiry | 15 minutes from creation |

The owner approved PostgreSQL `btree_gist` under the [slice 02 tool card](reports/slice-02.md#postgresql-btree_gist-and-exclusion-constraints), subject to its isolated version, privilege, constraint, restore and rollback checks. This implements the existing ADR-001 decision. The demo configuration does not grant authority for commercial commitments.
