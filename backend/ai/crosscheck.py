"""Canonical field merging, Indian name normalization, and cross-checks R10-R17."""

import hashlib
import json
import re

from rapidfuzz import fuzz

from cases.models import Case
from documents.models import Document

from .config import (
    AREA_TOLERANCE_HIGH,
    AREA_TOLERANCE_MEDIUM,
    DOC_TYPE_MISMATCH_CONFIDENCE,
    LOCATION_MATCH_THRESHOLD,
    NAME_MATCH_THRESHOLD,
)
from .extract import normalize_area_value
from .models import AIRun, CanonicalField, ExtractedField, Flag
from .rules import run_validation_rules

HONORIFICS_RE = re.compile(
    r"\b(?:shri|shrimati|smt|mr|mrs|ms|miss|dr|prof|kumari|late|sh)\b\.?",
    flags=re.IGNORECASE,
)
RELATION_SUFFIX_RE = re.compile(
    r"\b(?:s/o|d/o|w/o|c/o|son\s+of|daughter\s+of|wife\s+of|care\s+of)\b.*$",
    flags=re.IGNORECASE,
)


def normalize_name(name: str) -> str:
    """Normalize an Indian personal name for fuzzy matching."""
    if not name:
        return ""
    text = str(name).strip()
    text = RELATION_SUFFIX_RE.sub("", text)
    text = HONORIFICS_RE.sub("", text)
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip().lower()
    return text


def names_match_score(name_a: str, name_b: str) -> float:
    na = normalize_name(name_a)
    nb = normalize_name(name_b)
    if not na or not nb:
        return 0.0
    return float(fuzz.token_set_ratio(na, nb))


def _normalize_survey(val) -> str:
    if val is None:
        return ""
    return re.sub(r"\s+", "", str(val)).upper()


def _field_val(ef: ExtractedField | None, prefer_en: bool = False):
    if ef is None or ef.status == ExtractedField.Status.MISSING:
        return None
    if prefer_en and ef.value_en:
        return ef.value_en
    return ef.current_value


def _doc_fields_map(case: Case) -> dict[str, list[tuple[Document, dict[str, ExtractedField]]]]:
    docs = list(case.documents.order_by("created_at"))
    all_fields = ExtractedField.objects.filter(case=case)
    by_doc_id: dict = {}
    for ef in all_fields:
        by_doc_id.setdefault(ef.document_id, {})[ef.key] = ef

    grouped: dict[str, list[tuple[Document, dict[str, ExtractedField]]]] = {}
    for doc in docs:
        dt = doc.effective_doc_type or Document.DocType.OTHER
        grouped.setdefault(dt, []).append((doc, by_doc_id.get(doc.id, {})))
    return grouped


def _pick_by_priority(
    grouped: dict,
    priorities: list[tuple[str, str]],
) -> list[tuple[ExtractedField, object]]:
    """Return all non-missing (ExtractedField, value) candidates in priority order."""
    candidates = []
    for doc_type, field_key in priorities:
        for _doc, fdict in grouped.get(doc_type, []):
            ef = fdict.get(field_key)
            val = _field_val(ef)
            if val is not None and val != "" and val != []:
                candidates.append((ef, val))
    return candidates


