from django.conf import settings
from django.core.validators import MaxLengthValidator, MinLengthValidator
from django.db import models
from django.db.models.functions import Length
from django.db.models.lookups import GreaterThanOrEqual, LessThanOrEqual
from django.utils import timezone


class ActiveRantManager(models.Manager):
    """Default manager: hides soft-deleted rants everywhere in the app."""

    def get_queryset(self):
        return super().get_queryset().filter(is_deleted=False)


class Rant(models.Model):
    """A post on the Rant Board. Can be public or anonymous."""

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="rants",
    )
    mood = models.ForeignKey(
        "accounts.Tag",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        limit_choices_to={"kind": "mood"},
        related_name="rants",
    )
    title = models.CharField(max_length=100, blank=True)
    content = models.TextField(
        max_length=1000,
        validators=[
            MinLengthValidator(10, message="Please write at least 10 characters."),
            MaxLengthValidator(1000),
        ],
    )
    is_anonymous = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    # Soft delete (ISS-01): the row is kept, but hidden from the board.
    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    objects = ActiveRantManager()
    all_objects = models.Manager()  # includes soft-deleted rants (admin, limits)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["is_deleted", "-created_at"], name="rant_active_feed_idx"),
            models.Index(fields=["author", "-created_at"], name="rant_author_feed_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(GreaterThanOrEqual(Length("content"), 10))
                    & models.Q(LessThanOrEqual(Length("content"), 1000))
                ),
                name="rant_content_10_to_1000_chars",
            ),
        ]

    def __str__(self):
        return f"Rant #{self.pk} by {self.author}"

    def soft_delete(self, by):
        self.is_deleted = True
        self.deleted_at = timezone.now()
        self.deleted_by = by
        self.save(update_fields=["is_deleted", "deleted_at", "deleted_by"])

    def restore(self):
        self.is_deleted = False
        self.deleted_at = None
        self.deleted_by = None
        self.save(update_fields=["is_deleted", "deleted_at", "deleted_by"])


class Reaction(models.Model):
    """One private support reaction from a member on someone else's rant."""

    HEART = "heart"
    HUG = "hug"
    HEAR = "hear"
    KIND_CHOICES = [
        (HEART, "Heart"),
        (HUG, "Hug"),
        (HEAR, "I hear you"),
    ]

    rant = models.ForeignKey(Rant, on_delete=models.CASCADE, related_name="reactions")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reactions"
    )
    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["rant", "user"], name="one_reaction_per_user_per_rant"),
        ]

    def __str__(self):
        return f"{self.user} -> {self.get_kind_display()} on rant #{self.rant_id}"
