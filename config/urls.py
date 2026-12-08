from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("board/", include("board.urls")),
    path("", include("wellbeing.urls")),
    path("", include("connect.urls")),
    path("safety/", include("safety.urls")),
    path("", include("accounts.urls")),
]

