from django.conf import settings
from django.db import models
from django.db.models import Q


class Block(models.Model):
    """`blocker` does not want to be matched with, or hear from, `blocked`."""

    blocker = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="blocks_made")
    blocked = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="blocks_received")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["blocker", "blocked"], name="unique_block"),
            models.CheckConstraint(condition=~Q(blocker=models.F("blocked")), name="cannot_block_self"),
        ]

    def __str__(self):
        return f"{self.blocker} blocked {self.blocked}"

    @classmethod
    def blocked_by(cls, user):
        """IDs of users that `user` has blocked (used to hide their public rants)."""
        return set(cls.objects.filter(blocker=user).order_by().values_list("blocked_id", flat=True))

    @classmethod
    def either_way(cls, user):
        """IDs of users who are blocked by `user` OR have blocked `user` (used for matching and chat)."""
        ids = set()
        for a, b in cls.objects.filter(Q(blocker=user) | Q(blocked=user)).values_list("blocker_id", "blocked_id"):
            ids.add(b if a == user.pk else a)
        return ids

    @classmethod
    def exists_between(cls, a, b):
        return cls.objects.filter(Q(blocker=a, blocked=b) | Q(blocker=b, blocked=a)).exists()


class Report(models.Model):
    """A member's report of a rant, a chat message, or a chat partner, for moderators to review."""

    RANT = "rant"
    MESSAGE = "message"
    USER = "user"
    KIND_CHOICES = [(RANT, "Rant"), (MESSAGE, "Chat message"), (USER, "Member")]

    REASON_CHOICES = [
        ("harassment", "Harassment or bullying"),
        ("self_harm", "Someone may be at risk of harming themselves"),
        ("hate", "Hateful or abusive language"),
        ("sexual", "Sexual or inappropriate content"),
        ("spam", "Spam or scam"),
        ("other", "Something else"),
    ]

    OPEN = "open"
    DISMISSED = "dismissed"
    ACTIONED = "actioned"
    STATUS_CHOICES = [(OPEN, "Open"), (DISMISSED, "Dismissed"), (ACTIONED, "Action taken")]

    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reports_made")
    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    reported_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reports_received")
    rant = models.ForeignKey("board.Rant", on_delete=models.SET_NULL, null=True, blank=True, related_name="reports")
    message = models.ForeignKey("connect.Message", on_delete=models.SET_NULL, null=True, blank=True, related_name="reports")
    # Copy of the reported text at report time (chats are private; moderators only see what was reported).
    reported_text = models.TextField(blank=True)
    reason = models.CharField(max_length=20, choices=REASON_CHOICES)
    details = models.TextField(max_length=500, blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=OPEN)
    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    handled_at = models.DateTimeField(null=True, blank=True)
    resolution = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "-created_at"], name="report_status_idx")]
        constraints = [
            models.UniqueConstraint(
                fields=["reporter", "rant"], condition=Q(rant__isnull=False), name="one_report_per_rant_per_reporter"
            ),
            models.UniqueConstraint(
                fields=["reporter", "message"], condition=Q(message__isnull=False), name="one_report_per_message_per_reporter"
            ),
            models.UniqueConstraint(
                fields=["reporter", "reported_user"], condition=Q(kind="user"), name="one_user_report_per_reporter"
            ),
            models.CheckConstraint(condition=~Q(reporter=models.F("reported_user")), name="cannot_report_self"),
        ]

    def __str__(self):
        return f"Report #{self.pk} ({self.get_kind_display()}, {self.get_status_display()})"
