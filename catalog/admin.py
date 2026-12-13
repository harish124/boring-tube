import logging

from django.contrib import admin, messages

from .models import MISCELLANEOUS, Category, ImportToken, ParkedVideo, Video

log = logging.getLogger(__name__)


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


@admin.register(Video)
class VideoAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "hidden", "unavailable", "uploaded_at")
    list_filter = ("category", "hidden", "unavailable")
    readonly_fields = ("unavailable",)
    search_fields = ("title", "youtube_id")

    def has_add_permission(self, request):
        # Videos arrive through the Feeder (`--add LINK`), which owns every YouTube call.
        log.debug("admin add refused for %s: Videos come from the Feeder", request.user)
        return False


@admin.register(ImportToken)
class ImportTokenAdmin(admin.ModelAdmin):
    list_display = ("created_at",)
    exclude = ("token_hash", "created_at")

    def save_model(self, request, obj, form, change):
        row, secret = ImportToken.issue_row()
        # The form's obj is unsaved; copy the real row onto it so the log entry and redirect find a pk.
        obj.pk, obj.token_hash, obj.created_at = row.pk, row.token_hash, row.created_at
        obj._state.adding = False
        messages.success(request, f"Import token (shown once, valid one day): {secret}")

    def has_change_permission(self, request, obj=None):
        return False
