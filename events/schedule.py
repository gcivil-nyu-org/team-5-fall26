"""Spot events a member is registered for that clash with another (#222)."""

from django.utils import timezone

from .filters import NYC_TIMEZONE
from .models import Event


def _end(event):
    """An event with no end time is treated as lasting no time at all."""
    return event.end_time or event.start_time


def overlapping_registrations(user, event):
    """Return the other events ``user`` is registered for that overlap ``event``.

    Cancelled events don't count, and an event that ends just as the other
    one starts doesn't overlap it. Soonest first.
    """
    if not user.is_authenticated or event.start_time is None:
        return []
    candidates = (
        Event.objects.filter(registrations__user=user, start_time__lte=_end(event))
        .exclude(pk=event.pk)
        .exclude(status=Event.Status.CANCELLED)
        .order_by("start_time", "pk")
    )
    return [
        other
        for other in candidates
        if not other.is_cancelled
        and (
            other.start_time == event.start_time
            or (other.start_time < _end(event) and event.start_time < _end(other))
        )
    ]


def describe_conflicts(events):
    """Name the events with their New York start times, for a message."""
    return ", ".join(
        f"{event.title} "
        f"({timezone.localtime(event.start_time, NYC_TIMEZONE):%b %-d, %-I:%M %p})"
        for event in events
    )
