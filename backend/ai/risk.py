"""Deterministic risk checks R20-R23."""

from cases.models import Case
from documents.models import Document
from lands.models import LandParcel

from .config import NAME_MATCH_THRESHOLD
from .crosscheck import names_match_score
from .models import CanonicalField, Flag


def _canonical_map(case: Case) -> dict[str, CanonicalField]:
    return {cf.key: cf for cf in CanonicalField.objects.filter(case=case)}


def run_risk_checks(case: Case) -> list[dict]:
    """Run duplicate-file, existing-parcel, concurrent-case, and applicant-history checks."""
    flags: list[dict] = []

    # R20: Duplicate SHA-256 on another case
    for doc in case.documents.all():
        if not doc.sha256:
            continue
        dup = Document.objects.filter(sha256=doc.sha256).exclude(case=case).select_related("case").first()
        if dup is not None:
            flags.append(
                {
                    "document": doc,
                    "rule_code": "R20_DUPLICATE_FILE",
                    "severity": Flag.Severity.HIGH,
                    "message": f"File '{doc.file_name}' matches an identical file already uploaded in case {dup.case.reference_no}.",
                    "details": {"sha256": doc.sha256, "other_case_id": str(dup.case_id), "other_reference_no": dup.case.reference_no},
                }
            )

    canon = _canonical_map(case)
    survey = str((canon.get("survey_number").value if canon.get("survey_number") else None) or case.claimed_survey_number or "").strip()
    village = str((canon.get("village").value if canon.get("village") else None) or case.claimed_village or "").strip()
    tehsil = str((canon.get("tehsil").value if canon.get("tehsil") else None) or case.claimed_tehsil or "").strip()
    district = str((canon.get("district").value if canon.get("district") else None) or case.claimed_district or "").strip()
    state = str((canon.get("state").value if canon.get("state") else None) or case.claimed_state or "").strip()

    if survey and village and tehsil and district and state:
        # R21: Verified LandParcel already exists for this parcel key
        existing_parcel = (
            LandParcel.objects.filter(
                state__iexact=state,
                district__iexact=district,
                tehsil__iexact=tehsil,
                village__iexact=village,
                survey_number__iexact=survey,
            )
            .prefetch_related("ownerships")
            .first()
        )
        if existing_parcel is not None:
            current_owners = [o.owner_name for o in existing_parcel.ownerships.filter(is_current=True)]
            canon_owners = (
                canon["owner_names"].value
                if canon.get("owner_names") and isinstance(canon["owner_names"].value, list)
                else ([case.claimed_owner_name] if case.claimed_owner_name else [])
            )
            owner_matches = False
            if current_owners and canon_owners:
                best = max(
                    names_match_score(co, no)
                    for co in current_owners
                    for no in canon_owners
                )
                owner_matches = best >= NAME_MATCH_THRESHOLD

            severity = Flag.Severity.HIGH if owner_matches else Flag.Severity.CRITICAL
            flags.append(
                {
                    "document": None,
                    "rule_code": "R21_EXISTING_VERIFIED_PARCEL",
                    "severity": severity,
                    "message": (
                        f"A verified parcel already exists for Survey {survey} in {village}, {district} "
                        + ("with matching owner." if owner_matches else "under a different owner.")
                    ),
                    "details": {
                        "parcel_id": str(existing_parcel.id),
                        "existing_owners": current_owners,
                        "case_owners": canon_owners,
                        "owner_matches": owner_matches,
                    },
                }
            )

        # R22: Another open case claims the same parcel
        other_open = (
            Case.objects.filter(
                claimed_state__iexact=state,
                claimed_district__iexact=district,
                claimed_tehsil__iexact=tehsil,
                claimed_village__iexact=village,
                claimed_survey_number__iexact=survey,
            )
            .exclude(pk=case.pk)
            .exclude(status__in=[Case.Status.DRAFT, Case.Status.APPROVED, Case.Status.REJECTED])
            .first()
        )
        if other_open is not None:
            flags.append(
                {
                    "document": None,
                    "rule_code": "R22_CONCURRENT_OPEN_CASE",
                    "severity": Flag.Severity.MEDIUM,
                    "message": f"Another open case ({other_open.reference_no}) claims the same parcel.",
                    "details": {"other_case_id": str(other_open.id), "other_reference_no": other_open.reference_no},
                }
            )

    # R23: Applicant has 3 or more rejected cases
    rejected_count = (
        Case.objects.filter(applicant=case.applicant, status=Case.Status.REJECTED)
        .exclude(pk=case.pk)
        .count()
    )
    if rejected_count >= 3:
        flags.append(
            {
                "document": None,
                "rule_code": "R23_REPEAT_REJECTED_APPLICANT",
                "severity": Flag.Severity.MEDIUM,
                "message": f"Applicant has {rejected_count} previously rejected verification cases.",
                "details": {"rejected_count": rejected_count},
            }
        )

    return flags
