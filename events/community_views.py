"""Views for event interests, discussions, and contact requests."""

from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.ban_responses import banned_response
from accounts.ban_services import get_active_ban
from accounts.models import User

from .contact_services import create_contact_request, participates_in_event
from .forms import ContactRequestForm, EventPostForm, EventReplyForm
from .models import (
    ContactRequest,
    Conversation,
    Event,
    EventInterest,
    EventPost,
    EventReply,
    Notification,
)
from .notifications import notify_contact_accepted, notify_contact_request

CLOSED_EVENT = (
    "This event no longer takes new activity. " "Browse upcoming events instead."
)

CANCELLED_DISCUSSION = "This event was cancelled, so new comments are closed."

INVALID_ACTION = "That action isn't available. Please try again."

# A double click (or a retry on a slow connection) sends the same text twice
# within moments. Identical text from the same author inside this window is
# treated as the same submission instead of a second comment.
DUPLICATE_WINDOW = timedelta(seconds=10)


def lock_author(user):
    """Serialize one user's submissions inside the current transaction.

    Two requests from a double click can run at the same time. Without a lock
    both would pass the duplicate check before either saved, so the second one
    waits here until the first has committed.
    """
    User.objects.select_for_update().get(pk=user.pk)


def recent_cutoff():
    """Return the oldest creation time still counted as a duplicate."""
    return timezone.now() - DUPLICATE_WINDOW


def event_detail_url(event_id):
    """Return the URL for an event detail page."""
    return reverse("event_detail", args=[event_id])


def get_open_event(event_id):
    """Return an event that still accepts interest and contact interactions."""
    event = get_object_or_404(Event, pk=event_id)

    if not event.is_open or event.is_cancelled:
        return None

    return event


@login_required
@require_POST
def toggle_event_interest(request, event_id):
    """Set, switch, or remove the current user's attendance intention."""
    status = request.POST.get(
        "status",
        EventInterest.Status.INTERESTED,
    )

    if (
        status != EventInterest.Status.INTERESTED
        and get_active_ban(request.user) is not None
    ):
        return banned_response(request)

    event = get_open_event(event_id)

    if event is None:
        messages.error(request, CLOSED_EVENT)
        return redirect(event_detail_url(event_id))

    valid_statuses = {
        EventInterest.Status.INTERESTED,
    }

    if status not in valid_statuses:
        messages.error(
            request,
            "That choice isn't available. Reload the page and try again.",
        )
        return redirect(event_detail_url(event_id))

    with transaction.atomic():
        interest = EventInterest.objects.filter(
            event=event,
            user=request.user,
        ).first()

        if interest is None:
            EventInterest.objects.create(
                event=event,
                user=request.user,
                status=status,
            )
            messages.success(request, "Marked as interested.")

        elif interest.status == status:
            interest.delete()
            messages.success(
                request,
                "Removed from your interested events.",
            )

        else:
            interest.status = status
            interest.save(update_fields=["status"])
            messages.success(request, "Interest status updated.")

    return redirect(event_detail_url(event_id))


@login_required
@require_POST
def create_event_post(request, event_id):
    """Create a discussion post on any event that wasn't cancelled.

    Discussion stays open after an event ends, so attendees can talk about
    how it went.
    """
    event = get_object_or_404(Event, pk=event_id)

    if event.is_cancelled:
        messages.error(request, CANCELLED_DISCUSSION)
        return redirect(event_detail_url(event_id))

    form = EventPostForm(request.POST)

    if form.is_valid():
        with transaction.atomic():
            lock_author(request.user)
            is_duplicate = EventPost.objects.filter(
                event=event,
                author=request.user,
                body=form.cleaned_data["body"],
                created_at__gte=recent_cutoff(),
            ).exists()

            if not is_duplicate:
                post = form.save(commit=False)
                post.event = event
                post.author = request.user
                post.save()

        # The first request already queued "Comment posted."; a repeat stays
        # quiet so a double click shows one confirmation, not two.
        if not is_duplicate:
            messages.success(request, "Comment posted.")
    else:
        messages.error(
            request,
            "Write a comment before posting.",
        )

    return redirect(event_detail_url(event_id))


@login_required
@require_POST
def create_event_reply(request, post_id):
    """Reply to a post on any event that wasn't cancelled."""
    post = get_object_or_404(
        EventPost.objects.select_related("event", "author"),
        pk=post_id,
    )

    if post.event.is_cancelled:
        messages.error(request, CANCELLED_DISCUSSION)
        return redirect(event_detail_url(post.event_id))

    form = EventReplyForm(request.POST)

    if form.is_valid():
        with transaction.atomic():
            lock_author(request.user)
            is_duplicate = EventReply.objects.filter(
                post=post,
                author=request.user,
                body=form.cleaned_data["body"],
                created_at__gte=recent_cutoff(),
            ).exists()

            if not is_duplicate:
                reply = form.save(commit=False)
                reply.post = post
                reply.author = request.user
                reply.save()

                notify_thread_participants(post, request.user)

        if not is_duplicate:
            messages.success(request, "Reply posted.")
    else:
        messages.error(
            request,
            "Write a reply before posting.",
        )

    return redirect(event_detail_url(post.event_id))


