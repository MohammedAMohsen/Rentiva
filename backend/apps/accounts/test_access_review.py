"""Defects found in the slice 4 review. See docs/backend/REVIEW.md."""

from unittest.mock import patch

from django.contrib import admin
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from .emails import build_user_token
from .google_auth import get_or_create_user_from_google
from .models import StaffAccess, StaffInvitation, User
from .staff_services import (
    accept_invitation,
    invitation_reference,
    invite_staff,
    set_staff_grants,
)

PASSWORD = "Str0ng-pass-1"


class ReviewCase(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username="ahmed", email="ahmed@example.test", password=PASSWORD,
        )
        self.client = APIClient(raise_request_exception=False)


class LoginHasOneDoorTests(ReviewCase):
    """djoser's own JWT patterns have no `$` and an optional slash."""

    def test_near_misses_of_the_login_and_refresh_paths_do_not_exist(self):
        for path in ("jwt/create", "jwt/createX", "jwt/create/x", "jwt/refresh", "jwt/refreshX"):
            with self.subTest(path=path):
                response = self.client.post(
                    f"/api/v1/auth/{path}",
                    {"email": self.user.email, "password": PASSWORD},
                    format="json",
                )
                # 301 is APPEND_SLASH pointing at the protected path.
                self.assertIn(response.status_code, (301, 404))

    def test_the_documented_verify_endpoint_remains(self):
        token = str(RefreshToken.for_user(self.user).access_token)
        response = self.client.post("/api/v1/auth/jwt/verify/", {"token": token}, format="json")
        self.assertEqual(response.status_code, 200)


