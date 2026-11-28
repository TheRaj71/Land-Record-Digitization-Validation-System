from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from audit.utils import log as audit_log

from .models import Case, FinalDecision


class InvalidTransitionError(ValueError):
    """Raised when a case status transition violates the state machine."""


ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    Case.Status.DRAFT: {Case.Status.SUBMITTED},
    Case.Status.SUBMITTED: {Case.Status.PROCESSING},
    Case.Status.PROCESSING: {Case.Status.AI_REVIEWED, Case.Status.FAILED},
    Case.Status.FAILED: {Case.Status.PROCESSING},
    Case.Status.AI_REVIEWED: {Case.Status.UNDER_REVIEW},
    Case.Status.UNDER_REVIEW: {
        Case.Status.APPROVED,
        Case.Status.REJECTED,
        Case.Status.NEEDS_INFO,
        Case.Status.AI_REVIEWED,
    },
    Case.Status.NEEDS_INFO: {Case.Status.SUBMITTED},
    Case.Status.APPROVED: set(),
    Case.Status.REJECTED: set(),
}


@transaction.atomic
def transition(
    case: Case,
    new_status: str,
    actor=None,
    details: dict | None = None,
    ip: str | None = None,
) -> Case:
    """Enforce allowed case status transitions and write an AuditLog entry."""
    old_status = case.status
    allowed = ALLOWED_TRANSITIONS.get(old_status, set())
    if new_status not in allowed:
        raise InvalidTransitionError(
            f"Illegal case status transition from {old_status} to {new_status}."
        )

    case.status = new_status
    update_fields = ["status", "updated_at"]

    if new_status == Case.Status.SUBMITTED:
        case.submitted_at = timezone.now()
        update_fields.append("submitted_at")
    elif new_status in (Case.Status.APPROVED, Case.Status.REJECTED):
        case.decided_at = timezone.now()
        update_fields.append("decided_at")

    case.save(update_fields=update_fields)

    audit_log(
        actor=actor,
        action="CASE_STATUS_CHANGE",
        entity=case,
        details={"old_status": old_status, "new_status": new_status, **(details or {})},
        ip=ip,
    )
    return case


REQUIRED_CLAIM_FIELDS = (
    "claimed_survey_number",
    "claimed_village",
    "claimed_tehsil",
    "claimed_district",
    "claimed_state",
    "claimed_owner_name",
)


def submit_case(case: Case, actor, ip: str | None = None) -> Case:
    """Validate claim fields and documents, then transition case to SUBMITTED."""
    if case.status not in (Case.Status.DRAFT, Case.Status.NEEDS_INFO):
        raise ValidationError(
            f"Case cannot be submitted from status {case.status}."
        )

    missing = [f for f in REQUIRED_CLAIM_FIELDS if not str(getattr(case, f, "") or "").strip()]
    if missing:
        raise ValidationError(
            {"detail": f"Missing required claim fields: {', '.join(missing)}"}
        )

    if not case.documents.exists():
        raise ValidationError({"detail": "At least one document must be uploaded before submitting."})

    return transition(case, Case.Status.SUBMITTED, actor=actor, ip=ip)


@transaction.atomic
def claim_case(case: Case, admin, ip: str | None = None) -> Case:
    """Claim an AI_REVIEWED case for review by an admin."""
    if case.status != Case.Status.AI_REVIEWED:
        raise ValidationError({"detail": f"Only AI_REVIEWED cases can be claimed (current: {case.status})."})
    case.assigned_admin = admin
    case.save(update_fields=["assigned_admin", "updated_at"])
    return transition(case, Case.Status.UNDER_REVIEW, actor=admin, ip=ip)


@transaction.atomic
def release_case(case: Case, admin, ip: str | None = None) -> Case:
    """Release an UNDER_REVIEW case back to the AI_REVIEWED queue."""
    if case.status != Case.Status.UNDER_REVIEW:
        raise ValidationError({"detail": f"Only UNDER_REVIEW cases can be released (current: {case.status})."})
    case.assigned_admin = None
    case.save(update_fields=["assigned_admin", "updated_at"])
    return transition(case, Case.Status.AI_REVIEWED, actor=admin, ip=ip)


