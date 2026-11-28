"""Deterministic validation rules R00-R09 running on current_values."""

from datetime import date
import re

from dateutil import parser as date_parser
from dateutil.relativedelta import relativedelta
from django.utils import timezone

from documents.models import Document

from .config import (
    DEFAULT_SURVEY_REGEX,
    EC_MAX_AGE_MONTHS,
    MIN_CONSIDERATION_INR,
    STATE_SURVEY_REGEX,
)
from .field_catalog import get_fields_for_doc_type
from .models import ExtractedField, Flag


def _parse_iso_date(val) -> date | None:
    if not val or not isinstance(val, str):
        return None
    try:
        return date_parser.parse(val, dayfirst=False).date()
    except (ValueError, TypeError, OverflowError):
        return None


def _is_empty(val) -> bool:
    return val is None or val == "" or val == [] or val == {}


def rule_r00_unreadable_document(case, docs, fields_by_doc) -> list[dict]:
    flags = []
    for doc in docs:
        if doc.ocr_status == Document.OcrStatus.FAILED:
            flags.append(
                {
                    "document": doc,
                    "rule_code": "R00_UNREADABLE_DOCUMENT",
                    "severity": Flag.Severity.HIGH,
                    "message": f"Document '{doc.file_name}' could not be read clearly. Please upload a sharper scan.",
                    "details": {"file_name": doc.file_name, "ocr_status": doc.ocr_status},
                }
            )
    return flags


def rule_r01_missing_required_field(case, docs, fields_by_doc) -> list[dict]:
    flags = []
    for doc in docs:
        doc_type = doc.effective_doc_type
        required_keys = {
            f["key"]: f["label"]
            for f in get_fields_for_doc_type(doc_type)
            if f.get("required")
        }
        doc_fields = fields_by_doc.get(doc.id, {})
        for key, label in required_keys.items():
            ef = doc_fields.get(key)
            if ef is None or ef.status == ExtractedField.Status.MISSING or _is_empty(ef.current_value):
                severity = (
                    Flag.Severity.HIGH
                    if key in ("survey_number", "owner_names")
                    else Flag.Severity.MEDIUM
                )
                flags.append(
                    {
                        "document": doc,
                        "rule_code": "R01_MISSING_REQUIRED_FIELD",
                        "severity": severity,
                        "message": f"Required field '{label}' is missing from {doc.file_name}.",
                        "details": {"key": key, "doc_type": doc_type, "file_name": doc.file_name},
                    }
                )
    return flags


def rule_r02_survey_format(case, docs, fields_by_doc) -> list[dict]:
    flags = []
    state = (case.claimed_state or "").strip()
    pattern = STATE_SURVEY_REGEX.get(state, DEFAULT_SURVEY_REGEX)
    regex = re.compile(pattern)

    for doc in docs:
        ef = fields_by_doc.get(doc.id, {}).get("survey_number")
        if ef and not _is_empty(ef.current_value):
            val = str(ef.current_value).strip()
            if not regex.match(val):
                flags.append(
                    {
                        "document": doc,
                        "rule_code": "R02_INVALID_SURVEY_FORMAT",
                        "severity": Flag.Severity.MEDIUM,
                        "message": f"Survey number '{val}' in {doc.file_name} does not match expected format.",
                        "details": {"survey_number": val, "pattern": pattern},
                    }
                )
    return flags


def rule_r03_unit_needs_review(case, docs, fields_by_doc) -> list[dict]:
    flags = []
    for doc in docs:
        for key in ("area", "stated_area"):
            ef = fields_by_doc.get(doc.id, {}).get(key)
            if ef and isinstance(ef.current_value, dict):
                if ef.current_value.get("area_sqm") is None or ef.current_value.get("needs_manual_conversion"):
                    flags.append(
                        {
                            "document": doc,
                            "rule_code": "R03_UNIT_NEEDS_REVIEW",
                            "severity": Flag.Severity.MEDIUM,
                            "message": f"Area '{ef.current_value.get('raw_text', '')}' in {doc.file_name} uses a state-specific or unparsed unit and needs manual conversion.",
                            "details": {"key": key, "area": ef.current_value},
                        }
                    )
    return flags


