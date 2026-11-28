from django.conf import settings
from django.db import models

from config.models import BaseModel


class AIRun(BaseModel):
    """Audit and debug log for every external OCR or LLM call."""

    class Stage(models.TextChoices):
        OCR = "OCR", "OCR"
        CLASSIFY = "CLASSIFY", "Classify"
        EXTRACT = "EXTRACT", "Extract"
        RISK_EMBED = "RISK_EMBED", "Risk Embed"
        EXPLAIN = "EXPLAIN", "Explain"
        TRIAGE = "TRIAGE", "Triage"

    class Provider(models.TextChoices):
        SARVAM = "sarvam", "Sarvam"
        GEMINI = "gemini", "Gemini"
        TYPESAFE = "typesafe", "TypeSafe"

    class Status(models.TextChoices):
        OK = "OK", "OK"
        ERROR = "ERROR", "Error"

    case = models.ForeignKey(
        "cases.Case",
        on_delete=models.CASCADE,
        related_name="ai_runs",
    )
    document = models.ForeignKey(
        "documents.Document",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="ai_runs",
    )
    stage = models.CharField(max_length=24, choices=Stage.choices, db_index=True)
    provider = models.CharField(max_length=24, choices=Provider.choices)
    model = models.CharField(max_length=64, blank=True, default="")
    input_ref = models.TextField(blank=True, default="")
    output_raw = models.TextField(blank=True, default="")
    status = models.CharField(max_length=16, choices=Status.choices)
    error = models.TextField(blank=True, default="")
    latency_ms = models.IntegerField(default=0)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if self.input_ref and len(self.input_ref) > 20_000:
            self.input_ref = self.input_ref[:20_000]
        if self.output_raw and len(self.output_raw) > 50_000:
            self.output_raw = self.output_raw[:50_000]
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.stage} ({self.provider}) - {self.status}"


class ExtractedField(BaseModel):
    """One extracted land-record field per document, with immutable AI snapshot."""

    class Status(models.TextChoices):
        AI_EXTRACTED = "AI_EXTRACTED", "AI Extracted"
        EDITED = "EDITED", "Edited"
        CONFIRMED = "CONFIRMED", "Confirmed"
        MISSING = "MISSING", "Missing"

    document = models.ForeignKey(
        "documents.Document",
        on_delete=models.CASCADE,
        related_name="extracted_fields",
    )
    case = models.ForeignKey(
        "cases.Case",
        on_delete=models.CASCADE,
        related_name="extracted_fields",
    )
    key = models.CharField(max_length=64, db_index=True)
    ai_value = models.JSONField(null=True, blank=True)
    current_value = models.JSONField(null=True, blank=True)
    value_en = models.JSONField(null=True, blank=True)
    confidence = models.FloatField(default=0.0)
    source_page = models.IntegerField(null=True, blank=True)
    source_snippet = models.TextField(null=True, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.AI_EXTRACTED,
    )
    edited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="edited_fields",
    )
    edited_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["document", "key"],
                name="uniq_extracted_field_doc_key",
            )
        ]
        ordering = ["confidence", "key"]

    def __str__(self) -> str:
        return f"{self.document_id}:{self.key} ({self.status})"


class FieldRevision(BaseModel):
    """Append-only history of every admin edit or revert on an ExtractedField."""

    extracted_field = models.ForeignKey(
        ExtractedField,
        on_delete=models.CASCADE,
        related_name="revisions",
    )
    old_value = models.JSONField(null=True, blank=True)
    new_value = models.JSONField(null=True, blank=True)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="field_revisions",
    )
    reason = models.TextField()

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Revision on {self.extracted_field_id} by {self.changed_by_id}"


class CanonicalField(BaseModel):
    """Merged case-level canonical value derived from extracted fields or admin overrides."""

    class Origin(models.TextChoices):
        AI_MERGED = "AI_MERGED", "AI Merged"
        ADMIN_SET = "ADMIN_SET", "Admin Set"
        USER_CLAIM = "USER_CLAIM", "User Claim"

    class Status(models.TextChoices):
        OK = "OK", "OK"
        CONFLICT = "CONFLICT", "Conflict"
        MISSING = "MISSING", "Missing"

    case = models.ForeignKey(
        "cases.Case",
        on_delete=models.CASCADE,
        related_name="canonical_fields",
    )
    key = models.CharField(max_length=64, db_index=True)
    value = models.JSONField(null=True, blank=True)
    source_field = models.ForeignKey(
        ExtractedField,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="canonical_usages",
    )
    origin = models.CharField(
        max_length=20,
        choices=Origin.choices,
        default=Origin.AI_MERGED,
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.OK,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["case", "key"],
                name="uniq_canonical_field_case_key",
            )
        ]
        ordering = ["key"]

    def __str__(self) -> str:
        return f"{self.case_id}:{self.key} ({self.status})"


class Flag(BaseModel):
    """Validation, cross-check, or risk flag raised against a case."""

    class Severity(models.TextChoices):
        INFO = "INFO", "Info"
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        HIGH = "HIGH", "High"
        CRITICAL = "CRITICAL", "Critical"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        RESOLVED = "RESOLVED", "Resolved"
        OVERRIDDEN = "OVERRIDDEN", "Overridden"

    case = models.ForeignKey(
        "cases.Case",
        on_delete=models.CASCADE,
        related_name="flags",
    )
    document = models.ForeignKey(
        "documents.Document",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="flags",
    )
    rule_code = models.CharField(max_length=64, db_index=True)
    severity = models.CharField(max_length=16, choices=Severity.choices, db_index=True)
    message = models.TextField()
    details = models.JSONField(default=dict, blank=True)
    details_hash = models.CharField(max_length=64, db_index=True, blank=True, default="")
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.OPEN,
    )
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="resolved_flags",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_note = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.rule_code} [{self.severity}] ({self.status})"


class Decision(BaseModel):
    """Immutable snapshot of a deterministic decision-engine evaluation."""

    class Recommendation(models.TextChoices):
        RECOMMEND_APPROVE = "RECOMMEND_APPROVE", "Recommend Approve"
        NEEDS_REVIEW = "NEEDS_REVIEW", "Needs Review"
        RECOMMEND_REJECT = "RECOMMEND_REJECT", "Recommend Reject"

    class TriggeredBy(models.TextChoices):
        PIPELINE = "PIPELINE", "Pipeline"
        ADMIN_RERUN = "ADMIN_RERUN", "Admin Rerun"
        FIELD_EDIT = "FIELD_EDIT", "Field Edit"

    case = models.ForeignKey(
        "cases.Case",
        on_delete=models.CASCADE,
        related_name="decisions",
    )
    version = models.IntegerField()
    score = models.FloatField()
    recommendation = models.CharField(
        max_length=24,
        choices=Recommendation.choices,
    )
    components = models.JSONField(default=dict)
    explanation = models.TextField(blank=True, default="")
    triggered_by = models.CharField(
        max_length=20,
        choices=TriggeredBy.choices,
        default=TriggeredBy.PIPELINE,
    )

    class Meta:
        ordering = ["-version", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["case", "version"],
                name="uniq_ai_decision_case_version",
            )
        ]

    def __str__(self) -> str:
        return f"{self.case_id} v{self.version}: {self.recommendation} ({self.score})"
