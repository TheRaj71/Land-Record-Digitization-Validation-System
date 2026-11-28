from django.contrib import admin

from .models import Case, FinalDecision


@admin.register(Case)
class CaseAdmin(admin.ModelAdmin):
    list_display = ("reference_no", "applicant", "status", "pipeline_status", "claimed_district", "created_at")
    list_filter = ("status", "pipeline_status", "claimed_state")
    search_fields = ("reference_no", "claimed_survey_number", "claimed_owner_name", "applicant__email")


@admin.register(FinalDecision)
class FinalDecisionAdmin(admin.ModelAdmin):
    list_display = ("case", "decision", "decided_by", "agreed_with_ai", "decided_at")
    list_filter = ("decision", "agreed_with_ai")