def _compute_agreed_with_ai(human_decision: str, ai_decision) -> bool:
    if ai_decision is None:
        return False
    if human_decision == FinalDecision.DecisionType.APPROVED:
        return ai_decision.recommendation == "RECOMMEND_APPROVE"
    if human_decision == FinalDecision.DecisionType.REJECTED:
        return ai_decision.recommendation == "RECOMMEND_REJECT"
    if human_decision == FinalDecision.DecisionType.NEEDS_INFO:
        return ai_decision.recommendation == "NEEDS_REVIEW"
    return False


@transaction.atomic
def approve_case(case: Case, admin, note: str = "", ip: str | None = None) -> FinalDecision:
    """Atomically verify preconditions, create LandParcel + Ownership, and approve the case."""
    from ai.config import NAME_MATCH_THRESHOLD
    from ai.crosscheck import names_match_score
    from ai.models import CanonicalField, Decision, Flag
    from lands.models import LandParcel, Ownership

    if case.applicant_id == admin.id:
        raise PermissionDenied("An admin cannot approve their own submitted case.")

    if case.status not in (Case.Status.AI_REVIEWED, Case.Status.UNDER_REVIEW):
        raise ValidationError({"detail": f"Case cannot be approved from status {case.status}."})

    open_critical = Flag.objects.filter(
        case=case, status=Flag.Status.OPEN, severity=Flag.Severity.CRITICAL
    ).exists()
    if open_critical:
        raise ValidationError({"detail": "Cannot approve a case with open CRITICAL flags."})

    open_high = Flag.objects.filter(
        case=case, status=Flag.Status.OPEN, severity=Flag.Severity.HIGH
    ).exists()
    if open_high and len((note or "").strip()) < 10:
        raise ValidationError(
            {"note": "A decision note of at least 10 characters is required when open HIGH flags exist."}
        )

    canon = {cf.key: cf.value for cf in CanonicalField.objects.filter(case=case)}
    survey = str(canon.get("survey_number") or case.claimed_survey_number).strip()
    sub_division = str(canon.get("sub_division") or "").strip()
    village = str(canon.get("village") or case.claimed_village).strip()
    tehsil = str(canon.get("tehsil") or case.claimed_tehsil).strip()
    district = str(canon.get("district") or case.claimed_district).strip()
    state = str(canon.get("state") or case.claimed_state).strip()
    land_use = str(canon.get("land_use") or LandParcel.LandUse.OTHER).strip()
    if land_use not in LandParcel.LandUse.values:
        land_use = LandParcel.LandUse.OTHER

    area_sqm_raw = canon.get("area_sqm")
    area_sqm = Decimal(str(area_sqm_raw)) if area_sqm_raw is not None else None
    area_original_text = (
        f"{case.claimed_area_value} {case.claimed_area_unit}".strip()
        if case.claimed_area_value and case.claimed_area_unit
        else ""
    )

    owner_names = canon.get("owner_names")
    if not isinstance(owner_names, list) or not owner_names:
        owner_names = [case.claimed_owner_name] if case.claimed_owner_name else []
    owner_names = [str(o).strip() for o in owner_names if str(o).strip()]
    if not owner_names:
        raise ValidationError({"detail": "Cannot approve case without at least one owner name."})

    # Lock matching parcel if it exists
    parcel = (
        LandParcel.objects.select_for_update()
        .filter(
            state__iexact=state,
            district__iexact=district,
            tehsil__iexact=tehsil,
            village__iexact=village,
            survey_number__iexact=survey,
            sub_division__iexact=sub_division,
        )
        .first()
    )

    if parcel is not None:
        active_owners = list(parcel.ownerships.filter(is_current=True))
        if active_owners:
            all_match = all(
                max(names_match_score(ao.owner_name, no) for no in owner_names) >= NAME_MATCH_THRESHOLD
                for ao in active_owners
            )
            if not all_match:
                raise ValidationError(
                    {"detail": "A verified LandParcel already exists for a different owner. Resolve R21 before approving."}
                )
        if area_sqm is not None:
            parcel.area_sqm = area_sqm
        if land_use != LandParcel.LandUse.OTHER:
            parcel.land_use = land_use
        parcel.source_case = case
        parcel.save()
    else:
        parcel = LandParcel.objects.create(
            survey_number=survey,
            sub_division=sub_division,
            village=village,
            tehsil=tehsil,
            district=district,
            state=state,
            area_sqm=area_sqm,
            area_original_text=area_original_text,
            land_use=land_use,
            source_case=case,
        )

    today = timezone.localdate()
    parcel.ownerships.filter(is_current=True).update(is_current=False, end_date=today)

    share_each = (Decimal("100.00") / Decimal(len(owner_names))).quantize(Decimal("0.01"))
    for o_name in owner_names:
        matched_user = None
        if case.claimed_owner_name and names_match_score(case.claimed_owner_name, o_name) >= NAME_MATCH_THRESHOLD:
            matched_user = case.applicant
        Ownership.objects.create(
            parcel=parcel,
            owner=matched_user,
            owner_name=o_name,
            share_percent=share_each,
            start_date=today,
            end_date=None,
            is_current=True,
            source_case=case,
        )

    if case.status == Case.Status.AI_REVIEWED:
        case.assigned_admin = admin
        case.save(update_fields=["assigned_admin", "updated_at"])
        transition(case, Case.Status.UNDER_REVIEW, actor=admin, ip=ip)

    case.parcel = parcel
    case.assigned_admin = admin
    case.save(update_fields=["parcel", "assigned_admin", "updated_at"])
    transition(case, Case.Status.APPROVED, actor=admin, ip=ip)

    latest_ai = Decision.objects.filter(case=case).order_by("-version").first()
    final_dec = FinalDecision.objects.create(
        case=case,
        decision=FinalDecision.DecisionType.APPROVED,
        decided_by=admin,
        ai_decision=latest_ai,
        agreed_with_ai=_compute_agreed_with_ai(FinalDecision.DecisionType.APPROVED, latest_ai),
        note=(note or "").strip(),
    )

    audit_log(
        actor=admin,
        action="DECISION",
        entity=case,
        details={
            "decision": FinalDecision.DecisionType.APPROVED,
            "parcel_id": str(parcel.id),
            "agreed_with_ai": final_dec.agreed_with_ai,
            "note": final_dec.note,
        },
        ip=ip,
    )
    return final_dec


