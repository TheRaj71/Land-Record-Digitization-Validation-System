from rest_framework import serializers

from .models import Document


class DocumentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Document
        fields = [
            "id",
            "case",
            "doc_type_user",
            "doc_type_ai",
            "doc_type_final",
            "file_name",
            "mime_type",
            "size_bytes",
            "sha256",
            "page_count",
            "ocr_status",
            "language",
            "created_at",
        ]
        read_only_fields = fields


class DocumentTypeUpdateSerializer(serializers.Serializer):
    doc_type_final = serializers.ChoiceField(choices=Document.DocType.choices)
