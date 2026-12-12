from django.db import models


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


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
    # Owner's manual hide; only the owner changes it.
    hidden = models.BooleanField(default=False)
    # Set by refresh_videos when YouTube no longer serves the video (deleted, private, not embeddable).
    unavailable = models.BooleanField(default=False)

    @classmethod
    def visible(cls):
        return cls.objects.filter(hidden=False, unavailable=False)

    def __str__(self):
        return self.title
