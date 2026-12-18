"""Contract for the locally approved UX-BRAND-003 mail asset."""
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.staticfiles import finders
from django.template.loader import render_to_string
from django.test import SimpleTestCase, override_settings
from PIL import Image

from apps.accounts import emails
from apps.accounts.models import Profile, User
from apps.accounts.staff_emails import invitation_message

from .branding import LOGO_ID, BrandedEmail


class BrandEmailContractTests(SimpleTestCase):
    @override_settings(
        DOMAIN="preview.example.test",
        NOTIFICATION_LOGO_URL="https://preview.example.test/static/brand/rentiva-logo-light.png",
        LANGUAGE_CODE="ar",
    )
    def test_account_email_embeds_the_logo_and_keeps_a_plain_text_part(self):
        user = User(pk=1, username="preview", email="preview@example.test", is_active=False)
        Profile(user=user, preferred_language="ar")
        text, html = emails.activation_message(user)
        email = BrandedEmail("Rentiva", text, "rentiva@example.test", [user.email])
        email.attach_alternative(html, "text/html")
        message = email.message()
        self.assertEqual(message.get_content_type(), "multipart/alternative")
        plain, related = tuple(message.iter_parts())
        self.assertEqual(plain.get_content_type(), "text/plain")
        self.assertIn("/activate/", plain.get_content())
        self.assertEqual(related.get_content_type(), "multipart/related")
        html_part, logo = tuple(related.iter_parts())
        self.assertIn(f'src="cid:{LOGO_ID}"', html_part.get_content())
        self.assertEqual(logo.get_content_type(), "image/png")
        self.assertEqual(logo["Content-ID"], f"<{LOGO_ID}>")
        self.assertEqual(logo.get_content_disposition(), "inline")
        with Image.open(BytesIO(logo.get_content())) as image:
            self.assertEqual(image.mode, "RGB")
            self.assertEqual(image.size, (320, 100))
            self.assertEqual(image.getpixel((0, 0)), (237, 240, 244))
            self.assertIn((25, 36, 59), image.getdata())
        self.assertIn('name="color-scheme" content="light dark"', html_part.get_content())

    def test_static_logo_keeps_approved_palette_dimensions_and_transparency(self):
        matches = finders.find("brand/rentiva-logo-light.png", find_all=True)
        self.assertEqual(len(matches), 1)
        self.assertEqual(
            Path(matches[0]).parts[-4:],
            ("notifications", "static", "brand", "rentiva-logo-light.png"),
        )
        with Image.open(matches[0]) as image:
            self.assertEqual(image.size, (2400, 760))
            self.assertEqual(image.mode, "RGBA")
            alpha = image.getchannel("A")
            self.assertEqual(alpha.getextrema(), (0, 255))
            self.assertEqual(alpha.getbbox(), (327, 214, 2081, 554))
            colors = {color for _, color in image.getcolors(image.width * image.height)}
            self.assertIn((25, 36, 59, 255), colors)  # #19243B
            self.assertIn((255, 89, 46, 255), colors)  # #FF592E, right face only
            self.assertNotIn((18, 60, 60, 255), colors)
            self.assertNotIn((8, 121, 109, 255), colors)

    def test_account_and_invitation_mail_keep_logo_override_and_direction(self):
        url = "https://brand.example.invalid/static/brand/rentiva-logo-light.png"
        for locale, direction, title_edge in (("ar", "rtl", "right"), ("en", "ltr", "left")):
            with self.subTest(locale=locale), override_settings(
                NOTIFICATION_LOGO_URL=url, LANGUAGE_CODE=locale,
            ):
                user = User(
                    pk=1, username="brand-preview", email="brand@example.test",
                    pending_email="next@example.test", password="!disabled", is_active=False,
                )
                Profile(user=user, preferred_language=locale)
                messages = [
                    emails.activation_message(user),
                    emails.reset_password_message(user),
                    emails.password_changed_message(user),
                    emails.email_change_requested_message(user, "next@example.test"),
                    emails.change_email_message(user),
                ]
                with patch("apps.accounts.staff_emails.User.objects.filter") as query:
                    query.return_value.select_related.return_value.first.return_value = user
                    _, text, html = invitation_message(
                        SimpleNamespace(email=user.email), "synthetic-reference",
                    )
                    messages.append((text, html))
                for text, html in messages:
                    self.assertTrue(text.strip())
                    self.assertIn(f'lang="{locale}" dir="{direction}"', html)
                    self.assertIn(f'src="{url}" alt="Rentiva" width="160"', html)
                    self.assertIn(f"border-{title_edge}:3px solid #ff704c;", html)

    def test_missing_logo_keeps_site_name_fallback(self):
        for locale, direction in (("ar", "rtl"), ("en", "ltr")):
            with self.subTest(locale=locale):
                html = render_to_string("emails/base.html", {
                    "logo_url": "", "site_name": "Rentiva", "lang": locale, "dir": direction,
                })
                self.assertNotIn("<img", html)
                self.assertIn("Rentiva", html)
                self.assertIn(f'lang="{locale}" dir="{direction}"', html)
