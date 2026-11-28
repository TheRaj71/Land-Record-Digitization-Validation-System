from django.contrib import admin

from .models import AIRun, CanonicalField, Decision, ExtractedField, FieldRevision, Flag


@admin.register(AIRun)
class AIRunAdmin(admin.ModelAdmin):
    list_display = ("stage", "provider", "model", "status", "latency_ms", "case", "created_at")
    list_filter = ("stage", "provider", "status")
    search_fields = ("case__reference_no", "error")


@admin.register(ExtractedField)
class ExtractedFieldAdmin(admin.ModelAdmin):
    list_display = ("key", "case", "document", "status", "confidence", "source_page", "edited_by")
    list_filter = ("status", "key")
    search_fields = ("key", "case__reference_no", "source_snippet")


@admin.register(FieldRevision)
class FieldRevisionAdmin(admin.ModelAdmin):
    list_display = ("extracted_field", "changed_by", "reason", "created_at")
    readonly_fields = ("extracted_field", "old_value", "new_value", "changed_by", "reason", "created_at")


@admin.register(CanonicalField)
class CanonicalFieldAdmin(admin.ModelAdmin):
    list_display = ("case", "key", "origin", "status", "updated_at")
    list_filter = ("origin", "status", "key")


@admin.register(Flag)
class FlagAdmin(admin.ModelAdmin):
    list_display = ("rule_code", "severity", "status", "case", "created_at")
    list_filter = ("severity", "status", "rule_code")
    search_fields = ("rule_code", "message", "case__reference_no")


@admin.register(Decision)
class DecisionAdmin(admin.ModelAdmin):
    list_display = ("case", "version", "score", "recommendation", "triggered_by", "created_at")
    list_filter = ("recommendation", "triggered_by")
    readonly_fields = ("case", "version", "score", "recommendation", "components", "explanation", "triggered_by", "created_at")
