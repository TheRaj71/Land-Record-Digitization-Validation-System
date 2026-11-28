from django.urls import path

from .views import (
    AdminComplaintUpdateView,
    AdminRequestListCreateView,
    AdminRequestUpdateView,
    ComplaintCategoriesView,
    ComplaintDetailView,
    ComplaintListCreateView,
)

urlpatterns = [
    path("complaints/", ComplaintListCreateView.as_view(), name="api-complaint-list-create"),
    path("complaints/categories/", ComplaintCategoriesView.as_view(), name="api-complaint-categories"),
    path("complaints/<uuid:pk>/", ComplaintDetailView.as_view(), name="api-complaint-detail"),
    path("admin/complaints/<uuid:pk>/", AdminComplaintUpdateView.as_view(), name="api-admin-complaint-update"),
    path("admin/requests/", AdminRequestListCreateView.as_view(), name="api-admin-request-list-create"),
    path("admin/requests/<uuid:pk>/", AdminRequestUpdateView.as_view(), name="api-admin-request-update"),
]
