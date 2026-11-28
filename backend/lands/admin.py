from django.contrib import admin

from .models import LandParcel, Ownership


@admin.register(LandParcel)
class LandParcelAdmin(admin.ModelAdmin):
    list_display = ("survey_number", "sub_division", "village", "district", "state", "status", "area_sqm")
    list_filter = ("status", "land_use", "state")
    search_fields = ("survey_number", "village", "district")


@admin.register(Ownership)
class OwnershipAdmin(admin.ModelAdmin):
    list_display = ("parcel", "owner_name", "share_percent", "start_date", "end_date", "is_current")
    list_filter = ("is_current",)
    search_fields = ("owner_name", "parcel__survey_number")
