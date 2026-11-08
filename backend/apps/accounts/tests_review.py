from django.test import TestCase

from .access import MANAGER_GRANTS
from .models import StaffAccess, User
from .staff_services import accept_invitation, invitation_reference, invite_staff


class ReviewInvitationEmailTests(TestCase):
    def setUp(self):
        self.manager = User.objects.create_user(
            username="reviewmanager", email="manager@example.test",
        )
        self.recipient = User.objects.create_user(
            username="reviewrecipient", email="staff@example.test",
        )
        StaffAccess.objects.filter(user=self.manager).update(grants=list(MANAGER_GRANTS))
        # User.save() permits this value, including existing-account maintenance.
        self.recipient.email = "Staff@Example.Test"
        self.recipient.save(update_fields=["email"])

    def test_invitation_email_matching_keeps_case_insensitive_account_contract(self):
        invitation = invite_staff(self.manager, self.recipient.email, ["support"])
        access = accept_invitation(self.recipient, invitation_reference(invitation))
        self.assertEqual(access.grants, ["support"])

    def test_mixed_case_recipient_keeps_the_existing_language_preference(self):
        from .staff_emails import invitation_message

        self.recipient.profile.preferred_language = "en"
        self.recipient.profile.save(update_fields=["preferred_language"])
        invitation = invite_staff(self.manager, self.recipient.email, ["support"])
        subject, _, html = invitation_message(invitation, "review-reference")
        self.assertIn("invitation", subject)
        self.assertIn('lang="en"', html)
