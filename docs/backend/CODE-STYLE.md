# Backend code style

Approved by the owner on 2026-11-08. Examples are extracts from the four inspected local projects.

## Patterns to keep

| Rule | Example from the existing code | Source |
|---|---|---|
| Choose permissions by action through DRF hooks. | `permission_classes = [IsAuthenticated, IsAuthor]` | [StoryHub views:52](/home/mohammed/MyFiles/Projects/Django/StoryHub/backend/apps/stories/views.py:52) |
| Separate read/write serializers; declare fields. | `return StorySerializer`; `fields = ("first_name", "last_name", "email", "password")` | [StoryHub views:55](/home/mohammed/MyFiles/Projects/Django/StoryHub/backend/apps/stories/views.py:55), [Starter serializers:50](/home/mohammed/MyFiles/Projects/Django/DjangoStarter/backend/apps/accounts/serializers.py:50) |
| Set ownership server-side; filter private reads visibly. | `serializer.save(author=self.request.user)`; `return queryset.filter(user=self.request.user)` | [StoryHub views:60](/home/mohammed/MyFiles/Projects/Django/StoryHub/backend/apps/stories/views.py:60), [DRF_Core views:111](/home/mohammed/MyFiles/Projects/Django/DRF_Core/api/views.py:111) |
| Name a repeated visibility rule once. | `return queryset.visible_to(user)` | [StoryHub views:91](/home/mohammed/MyFiles/Projects/Django/StoryHub/backend/apps/stories/views.py:91), [queryset:119](/home/mohammed/MyFiles/Projects/Django/StoryHub/backend/apps/stories/models.py:119) |
| Load relations/aggregates with the queryset. | `.select_related('author__profile', 'category')`; `.prefetch_related('tags')` | [StoryHub views:76](/home/mohammed/MyFiles/Projects/Django/StoryHub/backend/apps/stories/views.py:76) |
| Use plain services and field validators. | `def build_email_change_confirmation_link(user):`; `def validate_email(value):` | [djoser_advanced services:7](/home/mohammed/MyFiles/Projects/Django/djoser_advanced/accounts/services.py:7), [validator:28](/home/mohammed/MyFiles/Projects/Django/djoser_advanced/accounts/validators/user.py:28) |
| Queue IDs after commit; keep signals for housekeeping. | `transaction.on_commit(lambda: send_change_email.delay(user.pk))`; `cache.delete("categories")` | [StoryHub service:49](/home/mohammed/MyFiles/Projects/Django/StoryHub/backend/apps/accounts/services.py:49), [signal:9](/home/mohammed/MyFiles/Projects/Django/StoryHub/backend/apps/stories/signals.py:9) |
| Declare filters and throttle scopes. | `filterset_class = ProductFilter`; `throttle_scope = 'products'` | [DRF_Core views:32](/home/mohammed/MyFiles/Projects/Django/DRF_Core/api/views.py:32) |
| Explain the reason for security/race handling. | `# Only swallow the collision we expected; a duplicate email must` / `# not be hidden.` | [Starter service:67](/home/mohammed/MyFiles/Projects/Django/DjangoStarter/backend/apps/accounts/services.py:67) |
| Order paginated rows deterministically. | `ordering = ["-created_at", "-id"]` | [Starter model:75](/home/mohammed/MyFiles/Projects/Django/DjangoStarter/backend/apps/accounts/models.py:75) |

Apply Rentiva's contracts when examples differ: paginate lists, keep avatars private, exclude private caching and persist delivery intent. Follow `DRF_Core/api.http`'s short ordered requests, using credential/token placeholders.

## Rules for Rentiva

- Separate files by responsibility; split large ones by meaning. Keep existing settings/tooling. Use short functions and clear English verbs.
- DRF hooks first. No new base classes, mixins, managers, decorators or dynamic dispatch without architecture support/owner approval. A visibility helper needs a real repeated rule.
- Filter before counts/pagination/serialization. Separate customer/operations/support/finance output. Recheck grants inside sensitive services, including internal callers; `is_staff` grants no domain access.
- Domain transitions live in `services.py`: explicit `atomic()`, approved lock order, bound SQL parameters where needed. Comments explain security/concurrency reasons.
- Money uses integer minor units; agreements are immutable revisions. Server-owned values are read-only. Use `settings.AUTH_USER_MODEL` across apps and protect history from cascading deletion.
- Declare permissions/throttles/pagination/relations. Actions accept `**kwargs`. Register `apps.X`, settings, `api_patterns` and reserved route roots correctly.
- Reuse image guards and unified private files. Admin/background paths perform the same ownership/purpose checks. Preserve migrations 0001–0007.
- Isolation tests first; real PostgreSQL connections for races, `assertNumQueries` for important reads. Keep security assertions, CI and both Axes modes.
- Plain English comments/docs; explain non-obvious reasons. Avoid banners, repetition, marketing and automatic long docstrings. Authorized commits use short imperative subjects.

## New work, written in the same style

These needs are not established by the inspected samples; this describes new work for Rentiva, not the owner's full experience.

| Need | Approach |
|---|---|
| Last unit/balance | Plain services, ordered locks/rechecks, exclusion constraint and a short race comment. |
| Source-backed money/agreements | Named allocation/preview functions, immutable revisions and explicit source links. |
| A-01R/private files | Shared `files` lifecycle; account service links a ready owned avatar-purpose file. |
| Durable delivery | Event/inbox/delivery in the transaction; ID-only workers and PostgreSQL recovery scanner. |
| Assistant | Read-only catalog adapter; server validates output, customer applies through cart API. |

The [plan](BUILD-PLAN.md) supplies tests/tool cards; [ACCOUNT-REVIEW](../starter/ACCOUNT-REVIEW.md) controls avatar/organization behavior. Preserve safety, then make its implementation clear.
