# Account review after the stage 04 handoff

Dated 2026-11-07. **The owner approved this account review and its recommendations, including A-01R in stage 05 slice 1 through the unified file system.** The approval is for the future implementation described here; the owner explicitly requested stopping after the handoff update and starting 05 in a new session. Stage 05 has not started; the current code still has no avatar field or upload route.

Approval source: the owner's message “أوافق على توصيات مراجعة الحساب، وعلى تنفيذ الصورة الشخصية الاختيارية ضمن الشريحة الأولى من 05 باستخدام نظام الملفات الموحّد.” The instruction to update the handoff and stop remains in force for this session.

## A-01R — Optional customer avatar with a fallback

The owner amended the minimal-profile decision after reviewing stage 04: “أفضّل إعادة الصورة الشخصية كخيار للعميل، مع صورة بديلة عند غيابها.” This supersedes **only the avatar-removal part of A-01**. A customer may set, replace or remove a personal avatar; an account without one displays a fallback. An avatar is not required for registration, booking or pickup.

The existing decisions to close public profiles/people search and omit the cover, biography, birth date, social links and global identity badge remain. Name plus pickup code, and optional visual ID inspection for selected equipment, remain the approved handover controls. A photo must not become proof of identity or replace those controls.

The preceding 169-test handoff describes the implemented no-avatar base. It is retained as historical evidence, not as evidence that this new requirement is implemented or tested. Current behavior is in [the README](../../README.md); [the amended plan](../../ADAPTATION-PLAN.md) records the supersession.

## Approved implementation point

**Stage 05, slice 1, alongside private files and the private account; render it in stage 06.** The approved [build order](/home/mohammed/MyFiles/Rentiva/03-architecture/output/15-build-order.md) already places private account/permission/file foundations in the first slice. [File architecture](/home/mohammed/MyFiles/Rentiva/03-architecture/output/05-files-and-storage.md) checks actual content, readiness, owner, purpose and current download permission before linking or serving a private file.

The avatar belongs to `accounts.Profile`; file validation, storage and lifecycle belong to the unified `files` system. The approved sequencing keeps the audited 04 runtime unchanged and uses one file pipeline in 05. Do not restore the original public ImageField/default-seeding/media-URL path or create a separate avatar upload system in 04.

Add a new migration after the current `0007`; never edit 0007 or the historical migrations to pretend the removal did not occur. Use an optional reference to a ready, owned avatar-purpose file rather than storing a default filename in every profile. This is an approved approach, not an implemented schema. Detailed endpoint/permission design belongs in the first 05 build-plan review under these accepted constraints.

Stage 06 supplies a bundled, neutral fallback icon and the choose/preview/replace/remove states. No user file is needed for the fallback, and it needs no external avatar service or automatic Google-photo import. Backend tests can establish the contract before the frontend exists. The current UI placeholder is not claimed to exist yet.

## Approved field decisions against the customer journey

| Field or information | Current state | Approved decision and when needed | Home / visibility |
|---|---|---|---|
| First/last name and email | Implemented; required at signup, email activated | Keep. The account holder must be contactable and able to recover access; keep existing verified-change flows | `User`; owner and explicitly authorized operational context |
| Password, account state, internal username | Implemented | Keep the security identity; do not turn phone or organization name into a login credential | `User`; credentials/flags are never customer-editable profile fields |
| Phone | Implemented, optional in profile | Keep; require completion at first booking confirmation in 05, as already approved. Completion does not assert SMS verification | Private `Profile`; operational use only within the relevant booking |
| Personal avatar | Removed in 04; restored as an accepted requirement, not yet implemented | A-01R: optional, with fallback. Implement through the unified private-file foundation in 05 slice 1; display in 06 | Optional `Profile` file reference; owner-only account display initially |
| Preferred language and theme | Implemented | Keep. They affect account messages and UI rather than permissions or rental eligibility | Private `Profile`; owner edits |
| Organization name | Implemented as optional `organization_name` | Keep as a saved convenience for repeat rentals. Require it only when the reviewed agreement is being made in that organization's name | Private `Profile` default; reviewed copy in the quote/booking snapshot in 05 |
| “For myself / for an organization” choice | Not implemented | Choose per quote/booking, prefilled from saved details when appropriate. One customer may rent personally one time and for an institution another time | Agreement context in 05; no permanent personal/company account type is needed |
| Organization representative/contact | Account name/phone already exist | Reuse the account contact by default. Add a separate contact to the particular agreement only if a different person actually coordinates that rental | Quote/booking context; not a duplicate mandatory profile contact |
| Organization legal/billing address, registration or tax identifiers | Absent | Defer until country and a concrete agreement/invoicing need are established. Do not introduce invoicing or a legal-entity verification workflow by adding profile fields | Conditional agreement/billing details in 05 or a separately approved later feature; O-01/O-02 remain open |
| Customer city/area (`location`) | Removed | Defer for this pickup-only MVP: it does not currently change pickup, return, capacity or price. If a later approved service needs it, use a clearly named optional locality field rather than a vague location string | Future private contact data only when a use is approved |
| Customer street address, GPS or map pin | Absent | Not needed for headquarters pickup/return. Do not collect a precise customer location as part of avatar restoration | No current profile addition |
| Headquarters location/address/directions | Not yet built as product configuration | Show the actual pickup address, hours and directions prominently. This is the location the current customer journey needs | Merchant/HQ configuration and public store, not the customer's Profile; 05/06 under O-01 |
| Organization website | Generic `website` removed | Defer: it is not needed to confirm a rental or contact its customer. If later justified, name it `organization_website`, make it optional and informational, and do not infer organization verification from it | Future private organization information; no public personal website or automatic site fetching |
| Cover, biography, birth date, GitHub/LinkedIn and `is_identity_verified` | Removed | Keep omitted. They do not serve the approved account journey; visual ID checks are rental events, without recording an ID image/number | No reintroduction with the avatar |
| Recipient name/pickup code and any different pickup contact | Approved behavior, not yet built | Keep in the rental. A changing recipient is not a permanent account attribute; any extra recipient contact must serve that pickup | Booking/handover in 05, with scoped operational access |
| Notification/channel preferences | Product workflow not yet built | Implement with notifications in 05. Do not let an optional preference suppress mandatory security/service notices | Notification context; retain the current language preference |

