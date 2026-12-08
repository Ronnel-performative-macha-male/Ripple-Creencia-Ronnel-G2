from django.urls import path

from . import views

app_name = "safety"

urlpatterns = [
    path("report/rant/<int:pk>/", views.report_rant, name="report_rant"),
    path("report/message/<int:pk>/", views.report_message, name="report_message"),
    path("report/chat/<int:conversation_pk>/", views.report_user, name="report_user"),
    path("block/<int:conversation_pk>/", views.block, name="block"),
    path("blocked/", views.blocked_list, name="blocked"),
    path("unblock/<int:pk>/", views.unblock, name="unblock"),
    path("reports/", views.queue, name="queue"),
    path("reports/<int:pk>/", views.report_detail, name="report_detail"),
]