def notify_thread_participants(post, replier):
    """Notify the comment's author and earlier repliers about a new reply."""
    replier_ids = (
        post.replies.exclude(author=replier)
        .values_list("author_id", flat=True)
        .distinct()
    )
    recipients = User.objects.filter(
        Q(pk=post.author_id) | Q(pk__in=replier_ids)
    ).exclude(pk=replier.pk)
    max_subject = Notification._meta.get_field("subject").max_length

    notifications = []
    for recipient in recipients:
        if recipient.pk == post.author_id:
            subject = f"New reply to your comment on {post.event.title}"
            body = (
                f"{replier.get_display_name()} replied to "
                f"your comment on '{post.event.title}'."
            )
        else:
            subject = f"New reply in a discussion on {post.event.title}"
            body = (
                f"{replier.get_display_name()} replied to a comment "
                f"you replied to on '{post.event.title}'."
            )
        notifications.append(
            Notification(
                recipient=recipient,
                event=post.event,
                subject=subject[:max_subject],
                body=body,
            )
        )
    Notification.objects.bulk_create(notifications)


@login_required
@require_POST
def send_contact_request(request, event_id, user_id):
    """Send a contact request to a visible attendee of the same event."""
    event = get_open_event(event_id)

    if event is None:
        messages.error(request, CLOSED_EVENT)
        return redirect(event_detail_url(event_id))

    recipient = get_object_or_404(
        User,
        pk=user_id,
        share_profile_with_attendees=True,
    )
    if not participates_in_event(recipient, event):
        raise Http404("Attendee not found.")

    if recipient.pk == request.user.pk:
        messages.error(
            request,
            "You can't send a contact request to yourself.",
        )
        return redirect(event_detail_url(event_id))

    if not participates_in_event(request.user, event):
        messages.error(
            request,
            "Mark yourself as interested or register for this event first, "
            "then send the request.",
        )
        return redirect(event_detail_url(event_id))

    if get_active_ban(recipient) is not None:
        messages.error(
            request,
            "Contact requests are currently unavailable for this member.",
        )
        return redirect(event_detail_url(event_id))

    form = ContactRequestForm(request.POST)

    if not form.is_valid():
        messages.error(
            request,
            "Your message is too long. Shorten it and send the request again.",
        )
        return redirect(event_detail_url(event_id))

    contact_request, created = create_contact_request(
        event,
        request.user,
        recipient,
        form.cleaned_data["message"],
        notification_sender=notify_contact_request,
    )

    if contact_request is None:
        if get_active_ban(recipient) is not None:
            messages.error(
                request,
                "Contact requests are currently unavailable for this member.",
            )
        else:
            messages.error(
                request,
                "This contact request can't be sent. Make sure you are both "
                "interested in or registered for this upcoming event, then try again.",
            )

    elif contact_request.status == ContactRequest.Status.ACCEPTED:
        if created:
            messages.success(
                request,
                "You're connected. You can message them now.",
            )
        else:
            messages.info(
                request,
                "You are already connected with this person.",
            )

    elif created:
        messages.success(request, "Contact request sent.")

    elif contact_request.sender_id == request.user.pk:
        messages.info(
            request,
            "Your contact request is already awaiting a response.",
        )

    else:
        messages.info(
            request,
            "This person already sent you a request. " "Respond in notifications.",
        )

    return redirect(event_detail_url(event_id))


@login_required
@require_POST
def respond_to_contact_request(request, request_id, action):
    """Accept or decline a pending contact request addressed to the user."""
    with transaction.atomic():
        contact_request = get_object_or_404(
            ContactRequest.objects.select_for_update(),
            pk=request_id,
            recipient=request.user,
            status=ContactRequest.Status.PENDING,
        )

        destination = (
            "notifications"
            if request.POST.get("return_to") == "notifications"
            else event_detail_url(contact_request.event_id)
        )

        if action == "accept":
            contact_request.status = ContactRequest.Status.ACCEPTED
        elif action == "decline":
            contact_request.status = ContactRequest.Status.DECLINED
        else:
            messages.error(request, INVALID_ACTION)
            return redirect(destination)

        contact_request.save(update_fields=["status", "updated_at"])

        if action == "accept":
            Conversation.get_or_create_for_users(
                contact_request.sender,
                contact_request.recipient,
            )
            notify_contact_accepted(contact_request)

        Notification.objects.filter(
            contact_request=contact_request,
            recipient=request.user,
            read_at__isnull=True,
        ).update(read_at=timezone.now())

    if action == "accept":
        messages.success(request, "Contact request accepted.")
    else:
        messages.success(request, "Contact request declined.")

    return redirect(destination)
