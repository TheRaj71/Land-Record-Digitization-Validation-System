from rest_framework.permissions import BasePermission


class IsAdminRole(BasePermission):
    """Allow access only to authenticated users with the ADMIN role."""

    def has_permission(self, request, view) -> bool:
        return bool(
            request.user
            and request.user.is_authenticated
            and getattr(request.user, "role", None) == "ADMIN"
        )


class IsOwnerOrAdmin(BasePermission):
    """Object-level permission allowing owners of the resource or ADMINs."""

    def has_object_permission(self, request, view, obj) -> bool:
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if getattr(user, "role", None) == "ADMIN":
            return True

        if obj == user:
            return True
        if hasattr(obj, "applicant_id") and obj.applicant_id == user.id:
            return True
        if hasattr(obj, "uploaded_by_id") and obj.uploaded_by_id == user.id:
            return True
        if hasattr(obj, "case") and getattr(obj.case, "applicant_id", None) == user.id:
            return True
        if hasattr(obj, "owner_id") and obj.owner_id == user.id:
            return True

        return False
