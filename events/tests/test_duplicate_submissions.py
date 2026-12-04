"""Tests that a double submit posts one comment or reply, not two (#217)."""

from datetime import timedelta

from django.contrib.messages import get_messages
from django.urls import reverse
from django.utils import timezone

from events.community_views import DUPLICATE_WINDOW
from events.models import EventPost, EventReply, Notification
from events.tests.test_community_views import CommunityViewTestBase, make_event


def messages_for(response):
    """Return the flash messages queued by a response as plain strings."""
    return [str(message) for message in get_messages(response.wsgi_request)]


class DuplicateCommentTests(CommunityViewTestBase):
    """A repeated comment from the same person shows up only once."""

    def post_comment(self, body="Looking forward to it!", event=None):
        event = event or self.event
        return self.client.post(
            reverse("create_event_post", args=[event.pk]),
            {"body": body},
        )

    def test_double_submit_creates_one_comment(self):
        first = self.post_comment()
        second = self.post_comment()

        self.assertRedirects(first, self.detail_url())
        self.assertRedirects(second, self.detail_url())
        self.assertEqual(EventPost.objects.count(), 1)
        # One confirmation for the one comment, not a second toast.
        self.assertEqual(messages_for(second), ["Comment posted."])

    def test_many_rapid_submits_still_create_one_comment(self):
        for _ in range(5):
            self.post_comment()

        self.assertEqual(EventPost.objects.count(), 1)

    def test_whitespace_differences_count_as_the_same_comment(self):
        self.post_comment("Hello there")
        self.post_comment("  Hello there  ")

        self.assertEqual(EventPost.objects.count(), 1)

    def test_same_text_is_allowed_again_after_the_window(self):
        self.post_comment()
        EventPost.objects.update(
            created_at=timezone.now() - DUPLICATE_WINDOW - timedelta(seconds=1)
        )

        self.post_comment()

        self.assertEqual(EventPost.objects.count(), 2)

    def test_different_text_is_a_new_comment(self):
        self.post_comment("First thought")
        self.post_comment("Second thought")

        self.assertEqual(EventPost.objects.count(), 2)

    def test_same_text_on_another_event_is_a_new_comment(self):
        other_event = make_event(guid="community-2", title="Other Event")

        self.post_comment()
        self.post_comment(event=other_event)

        self.assertEqual(EventPost.objects.count(), 2)

    def test_same_text_from_another_person_is_a_new_comment(self):
        self.post_comment()
        self.client.force_login(self.bob)
        self.post_comment()

        self.assertEqual(EventPost.objects.count(), 2)

    def test_first_submit_reports_success(self):
        response = self.post_comment()

        self.assertEqual(messages_for(response), ["Comment posted."])


class DuplicateReplyTests(CommunityViewTestBase):
    """A repeated reply from the same person shows up only once."""

    def setUp(self):
        super().setUp()
        self.post = EventPost.objects.create(
            event=self.event,
            author=self.bob,
            body="What should I bring?",
        )

    def post_reply(self, body="Bring a yoga mat.", post=None):
        post = post or self.post
        return self.client.post(
            reverse("create_event_reply", args=[post.pk]),
            {"body": body},
        )

    def test_double_submit_creates_one_reply(self):
        self.post_reply()
        second = self.post_reply()

        self.assertRedirects(second, self.detail_url())
        self.assertEqual(EventReply.objects.count(), 1)
        self.assertEqual(messages_for(second), ["Reply posted."])

    def test_double_submit_notifies_once(self):
        self.post_reply()
        self.post_reply()

        self.assertEqual(Notification.objects.filter(recipient=self.bob).count(), 1)

    def test_same_text_is_allowed_again_after_the_window(self):
        self.post_reply()
        EventReply.objects.update(
            created_at=timezone.now() - DUPLICATE_WINDOW - timedelta(seconds=1)
        )

        self.post_reply()

        self.assertEqual(EventReply.objects.count(), 2)

    def test_same_text_on_another_comment_is_a_new_reply(self):
        other_post = EventPost.objects.create(
            event=self.event,
            author=self.bob,
            body="Another question",
        )

        self.post_reply()
        self.post_reply(post=other_post)

        self.assertEqual(EventReply.objects.count(), 2)

    def test_first_submit_reports_success(self):
        response = self.post_reply()

        self.assertEqual(messages_for(response), ["Reply posted."])


class SingleSubmitFormTests(CommunityViewTestBase):
    """The page stops a second click before it reaches the server."""

    def test_comment_and_reply_forms_use_the_single_submit_script(self):
        EventPost.objects.create(
            event=self.event,
            author=self.bob,
            body="What should I bring?",
        )

        response = self.client.get(self.detail_url())

        self.assertContains(response, "events/single-submit.js")
        # One comment form plus one reply form for the existing comment.
        self.assertContains(response, "data-single-submit", count=2)