## Organization and location boundaries

`organization_name` is customer-supplied context, not proof that the customer represents that organization. It creates no shared organization wallet, team membership, access to other users' bookings or tenant. Rentiva remains a product for one rental company. No organization record, company logo or new permission model is implied by this review.

When an organization is selected, show its name and the contact details that will be used in the quote, then copy the confirmed values into the agreement snapshot. Later profile edits prefill later quotes; they do not rewrite an older agreement. A phone quote follows the same customer review/confirmation rule. Financial transfer sender/source matching remains a financial operation; an institution name in the profile does not approve a transfer or select its refund destination.

“Location” has three distinct meanings here: the merchant's pickup address, a customer's geographical address, and an organization's website. Only the first currently determines where a rental is collected/returned. Neither a website nor a map pin is needed to make the customer's optional avatar work.

## Approved avatar acceptance constraints

The owner approved these review recommendations for inclusion in the 05/06 plans. They constrain future implementation; they do not claim a completed endpoint, upload path or UI. Remaining endpoint names and schema details are settled through the existing build-plan protocol without reopening these product decisions.

- The owner alone edits their avatar. Keep ordinary account display owner-only initially; staff status or a public username gives no access. Any later staff use needs an explicit permission and operational purpose. No face recognition or identity badge is introduced.
- Upload through the shared private-file service with an avatar purpose. Reuse actual JPEG/PNG/WebP decoding, byte/pixel ceilings, EXIF removal and WebP re-encoding. Retain the existing outer 10 MiB/50-million-pixel ceilings and produce a derivative with longest side 512 px. Tighter per-purpose limits remain reviewable under O-02. User-uploaded SVG/HTML are not allowed; a trusted bundled fallback asset is different from an uploaded file.
- Link only a ready file belonging to this owner and purpose. A failed replacement leaves the previous avatar intact; removal clears the custom reference and restores the fallback. Admin forms/direct maintenance must not provide an unvalidated upload or cross-owner assignment bypass.
- Downloads recheck current permission and remain private/no-store. With the approved access token in frontend memory, a plain protected image URL in `<img src>` cannot supply a Bearer header. Use an authenticated fetch followed by a temporary blob URL, cleared on change/logout; no service-worker/shared/offline cache of the private image. The neutral fallback can be a public static asset.
- Show the fallback when no custom image exists or while a photo is loading/unavailable, while keeping authentication/network failures distinguishable from successful deletion. A fallback display must not clear the stored reference.
- Do not snapshot the avatar into rental agreements. It is a mutable display preference, not a contracting identity fact. Replaced/orphaned images use the file service's reference-aware cleanup; this must not change evidence-retention rules or delete a financial/inspection attachment.
- Required tests: optional signup/booking without a photo; fallback/clear semantics; valid upload and EXIF stripping; bad type/size/pixels; ownership/purpose/readiness rejection; private download isolation and no public `/media/` bypass; failure preserving the old reference; safe cleanup; and UI load/error/logout behavior in 06. The old 169-test result does not cover these unbuilt paths.

## Approved handoff to the next session

1. Carry A-01R into 05 slice 1 with private files, and implement the fallback display in 06. Keep the completed 04 code as its audited baseline until then.
2. Keep the existing name/email/phone/language/theme and optional organization name. Add the personal/organization choice and reviewed organization/contact snapshot to the agreement flow in 05, rather than fixing the account to one type.
3. Defer customer city/full address, organization website and additional legal/billing fields until there is an approved use. Add no other profile fields in this review.

**Stop here at the owner's explicit request; stage 05 will start in a new session.** No code, migration, upload/storage change, stage 05 build plan or new test was written or run for this documentation-only handoff. Existing runtime files and tests are compared with the final inventory; the 169-test result remains evidence for the unchanged 04 runtime, not the future avatar. The next session follows the [05 entry/build-plan/review protocol](/home/mohammed/MyFiles/Rentiva/05-backend/BACKEND-PROMPT.md) when the owner requests starting it. [Stage status](STATUS.md) · [Original handoff report](FINAL.md) · [Change record](../../CHANGES-FROM-STARTER.md).

The later stage 04 Git/GitHub publication authorization is recorded in [REPOSITORY.md](REPOSITORY.md). It preserves these accepted decisions and does not implement them or begin 05.
