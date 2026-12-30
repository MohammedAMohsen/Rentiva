"""The user, and everything about them that is not authentication.

Two models on purpose: User holds identity and the fields Django's auth
machinery touches, Profile holds what the interface shows — so the profile
can grow without widening the row every authenticated request loads.

USERNAME_FIELD is the email; username remains an internal compatibility
identifier. It is generated at signup rather than asked for — see services.py.
"""

import uuid

from django.conf import settings
from django.contrib.auth.models import AbstractUser, UserManager
from django.core.exceptions import PermissionDenied
from django.core.validators import RegexValidator
from django.db import models, transaction
from django.db.models.functions import Lower


class CaseInsensitiveUserManager(UserManager):
    """Lowercases the address on every account this manager creates.

    Django's normalize_email only lowercases the domain, so `A@B.com` stayed
    `A@b.com` and one mailbox could hold two accounts. Overriding here covers
    the API, createsuperuser, the admin and scripts.
    """

    @classmethod
    def normalize_email(cls, email):
        return super().normalize_email(email).lower()


class User(AbstractUser):
    # unique is not Django's default here, and it is what makes the address
    # usable as the sign-in credential.
    email = models.EmailField(unique=True)

    # A change of address waits here until confirmed, so a typo cannot lock
    # the owner out and a borrowed session cannot move the account outright.
    #
    # Deliberately NOT unique: that let anyone reserve another person's
    # address for days by asking to move to it and never confirming.
    # confirm_user_email checks again at the last step.
    pending_email = models.EmailField(blank=True, null=True)

    # Without this the address stayed reserved forever, even after the token
    # expired. apps.accounts.tasks.clear_stale_pending_emails clears them.
    pending_email_set_at = models.DateTimeField(blank=True, null=True)

    # Required, unlike Django's defaults.
    first_name = models.CharField(max_length=150, blank=False)
    last_name = models.CharField(max_length=150, blank=False)

    # `is_active=False` means both "has not confirmed their email" and "an
    # administrator shut this down". This field says which, so nothing turns
    # the wrong one back on — the Google path once un-banned a banned account.
    is_banned = models.BooleanField(
        default=False,
        help_text=(
            "Shut down by an administrator. Blocks every way back in, "
            "including Google sign-in."
        ),
    )

    closed_at = models.DateTimeField(null=True, editable=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = "email"
    # What createsuperuser asks for on top of the email and password.
    REQUIRED_FIELDS = ["username"]

    objects = CaseInsensitiveUserManager()

    class Meta:
        # `-id` as a tiebreaker: rows sharing created_at would otherwise
        # appear on two pages of one listing, or on neither.
        ordering = ["-created_at", "-id"]
        constraints = [
            # The database itself refuses a second row differing only in case.
            models.UniqueConstraint(Lower("email"), name="user_email_ci_unique"),
        ]

    @property
    def is_disabled(self):
        """Switched off on purpose, unlike a signup still waiting for its mail.

        An inactive account that has signed in before was active once, so
        somebody turned it off; no activation path may turn it back on.
        """
        return bool(
            self.is_banned or self.closed_at or (not self.is_active and self.last_login)
        )

    @transaction.atomic
    def save(self, *args, **kwargs):
        """A banned account cannot be active, and its sessions end.

        `is_banned` is also a checkbox on the admin edit page, and ticking it
        there left `is_active` alone — the account kept working. update_fields
        has to grow to match, or the change is computed and never written.
        """
        stored = User.objects.select_for_update(no_key=True).filter(pk=self.pk).values(
            "closed_at", "is_banned"
        ).first()
        if stored and stored["closed_at"]:
            raise PermissionDenied("A closed account cannot be modified or reopened.")
        if (self.is_banned or self.closed_at) and self.is_active:
            self.is_active = False
            update_fields = kwargs.get("update_fields")
            if update_fields is not None and "is_active" not in update_fields:
                kwargs["update_fields"] = [*update_fields, "is_active"]
        super().save(*args, **kwargs)
        if stored and self.is_banned and not stored["is_banned"]:
            from .services import revoke_all_tokens

            # Lifting the ban later must not revive a stolen session.
            revoke_all_tokens(self)

    def __str__(self):
        return self.email


class Profile(models.Model):
    """Private rental contact information and account preferences."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    phone = models.CharField(
        max_length=16, blank=True,
        validators=[RegexValidator(
            r"^\+[1-9][0-9]{6,14}$", "Use international format, e.g. +970599000000."
        )],
    )
    organization_name = models.CharField(max_length=200, blank=True)
    preferred_language = models.CharField(
        max_length=2, blank=True, choices=[("ar", "Arabic"), ("en", "English")]
    )
    theme = models.CharField(
        max_length=6, choices=[("system", "System"), ("light", "Light"), ("dark", "Dark")],
        default="system",
    )
    avatar_file = models.ForeignKey(
        "files.FileObject", null=True, blank=True, on_delete=models.PROTECT,
        related_name="avatar_profiles",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        # Nothing lists profiles today, but an unordered queryset pages
        # non-deterministically the moment something does.
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return self.user.email


class StaffAccess(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    grants = models.JSONField(default=list)
    # The last time a manager took a grant away. Older invitations are void,
    # whatever address the person had then or has now.
    withdrawn_at = models.DateTimeField(null=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-id"]


class StaffInvitation(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    email = models.EmailField()
    grants = models.JSONField(default=list)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="staff_invitations_sent",
    )
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT,
        related_name="staff_invitations_accepted",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(db_index=True)
    accepted_at = models.DateTimeField(null=True)
    revoked_at = models.DateTimeField(null=True)
    sent_at = models.DateTimeField(null=True)
    delivery_state = models.CharField(max_length=16, default="pending")

    class Meta:
        ordering = ["-created_at", "-id"]


class PolicyVersion(models.Model):
    terms = models.JSONField()
    published_at = models.DateTimeField(auto_now_add=True)


class OperatingVersion(models.Model):
    policy = models.ForeignKey(PolicyVersion, null=True, on_delete=models.PROTECT)
    configuration = models.JSONField(default=dict)
    commercial_enabled = models.BooleanField(default=False)
    policy_approved = models.BooleanField(default=False, editable=False)
    gateway_state = models.CharField(max_length=16, default="disabled", editable=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]


class OperatingState(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    active_version = models.ForeignKey(
        OperatingVersion, null=True, on_delete=models.PROTECT, related_name="+",
    )

    class Meta:
        ordering = ["id"]
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name="one_operating_state")]


class AuditEvent(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    action = models.CharField(max_length=80)
    object_ref = models.CharField(max_length=80)
    changes = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["object_ref", "created_at"])]


class StaffPasskey(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    credential_id = models.BinaryField(unique=True, editable=False)
    public_key = models.BinaryField(editable=False)
    sign_count = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True)


class StaffPortalSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    expires_at = models.DateTimeField()
    verified_at = models.DateTimeField(null=True)
    last_activity_at = models.DateTimeField(null=True)
    challenge = models.JSONField(default=dict)
    action = models.JSONField(default=dict)


class StaffPasskeyPermit(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+",
    )
    digest = models.CharField(max_length=64, editable=False)
    expires_at = models.DateTimeField()
