"""The admin, adjusted for a custom user model.

Subclassing UserAdmin rather than registering plainly is what keeps the
password field out and the password *change form* in: a plain ModelAdmin
shows the hash in a text box, and anything typed there is stored as a hash
of nothing, silently locking the account.
"""

from django import forms
from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import AdminUserCreationForm
from django.contrib.auth.models import Permission
from django.db import transaction
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework_simplejwt.token_blacklist.admin import (
    BlacklistedTokenAdmin,
    OutstandingTokenAdmin,
)
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from config.admin_inspection import ReadOnlyInspectionAdmin

from .models import (
    AuditEvent,
    OperatingState,
    OperatingVersion,
    PolicyVersion,
    Profile,
    StaffAccess,
    StaffInvitation,
    StaffPasskey,
    StaffPasskeyPermit,
    StaffPortalSession,
    User,
)
from .services import revoke_all_tokens
from .validators.user import validate_name, validate_username


def _as_form_error(validator, value):
    """Run an API validator inside a Django form.

    The validators raise DRF's ValidationError, which a form does not
    understand — so an invalid value was a 500 instead of a field error.
    """
    try:
        return validator(value)
    except DRFValidationError as error:
        raise forms.ValidationError(error.detail[0]) from None


class UserCreateForm(AdminUserCreationForm):
    """The admin's "Add user" form, with the fields this model needs.

    AdminUserCreationForm, not UserCreationForm: only the admin's version
    carries the `usable_password` choice, and naming that field on the plain
    form raises FieldError before the page loads.

    Django's add form asks only for username and password, so an account
    created here was saved with an empty email and could never sign in.
    """

    class Meta(AdminUserCreationForm.Meta):
        model = User
        fields = ("email", "username", "first_name", "last_name")

    # The same rules the API applies: the username becomes a public
    # /<username> page, so a reserved word would shadow a real route.
    def clean_username(self):
        return _as_form_error(validate_username, self.cleaned_data["username"])

    def clean_first_name(self):
        return _as_form_error(validate_name, self.cleaned_data["first_name"])

    def clean_last_name(self):
        return _as_form_error(validate_name, self.cleaned_data["last_name"])


