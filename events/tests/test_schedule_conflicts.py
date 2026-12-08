"""Registering for an event at the same time as another warns first (#222)."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth.models import AnonymousUser
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from events.models import Event, Registration
from events.schedule import describe_conflicts, overlapping_registrations

NYC = ZoneInfo("America/New_York")
SIX_PM = datetime(2099, 3, 14, 18, 0, tzinfo=NYC)


class ScheduleConflictTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.host = User.objects.create_user("planner-host", "ph@example.com")
        cls.member = User.objects.create_user("busy", "busy@example.com")
        cls.planned = cls.make("planned", "Evening Yoga", SIX_PM, hours=2)
        Registration.objects.create(event=cls.planned, user=cls.member)

    @classmethod
    def make(cls, guid, title, start, hours=1, **fields):
        return Event.objects.create(
            guid=Event.HOSTED_GUID_PREFIX + guid,
            host=cls.host,
            title=title,
            content_hash="",
            start_time=start,
            end_time=start + timedelta(hours=hours) if hours is not None else None,
            **fields,
        )

    def clashes(self, event, user=None):
        return overlapping_registrations(user or self.member, event)


class OverlapRuleTests(ScheduleConflictTestCase):
    def test_overlapping_events_clash(self):
        for name, start in (
            ("inside", SIX_PM + timedelta(minutes=30)),
            ("starts-before", SIX_PM - timedelta(minutes=30)),
            ("same-start", SIX_PM),
        ):
            with self.subTest(name=name):
                self.assertEqual(
                    self.clashes(self.make(name, name, start)), [self.planned]
                )

    def test_back_to_back_and_other_days_do_not_clash(self):
        for name, start in (
            ("right-after", SIX_PM + timedelta(hours=2)),
            ("right-before", SIX_PM - timedelta(hours=1)),
            ("next-day", SIX_PM + timedelta(days=1)),
        ):
            with self.subTest(name=name):
                self.assertEqual(self.clashes(self.make(name, name, start)), [])

    def test_events_without_an_end_time(self):
        during = self.make("no-end", "Drop-in", SIX_PM + timedelta(hours=1), None)
        self.assertEqual(self.clashes(during), [self.planned])
        after = self.make("no-end-later", "Late", SIX_PM + timedelta(hours=3), None)
        self.assertEqual(self.clashes(after), [])

    def test_cancelled_events_and_undated_events_do_not_clash(self):
        self.make("cancelled", "Called off", SIX_PM, status=Event.Status.CANCELLED)
        feed_cancelled = Event.objects.create(
            guid="feed-cancelled",
            title="CANCELLED: Park Tour",
            content_hash="c" * 64,
            start_time=SIX_PM,
            end_time=SIX_PM + timedelta(hours=1),
        )
        for event in Event.objects.exclude(pk=self.planned.pk):
            Registration.objects.create(event=event, user=self.member)
        later = self.make("later", "Later", SIX_PM + timedelta(minutes=15))
        self.assertEqual(self.clashes(later), [self.planned])
        self.assertNotIn(feed_cancelled, self.clashes(later))

        undated = self.make("undated", "Some day", SIX_PM)
        undated.start_time = undated.end_time = None
        self.assertEqual(self.clashes(undated), [])

    def test_only_the_members_own_registrations_count(self):
        other = User.objects.create_user("free", "free@example.com")
        clash = self.make("clash", "Clash", SIX_PM)
        self.assertEqual(self.clashes(clash, other), [])
        self.assertEqual(self.clashes(clash, AnonymousUser()), [])

    def test_description_uses_new_york_time(self):
        self.assertEqual(
            describe_conflicts([self.planned]), "Evening Yoga (Mar 14, 6:00 PM)"
        )


class RegisterWarningTests(ScheduleConflictTestCase):
    def setUp(self):
        self.client.force_login(self.member)
        self.clash = self.make("run", "Sunset Run", SIX_PM + timedelta(hours=1))
        self.url = reverse("event_detail", args=[self.clash.pk])
        self.register_url = reverse("event_register", args=[self.clash.pk])

    def test_page_warns_before_registering(self):
        page = self.client.get(self.url)
        self.assertEqual(page.context["schedule_conflicts"], [self.planned])
        self.assertContains(page, "This clashes with your plans.")
        self.assertContains(page, reverse("event_detail", args=[self.planned.pk]))
        self.assertContains(page, "Mar 14, 6:00 PM – 8:00 PM")
        self.assertContains(page, "data-schedule-conflict=")

    def test_no_warning_without_a_clash(self):
        free = self.make("free", "Morning Walk", SIX_PM - timedelta(hours=10))
        page = self.client.get(reverse("event_detail", args=[free.pk]))
        self.assertEqual(page.context["schedule_conflicts"], [])
        self.assertNotContains(page, "This clashes with your plans.")
        self.assertNotContains(page, "data-schedule-conflict=")

    def test_member_can_still_register_and_is_reminded(self):
        response = self.client.post(self.register_url, follow=True)

        self.assertTrue(
            Registration.objects.filter(event=self.clash, user=self.member).exists()
        )
        sent = [str(message) for message in response.context["messages"]]
        self.assertIn("Registered for this event.", sent)
        self.assertIn(
            "Heads up: this overlaps with Evening Yoga (Mar 14, 6:00 PM), "
            "which you're also registered for.",
            sent,
        )

    def test_changing_party_size_does_not_repeat_the_reminder(self):
        self.client.post(self.register_url, follow=True)
        response = self.client.post(self.register_url, {"party_size": 3}, follow=True)
        sent = [str(message) for message in response.context["messages"]]
        self.assertEqual(sent, ["Party size updated to 3."])
        self.assertNotContains(response, "This clashes with your plans.")
