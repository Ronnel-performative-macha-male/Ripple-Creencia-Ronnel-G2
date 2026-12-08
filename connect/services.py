"""Matching rules (kept out of the views so they can be tested on their own)."""
from django.db import transaction
from django.db.models import Case, IntegerField, Q, Value, When
from django.utils import timezone

from accounts.models import User
from safety.models import Block

from .models import MATCH_EXPIRY, Conversation, MatchRequest


def expire_stale_requests():
    MatchRequest.objects.filter(
        status=MatchRequest.WAITING, created_at__lt=timezone.now() - MATCH_EXPIRY
    ).update(status=MatchRequest.EXPIRED)


def active_partner_ids(user):
    ids = set()
    for one, two in Conversation.for_user(user).filter(ended_at__isnull=True).values_list("user_one_id", "user_two_id"):
        ids.add(two if one == user.pk else one)
    return ids


@transaction.atomic
def request_match(user, role, tag=None):
    """Create a waiting request and pair it with a compatible waiting member if there is one.

    Returns (request, conversation_or_None). Raises ValueError if the user is already waiting.
    """
    # Lock this member's row so a double click cannot create two requests.
    User.objects.select_for_update().get(pk=user.pk)
    expire_stale_requests()
    if MatchRequest.objects.filter(user=user, status=MatchRequest.WAITING).exists():
        raise ValueError("You already have a request waiting.")

    mine = MatchRequest.objects.create(user=user, role=role, tag=tag)

    excluded = Block.either_way(user) | active_partner_ids(user) | {user.pk}
    candidates = (
        MatchRequest.objects.select_for_update(skip_locked=True, of=("self",))
        .filter(
            status=MatchRequest.WAITING,
            role=MatchRequest.OPPOSITE[role],
            user__is_active=True,
            user__role=User.MEMBER,
        )
        .exclude(user_id__in=excluded)
    )
    if tag is not None:
        # Same topic, or the other person didn't pick one.
        candidates = candidates.filter(Q(tag=tag) | Q(tag__isnull=True))
        candidates = candidates.annotate(
            same_tag=Case(When(tag=tag, then=Value(0)), default=Value(1), output_field=IntegerField())
        ).order_by("same_tag", "created_at", "id")
    else:
        candidates = candidates.order_by("created_at", "id")

    other = candidates.first()
    if other is None:
        return mine, None

    conversation = Conversation.objects.create(user_one=other.user, user_two=user)
    MatchRequest.objects.filter(pk__in=[mine.pk, other.pk]).update(
        status=MatchRequest.MATCHED, conversation=conversation
    )
    mine.refresh_from_db()
    return mine, conversation
