from django.conf import settings
from django.db import models
from django.utils import timezone

from config.models import BaseModel


class Complaint(BaseModel):
    """Citizen complaint / grievance auto-tagged into predefined categories."""

    class Category(models.TextChoices):
        DELAY_IN_VERIFICATION = "DELAY_IN_VERIFICATION", "Delay in Verification"
        OCR_OR_DATA_ERROR = "OCR_OR_DATA_ERROR", "OCR or Data Extraction Error"
        DOCUMENT_UPLOAD_ISSUE = "DOCUMENT_UPLOAD_ISSUE", "Document Upload / Technical Issue"
        OWNERSHIP_DISPUTE = "OWNERSHIP_DISPUTE", "Ownership / Title Dispute"
        FRAUD_OR_IMPERSONATION = "FRAUD_OR_IMPERSONATION", "Fraud / Impersonation Report"
        BOUNDARY_DISCREPANCY = "BOUNDARY_DISCREPANCY", "Area or Boundary Discrepancy"
        OFFICER_CONDUCT = "OFFICER_CONDUCT", "Officer Conduct / Feedback"
        OTHER = "OTHER", "Other"

    class Priority(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        HIGH = "HIGH", "High"
        URGENT = "URGENT", "Urgent"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        IN_PROGRESS = "IN_PROGRESS", "In Progress"
        RESOLVED = "RESOLVED", "Resolved"
        DISMISSED = "DISMISSED", "Dismissed"

    ticket_no = models.CharField(max_length=32, unique=True, blank=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="complaints",
    )
    case = models.ForeignKey(
        "cases.Case",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="complaints",
    )
    parcel = models.ForeignKey(
        "lands.LandParcel",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="complaints",
    )
    subject = models.CharField(max_length=200)
    description = models.TextField()
    user_selected_category = models.CharField(
        max_length=32,
        choices=Category.choices,
        null=True,
        blank=True,
    )
    ai_category = models.CharField(
        max_length=32,
        choices=Category.choices,
        default=Category.OTHER,
    )
    final_category = models.CharField(
        max_length=32,
        choices=Category.choices,
        default=Category.OTHER,
        db_index=True,
    )
    ai_confidence = models.FloatField(default=0.0)
    ai_priority = models.CharField(
        max_length=16,
        choices=Priority.choices,
        default=Priority.MEDIUM,
        db_index=True,
    )
    ai_reason = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )
    assigned_admin = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assigned_complaints",
    )
    admin_response = models.TextField(blank=True, default="")
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.ticket_no:
            year = timezone.now().year
            prefix = f"CMP-{year}-"
            last = (
                Complaint.objects.filter(ticket_no__startswith=prefix)
                .order_by("-ticket_no")
                .values_list("ticket_no", flat=True)
                .first()
            )
            next_num = 1
            if last:
                try:
                    next_num = int(last.rsplit("-", 1)[-1]) + 1
                except ValueError:
                    next_num = Complaint.objects.filter(ticket_no__startswith=prefix).count() + 1
            self.ticket_no = f"{prefix}{next_num:06d}"
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.ticket_no} [{self.final_category}] ({self.status})"


class AdminRequest(BaseModel):
    """Inter-admin internal request / escalation linked to cases, parcels, or complaints."""

    class RequestType(models.TextChoices):
        SECOND_OPINION = "SECOND_OPINION", "Second Opinion"
        FIELD_VERIFICATION = "FIELD_VERIFICATION", "Field Verification"
        ESCALATION = "ESCALATION", "Escalation"
        ROLE_OR_ACCESS = "ROLE_OR_ACCESS", "Role or Access"
        COMPLAINT_FOLLOWUP = "COMPLAINT_FOLLOWUP", "Complaint Follow-up"
        OTHER = "OTHER", "Other"

    class Priority(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        HIGH = "HIGH", "High"
        URGENT = "URGENT", "Urgent"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        ACKNOWLEDGED = "ACKNOWLEDGED", "Acknowledged"
        COMPLETED = "COMPLETED", "Completed"
        DECLINED = "DECLINED", "Declined"

    request_no = models.CharField(max_length=32, unique=True, blank=True)
    from_admin = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sent_admin_requests",
    )
    to_admin = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="received_admin_requests",
    )
    request_type = models.CharField(
        max_length=32,
        choices=RequestType.choices,
        default=RequestType.OTHER,
    )
    ai_suggested_type = models.CharField(
        max_length=32,
        choices=RequestType.choices,
        null=True,
        blank=True,
    )
    priority = models.CharField(
        max_length=16,
        choices=Priority.choices,
        default=Priority.MEDIUM,
    )
    case = models.ForeignKey(
        "cases.Case",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="admin_requests",
    )
    parcel = models.ForeignKey(
        "lands.LandParcel",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="admin_requests",
    )
    complaint = models.ForeignKey(
        Complaint,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="admin_requests",
    )
    title = models.CharField(max_length=200)
    message = models.TextField()
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )
    response_note = models.TextField(blank=True, default="")
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="resolved_admin_requests",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.request_no:
            year = timezone.now().year
            prefix = f"REQ-{year}-"
            last = (
                AdminRequest.objects.filter(request_no__startswith=prefix)
                .order_by("-request_no")
                .values_list("request_no", flat=True)
                .first()
            )
            next_num = 1
            if last:
                try:
                    next_num = int(last.rsplit("-", 1)[-1]) + 1
                except ValueError:
                    next_num = AdminRequest.objects.filter(request_no__startswith=prefix).count() + 1
            self.request_no = f"{prefix}{next_num:06d}"
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.request_no} [{self.request_type}] ({self.status})"
