from rest_framework import serializers

from documents.serializers import DocumentSerializer

from .models import Case, FinalDecision


class CaseCreateUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Case
        fields = [
            "id",
            "reference_no",
            "status",
            "pipeline_status",
            "claimed_survey_number",
            "claimed_village",
            "claimed_tehsil",
            "claimed_district",
            "claimed_state",
            "claimed_area_value",
            "claimed_area_unit",
            "claimed_owner_name",
            "user_message",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "reference_no",
            "status",
            "pipeline_status",
            "created_at",
            "updated_at",
        ]


class CaseListSerializer(serializers.ModelSerializer):
    document_count = serializers.IntegerField(source="documents.count", read_only=True)
    latest_score = serializers.SerializerMethodField()
    latest_recommendation = serializers.SerializerMethodField()

    class Meta:
        model = Case
        fields = [
            "id",
            "reference_no",
            "status",
            "pipeline_status",
            "claimed_survey_number",
            "claimed_village",
            "claimed_district",
            "claimed_state",
            "claimed_owner_name",
            "document_count",
            "latest_score",
            "latest_recommendation",
            "submitted_at",
            "decided_at",
            "created_at",
        ]

    def get_latest_score(self, obj):
        request = self.context.get("request")
        if not request or getattr(request.user, "role", None) != "ADMIN":
            return None
        dec = obj.decisions.first()
        return dec.score if dec else None

    def get_latest_recommendation(self, obj):
        request = self.context.get("request")
        if not request or getattr(request.user, "role", None) != "ADMIN":
            return None
        dec = obj.decisions.first()
        return dec.recommendation if dec else None


class CaseUserDetailSerializer(serializers.ModelSerializer):
    """Citizen-facing case detail (never exposes raw AI score or recommendation)."""

    documents = DocumentSerializer(many=True, read_only=True)
    issues = serializers.SerializerMethodField()

    class Meta:
        model = Case
        fields = [
            "id",
            "reference_no",
            "status",
            "pipeline_status",
            "claimed_survey_number",
            "claimed_village",
            "claimed_tehsil",
            "claimed_district",
            "claimed_state",
            "claimed_area_value",
            "claimed_area_unit",
            "claimed_owner_name",
            "user_message",
            "documents",
            "issues",
            "parcel",
            "submitted_at",
            "decided_at",
            "created_at",
            "updated_at",
        ]

    def get_issues(self, obj) -> list[dict]:
        return [
            {
                "rule_code": f.rule_code,
                "severity": f.severity,
                "message": f.message,
                "status": f.status,
            }
            for f in obj.flags.all()
        ]


class CaseAdminDetailSerializer(CaseUserDetailSerializer):
    """Admin-facing case detail."""

    applicant_email = serializers.EmailField(source="applicant.email", read_only=True)
    assigned_admin_email = serializers.EmailField(
        source="assigned_admin.email", read_only=True, default=None
    )

    class Meta(CaseUserDetailSerializer.Meta):
        fields = CaseUserDetailSerializer.Meta.fields + [
            "applicant",
            "applicant_email",
            "assigned_admin",
            "assigned_admin_email",
        ]


class CaseDecisionInputSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=FinalDecision.DecisionType.choices)
    note = serializers.CharField(required=False, allow_blank=True, default="")


class FinalDecisionSerializer(serializers.ModelSerializer):
    decided_by_email = serializers.EmailField(source="decided_by.email", read_only=True)

    class Meta:
        model = FinalDecision
        fields = [
            "id",
            "case",
            "decision",
            "decided_by",
            "decided_by_email",
            "ai_decision",
            "agreed_with_ai",
            "note",
            "decided_at",
        ]
        read_only_fields = fields
