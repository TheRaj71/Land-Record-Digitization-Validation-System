from django.urls import path

from .views import (
    AdminCanonicalSetView,
    AdminCaseHistoryView,
    AdminCaseRerunView,
    AdminCaseReviewView,
    AdminDocumentFieldAddView,
    AdminDocumentFieldUpsertView,
    AdminFieldConfirmView,
    AdminFieldEditView,
    AdminFieldRevertView,
    AdminFlagResolveView,
    FieldCatalogView,
)

urlpatterns = [
    path("ai/field-catalog/", FieldCatalogView.as_view(), name="api-field-catalog"),
    path("admin/cases/<uuid:case_id>/rerun/", AdminCaseRerunView.as_view(), name="api-admin-case-rerun"),
    path("admin/cases/<uuid:case_id>/review/", AdminCaseReviewView.as_view(), name="api-admin-case-review"),
    path("admin/cases/<uuid:case_id>/history/", AdminCaseHistoryView.as_view(), name="api-admin-case-history"),
    path("admin/cases/<uuid:case_id>/canonical/<str:key>/", AdminCanonicalSetView.as_view(), name="api-admin-canonical-set"),
    path("admin/documents/<uuid:doc_id>/fields/", AdminDocumentFieldAddView.as_view(), name="api-admin-document-field-add"),
    path("admin/documents/<uuid:doc_id>/fields/<str:key>/", AdminDocumentFieldUpsertView.as_view(), name="api-admin-document-field-upsert"),
    path("admin/fields/<uuid:field_id>/", AdminFieldEditView.as_view(), name="api-admin-field-edit"),
    path("admin/fields/<uuid:field_id>/confirm/", AdminFieldConfirmView.as_view(), name="api-admin-field-confirm"),
    path("admin/fields/<uuid:field_id>/revert/", AdminFieldRevertView.as_view(), name="api-admin-field-revert"),
    path("admin/flags/<uuid:flag_id>/", AdminFlagResolveView.as_view(), name="api-admin-flag-resolve"),
]
