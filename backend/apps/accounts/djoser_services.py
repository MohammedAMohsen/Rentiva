"""Persist account mail with its mutation; wake ID-only dispatch after commit.

The PostgreSQL scanner recovers queue loss without repeating credential changes.
"""

from djoser.email import ActivationEmail, PasswordChangedConfirmationEmail, PasswordResetEmail

from apps.notifications.security import record_security


class CeleryActivationEmail(ActivationEmail):
    def send(self, to, *args, **kwargs):
        record_security(self.context["user"].pk, "activation")


class CeleryPasswordResetEmail(PasswordResetEmail):
    def send(self, to, *args, **kwargs):
        record_security(self.context["user"].pk, "reset_password")


class CeleryPasswordChangedEmail(PasswordChangedConfirmationEmail):
    def send(self, to, *args, **kwargs):
        record_security(self.context["user"].pk, "password_changed")
