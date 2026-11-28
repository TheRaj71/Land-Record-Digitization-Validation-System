from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from audit.utils import get_client_ip, log as audit_log

from .models import User
from .permissions import IsAdminRole
from .serializers import (
    ActiveUpdateSerializer,
    AdminUserSerializer,
    MeSerializer,
    RoleUpdateSerializer,
)


class MeView(APIView):
    """Get or update the currently authenticated user's profile."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(MeSerializer(request.user).data)

    def patch(self, request):
        serializer = MeSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class AdminUserListView(generics.ListAPIView):
    """Paginated list of all users (ADMIN only)."""

    permission_classes = [IsAdminRole]
    serializer_class = AdminUserSerializer
    queryset = User.objects.all()


class AdminUserRoleView(APIView):
    """Promote or demote a user's role (ADMIN only)."""

    permission_classes = [IsAdminRole]

    def patch(self, request, user_id):
        target = get_object_or_404(User, pk=user_id)
        serializer = RoleUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        new_role = serializer.validated_data["role"]
        old_role = target.role

        if old_role == new_role:
            return Response(AdminUserSerializer(target).data)

        if old_role == User.Role.ADMIN and new_role != User.Role.ADMIN:
            other_active_admins = (
                User.objects.filter(role=User.Role.ADMIN, is_active=True)
                .exclude(pk=target.pk)
                .exists()
            )
            if not other_active_admins:
                return Response(
                    {"detail": "Cannot demote the last remaining admin."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        target.role = new_role
        target.save(update_fields=["role", "updated_at"])

        audit_log(
            actor=request.user,
            action="ROLE_CHANGE",
            entity=target,
            details={"old_role": old_role, "new_role": new_role},
            ip=get_client_ip(request),
        )
        return Response(AdminUserSerializer(target).data)


class AdminUserActiveView(APIView):
    """Activate or deactivate a user account (ADMIN only)."""

    permission_classes = [IsAdminRole]

    def patch(self, request, user_id):
        target = get_object_or_404(User, pk=user_id)
        serializer = ActiveUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        new_active = serializer.validated_data["is_active"]
        old_active = target.is_active

        if old_active == new_active:
            return Response(AdminUserSerializer(target).data)

        if not new_active and target.role == User.Role.ADMIN:
            other_active_admins = (
                User.objects.filter(role=User.Role.ADMIN, is_active=True)
                .exclude(pk=target.pk)
                .exists()
            )
            if not other_active_admins:
                return Response(
                    {"detail": "Cannot deactivate the last remaining admin."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        target.is_active = new_active
        target.save(update_fields=["is_active", "updated_at"])

        audit_log(
            actor=request.user,
            action="USER_ACTIVE_CHANGE",
            entity=target,
            details={"old_active": old_active, "new_active": new_active},
            ip=get_client_ip(request),
        )
        return Response(AdminUserSerializer(target).data)
