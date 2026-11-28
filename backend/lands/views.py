from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import generics, serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminRole
from audit.utils import get_client_ip, log as audit_log

from .models import LandParcel, Ownership
from .serializers import LandParcelSerializer, OwnershipSerializer


def _scoped_parcel_queryset(user):
    qs = LandParcel.objects.prefetch_related("ownerships__owner", "ownerships__source_case")
    if getattr(user, "role", None) == "ADMIN":
        return qs
    return qs.filter(ownerships__owner=user, ownerships__is_current=True).distinct()


class ParcelListView(generics.ListAPIView):
    """List verified parcels (USER sees own current parcels; ADMIN sees all)."""

    permission_classes = [IsAuthenticated]
    serializer_class = LandParcelSerializer

    def get_queryset(self):
        qs = _scoped_parcel_queryset(self.request.user)
        state = self.request.query_params.get("state")
        if state:
            qs = qs.filter(state__icontains=state.strip())
        district = self.request.query_params.get("district")
        if district:
            qs = qs.filter(district__icontains=district.strip())
        status_val = self.request.query_params.get("status")
        if status_val:
            qs = qs.filter(status=status_val)
        search = self.request.query_params.get("search")
        if search:
            term = search.strip()
            qs = qs.filter(
                Q(survey_number__icontains=term)
                | Q(village__icontains=term)
                | Q(district__icontains=term)
                | Q(ownerships__owner_name__icontains=term)
            ).distinct()
        return qs


class ParcelDetailView(generics.RetrieveAPIView):
    """Retrieve verified parcel details (scoped by ownership or ADMIN)."""

    permission_classes = [IsAuthenticated]
    serializer_class = LandParcelSerializer

    def get_object(self):
        parcel = get_object_or_404(LandParcel, pk=self.kwargs["pk"])
        user = self.request.user
        if user.role != "ADMIN" and not parcel.ownerships.filter(owner=user, is_current=True).exists():
            raise PermissionDenied("You do not have permission to view this parcel.")
        return parcel


class ParcelOwnershipTimelineView(APIView):
    """Return full immutable ownership timeline for a parcel."""

    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        parcel = get_object_or_404(LandParcel, pk=pk)
        user = request.user
        if user.role != "ADMIN" and not parcel.ownerships.filter(owner=user, is_current=True).exists():
            raise PermissionDenied("You do not have permission to view this parcel's ownership history.")
        rows = Ownership.objects.filter(parcel=parcel).select_related("owner", "source_case")
        return Response(OwnershipSerializer(rows, many=True).data)


class AdminParcelUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=LandParcel.Status.choices, required=False)
    land_use = serializers.ChoiceField(choices=LandParcel.LandUse.choices, required=False)
    area_sqm = serializers.DecimalField(max_digits=14, decimal_places=4, required=False, allow_null=True)
    area_original_text = serializers.CharField(max_length=255, required=False, allow_blank=True)
    boundary_geojson = serializers.JSONField(required=False, allow_null=True)
    reason = serializers.CharField(min_length=3, trim_whitespace=True)


class AdminParcelUpdateView(APIView):
    """ADMIN endpoint to update verified parcel status, land use, area, or boundary GeoJSON."""

    permission_classes = [IsAdminRole]

    def patch(self, request, pk):
        parcel = get_object_or_404(LandParcel, pk=pk)
        serializer = AdminParcelUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        reason = data.pop("reason")

        changed = {}
        for field_name, new_val in data.items():
            old_val = getattr(parcel, field_name)
            if old_val != new_val:
                changed[field_name] = {"old": str(old_val), "new": str(new_val)}
                setattr(parcel, field_name, new_val)

        if changed:
            parcel.save()
            audit_log(
                actor=request.user,
                action="PARCEL_UPDATED",
                entity=parcel,
                details={"reason": reason, "changes": changed},
                ip=get_client_ip(request),
            )

        return Response(LandParcelSerializer(parcel).data)
