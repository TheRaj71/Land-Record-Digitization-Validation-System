from django.contrib import admin

from .models import AdminRequest, Complaint


@admin.register(Complaint)
class ComplaintAdmin(admin.ModelAdmin):
    list_display = ("ticket_no", "user", "final_category", "ai_priority", "status", "created_at")
    list_filter = ("final_category", "ai_priority", "status")
    search_fields = ("ticket_no", "subject", "description", "user__email")


@admin.register(AdminRequest)
class AdminRequestAdmin(admin.ModelAdmin):
    list_display = ("request_no", "from_admin", "to_admin", "request_type", "priority", "status", "created_at")
    list_filter = ("request_type", "priority", "status")
    search_fields = ("request_no", "title", "message")
