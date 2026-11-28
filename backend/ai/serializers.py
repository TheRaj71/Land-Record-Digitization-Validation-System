from rest_framework import serializers

from .field_catalog import get_field_def
from .models import AIRun, CanonicalField, Decision, ExtractedField, FieldRevision, Flag


class FieldRevisionSerializer(serializers.ModelSerializer):
    changed_by_email = serializers.EmailField(source="changed_by.email", read_only=True)

    class Meta:
        model = FieldRevision
        fields = [
            "id",
            "extracted_field",
            "old_value",
            "new_value",
            "changed_by",
            "changed_by_email",
            "reason",
            "created_at",
        ]
        read_only_fields = fields


class ExtractedFieldSerializer(serializers.ModelSerializer):
    revisions = FieldRevisionSerializer(many=True, read_only=True)
    label = serializers.SerializerMethodField()
    field_type = serializers.SerializerMethodField()
    required = serializers.SerializerMethodField()
    sensitive = serializers.SerializerMethodField()
    help_text = serializers.SerializerMethodField()
    masked_value = serializers.SerializerMethodField()

    class Meta:
        model = ExtractedField
        fields = [
            "id",
            "document",
            "case",
            "key",
            "label",
            "field_type",
            "required",
            "sensitive",
            "help_text",
            "ai_value",
            "current_value",
            "masked_value",
            "value_en",
            "confidence",
            "source_page",
            "source_snippet",
            "status",
            "edited_by",
            "edited_at",
            "revisions",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def _catalog_def(self, obj) -> dict:
        doc_type = obj.document.effective_doc_type if obj.document_id else None
        return get_field_def(doc_type, obj.key) or {}

    def get_label(self, obj) -> str:
        return self._catalog_def(obj).get("label", obj.key)

    def get_field_type(self, obj) -> str:
        return self._catalog_def(obj).get("type", "string")

    def get_required(self, obj) -> bool:
        return bool(self._catalog_def(obj).get("required", False))

    def get_sensitive(self, obj) -> bool:
        return bool(self._catalog_def(obj).get("sensitive", False))

    def get_help_text(self, obj) -> str:
        return self._catalog_def(obj).get("help_text", "")

    def get_masked_value(self, obj):
        if self.get_sensitive(obj) and obj.current_value:
            return f"****{str(obj.current_value)[-4:]}"
        return obj.current_value


class CanonicalFieldSerializer(serializers.ModelSerializer):
    class Meta:
        model = CanonicalField
        fields = [
            "id",
            "case",
            "key",
            "value",
            "source_field",
            "origin",
            "status",
            "updated_at",
        ]
        read_only_fields = fields


class FlagSerializer(serializers.ModelSerializer):
    resolved_by_email = serializers.EmailField(
        source="resolved_by.email", read_only=True, default=None
    )

    class Meta:
        model = Flag
        fields = [
            "id",
            "case",
            "document",
            "rule_code",
            "severity",
            "message",
            "details",
            "status",
            "resolved_by",
            "resolved_by_email",
            "resolved_at",
            "resolution_note",
            "created_at",
        ]
        read_only_fields = fields


class FieldEditSerializer(serializers.Serializer):
    value = serializers.JSONField(allow_null=True)
    reason = serializers.CharField(min_length=3, trim_whitespace=True)


class FieldCreateSerializer(serializers.Serializer):
    key = serializers.RegexField(regex=r"^[a-z][a-z0-9_]{1,62}$")
    value = serializers.JSONField(allow_null=True)
    reason = serializers.CharField(min_length=3, trim_whitespace=True)
    source_page = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    source_snippet = serializers.CharField(required=False, allow_null=True, allow_blank=True, max_length=500)
    value_en = serializers.JSONField(required=False, allow_null=True)


class FieldPutSerializer(serializers.Serializer):
    value = serializers.JSONField(allow_null=True)
    reason = serializers.CharField(min_length=3, trim_whitespace=True)
    source_page = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    source_snippet = serializers.CharField(required=False, allow_null=True, allow_blank=True, max_length=500)
    value_en = serializers.JSONField(required=False, allow_null=True)


class AIRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = AIRun
        fields = [
            "id",
            "case",
            "document",
            "stage",
            "provider",
            "model",
            "status",
            "error",
            "latency_ms",
            "created_at",
        ]
        read_only_fields = fields


class FieldRevertSerializer(serializers.Serializer):
    reason = serializers.CharField(min_length=3, trim_whitespace=True, required=False, default="Reverted to AI value")


class CanonicalSetSerializer(serializers.Serializer):
    value = serializers.JSONField(allow_null=True)
    reason = serializers.CharField(min_length=3, trim_whitespace=True)


class FlagResolutionSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[Flag.Status.RESOLVED, Flag.Status.OVERRIDDEN, Flag.Status.OPEN]
    )
    note = serializers.CharField(min_length=3, trim_whitespace=True)


class DecisionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Decision
        fields = [
            "id",
            "case",
            "version",
            "score",
            "recommendation",
            "components",
            "explanation",
            "triggered_by",
            "created_at",
        ]
        read_only_fields = fields
