from django.conf import settings
from django.db import models
from django.utils import timezone

from config.models import BaseModel


class Case(BaseModel):
    """One land-record verification request submitted by a citizen."""

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        SUBMITTED = "SUBMITTED", "Submitted"
        PROCESSING = "PROCESSING", "Processing"
        AI_REVIEWED = "AI_REVIEWED", "AI Reviewed"
        UNDER_REVIEW = "UNDER_REVIEW", "Under Review"
        NEEDS_INFO = "NEEDS_INFO", "Needs Info"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        FAILED = "FAILED", "Failed"

    class PipelineStatus(models.TextChoices):
        NOT_STARTED = "NOT_STARTED", "Not Started"
        OCR = "OCR", "OCR"
        CLASSIFY = "CLASSIFY", "Classify"
        EXTRACT = "EXTRACT", "Extract"
        VALIDATE = "VALIDATE", "Validate"
        CROSSCHECK = "CROSSCHECK", "Cross-check"
        RISK = "RISK", "Risk"
        DECIDE = "DECIDE", "Decide"
        DONE = "DONE", "Done"
        FAILED = "FAILED", "Failed"

    class AreaUnit(models.TextChoices):
        ACRE = "ACRE", "Acre"
        HECTARE = "HECTARE", "Hectare"
        SQ_M = "SQ_M", "Sq. Metres"
        SQ_FT = "SQ_FT", "Sq. Feet"
        GUNTHA = "GUNTHA", "Guntha"
        BIGHA = "BIGHA", "Bigha"

    reference_no = models.CharField(max_length=32, unique=True, blank=True)
    applicant = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="cases",
    )
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    pipeline_status = models.CharField(
        max_length=24,
        choices=PipelineStatus.choices,
        default=PipelineStatus.NOT_STARTED,
    )

    claimed_survey_number = models.CharField(max_length=64)
    claimed_village = models.CharField(max_length=128)
    claimed_tehsil = models.CharField(max_length=128)
    claimed_district = models.CharField(max_length=128, db_index=True)
    claimed_state = models.CharField(max_length=128)
    claimed_area_value = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    claimed_area_unit = models.CharField(
        max_length=16,
        choices=AreaUnit.choices,
        null=True,
        blank=True,
    )
    claimed_owner_name = models.CharField(max_length=255)

    assigned_admin = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assigned_cases",
    )
    parcel = models.ForeignKey(
        "lands.LandParcel",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="linked_cases",
    )
    user_message = models.TextField(blank=True, default="")
    submitted_at = models.DateTimeField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.reference_no:
            year = timezone.now().year
            prefix = f"LR-{year}-"
            last = (
                Case.objects.filter(reference_no__startswith=prefix)
                .order_by("-reference_no")
                .values_list("reference_no", flat=True)
                .first()
            )
            next_num = 1
            if last:
                try:
                    next_num = int(last.rsplit("-", 1)[-1]) + 1
                except ValueError:
                    next_num = Case.objects.filter(reference_no__startswith=prefix).count() + 1
            self.reference_no = f"{prefix}{next_num:06d}"
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.reference_no} ({self.status})"


class FinalDecision(BaseModel):
    """Human officer decision recorded on a Case."""

    class DecisionType(models.TextChoices):
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        NEEDS_INFO = "NEEDS_INFO", "Needs Info"

    case = models.ForeignKey(
        Case,
        on_delete=models.CASCADE,
        related_name="final_decisions",
    )
    decision = models.CharField(max_length=20, choices=DecisionType.choices)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="final_decisions",
    )
    ai_decision = models.ForeignKey(
        "ai.Decision",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="human_decisions",
    )
    agreed_with_ai = models.BooleanField(default=False)
    note = models.TextField(blank=True, default="")
    decided_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-decided_at", "-created_at"]

    def __str__(self) -> str:
        return f"{self.case.reference_no}: {self.decision}"
