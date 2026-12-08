from django.urls import path

from . import views

app_name = "wellbeing"

urlpatterns = [
    path("mood/", views.mood_checkin, name="mood"),
    path("resources/", views.resources, name="resources"),
    path("feedback/", views.feedback, name="feedback"),
]
