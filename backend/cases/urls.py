from django.urls import path

from .views import (
    AdminCaseClaimView,
    AdminCaseDecisionView,
    AdminCaseReleaseView,
    AdminGlobalSearchView,
    AdminQueueListView,
    AdminStatsView,
    CaseDetailView,
    CaseListCreateView,
    CaseSubmitView,
)

urlpatterns = [
    path("cases/", CaseListCreateView.as_view(), name="api-case-list-create"),
    path("cases/<uuid:pk>/", CaseDetailView.as_view(), name="api-case-detail"),
    path("cases/<uuid:pk>/submit/", CaseSubmitView.as_view(), name="api-case-submit"),
    path("admin/queue/", AdminQueueListView.as_view(), name="api-admin-queue"),
    path("admin/stats/", AdminStatsView.as_view(), name="api-admin-stats"),
    path("admin/search/", AdminGlobalSearchView.as_view(), name="api-admin-search"),
    path("admin/cases/<uuid:pk>/claim/", AdminCaseClaimView.as_view(), name="api-admin-case-claim"),
    path("admin/cases/<uuid:pk>/release/", AdminCaseReleaseView.as_view(), name="api-admin-case-release"),
    path("admin/cases/<uuid:pk>/decision/", AdminCaseDecisionView.as_view(), name="api-admin-case-decision"),
]
