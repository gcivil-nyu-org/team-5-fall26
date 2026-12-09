"""Prevent old account information from appearing after logout (#215)."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class PrivateHistoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            "privatehistory", "privatehistory@example.com"
        )

    def test_authenticated_pages_are_not_cached_and_protect_history(self):
        self.client.force_login(self.user)
        for route in (
            "account_settings",
            "delete_account",
            "landing",
            "home",
            "search",
            "my_events",
            "inbox",
            "notifications",
        ):
            with self.subTest(route=route):
                response = self.client.get(reverse(route))
                self.assertEqual(response.status_code, 200)
                cache_control = response.headers["Cache-Control"]
                self.assertIn("no-store", cache_control)
                self.assertIn("no-cache", cache_control)
                self.assertIn("private", cache_control)
                self.assertContains(response, "accounts/private-history.js", count=1)

    def test_logout_removes_access_to_account_settings_and_private_pages(self):
        self.client.force_login(self.user)
        settings_url = reverse("account_settings")
        self.assertContains(self.client.get(settings_url), "privatehistory")
        response = self.client.post(reverse("logout"))
        self.assertRedirects(response, reverse("landing"))
        self.assertNotIn("_auth_user_id", self.client.session)
        for route in ("account_settings", "delete_account", "my_events", "inbox"):
            with self.subTest(route=route):
                url = reverse(route)
                self.assertRedirects(
                    self.client.get(url),
                    f'{reverse("login")}?next={url}',
                    fetch_redirect_response=False,
                )
        self.assertRedirects(
            self.client.post(settings_url, {"display_name": "Changed"}),
            f'{reverse("login")}?next={settings_url}',
            fetch_redirect_response=False,
        )
        self.user.refresh_from_db()
        self.assertNotEqual(self.user.display_name, "Changed")
        for route in ("landing", "home"):
            with self.subTest(route=route):
                page = self.client.get(reverse(route))
                self.assertNotContains(page, "privatehistory")
                self.assertNotContains(page, "accounts/private-history.js")
                self.assertNotContains(page, 'class="account-menu"')