def rule_r04_invalid_dates(case, docs, fields_by_doc) -> list[dict]:
    flags = []
    today = timezone.localdate()
    date_keys = ("registration_date", "date_of_birth", "record_date", "period_from", "period_to")

    for doc in docs:
        doc_fields = fields_by_doc.get(doc.id, {})
        for key in date_keys:
            ef = doc_fields.get(key)
            if ef and not _is_empty(ef.current_value):
                parsed = _parse_iso_date(ef.current_value)
                if parsed and parsed > today:
                    flags.append(
                        {
                            "document": doc,
                            "rule_code": "R04_INVALID_DATE",
                            "severity": Flag.Severity.HIGH,
                            "message": f"Date '{key}' ({parsed.isoformat()}) in {doc.file_name} is in the future.",
                            "details": {"key": key, "value": parsed.isoformat()},
                        }
                    )

        p_from = _parse_iso_date(getattr(doc_fields.get("period_from"), "current_value", None))
        p_to = _parse_iso_date(getattr(doc_fields.get("period_to"), "current_value", None))
        if p_from and p_to and p_to < p_from:
            flags.append(
                {
                    "document": doc,
                    "rule_code": "R04_INVALID_DATE",
                    "severity": Flag.Severity.HIGH,
                    "message": f"Encumbrance period end date ({p_to.isoformat()}) is before start date ({p_from.isoformat()}) in {doc.file_name}.",
                    "details": {"period_from": p_from.isoformat(), "period_to": p_to.isoformat()},
                }
            )
    return flags


def rule_r05_age_or_dob(case, docs, fields_by_doc) -> list[dict]:
    flags = []
    reg_dates = []
    dobs = []
    for doc in docs:
        df = fields_by_doc.get(doc.id, {})
        if doc.effective_doc_type == Document.DocType.SALE_DEED:
            d = _parse_iso_date(getattr(df.get("registration_date"), "current_value", None))
            if d:
                reg_dates.append((doc, d))
        if doc.effective_doc_type == Document.DocType.ID_PROOF:
            dob = _parse_iso_date(getattr(df.get("date_of_birth"), "current_value", None))
            if dob:
                dobs.append((doc, dob))

    for id_doc, dob in dobs:
        for deed_doc, reg_date in reg_dates:
            if reg_date < dob:
                flags.append(
                    {
                        "document": deed_doc,
                        "rule_code": "R05_AGE_OR_DOB_INVALID",
                        "severity": Flag.Severity.MEDIUM,
                        "message": f"Sale deed registration date ({reg_date.isoformat()}) is before ID holder's date of birth ({dob.isoformat()}).",
                        "details": {"registration_date": reg_date.isoformat(), "date_of_birth": dob.isoformat()},
                    }
                )
            elif reg_date < dob + relativedelta(years=18):
                flags.append(
                    {
                        "document": id_doc,
                        "rule_code": "R05_AGE_OR_DOB_INVALID",
                        "severity": Flag.Severity.MEDIUM,
                        "message": f"Party appears to be under 18 at the deed registration date ({reg_date.isoformat()}).",
                        "details": {"registration_date": reg_date.isoformat(), "date_of_birth": dob.isoformat()},
                    }
                )
    return flags


def rule_r06_missing_stamp_duty(case, docs, fields_by_doc) -> list[dict]:
    flags = []
    for doc in docs:
        if doc.effective_doc_type != Document.DocType.SALE_DEED:
            continue
        df = fields_by_doc.get(doc.id, {})
        cons = getattr(df.get("consideration_amount"), "current_value", None)
        duty = getattr(df.get("stamp_duty_paid"), "current_value", None)
        try:
            cons_num = float(cons) if cons is not None else 0.0
            duty_num = float(duty) if duty is not None else 0.0
        except (TypeError, ValueError):
            continue
        if cons_num > 0 and duty_num <= 0:
            flags.append(
                {
                    "document": doc,
                    "rule_code": "R06_MISSING_STAMP_DUTY",
                    "severity": Flag.Severity.LOW,
                    "message": f"Stamp duty is missing or zero on sale deed {doc.file_name} despite positive consideration.",
                    "details": {"consideration_amount": cons_num, "stamp_duty_paid": duty},
                }
            )
    return flags