@transaction.atomic
def decide_non_approval(
    case: Case,
    admin,
    decision: str,
    note: str,
    ip: str | None = None,
) -> FinalDecision:
    """Record REJECTED or NEEDS_INFO decision on a case."""
    from ai.models import Decision

    if case.applicant_id == admin.id:
        raise PermissionDenied("An admin cannot decide their own submitted case.")

    if case.status not in (Case.Status.AI_REVIEWED, Case.Status.UNDER_REVIEW):
        raise ValidationError({"detail": f"Case cannot be decided from status {case.status}."})

    clean_note = (note or "").strip()
    if len(clean_note) < 3:
        raise ValidationError({"note": "A note of at least 3 characters is required for REJECTED or NEEDS_INFO."})

    if case.status == Case.Status.AI_REVIEWED:
        case.assigned_admin = admin
        case.save(update_fields=["assigned_admin", "updated_at"])
        transition(case, Case.Status.UNDER_REVIEW, actor=admin, ip=ip)

    if decision == FinalDecision.DecisionType.NEEDS_INFO:
        case.user_message = clean_note
        case.save(update_fields=["user_message", "updated_at"])
        transition(case, Case.Status.NEEDS_INFO, actor=admin, ip=ip)
    elif decision == FinalDecision.DecisionType.REJECTED:
        transition(case, Case.Status.REJECTED, actor=admin, ip=ip)
    else:
        raise ValidationError({"decision": "Invalid non-approval decision."})

    latest_ai = Decision.objects.filter(case=case).order_by("-version").first()
    final_dec = FinalDecision.objects.create(
        case=case,
        decision=decision,
        decided_by=admin,
        ai_decision=latest_ai,
        agreed_with_ai=_compute_agreed_with_ai(decision, latest_ai),
        note=clean_note,
    )

    audit_log(
        actor=admin,
        action="DECISION",
        entity=case,
        details={
            "decision": decision,
            "agreed_with_ai": final_dec.agreed_with_ai,
            "note": clean_note,
        },
        ip=ip,
    )
    return final_dec
