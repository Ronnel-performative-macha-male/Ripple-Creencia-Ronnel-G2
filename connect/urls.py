from django.urls import path

from . import views

app_name = "connect"

urlpatterns = [
    path("connect/", views.home, name="home"),
    path("connect/cancel/", views.cancel, name="cancel"),
    path("chats/", views.chat_list, name="chats"),
    path("chats/<int:pk>/", views.chat, name="chat"),
    path("chats/<int:pk>/messages/", views.poll, name="poll"),
    path("chats/<int:pk>/end/", views.end, name="end"),
]
