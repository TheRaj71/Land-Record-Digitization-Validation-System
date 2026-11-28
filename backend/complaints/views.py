from django.contrib.auth import get_user_model
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminRole
from audit.utils import get_client_ip, log as audit_log

from .models import AdminRequest, Complaint
from .serializers import (
    AdminComplaintUpdateSerializer,
    AdminRequestCreateSerializer,
    AdminRequestSerializer,
    AdminRequestUpdateSerializer,
    ComplaintCreateSerializer,
    ComplaintSerializer,
)
from .triage import triage_admin_request, triage_complaint

User = get_user_model()


class ComplaintListCreateView(generics.ListCreateAPIView):
    """Citizens file complaints (AI auto-tags category/priority); admins view all."""

    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return ComplaintCreateSerializer
        return ComplaintSerializer

    def get_queryset(self):
        user = self.request.user
        qs = Complaint.objects.select_related("user", "assigned_admin", "case", "parcel")
        if user.role != "ADMIN":
            qs = qs.filter(user=user)

        category = self.request.query_params.get("category")
        if category:
            qs = qs.filter(final_category=category)
        status_val = self.request.query_params.get("status")
        if status_val:
            qs = qs.filter(status=status_val)
        priority = self.request.query_params.get("priority")
        if priority:
            qs = qs.filter(ai_priority=priority)
        search = self.request.query_params.get("search")
        if search:
            term = search.strip()
            qs = qs.filter(
                Q(ticket_no__icontains=term)
                | Q(subject__icontains=term)
                | Q(description__icontains=term)
            )
        return qs

    def perform_create(self, serializer):
        case = serializer.validated_data.get("case")
        if case is not None and self.request.user.role != "ADMIN" and case.applicant_id != self.request.user.id:
            raise PermissionDenied("You can only link complaints to your own case.")

        subject = serializer.validated_data["subject"]
        description = serializer.validated_data["description"]
        triage = triage_complaint(subject, description, case=case)

        complaint = serializer.save(
            user=self.request.user,
            ai_category=triage["category"],
            final_category=triage["category"],
            ai_confidence=triage["confidence"],
            ai_priority=triage["priority"],
            ai_reason=triage["reason"],
        )
        audit_log(
            actor=self.request.user,
            action="COMPLAINT_CREATED",
            entity=complaint,
            details={
                "ticket_no": complaint.ticket_no,
                "ai_category": complaint.ai_category,
                "ai_priority": complaint.ai_priority,
            },
            ip=get_client_ip(self.request),
        )


class ComplaintDetailView(generics.RetrieveAPIView):
    """View a complaint (owner or ADMIN)."""

    permission_classes = [IsAuthenticated]
    serializer_class = ComplaintSerializer

    def get_object(self):
        complaint = get_object_or_404(Complaint, pk=self.kwargs["pk"])
        if self.request.user.role != "ADMIN" and complaint.user_id != self.request.user.id:
            raise PermissionDenied("You do not have permission to view this complaint.")
        return complaint


class AdminComplaintUpdateView(APIView):
    """ADMIN updates complaint category tag, assignment, status, or response."""

    permission_classes = [IsAdminRole]

    def patch(self, request, pk):
        complaint = get_object_or_404(Complaint, pk=pk)
        serializer = AdminComplaintUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if "final_category" in data:
            complaint.final_category = data["final_category"]
        if "admin_response" in data:
            complaint.admin_response = data["admin_response"]
        if "assigned_admin" in data:
            admin_id = data["assigned_admin"]
            if admin_id is None:
                complaint.assigned_admin = None
            else:
                target_admin = get_object_or_404(User, pk=admin_id)
                if target_admin.role != "ADMIN":
                    raise ValidationError({"assigned_admin": "Assigned user must have ADMIN role."})
                complaint.assigned_admin = target_admin
        if "status" in data:
            complaint.status = data["status"]
            if data["status"] in (Complaint.Status.RESOLVED, Complaint.Status.DISMISSED):
                complaint.resolved_at = timezone.now()

        complaint.save()
        audit_log(
            actor=request.user,
            action="COMPLAINT_UPDATED",
            entity=complaint,
            details={
                "ticket_no": complaint.ticket_no,
                "final_category": complaint.final_category,
                "status": complaint.status,
            },
            ip=get_client_ip(request),
        )
        return Response(ComplaintSerializer(complaint).data)


class AdminRequestListCreateView(generics.ListCreateAPIView):
    """ADMINs create and list inter-admin internal requests."""

    permission_classes = [IsAdminRole]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return AdminRequestCreateSerializer
        return AdminRequestSerializer

    def get_queryset(self):
        qs = AdminRequest.objects.select_related("from_admin", "to_admin", "resolved_by")
        status_val = self.request.query_params.get("status")
        if status_val:
            qs = qs.filter(status=status_val)
        req_type = self.request.query_params.get("request_type")
        if req_type:
            qs = qs.filter(request_type=req_type)
        assigned_to_me = self.request.query_params.get("mine")
        if assigned_to_me == "true":
            qs = qs.filter(Q(to_admin=self.request.user) | Q(to_admin__isnull=True))
        return qs

    def perform_create(self, serializer):
        to_admin = serializer.validated_data.get("to_admin")
        if to_admin is not None and to_admin.role != "ADMIN":
            raise ValidationError({"to_admin": "Recipient must have ADMIN role."})

        suggested = triage_admin_request(
            serializer.validated_data["title"],
            serializer.validated_data["message"],
        )
        req_type = serializer.validated_data.get("request_type") or suggested
        obj = serializer.save(
            from_admin=self.request.user,
            request_type=req_type,
            ai_suggested_type=suggested,
        )
        audit_log(
            actor=self.request.user,
            action="ADMIN_REQUEST_CREATED",
            entity=obj,
            details={"request_no": obj.request_no, "request_type": obj.request_type},
            ip=get_client_ip(self.request),
        )


class AdminRequestUpdateView(APIView):
    """ADMIN acknowledges, completes, or declines an inter-admin request."""

    permission_classes = [IsAdminRole]

    def patch(self, request, pk):
        req_obj = get_object_or_404(AdminRequest, pk=pk)
        serializer = AdminRequestUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        req_obj.status = serializer.validated_data["status"]
        req_obj.response_note = serializer.validated_data["response_note"]
        if req_obj.status in (AdminRequest.Status.COMPLETED, AdminRequest.Status.DECLINED):
            req_obj.resolved_by = request.user
            req_obj.resolved_at = timezone.now()
        req_obj.save()

        audit_log(
            actor=request.user,
            action="ADMIN_REQUEST_UPDATED",
            entity=req_obj,
            details={"request_no": req_obj.request_no, "status": req_obj.status},
            ip=get_client_ip(request),
        )
        return Response(AdminRequestSerializer(req_obj).data)


class ComplaintCategoriesView(APIView):
    """Return predefined complaint categories and request types for UI dropdowns."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(
            {
                "complaint_categories": [
                    {"value": val, "label": label}
                    for val, label in Complaint.Category.choices
                ],
                "priorities": [
                    {"value": val, "label": label}
                    for val, label in Complaint.Priority.choices
                ],
                "admin_request_types": [
                    {"value": val, "label": label}
                    for val, label in AdminRequest.RequestType.choices
                ],
            }
        )
