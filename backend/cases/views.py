from django.db.models import Avg, Count, F, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminRole, IsOwnerOrAdmin
from ai.models import AIRun, Decision
from ai.pipeline import launch_pipeline_async
from audit.utils import get_client_ip
from complaints.models import AdminRequest, Complaint
from complaints.serializers import ComplaintSerializer
from documents.models import Document
from documents.serializers import DocumentSerializer
from lands.models import LandParcel
from lands.serializers import LandParcelSerializer

from .models import Case, FinalDecision
from .serializers import (
    CaseAdminDetailSerializer,
    CaseCreateUpdateSerializer,
    CaseDecisionInputSerializer,
    CaseListSerializer,
    CaseUserDetailSerializer,
    FinalDecisionSerializer,
)
from .services import approve_case, claim_case, decide_non_approval, release_case, submit_case


class CaseListCreateView(generics.ListCreateAPIView):
    """List cases (scoped by role) or create a new DRAFT case."""

    permission_classes = [IsAuthenticated]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return CaseCreateUpdateSerializer
        return CaseListSerializer

    def get_queryset(self):
        user = self.request.user
        qs = Case.objects.all() if user.role == "ADMIN" else Case.objects.filter(applicant=user)

        status_filter = self.request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)

        district_filter = self.request.query_params.get("district")
        if district_filter:
            qs = qs.filter(claimed_district__icontains=district_filter)

        state_filter = self.request.query_params.get("state")
        if state_filter:
            qs = qs.filter(claimed_state__icontains=state_filter)

        village_filter = self.request.query_params.get("village")
        if village_filter:
            qs = qs.filter(claimed_village__icontains=village_filter)

        if user.role == "ADMIN":
            assigned = self.request.query_params.get("assigned")
            if assigned == "me":
                qs = qs.filter(assigned_admin=user)
            elif assigned == "unassigned":
                qs = qs.filter(assigned_admin__isnull=True)

            rec = self.request.query_params.get("recommendation")
            if rec:
                latest_rec_sq = Subquery(
                    Decision.objects.filter(case=OuterRef("pk"))
                    .order_by("-version")
                    .values("recommendation")[:1]
                )
                qs = qs.annotate(latest_rec=latest_rec_sq).filter(latest_rec=rec)

        search = self.request.query_params.get("search")
        if search:
            term = search.strip()
            qs = qs.filter(
                Q(reference_no__icontains=term)
                | Q(claimed_survey_number__icontains=term)
                | Q(claimed_owner_name__icontains=term)
                | Q(claimed_village__icontains=term)
                | Q(extracted_fields__current_value__icontains=term)
            ).distinct()

        return qs.prefetch_related("decisions", "documents")

    def perform_create(self, serializer):
        serializer.save(applicant=self.request.user)


class CaseDetailView(generics.RetrieveUpdateAPIView):
    """Retrieve or update a case (PATCH allowed for owner in DRAFT or NEEDS_INFO)."""

    permission_classes = [IsAuthenticated, IsOwnerOrAdmin]
    queryset = Case.objects.prefetch_related("documents", "flags").select_related("applicant", "assigned_admin")

    def get_serializer_class(self):
        if self.request.method in ("PATCH", "PUT"):
            return CaseCreateUpdateSerializer
        if self.request.user.role == "ADMIN":
            return CaseAdminDetailSerializer
        return CaseUserDetailSerializer

    def update(self, request, *args, **kwargs):
        case = self.get_object()
        if case.applicant_id != request.user.id:
            raise PermissionDenied("Only the case owner can edit claim fields.")
        if case.status not in (Case.Status.DRAFT, Case.Status.NEEDS_INFO):
            raise ValidationError(
                {"detail": f"Case cannot be edited while in status {case.status}."}
            )
        return super().update(request, *args, **kwargs)


class CaseSubmitView(APIView):
    """Submit a DRAFT or NEEDS_INFO case for verification."""

    permission_classes = [IsAuthenticated, IsOwnerOrAdmin]

    def post(self, request, pk):
        case = get_object_or_404(Case, pk=pk)
        self.check_object_permissions(request, case)
        if case.applicant_id != request.user.id:
            raise PermissionDenied("Only the case owner can submit this case.")

        submit_case(case, actor=request.user, ip=get_client_ip(request))
        launch_pipeline_async(case.id, actor=request.user)
        return Response(CaseUserDetailSerializer(case).data, status=status.HTTP_200_OK)


class AdminCaseClaimView(APIView):
    """Claim an AI_REVIEWED case for admin review."""

    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        case = get_object_or_404(Case, pk=pk)
        claim_case(case, admin=request.user, ip=get_client_ip(request))
        return Response(CaseAdminDetailSerializer(case).data)


class AdminCaseReleaseView(APIView):
    """Release an UNDER_REVIEW case back to AI_REVIEWED."""

    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        case = get_object_or_404(Case, pk=pk)
        release_case(case, admin=request.user, ip=get_client_ip(request))
        return Response(CaseAdminDetailSerializer(case).data)


class AdminCaseDecisionView(APIView):
    """Record human APPROVED, REJECTED, or NEEDS_INFO decision on a case."""

    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        case = get_object_or_404(Case, pk=pk)
        serializer = CaseDecisionInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        decision = serializer.validated_data["decision"]
        note = serializer.validated_data["note"]
        ip = get_client_ip(request)

        if decision == FinalDecision.DecisionType.APPROVED:
            final_dec = approve_case(case, admin=request.user, note=note, ip=ip)
        else:
            final_dec = decide_non_approval(case, admin=request.user, decision=decision, note=note, ip=ip)

        case.refresh_from_db()
        return Response(
            {
                "final_decision": FinalDecisionSerializer(final_dec).data,
                "case": CaseAdminDetailSerializer(case).data,
            }
        )


