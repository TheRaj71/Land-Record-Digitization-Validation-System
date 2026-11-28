from rest_framework import generics, serializers
from rest_framework.pagination import PageNumberPagination

from accounts.permissions import IsAdminRole

from .models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    actor_email = serializers.EmailField(source="actor.email", read_only=True, default=None)

    class Meta:
        model = AuditLog
        fields = [
            "id",
            "actor",
            "actor_email",
            "action",
            "entity_type",
            "entity_id",
            "details",
            "ip",
            "created_at",
        ]
        read_only_fields = fields


class AdminAuditLogListView(generics.ListAPIView):
    """Paginated audit log viewer with filters (ADMIN only)."""

    permission_classes = [IsAdminRole]
    serializer_class = AuditLogSerializer
    pagination_class = PageNumberPagination

    def get_queryset(self):
        qs = AuditLog.objects.select_related("actor")
        action = self.request.query_params.get("action")
        if action:
            qs = qs.filter(action=action.strip())
        entity_type = self.request.query_params.get("entity_type")
        if entity_type:
            qs = qs.filter(entity_type=entity_type.strip())
        entity_id = self.request.query_params.get("entity_id")
        if entity_id:
            qs = qs.filter(entity_id=entity_id.strip())
        actor_email = self.request.query_params.get("actor_email")
        if actor_email:
            qs = qs.filter(actor__email__icontains=actor_email.strip())
        return qs
