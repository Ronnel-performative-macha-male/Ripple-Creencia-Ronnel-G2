from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

MATCH_EXPIRY = timedelta(hours=24)


class Conversation(models.Model):
    """A private one-to-one chat created by a match."""

    user_one = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    user_two = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    ended_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=~Q(user_one=models.F("user_two")), name="conversation_two_different_users"),
        ]

    def __str__(self):
        return f"Chat #{self.pk}: {self.user_one} & {self.user_two}"

    @property
    def is_active(self):
        return self.ended_at is None

    def has_member(self, user):
        return user.pk in (self.user_one_id, self.user_two_id)

    def other(self, user):
        return self.user_two if user.pk == self.user_one_id else self.user_one

    def end(self, by):
        if self.ended_at is None:
            self.ended_at = timezone.now()
            self.ended_by = by
            self.save(update_fields=["ended_at", "ended_by"])

    @classmethod
    def for_user(cls, user):
        return cls.objects.filter(Q(user_one=user) | Q(user_two=user))


class Message(models.Model):
    MAX_LENGTH = 500

    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="chat_messages")
    content = models.TextField(max_length=MAX_LENGTH)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["conversation", "id"], name="message_conv_idx")]

    def __str__(self):
        return f"Message #{self.pk} in chat #{self.conversation_id}"


class MatchRequest(models.Model):
    """A member asking to be matched: either to share (vent) or to listen."""

    SHARE = "share"
    LISTEN = "listen"
    ROLE_CHOICES = [(SHARE, "I want to share what's on my mind"), (LISTEN, "I want to listen to someone")]
    OPPOSITE = {SHARE: LISTEN, LISTEN: SHARE}

    WAITING = "waiting"
    MATCHED = "matched"
    CANCELLED = "cancelled"
    EXPIRED = "expired"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="match_requests")
    role = models.CharField(max_length=10, choices=ROLE_CHOICES)
    tag = models.ForeignKey("accounts.Tag", on_delete=models.SET_NULL, null=True, blank=True, related_name="match_requests")
    status = models.CharField(
        max_length=10,
        choices=[(WAITING, "Waiting"), (MATCHED, "Matched"), (CANCELLED, "Cancelled"), (EXPIRED, "Expired")],
        default=WAITING,
    )
    conversation = models.ForeignKey(Conversation, on_delete=models.SET_NULL, null=True, blank=True, related_name="requests")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [
            # A member can only be waiting once at a time.
            models.UniqueConstraint(fields=["user"], condition=Q(status="waiting"), name="one_waiting_request_per_user"),
        ]
        indexes = [models.Index(fields=["status", "role", "created_at"], name="match_waiting_idx")]

    def __str__(self):
        return f"{self.user} wants to {self.role} ({self.status})"

    @property
    def is_stale(self):
        return self.created_at < timezone.now() - MATCH_EXPIRY