class AdminQueueListView(generics.ListAPIView):
    """Queue of AI_REVIEWED and UNDER_REVIEW cases sorted by score or age (ADMIN only)."""

    permission_classes = [IsAdminRole]
    serializer_class = CaseListSerializer

    def get_queryset(self):
        latest_score_sq = Subquery(
            Decision.objects.filter(case=OuterRef("pk"))
            .order_by("-version")
            .values("score")[:1]
        )
        qs = (
            Case.objects.filter(status__in=[Case.Status.AI_REVIEWED, Case.Status.UNDER_REVIEW])
            .prefetch_related("decisions", "documents")
            .annotate(latest_ai_score=latest_score_sq)
        )
        sort = self.request.query_params.get("sort", "score")
        if sort == "age":
            return qs.order_by(Coalesce("submitted_at", "created_at").asc())
        return qs.order_by(F("latest_ai_score").asc(nulls_first=True), "created_at")


class AdminStatsView(APIView):
    """Summary dashboard statistics for admins."""

    permission_classes = [IsAdminRole]

    def get(self, request):
        status_rows = Case.objects.values("status").annotate(count=Count("id"))
        counts_by_status = {s: 0 for s in Case.Status.values}
        for row in status_rows:
            counts_by_status[row["status"]] = row["count"]

        latest_scores = []
        for c in Case.objects.prefetch_related("decisions"):
            d = c.decisions.first()
            if d is not None:
                latest_scores.append(d.score)
        avg_score = round(sum(latest_scores) / len(latest_scores), 2) if latest_scores else None

        total_final = FinalDecision.objects.count()
        agreed_count = FinalDecision.objects.filter(agreed_with_ai=True).count()
        agreed_pct = round((agreed_count / total_final) * 100.0, 2) if total_final > 0 else None

        avg_ai_latency = AIRun.objects.filter(status=AIRun.Status.OK).aggregate(
            avg=Avg("latency_ms")
        )["avg"]

        turnaround_secs = []
        for c in Case.objects.filter(submitted_at__isnull=False, decided_at__isnull=False):
            delta = (c.decided_at - c.submitted_at).total_seconds()
            if delta >= 0:
                turnaround_secs.append(delta)
        avg_turnaround = (
            round(sum(turnaround_secs) / len(turnaround_secs), 2) if turnaround_secs else None
        )

        complaint_cats = {
            row["final_category"]: row["count"]
            for row in Complaint.objects.values("final_category").annotate(count=Count("id"))
        }

        return Response(
            {
                "total_cases": sum(counts_by_status.values()),
                "counts_by_status": counts_by_status,
                "average_ai_score": avg_score,
                "admin_ai_agreement_percent": agreed_pct,
                "total_final_decisions": total_final,
                "average_ai_latency_ms": round(avg_ai_latency, 2) if avg_ai_latency is not None else None,
                "average_turnaround_seconds": avg_turnaround,
                "verified_parcels_count": LandParcel.objects.count(),
                "complaints": {
                    "total": Complaint.objects.count(),
                    "open": Complaint.objects.filter(status__in=[Complaint.Status.OPEN, Complaint.Status.IN_PROGRESS]).count(),
                    "by_category": complaint_cats,
                },
                "admin_requests_open": AdminRequest.objects.filter(
                    status__in=[AdminRequest.Status.OPEN, AdminRequest.Status.ACKNOWLEDGED]
                ).count(),
            }
        )


class AdminGlobalSearchView(APIView):
    """Unified admin search across cases, verified parcels, documents, and complaints."""

    permission_classes = [IsAdminRole]

    def get(self, request):
        q = (request.query_params.get("q") or "").strip()
        if not q:
            return Response({"query": q, "cases": [], "parcels": [], "documents": [], "complaints": []})

        cases_qs = (
            Case.objects.filter(
                Q(reference_no__icontains=q)
                | Q(claimed_survey_number__icontains=q)
                | Q(claimed_owner_name__icontains=q)
                | Q(claimed_village__icontains=q)
                | Q(claimed_district__icontains=q)
                | Q(extracted_fields__current_value__icontains=q)
            )
            .distinct()
            .prefetch_related("decisions", "documents")[:20]
        )
        parcels_qs = (
            LandParcel.objects.filter(
                Q(survey_number__icontains=q)
                | Q(village__icontains=q)
                | Q(district__icontains=q)
                | Q(state__icontains=q)
                | Q(ownerships__owner_name__icontains=q)
            )
            .distinct()
            .prefetch_related("ownerships")[:20]
        )
        docs_qs = Document.objects.filter(
            Q(file_name__icontains=q) | Q(sha256__icontains=q)
        )[:20]
        complaints_qs = Complaint.objects.filter(
            Q(ticket_no__icontains=q) | Q(subject__icontains=q) | Q(description__icontains=q)
        ).select_related("user", "assigned_admin")[:20]

        return Response(
            {
                "query": q,
                "cases": CaseListSerializer(cases_qs, many=True, context={"request": request}).data,
                "parcels": LandParcelSerializer(parcels_qs, many=True).data,
                "documents": DocumentSerializer(docs_qs, many=True).data,
                "complaints": ComplaintSerializer(complaints_qs, many=True).data,
            }
        )