def rebuild_canonical_fields(case: Case) -> list[CanonicalField]:
    """Merge extracted fields into CanonicalField rows (preserving ADMIN_SET overrides)."""
    grouped = _doc_fields_map(case)
    existing_admin = {
        cf.key: cf
        for cf in CanonicalField.objects.filter(case=case, origin=CanonicalField.Origin.ADMIN_SET)
    }

    specs: list[tuple[str, list[tuple[str, str]], object]] = [
        (
            "survey_number",
            [
                (Document.DocType.RECORD_OF_RIGHTS, "survey_number"),
                (Document.DocType.SALE_DEED, "survey_number"),
                (Document.DocType.SITE_MAP, "survey_number"),
                (Document.DocType.ENCUMBRANCE_CERT, "survey_number"),
            ],
            case.claimed_survey_number,
        ),
        (
            "sub_division",
            [
                (Document.DocType.RECORD_OF_RIGHTS, "sub_division"),
                (Document.DocType.SALE_DEED, "sub_division"),
            ],
            None,
        ),
        (
            "village",
            [
                (Document.DocType.RECORD_OF_RIGHTS, "village"),
                (Document.DocType.SALE_DEED, "village"),
                (Document.DocType.ENCUMBRANCE_CERT, "village"),
            ],
            case.claimed_village,
        ),
        (
            "tehsil",
            [
                (Document.DocType.RECORD_OF_RIGHTS, "tehsil"),
                (Document.DocType.SALE_DEED, "tehsil"),
            ],
            case.claimed_tehsil,
        ),
        (
            "district",
            [
                (Document.DocType.RECORD_OF_RIGHTS, "district"),
                (Document.DocType.SALE_DEED, "district"),
                (Document.DocType.ENCUMBRANCE_CERT, "district"),
            ],
            case.claimed_district,
        ),
        (
            "state",
            [
                (Document.DocType.RECORD_OF_RIGHTS, "state"),
                (Document.DocType.SALE_DEED, "state"),
                (Document.DocType.ENCUMBRANCE_CERT, "state"),
            ],
            case.claimed_state,
        ),
        (
            "owner_names",
            [
                (Document.DocType.RECORD_OF_RIGHTS, "owner_names"),
                (Document.DocType.SALE_DEED, "buyer_names"),
            ],
            [case.claimed_owner_name] if case.claimed_owner_name else None,
        ),
        (
            "land_use",
            [(Document.DocType.RECORD_OF_RIGHTS, "land_use")],
            None,
        ),
    ]

    result_objs: list[CanonicalField] = []

    def _upsert(key: str, value, source_field, origin: str, cf_status: str):
        if key in existing_admin:
            result_objs.append(existing_admin[key])
            return
        obj, _ = CanonicalField.objects.update_or_create(
            case=case,
            key=key,
            defaults={
                "value": value,
                "source_field": source_field,
                "origin": origin,
                "status": cf_status,
            },
        )
        result_objs.append(obj)

    for key, priorities, claim_fallback in specs:
        candidates = _pick_by_priority(grouped, priorities)
        if candidates:
            top_field, top_val = candidates[0]
            cf_status = CanonicalField.Status.OK
            if key == "survey_number" and len({_normalize_survey(v) for _, v in candidates}) > 1:
                cf_status = CanonicalField.Status.CONFLICT
            elif key in ("village", "tehsil", "district", "state"):
                base = str(top_val).lower().strip()
                if any(fuzz.token_set_ratio(base, str(v).lower().strip()) < LOCATION_MATCH_THRESHOLD for _, v in candidates[1:]):
                    cf_status = CanonicalField.Status.CONFLICT
            _upsert(key, top_val, top_field, CanonicalField.Origin.AI_MERGED, cf_status)
        elif claim_fallback:
            _upsert(key, claim_fallback, None, CanonicalField.Origin.USER_CLAIM, CanonicalField.Status.OK)
        else:
            _upsert(key, None, None, CanonicalField.Origin.AI_MERGED, CanonicalField.Status.MISSING)

    # area_sqm
    area_candidates = _pick_by_priority(
        grouped,
        [
            (Document.DocType.RECORD_OF_RIGHTS, "area"),
            (Document.DocType.SALE_DEED, "area"),
            (Document.DocType.SITE_MAP, "stated_area"),
        ],
    )
    sqm_vals = [
        (ef, val.get("area_sqm"))
        for ef, val in area_candidates
        if isinstance(val, dict) and val.get("area_sqm") is not None
    ]
    if sqm_vals:
        top_ef, top_sqm = sqm_vals[0]
        conflict = False
        for _, other_sqm in sqm_vals[1:]:
            denom = max(float(top_sqm), float(other_sqm), 1e-6)
            if abs(float(top_sqm) - float(other_sqm)) / denom > AREA_TOLERANCE_MEDIUM:
                conflict = True
                break
        _upsert(
            "area_sqm",
            top_sqm,
            top_ef,
            CanonicalField.Origin.AI_MERGED,
            CanonicalField.Status.CONFLICT if conflict else CanonicalField.Status.OK,
        )
    elif case.claimed_area_value and case.claimed_area_unit:
        norm, _ = normalize_area_value({"value": float(case.claimed_area_value), "unit": case.claimed_area_unit})
        sqm = norm.get("area_sqm") if isinstance(norm, dict) else None
        _upsert(
            "area_sqm",
            sqm,
            None,
            CanonicalField.Origin.USER_CLAIM,
            CanonicalField.Status.OK if sqm is not None else CanonicalField.Status.MISSING,
        )
    else:
        _upsert("area_sqm", None, None, CanonicalField.Origin.AI_MERGED, CanonicalField.Status.MISSING)

    # encumbrance_status
    ec_docs = grouped.get(Document.DocType.ENCUMBRANCE_CERT, [])
    if ec_docs:
        _doc, ec_fields = ec_docs[0]
        liens = _field_val(ec_fields.get("active_liens")) or []
        is_nil = _field_val(ec_fields.get("is_nil"))
        if liens or is_nil is False:
            enc_status = "ACTIVE_LIEN"
        elif is_nil is True:
            enc_status = "NIL"
        else:
            enc_status = "UNKNOWN"
        _upsert("encumbrance_status", enc_status, ec_fields.get("is_nil"), CanonicalField.Origin.AI_MERGED, CanonicalField.Status.OK)
    else:
        _upsert("encumbrance_status", "UNKNOWN", None, CanonicalField.Origin.AI_MERGED, CanonicalField.Status.MISSING)

    # applicant_identity_verified
    id_docs = grouped.get(Document.DocType.ID_PROOF, [])
    if id_docs:
        _doc, id_fields = id_docs[0]
        holder = _field_val(id_fields.get("holder_name"), prefer_en=True)
        if holder and case.claimed_owner_name:
            verified = names_match_score(case.claimed_owner_name, str(holder)) >= NAME_MATCH_THRESHOLD
            _upsert("applicant_identity_verified", verified, id_fields.get("holder_name"), CanonicalField.Origin.AI_MERGED, CanonicalField.Status.OK)
        else:
            _upsert("applicant_identity_verified", False, None, CanonicalField.Origin.AI_MERGED, CanonicalField.Status.MISSING)
    else:
        _upsert("applicant_identity_verified", False, None, CanonicalField.Origin.AI_MERGED, CanonicalField.Status.MISSING)

    return result_objs


