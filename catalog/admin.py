from django import forms
from django.contrib import admin

from . import youtube
from .models import Category, Video

admin.site.register(Category)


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
        details = youtube.fetch_details([vid]).get(vid)
        if details is None:
            raise forms.ValidationError("That is not a public YouTube video.")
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
