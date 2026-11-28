from django.contrib import admin

from .models import Document


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("file_name", "case", "mime_type", "size_bytes", "ocr_status", "created_at")
    list_filter = ("mime_type", "ocr_status", "doc_type_final")
    search_fields = ("file_name", "sha256", "case__reference_no")
