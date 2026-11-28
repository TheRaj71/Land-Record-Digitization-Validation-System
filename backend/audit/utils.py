from typing import Any

from .models import AuditLog


def get_client_ip(request) -> str | None:
    """Extract client IP address from a Django/DRF request."""
    if request is None:
        return None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def log(
    actor,
    action: str,
    entity: Any = None,
    details: dict | None = None,
    ip: str | None = None,
) -> AuditLog:
    """Record an audit log entry for any state change or privileged action."""
    if entity is None:
        entity_type = "System"
        entity_id = ""
    elif isinstance(entity, tuple) and len(entity) == 2:
        entity_type, entity_id = str(entity[0]), str(entity[1])
    else:
        entity_type = entity.__class__.__name__
        entity_id = str(getattr(entity, "pk", "") or "")

    actor_obj = actor if getattr(actor, "is_authenticated", False) else None

    return AuditLog.objects.create(
        actor=actor_obj,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details or {},
        ip=ip,
    )
