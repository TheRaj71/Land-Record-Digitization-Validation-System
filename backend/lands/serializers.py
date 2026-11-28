from rest_framework import serializers

from .models import LandParcel, Ownership


class OwnershipSerializer(serializers.ModelSerializer):
    owner_email = serializers.EmailField(source="owner.email", read_only=True, default=None)
    source_case_reference = serializers.CharField(source="source_case.reference_no", read_only=True)

    class Meta:
        model = Ownership
        fields = [
            "id",
            "parcel",
            "owner",
            "owner_email",
            "owner_name",
            "share_percent",
            "start_date",
            "end_date",
            "is_current",
            "source_case",
            "source_case_reference",
            "created_at",
        ]
        read_only_fields = fields


class LandParcelSerializer(serializers.ModelSerializer):
    current_owners = serializers.SerializerMethodField()

    class Meta:
        model = LandParcel
        fields = [
            "id",
            "survey_number",
            "sub_division",
            "village",
            "tehsil",
            "district",
            "state",
            "area_sqm",
            "area_original_text",
            "land_use",
            "boundary_geojson",
            "status",
            "source_case",
            "current_owners",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_current_owners(self, obj) -> list[dict]:
        rows = obj.ownerships.filter(is_current=True)
        return OwnershipSerializer(rows, many=True).data
