from django.urls import path

from .views import (
    AdminParcelUpdateView,
    ParcelDetailView,
    ParcelListView,
    ParcelOwnershipTimelineView,
)

urlpatterns = [
    path("parcels/", ParcelListView.as_view(), name="api-parcel-list"),
    path("parcels/<uuid:pk>/", ParcelDetailView.as_view(), name="api-parcel-detail"),
    path("parcels/<uuid:pk>/ownership/", ParcelOwnershipTimelineView.as_view(), name="api-parcel-ownership"),
    path("admin/parcels/<uuid:pk>/", AdminParcelUpdateView.as_view(), name="api-admin-parcel-update"),
]
