import hashlib
import secrets
from datetime import timedelta

from django.db import models
from django.db.models.signals import pre_delete
from django.dispatch import receiver
from django.utils import timezone

from contract.upload import MAX_CATEGORY_NAME_LENGTH, MISCELLANEOUS, FeederParkReason  # Miscellaneous: built in by migration 0003, never deleted


class Category(models.Model):
    name = models.CharField(max_length=MAX_CATEGORY_NAME_LENGTH, unique=True)

    class Meta:
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


@receiver(pre_delete, sender=Category)
def refuse_miscellaneous_delete(sender, instance, **kwargs):
    if instance.name == MISCELLANEOUS:
        raise models.ProtectedError("Miscellaneous is built in and cannot be deleted.", {instance})


class Video(models.Model):
    youtube_id = models.CharField(max_length=20, unique=True)
    # Deleting a Category with Videos is blocked: the owner moves them first.
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="videos")
    title = models.CharField(max_length=300)
    description = models.TextField(blank=True)
    duration_seconds = models.PositiveIntegerField(default=0)
    views = models.PositiveBigIntegerField(default=0)
    likes = models.PositiveBigIntegerField(default=0)
    uploaded_at = models.DateField()
    # Hacker News points at import (highest across posts); empty for hand-added Videos. Stored only, never shown.
    hn_points = models.PositiveIntegerField(null=True, blank=True)
    # Owner's manual hide; only the owner changes it.
    hidden = models.BooleanField(default=False)
    # Set by the Feeder's --refresh when YouTube no longer serves the video (deleted, private, not embeddable).
    unavailable = models.BooleanField(default=False)

    @classmethod
    def visible(cls):
        return cls.objects.filter(hidden=False, unavailable=False)

    def __str__(self):
        return self.title


class ParkedVideo(models.Model):
    """A YouTube id the importer set aside; later runs skip it. Deleting the row lets it be retried."""

    # The Upload contract owns the codes; Django choices are built from them.
    Reason = models.TextChoices("Reason", [(code.value, code.value) for code in FeederParkReason])

    youtube_id = models.CharField(max_length=20, unique=True)
    reason = models.CharField(max_length=20, choices=Reason)
    attempts = models.PositiveIntegerField(default=1)

    def __str__(self):
        return f"{self.youtube_id} ({self.reason})"


# An Import token works for one day, so a leaked token stops working soon (spec #29).
IMPORT_TOKEN_LIFETIME = timedelta(days=1)


def hash_token(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


class ImportToken(models.Model):
    """Lets the Feeder upload for one day. Only the SHA-256 hash of the secret is stored."""

    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(default=timezone.now)

    @classmethod
    def issue_row(cls):
        """Create a token; returns (saved row, secret). The secret is never stored."""
        secret = secrets.token_urlsafe()
        return cls.objects.create(token_hash=hash_token(secret)), secret

    @classmethod
    def issue(cls):
        """Create a token and return its secret, which is never stored."""
        return cls.issue_row()[1]

    @classmethod
    def is_valid(cls, secret):
        oldest = timezone.now() - IMPORT_TOKEN_LIFETIME
        return cls.objects.filter(token_hash=hash_token(secret), created_at__gt=oldest).exists()