class AccountUpdateTests(ReviewCase):
    def test_a_username_taken_in_another_case_is_a_field_error(self):
        other = User.objects.create_user(username="other", email="other@example.test")
        self.client.force_authenticate(other)
        response = self.client.patch(
            "/api/v1/auth/users/me/", {"username": "Ahmed"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("username", response.data)

    def test_my_own_username_in_another_case_is_accepted(self):
        self.client.force_authenticate(self.user)
        response = self.client.patch(
            "/api/v1/auth/users/me/", {"username": "Ahmed"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["username"], "ahmed")

    def confirm_email(self):
        uid, token = build_user_token(self.user, "confirm_email")
        return self.client.post(
            "/api/v1/auth/users/confirm-email-change/",
            {"uid": uid, "token": token},
            format="json",
        )

    def test_a_banned_account_cannot_move_its_address(self):
        self.user.pending_email = "new@example.test"
        self.user.is_banned = True
        self.user.save()
        self.assertEqual(self.confirm_email().status_code, 400)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "ahmed@example.test")

    def test_an_address_taken_between_the_check_and_the_write_is_a_400(self):
        self.user.pending_email = "new@example.test"
        self.user.save()
        User.objects.create_user(username="fast", email="new@example.test")
        with patch("django.db.models.query.QuerySet.exists", return_value=False):
            self.assertEqual(self.confirm_email().status_code, 400)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "ahmed@example.test")

    def test_two_first_google_sign_ins_share_one_account(self):
        existing = User.objects.create_user(username="racer", email="racer@gmail.com")
        with patch("django.db.models.query.QuerySet.exists", return_value=False):
            user = get_or_create_user_from_google({"email": "racer@gmail.com"})
        self.assertEqual(user.pk, existing.pk)


class WithdrawnAccessStaysWithdrawnTests(ReviewCase):
    def setUp(self):
        super().setUp()
        self.manager = User.objects.create_user(username="manager", email="manager@example.test")
        StaffAccess.objects.filter(user=self.manager).update(grants=["team.manage"])

    def join(self, grants):
        invitation = invite_staff(self.manager, self.user.email, grants)
        accept_invitation(self.user, invitation_reference(invitation))
        return invitation

    def grants(self):
        return StaffAccess.objects.get(user=self.user).grants

    def test_a_second_invitation_cannot_bring_withdrawn_grants_back(self):
        second = invite_staff(self.manager, self.user.email, ["finance"])
        self.join(["finance"])
        set_staff_grants(self.manager, self.user.pk, [])
        self.client.force_authenticate(self.user)
        response = self.client.post(
            "/api/v1/staff/team/invitations/accept/",
            {"reference": invitation_reference(second)},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.grants(), [])

    def test_moving_the_address_away_and_back_does_not_save_an_invitation(self):
        second = invite_staff(self.manager, self.user.email, ["finance"])
        self.join(["finance"])
        User.objects.filter(pk=self.user.pk).update(email="moved@example.test")
        set_staff_grants(self.manager, self.user.pk, [])
        User.objects.filter(pk=self.user.pk).update(email=second.email)
        self.client.force_authenticate(self.user)
        response = self.client.post(
            "/api/v1/staff/team/invitations/accept/",
            {"reference": invitation_reference(second)},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.grants(), [])

    def change_address(self, email):
        self.client.force_authenticate(self.user)
        response = self.client.post(
            "/api/v1/auth/users/change-email/",
            {"email": email, "current_password": PASSWORD},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        uid, token = build_user_token(self.user, "confirm_email")
        response = self.client.post(
            "/api/v1/auth/users/confirm-email-change/", {"uid": uid, "token": token}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()

    def test_a_new_account_at_a_former_address_cannot_use_an_old_invitation(self):
        first, middle = self.user.email, "middle@example.test"
        self.join(["finance"])
        pending = [invite_staff(self.manager, email, ["finance"]) for email in (first, middle)]
        # The middle address accepted nothing; only the change itself records it.
        self.change_address(middle)
        self.change_address("last@example.test")
        set_staff_grants(self.manager, self.user.pk, [])
        for invitation in pending:
            again = User.objects.create_user(
                username=f"again{invitation.pk}", email=invitation.email
            )
            self.client.force_authenticate(again)
            response = self.client.post(
                "/api/v1/staff/team/invitations/accept/",
                {"reference": invitation_reference(invitation)},
                format="json",
            )
            self.assertEqual(response.status_code, 400)
            self.assertEqual(StaffAccess.objects.get(user=again).grants, [])

    def test_only_a_reduction_cancels_and_only_that_persons_invitations(self):
        self.join(["finance"])
        mine = invite_staff(self.manager, self.user.email, ["support"])
        other = invite_staff(self.manager, "someone@example.test", ["support"])
        set_staff_grants(self.manager, self.user.pk, ["finance", "operations"])
        self.assertIsNone(StaffInvitation.objects.get(pk=mine.pk).revoked_at)
        set_staff_grants(self.manager, self.user.pk, ["finance"])
        self.assertIsNotNone(StaffInvitation.objects.get(pk=mine.pk).revoked_at)
        self.assertIsNone(StaffInvitation.objects.get(pk=other.pk).revoked_at)

    def test_a_new_invitation_after_the_withdrawal_still_works(self):
        self.join(["finance"])
        set_staff_grants(self.manager, self.user.pk, [])
        self.join(["support"])
        self.assertEqual(self.grants(), ["support"])

    def test_revoking_an_accepted_invitation_says_the_grants_remain(self):
        invitation = self.join(["finance"])
        self.client.force_authenticate(self.manager)
        response = self.client.post(
            f"/api/v1/staff/team/invitations/{invitation.public_id}/revoke/"
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "invitation_accepted")
        self.assertIsNone(StaffInvitation.objects.get(pk=invitation.pk).revoked_at)

    def test_a_manager_cannot_read_or_promote_an_account_outside_the_team(self):
        self.client.force_authenticate(self.manager)
        missing = self.client.put(
            "/api/v1/staff/team/999999/grants/", {"grants": []}, format="json"
        )
        for grants in ([], ["finance"]):
            response = self.client.put(
                f"/api/v1/staff/team/{self.user.pk}/grants/", {"grants": grants}, format="json"
            )
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.data, missing.data)
        self.assertEqual(self.grants(), [])

    def test_the_first_manager_can_still_be_created_from_an_ordinary_account(self):
        StaffAccess.objects.update(grants=[])
        call_command("bootstrap_manager", email=self.user.email, verbosity=0)
        self.assertIn("team.manage", self.grants())


class DisabledAccountTests(ReviewCase):
    """is_active switched off in the admin, without a ban, after the account was used."""

    def setUp(self):
        super().setUp()
        self.user.last_login = timezone.now()
        self.user.is_active = False
        self.user.save()

    def login(self, email, password):
        return self.client.post(
            "/api/v1/auth/jwt/create/", {"email": email, "password": password}, format="json"
        )

    def test_it_receives_no_activation_link(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                "/api/v1/auth/users/resend_activation/", {"email": self.user.email}, format="json"
            )
        self.assertEqual(response.status_code, 204)
        self.assertEqual(mail.outbox, [])

    def test_an_activation_link_does_not_reopen_it(self):
        uid, token = build_user_token(self.user, "activate")
        response = self.client.post(
            "/api/v1/auth/users/activation/", {"uid": uid, "token": token}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)

    def test_only_the_right_password_reveals_that_it_is_disabled(self):
        response = self.login(self.user.email, PASSWORD)
        self.assertEqual((response.status_code, response.data["code"]), (403, "account_disabled"))
        wrong = self.login(self.user.email, "wrong")
        unknown = self.login("nobody@example.test", "wrong")
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual((wrong.status_code, wrong.data), (unknown.status_code, unknown.data))

    def test_a_signup_that_never_signed_in_is_still_told_to_activate(self):
        User.objects.filter(pk=self.user.pk).update(last_login=None)
        response = self.login(self.user.email, PASSWORD)
        self.assertEqual(response.data["code"], "account_inactive")


class BanEndsSessionsTests(ReviewCase):
    def setUp(self):
        super().setUp()
        self.user.last_login = timezone.now()
        self.user.save()
        self.refresh = str(RefreshToken.for_user(self.user))
        self.admin = admin.site._registry[User]

    def assert_session_is_dead_after_unban(self):
        with patch.object(self.admin, "message_user"):
            self.admin.unban_users(None, User.objects.filter(pk=self.user.pk))
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)
        self.client.cookies["rentiva_refresh"] = self.refresh
        response = self.client.post("/api/v1/auth/jwt/refresh/", {}, format="json")
        self.assertEqual(response.status_code, 401)

    def test_the_ban_action_ends_them(self):
        with patch.object(self.admin, "message_user"):
            self.admin.ban_users(None, User.objects.filter(pk=self.user.pk))
        self.assert_session_is_dead_after_unban()

    def test_the_checkbox_on_the_edit_page_ends_them(self):
        self.user.is_banned = True
        self.user.save()
        self.assert_session_is_dead_after_unban()


class PasswordGuessingTests(ReviewCase):
    def test_changing_the_password_uses_the_tight_budget(self):
        self.client.force_authenticate(self.user)
        codes = [
            self.client.post(
                "/api/v1/auth/users/set_password/",
                {"current_password": "x", "new_password": "x", "re_new_password": "x"},
                format="json",
            ).status_code
            for _ in range(11)
        ]
        self.assertEqual(codes, [400] * 10 + [429])


class AdminActiveCheckboxTests(ReviewCase):
    """Switching an account off in the admin must hold even before its first sign-in."""

    def setUp(self):
        super().setUp()
        owner = User.objects.create_superuser(
            username="owner", email="owner@example.test", password=PASSWORD
        )
        self.client.force_login(owner)
        self.path = reverse("admin:accounts_user_change", args=[self.user.pk])

    def submit(self, **changes):
        form = self.client.get(self.path).context["adminform"].form
        data = {
            "username": "ahmed", "email": self.user.email, "first_name": "Ahmed",
            "last_name": "Ali", "pending_email": "",
            "profile-TOTAL_FORMS": 1, "profile-INITIAL_FORMS": 1,
            "profile-0-id": self.user.profile.pk, "profile-0-user": self.user.pk,
            "profile-0-theme": "system",
        }
        flags = {name: form.initial[name] for name in ("is_active", "is_banned")} | changes
        data |= {name: "on" for name, value in flags.items() if value}
        response = self.client.post(self.path, data)
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()

    def test_an_unused_account_switched_off_cannot_reopen_itself(self):
        uid, token = build_user_token(self.user, "activate")
        self.submit(is_active=False)
        response = self.client.post(
            "/api/v1/auth/users/activation/", {"uid": uid, "token": token}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        get_or_create_user_from_google({"email": self.user.email})
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)

    def test_ticking_active_again_opens_it(self):
        self.submit(is_active=False)
        self.submit(is_active=True)
        self.assertTrue(self.user.is_active)
        self.assertFalse(self.user.is_banned)

    def test_an_explicit_ban_still_works_from_the_same_form(self):
        self.submit(is_banned=True)
        self.assertTrue(self.user.is_banned)
        self.assertFalse(self.user.is_active)

    def test_lifting_bans_leaves_accounts_that_were_not_banned(self):
        User.objects.filter(pk=self.user.pk).update(is_active=False, last_login=timezone.now())
        model_admin = admin.site._registry[User]
        with patch.object(model_admin, "message_user"):
            model_admin.unban_users(None, User.objects.filter(pk=self.user.pk))
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_active)
