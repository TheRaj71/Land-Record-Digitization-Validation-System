"""AI triage for citizen complaints & inter-admin requests using TypeSafe System One (jev) with deterministic fallback."""

import json
import threading
import time

from django.conf import settings

from ai.models import AIRun

from .models import AdminRequest, Complaint

CATEGORY_DESCRIPTIONS = {
    Complaint.Category.DELAY_IN_VERIFICATION: "Case stuck, pending too long, slow review or delayed approval.",
    Complaint.Category.OCR_OR_DATA_ERROR: "AI misread text, wrong survey number, wrong owner name, or wrong extracted field.",
    Complaint.Category.DOCUMENT_UPLOAD_ISSUE: "Cannot upload PDF/image, file rejected, preview or signed URL error.",
    Complaint.Category.OWNERSHIP_DISPUTE: "Conflicting ownership claim, unauthorized sale, or wrong owner on verified parcel.",
    Complaint.Category.FRAUD_OR_IMPERSONATION: "Fake document, forged deed, impersonation, or duplicate fraudulent claim.",
    Complaint.Category.BOUNDARY_DISCREPANCY: "Incorrect land area, unit conversion mismatch, or boundary sketch error.",
    Complaint.Category.OFFICER_CONDUCT: "Complaint about an officer's decision, note, or behavior.",
    Complaint.Category.OTHER: "General question or issue not matching any specific category.",
}

PRIORITY_RUBRIC = [
    "Low urgency: general feedback or minor cosmetic/non-blocking question.",
    "Medium urgency: normal support issue, typo correction, or routine verification inquiry.",
    "High urgency: blocked submission, ownership dispute, or long verification delay.",
    "Urgent: active fraud, forged document, impersonation, or critical legal dispute.",
]
PRIORITY_LEVELS = [
    Complaint.Priority.LOW,
    Complaint.Priority.MEDIUM,
    Complaint.Priority.HIGH,
    Complaint.Priority.URGENT,
]

REQUEST_TYPE_DESCRIPTIONS = {
    AdminRequest.RequestType.SECOND_OPINION: "Requesting another officer to review ambiguous documents or flags.",
    AdminRequest.RequestType.FIELD_VERIFICATION: "Requesting physical/revenue-office field inspection of land or boundaries.",
    AdminRequest.RequestType.ESCALATION: "Escalating a high-risk, R21 conflict, or suspected fraud case to senior admin.",
    AdminRequest.RequestType.ROLE_OR_ACCESS: "Requesting admin role promotion, deactivation, or account access change.",
    AdminRequest.RequestType.COMPLAINT_FOLLOWUP: "Internal follow-up to resolve a citizen complaint ticket.",
    AdminRequest.RequestType.OTHER: "Other internal administrative coordination request.",
}


class _ThreadClients(threading.local):
    def __init__(self) -> None:
        from typesafe_sdk import TypeSafeClient

        self.client = TypeSafeClient(api_key=settings.TYPESAFE_API_KEY)


_thread_clients: _ThreadClients | None = None


def _get_typesafe_client():
    global _thread_clients
    if _thread_clients is None:
        _thread_clients = _ThreadClients()
    return _thread_clients.client


def _keyword_fallback_complaint(subject: str, description: str) -> dict:
    text = f"{subject} {description}".lower()
    if any(w in text for w in ("fraud", "forged", "fake", "impersonat", "scam")):
        return {
            "category": Complaint.Category.FRAUD_OR_IMPERSONATION,
            "priority": Complaint.Priority.URGENT,
            "confidence": 0.75,
            "reason": "Matched fraud/forgery keywords (deterministic fallback).",
        }
    if any(w in text for w in ("dispute", "wrong owner", "someone else owns", "ownership")):
        return {
            "category": Complaint.Category.OWNERSHIP_DISPUTE,
            "priority": Complaint.Priority.HIGH,
            "confidence": 0.72,
            "reason": "Matched ownership dispute keywords (deterministic fallback).",
        }
    if any(w in text for w in ("ocr", "misread", "wrong name", "wrong survey", "extracted", "typo")):
        return {
            "category": Complaint.Category.OCR_OR_DATA_ERROR,
            "priority": Complaint.Priority.MEDIUM,
            "confidence": 0.72,
            "reason": "Matched OCR/extraction error keywords (deterministic fallback).",
        }
    if any(w in text for w in ("upload", "pdf", "file", "error", "preview", "size")):
        return {
            "category": Complaint.Category.DOCUMENT_UPLOAD_ISSUE,
            "priority": Complaint.Priority.MEDIUM,
            "confidence": 0.7,
            "reason": "Matched document upload keywords (deterministic fallback).",
        }
    if any(w in text for w in ("area", "bigha", "guntha", "acre", "boundary", "map")):
        return {
            "category": Complaint.Category.BOUNDARY_DISCREPANCY,
            "priority": Complaint.Priority.MEDIUM,
            "confidence": 0.7,
            "reason": "Matched area/boundary keywords (deterministic fallback).",
        }
    if any(w in text for w in ("delay", "pending", "stuck", "days", "slow", "waiting")):
        return {
            "category": Complaint.Category.DELAY_IN_VERIFICATION,
            "priority": Complaint.Priority.HIGH,
            "confidence": 0.7,
            "reason": "Matched delay keywords (deterministic fallback).",
        }
    if any(w in text for w in ("officer", "rude", "bribe", "conduct", "admin")):
        return {
            "category": Complaint.Category.OFFICER_CONDUCT,
            "priority": Complaint.Priority.HIGH,
            "confidence": 0.7,
            "reason": "Matched officer conduct keywords (deterministic fallback).",
        }
    return {
        "category": Complaint.Category.OTHER,
        "priority": Complaint.Priority.MEDIUM,
        "confidence": 0.5,
        "reason": "Default category (deterministic fallback).",
    }


