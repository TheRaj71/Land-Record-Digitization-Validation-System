from django.urls import path

from .views import (
    AdminUserActiveView,
    AdminUserListView,
    AdminUserRoleView,
    MeView,
)

urlpatterns = [
    path("me/", MeView.as_view(), name="api-me"),
    path("admin/users/", AdminUserListView.as_view(), name="api-admin-users"),
    path("admin/users/<uuid:user_id>/role/", AdminUserRoleView.as_view(), name="api-admin-user-role"),
    path("admin/users/<uuid:user_id>/active/", AdminUserActiveView.as_view(), name="api-admin-user-active"),
]
