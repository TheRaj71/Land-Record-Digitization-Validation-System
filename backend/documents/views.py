import hashlib
import uuid

import puremagic
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminRole, IsOwnerOrAdmin
from audit.utils import get_client_ip, log as audit_log
from cases.models import Case

from . import storage
from .models import Document
from .serializers import DocumentSerializer, DocumentTypeUpdateSerializer

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_FILES_PER_CASE = 10

ALLOWED_MIME_TO_EXT = {
    "application/pdf": "pdf",
    "image/jpeg": "jpg",
    "image/png": "png",
}


def _detect_allowed_mime(file_bytes: bytes) -> str | None:
    """Validate file content using magic bytes (not filename extension)."""
    if file_bytes.startswith(b"%PDF-"):
        return "application/pdf"
    if file_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if file_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"

    try:
        detected = puremagic.from_string(file_bytes, mime=True)
    except Exception:
        return None
    return detected if detected in ALLOWED_MIME_TO_EXT else None


class CaseDocumentUploadView(APIView):
    """Upload a PDF/JPG/PNG document to a case."""

    permission_classes = [IsAuthenticated, IsOwnerOrAdmin]
    parser_classes = [MultiPartParser]
    throttle_scope = "uploads"

    def post(self, request, case_id):
        case = get_object_or_404(Case, pk=case_id)
        self.check_object_permissions(request, case)

        if request.user.role != "ADMIN" and case.status not in (
            Case.Status.DRAFT,
            Case.Status.NEEDS_INFO,
        ):
            raise ValidationError(
                {"detail": f"Cannot upload documents while case is in status {case.status}."}
            )

        if case.documents.count() >= MAX_FILES_PER_CASE:
            raise ValidationError(
                {"detail": f"Maximum {MAX_FILES_PER_CASE} documents allowed per case."}
            )

        uploaded_file = request.FILES.get("file")
        if uploaded_file is None:
            raise ValidationError({"file": "No file provided."})

        if uploaded_file.size > MAX_FILE_SIZE_BYTES:
            raise ValidationError({"file": "File exceeds the 10 MB limit."})

        file_bytes = uploaded_file.read()
        if len(file_bytes) > MAX_FILE_SIZE_BYTES:
            raise ValidationError({"file": "File exceeds the 10 MB limit."})

        mime_type = _detect_allowed_mime(file_bytes)
        if not mime_type:
            raise ValidationError(
                {"file": "Unsupported file content. Only PDF, JPG, and PNG files are allowed."}
            )

        doc_type_user = request.data.get("doc_type_user") or None
        if doc_type_user and doc_type_user not in Document.DocType.values:
            raise ValidationError({"doc_type_user": "Invalid document type."})

        ext = ALLOWED_MIME_TO_EXT[mime_type]
        file_key = f"cases/{case.id}/{uuid.uuid4()}.{ext}"
        sha256_hex = hashlib.sha256(file_bytes).hexdigest()

        storage.put(file_key, file_bytes, mime_type)

        doc = Document.objects.create(
            case=case,
            uploaded_by=request.user,
            doc_type_user=doc_type_user,
            file_key=file_key,
            file_name=uploaded_file.name[:255],
            mime_type=mime_type,
            size_bytes=len(file_bytes),
            sha256=sha256_hex,
        )

        audit_log(
            actor=request.user,
            action="DOCUMENT_UPLOAD",
            entity=doc,
            details={"case_id": str(case.id), "mime_type": mime_type, "size_bytes": len(file_bytes)},
            ip=get_client_ip(request),
        )
        return Response(DocumentSerializer(doc).data, status=status.HTTP_201_CREATED)


class DocumentDetailView(APIView):
    """ADMIN can set doc_type_final; Owner can delete in DRAFT or NEEDS_INFO."""

    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        if not IsAdminRole().has_permission(request, self):
            raise PermissionDenied("Only admins can update document classification.")
        doc = get_object_or_404(Document, pk=pk)
        serializer = DocumentTypeUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        doc.doc_type_final = serializer.validated_data["doc_type_final"]
        doc.save(update_fields=["doc_type_final", "updated_at"])

        audit_log(
            actor=request.user,
            action="DOC_TYPE_SET",
            entity=doc,
            details={"doc_type_final": doc.doc_type_final},
            ip=get_client_ip(request),
        )
        return Response(DocumentSerializer(doc).data)

    def delete(self, request, pk):
        doc = get_object_or_404(Document.objects.select_related("case"), pk=pk)
        if doc.case.applicant_id != request.user.id:
            raise PermissionDenied("Only the case owner can delete this document.")
        if doc.case.status not in (Case.Status.DRAFT, Case.Status.NEEDS_INFO):
            raise ValidationError(
                {"detail": f"Cannot delete documents while case is in status {doc.case.status}."}
            )

        storage.delete(doc.file_key)
        doc_id = str(doc.id)
        case_id = str(doc.case_id)
        doc.delete()

        audit_log(
            actor=request.user,
            action="DOCUMENT_DELETE",
            entity=("Document", doc_id),
            details={"case_id": case_id},
            ip=get_client_ip(request),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class DocumentSignedUrlView(APIView):
    """Return a 5-minute signed URL for previewing/downloading a document."""

    permission_classes = [IsAuthenticated, IsOwnerOrAdmin]

    def get(self, request, pk):
        doc = get_object_or_404(Document.objects.select_related("case"), pk=pk)
        self.check_object_permissions(request, doc)

        url = storage.signed_url(doc.file_key, expires=300)
        if request.user.role == "ADMIN":
            audit_log(
                actor=request.user,
                action="DOCUMENT_SIGNED_URL",
                entity=doc,
                details={"case_id": str(doc.case_id)},
                ip=get_client_ip(request),
            )
        return Response({"url": url, "expires_in": 300})
