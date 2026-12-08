from django.contrib import admin

from .models import Conversation, MatchRequest


@admin.register(MatchRequest)
class MatchRequestAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "role", "tag", "status", "created_at")
    list_filter = ("status", "role")
    list_select_related = ("user", "tag")


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    """Chats are private: the admin lists who is chatting, but message text is not exposed here."""

    list_display = ("id", "user_one", "user_two", "created_at", "ended_at")
    list_select_related = ("user_one", "user_two")
