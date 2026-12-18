from django.conf import settings
from django.core import mail
from django.test import TestCase
from django.utils import translation

from apps.accounts import emails, tasks
from apps.accounts.models import Profile, User


class AccountEmailLanguageTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="languages", email="languages@example.com")
        self.user.pending_email = "new@example.com"
        self.user.save(update_fields=["pending_email"])

    def test_all_five_messages_follow_the_account_language(self):
        builders = (
            emails.activation_message,
            emails.reset_password_message,
            emails.password_changed_message,
            emails.change_email_message,
            lambda user: emails.email_change_requested_message(user, "new@example.com"),
        )
        for language, direction in (("ar", "rtl"), ("en", "ltr")):
            self.user.profile.preferred_language = language
            self.user.profile.save(update_fields=["preferred_language"])
            for builder in builders:
                with self.subTest(language=language, builder=builder):
                    text, html = builder(self.user)
                    self.assertIn(settings.SITE_NAME, text)
                    self.assertIn(f'lang="{language}"', html)
                    self.assertIn(f'dir="{direction}"', html)
                    self.assertNotIn("{#", html)
                    self.assertNotIn("{%", html)
                    self.assertEqual(any("\u0600" <= c <= "\u06ff" for c in text), language == "ar")
                    for word in text.split():
                        if word.startswith("http"):
                            self.assertIn(word, html)

    def test_arabic_is_the_default_even_without_a_profile(self):
        Profile.objects.filter(user=self.user).delete()
        self.user.refresh_from_db()
        text, html = emails.activation_message(self.user)
        self.assertIn("أُنشئ", text)
        self.assertIn('dir="rtl"', html)

    def test_rendering_restores_the_workers_previous_language(self):
        with translation.override("en"):
            emails.activation_message(self.user)
            self.assertEqual(translation.get_language(), "en")

    def test_html_escapes_untrusted_account_context(self):
        _, html = emails.email_change_requested_message(self.user, "<script>unsafe</script>")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_tasks_translate_subjects_and_preserve_both_destinations(self):
        tasks.send_email_change_notice(self.user.pk, "old@example.com", "new@example.com")
        tasks.send_change_email(self.user.pk)
        warning, confirmation = mail.outbox[-2:]
        self.assertEqual(warning.to, ["old@example.com"])
        self.assertEqual(confirmation.to, ["new@example.com"])
        self.assertIn("بريد", warning.subject)
        self.assertNotIn("http", warning.body)
        self.assertIn("/confirm-email/", confirmation.body)
        self.assertEqual(warning.alternatives[0].mimetype, "text/html")

    def test_explicit_english_preference_overrides_the_arabic_site_default(self):
        self.user.profile.preferred_language = "en"
        self.user.profile.save(update_fields=["preferred_language"])
        tasks.send_password_changed_email(self.user.pk)
        self.assertEqual(mail.outbox[-1].subject, "Your password was changed")
        self.assertNotIn("http", mail.outbox[-1].body)

    def test_signup_uses_the_visitor_language_for_the_first_activation(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                "/api/v1/auth/users/",
                {
                    "email": "english-signup@example.com",
                    "first_name": "Sample",
                    "last_name": "Customer",
                    "password": "sample-secure-password-345",
                    "re_password": "sample-secure-password-345",
                },
                headers={"Accept-Language": "en"},
            )
        self.assertEqual(response.status_code, 201)
        profile = Profile.objects.get(user__email="english-signup@example.com")
        self.assertEqual(profile.preferred_language, "en")
        self.assertEqual(mail.outbox[-1].subject, "Activate your account")
