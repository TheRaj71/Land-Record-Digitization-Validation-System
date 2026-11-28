from django.conf import settings
from django.db import models

from config.models import BaseModel


class Document(BaseModel):
    """Uploaded land document attached to a Case."""

    class DocType(models.TextChoices):
        SALE_DEED = "SALE_DEED", "Sale Deed"
        RECORD_OF_RIGHTS = "RECORD_OF_RIGHTS", "Record of Rights"
        ID_PROOF = "ID_PROOF", "ID Proof"
        ENCUMBRANCE_CERT = "ENCUMBRANCE_CERT", "Encumbrance Certificate"
        SITE_MAP = "SITE_MAP", "Site Map"
        OTHER = "OTHER", "Other"

    class OcrStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        DONE = "DONE", "Done"
        FAILED = "FAILED", "Failed"

    case = models.ForeignKey(
        "cases.Case",
        on_delete=models.CASCADE,
        related_name="documents",
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="uploaded_documents",
    )
    doc_type_user = models.CharField(
        max_length=32,
        choices=DocType.choices,
        null=True,
        blank=True,
    )
    doc_type_ai = models.CharField(
        max_length=32,
        choices=DocType.choices,
        null=True,
        blank=True,
    )
    doc_type_final = models.CharField(
        max_length=32,
        choices=DocType.choices,
        null=True,
        blank=True,
    )
    file_key = models.CharField(max_length=512)
    file_name = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=64)
    size_bytes = models.IntegerField()
    sha256 = models.CharField(max_length=64, db_index=True)
    page_count = models.IntegerField(default=0)
    ocr_text = models.TextField(blank=True, default="")
    ocr_pages = models.JSONField(default=list, blank=True)
    ocr_status = models.CharField(
        max_length=16,
        choices=OcrStatus.choices,
        default=OcrStatus.PENDING,
    )
    language = models.CharField(max_length=16, null=True, blank=True)

    class Meta:
        ordering = ["created_at"]

    @property
    def effective_doc_type(self) -> str | None:
        return self.doc_type_final or self.doc_type_ai or self.doc_type_user

    def __str__(self) -> str:
        return f"{self.file_name} ({self.case.reference_no})"
