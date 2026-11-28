from django.conf import settings
from django.db import models

from config.models import BaseModel


class LandParcel(BaseModel):
    """Verified land parcel created on case approval."""

    class LandUse(models.TextChoices):
        AGRICULTURAL = "AGRICULTURAL", "Agricultural"
        RESIDENTIAL = "RESIDENTIAL", "Residential"
        COMMERCIAL = "COMMERCIAL", "Commercial"
        INDUSTRIAL = "INDUSTRIAL", "Industrial"
        OTHER = "OTHER", "Other"

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        DISPUTED = "DISPUTED", "Disputed"
        UNDER_TRANSFER = "UNDER_TRANSFER", "Under Transfer"

    survey_number = models.CharField(max_length=64, db_index=True)
    sub_division = models.CharField(max_length=64, blank=True, default="")
    village = models.CharField(max_length=128, db_index=True)
    tehsil = models.CharField(max_length=128)
    district = models.CharField(max_length=128, db_index=True)
    state = models.CharField(max_length=128, db_index=True)
    area_sqm = models.DecimalField(max_digits=14, decimal_places=4, null=True, blank=True)
    area_original_text = models.CharField(max_length=255, blank=True, default="")
    land_use = models.CharField(
        max_length=24,
        choices=LandUse.choices,
        default=LandUse.OTHER,
    )
    boundary_geojson = models.JSONField(null=True, blank=True)
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    source_case = models.ForeignKey(
        "cases.Case",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_parcels",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["state", "district", "tehsil", "village", "survey_number", "sub_division"],
                name="uniq_land_parcel_location",
            )
        ]
        ordering = ["-created_at"]

    def __str__(self) -> str:
        sub = f"/{self.sub_division}" if self.sub_division else ""
        return f"Survey {self.survey_number}{sub}, {self.village}, {self.district}"


class Ownership(BaseModel):
    """Immutable ownership history row for a LandParcel."""

    parcel = models.ForeignKey(
        LandParcel,
        on_delete=models.CASCADE,
        related_name="ownerships",
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="land_ownerships",
    )
    owner_name = models.CharField(max_length=255, db_index=True)
    share_percent = models.DecimalField(max_digits=5, decimal_places=2, default=100)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    is_current = models.BooleanField(default=True, db_index=True)
    source_case = models.ForeignKey(
        "cases.Case",
        on_delete=models.PROTECT,
        related_name="ownership_records",
    )

    class Meta:
        ordering = ["-is_current", "-start_date", "-created_at"]

    def __str__(self) -> str:
        state_label = "current" if self.is_current else f"ended {self.end_date}"
        return f"{self.owner_name} ({state_label})"
