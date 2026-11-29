from django.contrib import admin

from .models import Rant, Reaction


@admin.register(Rant)
class RantAdmin(admin.ModelAdmin):
    list_display = ("id", "author", "mood", "is_anonymous", "is_deleted", "created_at")
    list_filter = ("is_deleted", "is_anonymous", "mood")
    search_fields = ("content", "author__username")
    list_select_related = ("author", "mood")
    actions = ["restore_selected"]

    def get_queryset(self, request):
        # Admins can see soft-deleted rants (the default manager hides them).
        return Rant.all_objects.select_related("author", "mood")

    @admin.action(description="Restore selected deleted rants")
    def restore_selected(self, request, queryset):
        for rant in queryset.filter(is_deleted=True):
            rant.restore()


@admin.register(Reaction)
class ReactionAdmin(admin.ModelAdmin):
    list_display = ("id", "rant", "user", "kind", "created_at")
    list_filter = ("kind",)
    list_select_related = ("rant", "user")
