from django import forms
from django.core.exceptions import ImproperlyConfigured
from django.contrib import admin

from . import youtube
from .models import MISCELLANEOUS, Category, ParkedVideo, Video


@admin.register(ParkedVideo)
class ParkedVideoAdmin(admin.ModelAdmin):
    list_display = ("youtube_id", "error_code", "attempts")
    list_filter = ("error_code",)
    search_fields = ("youtube_id",)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    def get_readonly_fields(self, request, obj=None):
        # The importer and delete protection find Miscellaneous by name, so the name is fixed.
        return ("name",) if obj and obj.name == MISCELLANEOUS else ()

    def has_delete_permission(self, request, obj=None):
        # Without an object this gates bulk delete; the model signal still refuses Miscellaneous.
        return obj is None or obj.name != MISCELLANEOUS


class AddVideoForm(forms.ModelForm):
    """Owner pastes a link and picks a Category; the rest comes from YouTube."""

    youtube_url = forms.CharField(label="YouTube link")

    class Meta:
        model = Video
        fields = ["category"]

    def clean(self):
        data = super().clean()
        if "youtube_url" not in data:
            return data
        vid = youtube.extract_video_id(data["youtube_url"])
        if vid is None:
            raise forms.ValidationError("That is not a valid YouTube video link.")
        if Video.objects.filter(youtube_id=vid).exists():
            raise forms.ValidationError("That video is already in the Catalog.")
        try:
            details = youtube.fetch_details([vid]).get(vid)
        except ImproperlyConfigured as exc:
            raise forms.ValidationError(f"YouTube is not configured: {exc}")
        except youtube.YouTubeError:
            raise forms.ValidationError("Could not reach YouTube. Try again in a moment.")
        if details is None:
            raise forms.ValidationError("That is not a public YouTube video.")
        if not details.embeddable:
            raise forms.ValidationError("That video cannot be embedded, so it cannot be added.")
        inst = self.instance
        inst.youtube_id = vid
        inst.title, inst.description = details.title, details.description
        inst.duration_seconds, inst.views = details.duration_seconds, details.views
        inst.likes, inst.uploaded_at = details.likes, details.uploaded_at
        return data


@admin.register(Video)
class VideoAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "hidden", "unavailable", "uploaded_at")
    list_filter = ("category", "hidden", "unavailable")
    readonly_fields = ("unavailable",)
    search_fields = ("title", "youtube_id")

    def get_form(self, request, obj=None, **kwargs):
        if obj is None:
            return AddVideoForm
        return super().get_form(request, obj, **kwargs)