def run_crosschecks(case: Case) -> tuple[list[dict], dict]:
    """Run cross-document checks R10-R17 and return (flag_specs, metrics)."""
    grouped = _doc_fields_map(case)
    flags: list[dict] = []
    checks_run = 0
    checks_failed = 0

    # R10: Survey number mismatch across documents or user claim
    survey_entries = []
    for doc_type, doc_list in grouped.items():
        for doc, fdict in doc_list:
            val = _field_val(fdict.get("survey_number"))
            if val:
                survey_entries.append((doc, str(val)))

    if survey_entries:
        checks_run += 1
        claim_survey = _normalize_survey(case.claimed_survey_number)
        unique_surveys = {_normalize_survey(v) for _, v in survey_entries}
        if len(unique_surveys) > 1 or (claim_survey and claim_survey not in unique_surveys):
            checks_failed += 1
            flags.append(
                {
                    "document": None,
                    "rule_code": "R10_SURVEY_MISMATCH",
                    "severity": Flag.Severity.HIGH,
                    "message": "Survey number differs between documents or does not match the claimed survey number.",
                    "details": {
                        "claimed": case.claimed_survey_number,
                        "documents": {str(d.id): v for d, v in survey_entries},
                    },
                }
            )

    # R11: Location mismatch (village, tehsil, district, state)
    for loc_key, claim_val in (
        ("village", case.claimed_village),
        ("tehsil", case.claimed_tehsil),
        ("district", case.claimed_district),
        ("state", case.claimed_state),
    ):
        loc_entries = []
        for _dt, doc_list in grouped.items():
            for doc, fdict in doc_list:
                val = _field_val(fdict.get(loc_key), prefer_en=True)
                if val:
                    loc_entries.append((doc, str(val)))
        if loc_entries:
            checks_run += 1
            ref = str(claim_val or loc_entries[0][1])
            mismatched = [
                (d, v)
                for d, v in loc_entries
                if fuzz.token_set_ratio(ref.lower().strip(), v.lower().strip()) < LOCATION_MATCH_THRESHOLD
            ]
            if mismatched:
                checks_failed += 1
                flags.append(
                    {
                        "document": None,
                        "rule_code": "R11_LOCATION_MISMATCH",
                        "severity": Flag.Severity.MEDIUM,
                        "message": f"{loc_key.title()} differs across documents or from the user's claim.",
                        "details": {"field": loc_key, "claimed": claim_val, "values": {str(d.id): v for d, v in loc_entries}},
                    }
                )

    # R12: Area mismatch (>5% MEDIUM, >15% HIGH)
    area_entries = []
    for _dt, doc_list in grouped.items():
        for doc, fdict in doc_list:
            for akey in ("area", "stated_area"):
                val = _field_val(fdict.get(akey))
                if isinstance(val, dict) and val.get("area_sqm") is not None:
                    area_entries.append((doc, float(val["area_sqm"])))
    if len(area_entries) >= 2:
        checks_run += 1
        vals = [v for _, v in area_entries]
        max_v, min_v = max(vals), min(vals)
        diff_pct = (max_v - min_v) / max(max_v, 1e-6)
        if diff_pct > AREA_TOLERANCE_MEDIUM:
            checks_failed += 1
            sev = Flag.Severity.HIGH if diff_pct > AREA_TOLERANCE_HIGH else Flag.Severity.MEDIUM
            flags.append(
                {
                    "document": None,
                    "rule_code": "R12_AREA_MISMATCH",
                    "severity": sev,
                    "message": f"Normalized land area differs by {diff_pct * 100:.1f}% across documents.",
                    "details": {
                        "diff_percent": round(diff_pct * 100, 2),
                        "areas_sqm": {str(d.id): v for d, v in area_entries},
                    },
                }
            )

    # R13: Document type mismatch (user vs AI with confidence >= 0.7)
    for _dt, doc_list in grouped.items():
        for doc, _ in doc_list:
            if doc.doc_type_user and doc.doc_type_ai and doc.doc_type_user != doc.doc_type_ai:
                latest_classify = (
                    AIRun.objects.filter(document=doc, stage=AIRun.Stage.CLASSIFY, status=AIRun.Status.OK)
                    .order_by("-created_at")
                    .first()
                )
                conf = 1.0
                if latest_classify and latest_classify.output_raw:
                    try:
                        raw = json.loads(latest_classify.output_raw)
                        c = raw.get("result", {}).get("confidence") if isinstance(raw.get("result"), dict) else raw.get("confidence")
                        if c is not None:
                            conf = float(c)
                    except Exception:
                        pass
                if conf >= DOC_TYPE_MISMATCH_CONFIDENCE:
                    checks_run += 1
                    checks_failed += 1
                    flags.append(
                        {
                            "document": doc,
                            "rule_code": "R13_DOC_TYPE_MISMATCH",
                            "severity": Flag.Severity.LOW,
                            "message": f"Uploaded file '{doc.file_name}' was marked as {doc.doc_type_user} but classified by AI as {doc.doc_type_ai}.",
                            "details": {"doc_type_user": doc.doc_type_user, "doc_type_ai": doc.doc_type_ai, "confidence": conf},
                        }
                    )

    # R14: Applicant name vs RECORD_OF_RIGHTS owner_names
    ror_docs = grouped.get(Document.DocType.RECORD_OF_RIGHTS, [])
    ror_owners: list[str] = []
    for doc, fdict in ror_docs:
        val = _field_val(fdict.get("owner_names"), prefer_en=True)
        if isinstance(val, list):
            ror_owners.extend(str(x) for x in val if x)
    if ror_owners and case.claimed_owner_name:
        checks_run += 1
        best = max(names_match_score(case.claimed_owner_name, owner) for owner in ror_owners)
        if best < NAME_MATCH_THRESHOLD:
            checks_failed += 1
            flags.append(
                {
                    "document": ror_docs[0][0],
                    "rule_code": "R14_APPLICANT_ROR_MISMATCH",
                    "severity": Flag.Severity.HIGH,
                    "message": f"Applicant's claimed name '{case.claimed_owner_name}' does not match recorded owner(s) on the Record of Rights.",
                    "details": {"claimed_owner_name": case.claimed_owner_name, "ror_owners": ror_owners, "best_score": best},
                }
            )

    # R15: Applicant name vs ID_PROOF holder_name
    id_docs = grouped.get(Document.DocType.ID_PROOF, [])
    if id_docs and case.claimed_owner_name:
        id_doc, id_fields = id_docs[0]
        holder = _field_val(id_fields.get("holder_name"), prefer_en=True)
        if holder:
            checks_run += 1
            score = names_match_score(case.claimed_owner_name, str(holder))
            if score < NAME_MATCH_THRESHOLD:
                checks_failed += 1
                flags.append(
                    {
                        "document": id_doc,
                        "rule_code": "R15_APPLICANT_ID_MISMATCH",
                        "severity": Flag.Severity.HIGH,
                        "message": f"Applicant's claimed name '{case.claimed_owner_name}' does not match ID proof holder '{holder}'.",
                        "details": {"claimed_owner_name": case.claimed_owner_name, "holder_name": holder, "score": score},
                    }
                )

    # R16: SALE_DEED buyer_names vs RECORD_OF_RIGHTS owner_names
    sale_docs = grouped.get(Document.DocType.SALE_DEED, [])
    buyers: list[str] = []
    for _doc, fdict in sale_docs:
        val = _field_val(fdict.get("buyer_names"), prefer_en=True)
        if isinstance(val, list):
            buyers.extend(str(x) for x in val if x)
    if buyers and ror_owners:
        checks_run += 1
        best_overlap = max(names_match_score(b, o) for b in buyers for o in ror_owners)
        if best_overlap < NAME_MATCH_THRESHOLD:
            checks_failed += 1
            flags.append(
                {
                    "document": None,
                    "rule_code": "R16_BUYER_ROR_STALE",
                    "severity": Flag.Severity.MEDIUM,
                    "message": "Sale deed buyer names do not overlap with Record of Rights owner names (the RoR may be stale).",
                    "details": {"buyer_names": buyers, "ror_owners": ror_owners, "best_score": best_overlap},
                }
            )

    # R17: RoR encumbrances_noted has text but no EC uploaded
    ec_docs = grouped.get(Document.DocType.ENCUMBRANCE_CERT, [])
    for doc, fdict in ror_docs:
        enc_text = str(_field_val(fdict.get("encumbrances_noted")) or "").strip()
        if enc_text and enc_text.lower() not in ("nil", "none", "no", "na", "n/a") and not ec_docs:
            checks_run += 1
            checks_failed += 1
            flags.append(
                {
                    "document": doc,
                    "rule_code": "R17_ENCUMBRANCE_WITHOUT_EC",
                    "severity": Flag.Severity.LOW,
                    "message": "Record of Rights mentions encumbrances, but no Encumbrance Certificate was uploaded.",
                    "details": {"encumbrances_noted": enc_text},
                }
            )

    return flags, {"checks_run": checks_run, "checks_passed": max(0, checks_run - checks_failed)}


