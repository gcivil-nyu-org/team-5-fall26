"""Regression tests for stale registration state on history navigation (#221)."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from events.models import Event


class RegistrationHistoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user_model = get_user_model()
        cls.host = user_model.objects.create_user("historyhost", "host@example.com")
        cls.viewer = user_model.objects.create_user(
            "historyviewer", "viewer@example.com"
        )
        start = timezone.now() + timedelta(days=2)
        cls.event = Event.objects.create(
            guid=Event.HOSTED_GUID_PREFIX + "history",
            title="Community Yoga",
            host=cls.host,
            start_time=start,
            end_time=start + timedelta(hours=1),
        )

    def setUp(self):
        self.client.force_login(self.viewer)

    def test_registration_pages_prevent_stale_http_cache_and_refresh_history(self):
        urls = (
            reverse("landing"),
            reverse("search"),
            reverse("my_events"),
            reverse("archived_events"),
            reverse("event_detail", args=[self.event.pk]),
        )
        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertIn("no-store", response.headers["Cache-Control"])
                self.assertIn("no-cache", response.headers["Cache-Control"])
                self.assertContains(response, "events/refresh-history.js", count=1)

    def test_fresh_home_and_search_show_registration_and_cancellation(self):
        detail = reverse("event_detail", args=[self.event.pk])
        register = reverse("event_register", args=[self.event.pk])
        cancel = reverse("event_cancel_registration", args=[self.event.pk])
        pages = (
            reverse("landing"),
            reverse("search") + "?q=Community+Yoga",
        )
        register_link = f'href="{detail}#register"'
        cancel_action = f'action="{cancel}"'

        for url in pages:
            with self.subTest(url=url):
                initial = self.client.get(url)
                self.assertContains(initial, register_link)
                self.assertNotContains(initial, cancel_action)

        self.client.post(register)
        for url in pages:
            with self.subTest(url=url):
                registered = self.client.get(url)
                self.assertContains(registered, cancel_action)
                self.assertNotContains(registered, register_link)

        self.client.post(cancel)
        for url in pages:
            with self.subTest(url=url):
                cancelled = self.client.get(url)
                self.assertContains(cancelled, register_link)
                self.assertNotContains(cancelled, cancel_action)