class ProfileInline(admin.StackedInline):
    model = Profile
    extra = 0
    can_delete = False
    exclude = ("avatar_file",)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    # Appending, not replacing: replacing drops the permissions and dates
    # sections from the page.
    fieldsets = BaseUserAdmin.fieldsets + (
        ("Extra fields", {"fields": ("pending_email", "is_banned", "closed_at")}),
    )
    actions = ["ban_users", "unban_users"]
    add_form = UserCreateForm
    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": ("email", "username", "first_name", "last_name",
                       "usable_password", "password1", "password2"),
        }),
    )
    list_display = ("id", "email", "username", "is_staff", "is_active",
                    "is_banned", "date_joined")
    list_filter = ("is_staff", "is_active", "is_banned", "date_joined")
    search_fields = ("email", "username", "first_name", "last_name")
    ordering = ("-date_joined",)
    readonly_fields = ("date_joined", "last_login", "created_at", "updated_at", "closed_at")
    inlines = [ProfileInline]

    def has_delete_permission(self, request, obj=None):
        # Maintenance access cannot bypass the future retention workflow.
        return False

    def has_change_permission(self, request, obj=None):
        if obj is not None and obj.closed_at is not None:
            return False
        return super().has_change_permission(request, obj)

    def save_model(self, request, obj, form, change):
        """The Active checkbox and the ban move together.

        is_active=False alone looks like a signup that never opened its
        activation mail, so the account could activate itself again.
        """
        if change and "is_active" in form.changed_data and "is_banned" not in form.changed_data:
            obj.is_banned = not obj.is_active
        super().save_model(request, obj, form, change)

    @admin.action(permissions=["change"], description="Ban selected users")
    @transaction.atomic
    def ban_users(self, request, queryset):
        """Both flags, in one action, and the end of every session.

        `is_active` blocks the sign-in; `is_banned` stops an automatic path
        such as Google undoing it. Setting one alone is the mistake this
        action exists to prevent.
        """
        accounts = list(queryset.filter(closed_at__isnull=True))
        User.objects.filter(pk__in=[user.pk for user in accounts]).update(
            is_banned=True, is_active=False
        )
        for user in accounts:
            revoke_all_tokens(user)
        self.message_user(request, f"{len(accounts)} account(s) banned.")

    @admin.action(permissions=["change"], description="Lift the ban on selected users")
    def unban_users(self, request, queryset):
        """Lifts the ban, and restores only what the ban took away.

        An account that had signed in before was active when banned, so it
        goes back to active. One that never signed in was waiting for its
        activation mail; turning it on here would grant a confirmed status
        nobody proved, so the ban lifts and it stays inactive.
        """
        banned = queryset.filter(closed_at__isnull=True, is_banned=True)
        accounts = User.objects.filter(pk__in=list(banned.values_list("pk", flat=True)))
        lifted = accounts.update(is_banned=False)
        restored = accounts.filter(last_login__isnull=False).update(is_active=True)
        self.message_user(
            request,
            f"{lifted} ban(s) lifted; {restored} account(s) reactivated. "
            f"Accounts that had never signed in stay inactive until they "
            f"confirm their email.",
        )


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    exclude = ("avatar_file",)
    readonly_fields = ("user",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        if obj is not None and obj.user.closed_at is not None:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.user.closed_at is not None:
            return False
        return super().has_delete_permission(request, obj)

    list_display = ("user", "preferred_language", "created_at")
    list_filter = ("preferred_language",)
    search_fields = ("user__email", "user__username")
    # A plain ForeignKey widget loads every user into a <select>: fine at 50
    # accounts, a page that never renders at 50,000.
    raw_id_fields = ("user",)


@admin.register(StaffAccess, StaffInvitation, PolicyVersion, OperatingState, OperatingVersion)
class AccountAdministrationHistory(ReadOnlyInspectionAdmin):
    inspection_note = "Read-only here. Team and Operating Settings workflows record changes."


@admin.register(StaffPasskey)
class StaffPasskeyHistoryAdmin(ReadOnlyInspectionAdmin):
    exclude = ("credential_id", "public_key")
    list_display = ("user", "created_at", "revoked_at")


@admin.register(StaffPasskeyPermit)
class StaffEnrollmentHistoryAdmin(ReadOnlyInspectionAdmin):
    exclude = ("digest",)
    list_display = ("user", "issued_by", "expires_at")


@admin.register(StaffPortalSession)
class StaffPortalSessionHistoryAdmin(ReadOnlyInspectionAdmin):
    exclude = ("challenge", "action")
    list_display = ("user", "verified_at", "expires_at")


@admin.register(AuditEvent)
class AuditEventAdmin(ReadOnlyInspectionAdmin):
    list_display = ("action", "object_ref", "actor", "created_at")
    list_select_related = ("actor",)
    search_fields = ("action", "object_ref", "actor__email")
    inspection_note = "Read-only audit history."


admin.site.register((LogEntry, Permission), ReadOnlyInspectionAdmin)


class TokenHistoryAdmin(ReadOnlyInspectionAdmin):
    has_module_permission = admin.ModelAdmin.has_module_permission
    has_view_permission = admin.ModelAdmin.has_view_permission
    inspection_note = "Read-only session metadata. Token values are private."


admin.site.unregister((OutstandingToken, BlacklistedToken))


@admin.register(OutstandingToken)
class OutstandingSessionAdmin(TokenHistoryAdmin, OutstandingTokenAdmin):
    exclude = ("token",)
    list_display = OutstandingTokenAdmin.list_display


@admin.register(BlacklistedToken)
class RevokedSessionAdmin(TokenHistoryAdmin, BlacklistedTokenAdmin):
    list_display = BlacklistedTokenAdmin.list_display
