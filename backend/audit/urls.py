from django.urls import path

from .views import AdminAuditLogListView

urlpatterns = [
    path("admin/audit/", AdminAuditLogListView.as_view(), name="api-admin-audit"),
]