def _call_typesafe_complaint(subject: str, description: str) -> dict:
    from typesafe_sdk import Choice, Score

    client = _get_typesafe_client()
    state = f"Subject: {subject}\nDescription: {description}"
    model_name = getattr(settings, "TYPESAFE_MODEL", "jev-latest")

    resp = client.system_one(
        state=state,
        model=model_name,
        questions={
            "category": Choice(
                instructions="Choose the single best category for this Indian land-record citizen complaint.",
                criteria=CATEGORY_DESCRIPTIONS,
            ),
            "priority": Score(
                instructions="Rate the urgency of this complaint from 0 (low) to 3 (urgent).",
                criteria=PRIORITY_RUBRIC,
            ),
        },
    )

    cat_ans = resp.choices["category"]
    category = getattr(cat_ans, "choice", Complaint.Category.OTHER)
    if category not in Complaint.Category.values:
        category = Complaint.Category.OTHER

    probs = getattr(cat_ans, "probabilities", None) or {}
    conf = float(probs.get(category, 0.85)) if isinstance(probs, dict) else 0.85

    score_ans = resp.scores["priority"]
    raw_score = getattr(score_ans, "score", 1)
    idx = max(0, min(len(PRIORITY_LEVELS) - 1, round(float(raw_score))))
    priority = PRIORITY_LEVELS[idx]

    return {
        "category": category,
        "priority": priority,
        "confidence": round(conf, 4),
        "reason": f"Auto-tagged by TypeSafe System One ({model_name}).",
    }


def triage_complaint(subject: str, description: str, case=None) -> dict:
    """Classify a complaint into predefined categories using TypeSafe jev (with safe fallback)."""
    api_key = getattr(settings, "TYPESAFE_API_KEY", "")
    if not api_key:
        return _keyword_fallback_complaint(subject, description)

    start = time.monotonic()
    model_name = getattr(settings, "TYPESAFE_MODEL", "jev-latest")
    try:
        res = _call_typesafe_complaint(subject, description)
        if case is not None:
            AIRun.objects.create(
                case=case,
                stage=AIRun.Stage.TRIAGE,
                provider=AIRun.Provider.TYPESAFE,
                model=model_name,
                input_ref=f"{subject}\n{description}",
                output_raw=json.dumps(res),
                status=AIRun.Status.OK,
                latency_ms=int((time.monotonic() - start) * 1000),
            )
        return res
    except Exception as exc:
        if case is not None:
            AIRun.objects.create(
                case=case,
                stage=AIRun.Stage.TRIAGE,
                provider=AIRun.Provider.TYPESAFE,
                model=model_name,
                input_ref=f"{subject}\n{description}",
                status=AIRun.Status.ERROR,
                error=str(exc),
                latency_ms=int((time.monotonic() - start) * 1000),
            )
        return _keyword_fallback_complaint(subject, description)


def triage_admin_request(title: str, message: str) -> str:
    """Suggest an internal request_type using TypeSafe jev or keyword fallback."""
    api_key = getattr(settings, "TYPESAFE_API_KEY", "")
    if api_key:
        try:
            from typesafe_sdk import Choice

            client = _get_typesafe_client()
            resp = client.system_one(
                state=f"Title: {title}\nMessage: {message}",
                model=getattr(settings, "TYPESAFE_MODEL", "jev-latest"),
                questions={
                    "request_type": Choice(
                        instructions="Choose the best internal administrative request type.",
                        criteria=REQUEST_TYPE_DESCRIPTIONS,
                    )
                },
            )
            choice = getattr(resp.choices["request_type"], "choice", None)
            if choice in AdminRequest.RequestType.values:
                return choice
        except Exception:
            pass

    text = f"{title} {message}".lower()
    if any(w in text for w in ("field", "inspect", "site", "surveyor")):
        return AdminRequest.RequestType.FIELD_VERIFICATION
    if any(w in text for w in ("escalat", "r21", "fraud", "critical")):
        return AdminRequest.RequestType.ESCALATION
    if any(w in text for w in ("complaint", "ticket", "cmp-")):
        return AdminRequest.RequestType.COMPLAINT_FOLLOWUP
    if any(w in text for w in ("role", "promote", "access", "deactivate")):
        return AdminRequest.RequestType.ROLE_OR_ACCESS
    if any(w in text for w in ("opinion", "second", "review", "check")):
        return AdminRequest.RequestType.SECOND_OPINION
    return AdminRequest.RequestType.OTHER