def _compute_details_hash(rule_code: str, document_id, details: dict) -> str:
    payload = json.dumps(
        {"rule_code": rule_code, "document_id": str(document_id or ""), "details": details},
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def sync_flags(case: Case, specs: list[dict]) -> list[Flag]:
    """Replace OPEN/stale flags while preserving RESOLVED/OVERRIDDEN for identical findings."""
    preserved = {}
    for existing in Flag.objects.filter(
        case=case,
        status__in=[Flag.Status.RESOLVED, Flag.Status.OVERRIDDEN],
    ):
        preserved[(existing.rule_code, existing.details_hash)] = {
            "status": existing.status,
            "resolved_by": existing.resolved_by,
            "resolved_at": existing.resolved_at,
            "resolution_note": existing.resolution_note,
        }

    Flag.objects.filter(case=case).delete()

    created: list[Flag] = []
    for spec in specs:
        doc = spec.get("document")
        rule_code = spec["rule_code"]
        details = spec.get("details") or {}
        d_hash = _compute_details_hash(rule_code, getattr(doc, "id", None), details)
        prev = preserved.get((rule_code, d_hash))

        flag = Flag.objects.create(
            case=case,
            document=doc,
            rule_code=rule_code,
            severity=spec["severity"],
            message=spec["message"],
            details=details,
            details_hash=d_hash,
            status=prev["status"] if prev else Flag.Status.OPEN,
            resolved_by=prev["resolved_by"] if prev else None,
            resolved_at=prev["resolved_at"] if prev else None,
            resolution_note=prev["resolution_note"] if prev else "",
        )
        created.append(flag)

    return created


def revalidate_case(case: Case) -> list[Flag]:
    """Rebuild canonical fields and re-run validation + cross-checks (preserving resolved flags)."""
    rebuild_canonical_fields(case)
    val_specs, _ = run_validation_rules(case)
    cross_specs, _ = run_crosschecks(case)
    return sync_flags(case, val_specs + cross_specs)