def rule_r07_low_consideration(case, docs, fields_by_doc) -> list[dict]:
    flags = []
    for doc in docs:
        if doc.effective_doc_type != Document.DocType.SALE_DEED:
            continue
        ef = fields_by_doc.get(doc.id, {}).get("consideration_amount")
        if ef and ef.current_value is not None:
            try:
                amount = float(ef.current_value)
            except (TypeError, ValueError):
                continue
            if amount < MIN_CONSIDERATION_INR:
                flags.append(
                    {
                        "document": doc,
                        "rule_code": "R07_LOW_CONSIDERATION",
                        "severity": Flag.Severity.MEDIUM,
                        "message": f"Sale consideration (Rs {amount:,.2f}) in {doc.file_name} is implausibly low.",
                        "details": {"consideration_amount": amount, "min_threshold": MIN_CONSIDERATION_INR},
                    }
                )
    return flags


def rule_r08_stale_ec(case, docs, fields_by_doc) -> list[dict]:
    flags = []
    cutoff = timezone.localdate() - relativedelta(months=EC_MAX_AGE_MONTHS)
    for doc in docs:
        if doc.effective_doc_type != Document.DocType.ENCUMBRANCE_CERT:
            continue
        p_to = _parse_iso_date(getattr(fields_by_doc.get(doc.id, {}).get("period_to"), "current_value", None))
        if p_to and p_to < cutoff:
            flags.append(
                {
                    "document": doc,
                    "rule_code": "R08_STALE_EC",
                    "severity": Flag.Severity.LOW,
                    "message": f"Encumbrance certificate period in {doc.file_name} ended on {p_to.isoformat()} (more than {EC_MAX_AGE_MONTHS} months ago).",
                    "details": {"period_to": p_to.isoformat(), "cutoff": cutoff.isoformat()},
                }
            )
    return flags


def rule_r09_active_lien(case, docs, fields_by_doc) -> list[dict]:
    flags = []
    for doc in docs:
        if doc.effective_doc_type != Document.DocType.ENCUMBRANCE_CERT:
            continue
        df = fields_by_doc.get(doc.id, {})
        liens = getattr(df.get("active_liens"), "current_value", None) or []
        is_nil = getattr(df.get("is_nil"), "current_value", None)
        if liens or is_nil is False:
            flags.append(
                {
                    "document": doc,
                    "rule_code": "R09_ACTIVE_LIEN",
                    "severity": Flag.Severity.HIGH,
                    "message": f"Encumbrance certificate {doc.file_name} indicates an active lien or non-nil encumbrance.",
                    "details": {"is_nil": is_nil, "active_liens": liens},
                }
            )
    return flags


VALIDATION_RULES = [
    rule_r00_unreadable_document,
    rule_r01_missing_required_field,
    rule_r02_survey_format,
    rule_r03_unit_needs_review,
    rule_r04_invalid_dates,
    rule_r05_age_or_dob,
    rule_r06_missing_stamp_duty,
    rule_r07_low_consideration,
    rule_r08_stale_ec,
    rule_r09_active_lien,
]


def run_validation_rules(case) -> tuple[list[dict], dict]:
    """Run all deterministic rules R00-R09 on the case's current field values."""
    docs = list(case.documents.order_by("created_at"))
    all_fields = ExtractedField.objects.filter(case=case).select_related("document")
    fields_by_doc: dict = {}
    for ef in all_fields:
        fields_by_doc.setdefault(ef.document_id, {})[ef.key] = ef

    collected: list[dict] = []
    for rule_fn in VALIDATION_RULES:
        collected.extend(rule_fn(case, docs, fields_by_doc))

    return collected, {"rules_run": len(VALIDATION_RULES)}
