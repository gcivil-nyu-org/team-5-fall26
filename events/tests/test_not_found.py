"""Tests for the site's custom not-found page (#244)."""

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse


@override_settings(DEBUG=False)
class NotFoundPageTests(TestCase):
    def assert_not_found_page(self, response):
        self.assertTemplateUsed(response, "404.html")
        self.assertContains(response, "<h1>Page not found</h1>", status_code=404)
        self.assertContains(response, 'class="topbar site-header"', status_code=404)
        self.assertContains(response, 'class="site-footer"', status_code=404)
        self.assertContains(
            response,
            f'href="{reverse("landing")}">Back to home</a>',
            status_code=404,
        )
        self.assertContains(
            response,
            f'href="{reverse("search")}">Search events</a>',
            status_code=404,
        )

    def test_missing_url(self):
        self.assert_not_found_page(self.client.get("/this-page-does-not-exist/"))

    def test_invalid_search_pages(self):
        for page in ("0", "-1", "abc", "99999999999999999999"):
            with self.subTest(page=page):
                response = self.client.get(reverse("search"), {"page": page})
                self.assert_not_found_page(response)

    def test_missing_event_for_signed_in_user(self):
        user = get_user_model().objects.create_user(
            username="lostvisitor", email="lost@example.com", password="pass12345"
        )
        self.client.force_login(user)
        response = self.client.get(reverse("event_detail", args=[999999]))
        self.assert_not_found_page(response)
        self.assertContains(response, "My events", status_code=404)
