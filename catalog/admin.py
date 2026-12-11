from django.contrib import admin

from .models import Category, Video

admin.site.register(Category)


@admin.register(Video)
class VideoAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "hidden", "uploaded_at")
    list_filter = ("category", "hidden")
    search_fields = ("title", "youtube_id")
