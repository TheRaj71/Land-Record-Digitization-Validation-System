from rest_framework import serializers

from .models import AdminRequest, Complaint


class ComplaintCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Complaint
        fields = [
            "id",
            "ticket_no",
            "case",
            "parcel",
            "subject",
            "description",
            "user_selected_category",
            "ai_category",
            "final_category",
            "ai_confidence",
            "ai_priority",
            "ai_reason",
            "status",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "ticket_no",
            "ai_category",
            "final_category",
            "ai_confidence",
            "ai_priority",
            "ai_reason",
            "status",
            "created_at",
        ]


class ComplaintSerializer(serializers.ModelSerializer):
    user_email = serializers.EmailField(source="user.email", read_only=True)
    assigned_admin_email = serializers.EmailField(
        source="assigned_admin.email", read_only=True, default=None
    )

    class Meta:
        model = Complaint
        fields = [
            "id",
            "ticket_no",
            "user",
            "user_email",
            "case",
            "parcel",
            "subject",
            "description",
            "user_selected_category",
            "ai_category",
            "final_category",
            "ai_confidence",
            "ai_priority",
            "ai_reason",
            "status",
            "assigned_admin",
            "assigned_admin_email",
            "admin_response",
            "resolved_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class AdminComplaintUpdateSerializer(serializers.Serializer):
    final_category = serializers.ChoiceField(choices=Complaint.Category.choices, required=False)
    status = serializers.ChoiceField(choices=Complaint.Status.choices, required=False)
    assigned_admin = serializers.UUIDField(required=False, allow_null=True)
    admin_response = serializers.CharField(required=False, allow_blank=True)


class AdminRequestCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = AdminRequest
        fields = [
            "id",
            "request_no",
            "to_admin",
            "request_type",
            "ai_suggested_type",
            "priority",
            "case",
            "parcel",
            "complaint",
            "title",
            "message",
            "status",
            "created_at",
        ]
        read_only_fields = ["id", "request_no", "ai_suggested_type", "status", "created_at"]


class AdminRequestSerializer(serializers.ModelSerializer):
    from_admin_email = serializers.EmailField(source="from_admin.email", read_only=True)
    to_admin_email = serializers.EmailField(source="to_admin.email", read_only=True, default=None)
    resolved_by_email = serializers.EmailField(source="resolved_by.email", read_only=True, default=None)

    class Meta:
        model = AdminRequest
        fields = [
            "id",
            "request_no",
            "from_admin",
            "from_admin_email",
            "to_admin",
            "to_admin_email",
            "request_type",
            "ai_suggested_type",
            "priority",
            "case",
            "parcel",
            "complaint",
            "title",
            "message",
            "status",
            "response_note",
            "resolved_by",
            "resolved_by_email",
            "resolved_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class AdminRequestUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=AdminRequest.Status.choices)
    response_note = serializers.CharField(required=False, allow_blank=True, default="")
