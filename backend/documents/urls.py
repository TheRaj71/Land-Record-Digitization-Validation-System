from django.urls import path

from .views import CaseDocumentUploadView, DocumentDetailView, DocumentSignedUrlView

urlpatterns = [
    path("cases/<uuid:case_id>/documents/", CaseDocumentUploadView.as_view(), name="api-case-document-upload"),
    path("documents/<uuid:pk>/", DocumentDetailView.as_view(), name="api-document-detail"),
    path("documents/<uuid:pk>/url/", DocumentSignedUrlView.as_view(), name="api-document-signed-url"),
]
