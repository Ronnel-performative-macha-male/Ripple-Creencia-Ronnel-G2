from django.contrib import admin

from .models import Feedback, MoodCheckIn


@admin.register(MoodCheckIn)
class MoodCheckInAdmin(admin.ModelAdmin):
    list_display = ("user", "mood", "date")
    list_filter = ("mood", "date")
    list_select_related = ("user", "mood")


@admin.register(Feedback)
class FeedbackAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "ease_of_use", "helpfulness", "felt_safe", "would_recommend", "created_at")
    list_filter = ("would_recommend", "ease_of_use", "helpfulness", "felt_safe")
    list_select_related = ("user",)
