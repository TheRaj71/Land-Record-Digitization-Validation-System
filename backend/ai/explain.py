"""Plain-language decision explanation using Gemini with guaranteed template fallback."""

import json
import time

from django.conf import settings

from .models import AIRun, Flag

EXPLAIN_INSTRUCTIONS = (
    "You explain a land-record verification result to a government officer. "
    "You are given the score components and the list of open flags. "
    "Write at most 5 short sentences in plain English. "
    "Mention the strongest reasons for the recommendation and the single most important thing the officer should check first. "
    "Do not change or contradict the recommendation. Do not invent facts that are not in the input."
)

SEVERITY_ORDER = {
    Flag.Severity.CRITICAL: 0,
    Flag.Severity.HIGH: 1,
    Flag.Severity.MEDIUM: 2,
    Flag.Severity.LOW: 3,
    Flag.Severity.INFO: 4,
}


def build_template_explanation(
    score: float,
    recommendation: str,
    components: dict,
    open_flags: list[Flag],
) -> str:
    """Deterministic plain-English summary used when Gemini is unavailable or rate-limited."""
    sorted_flags = sorted(
        open_flags,
        key=lambda f: SEVERITY_ORDER.get(f.severity, 99),
    )
    top_flags = sorted_flags[:3]

    rec_label = {
        "RECOMMEND_APPROVE": "Recommended for approval",
        "NEEDS_REVIEW": "Needs officer review",
        "RECOMMEND_REJECT": "Recommended for rejection",
    }.get(recommendation, recommendation)

    if not top_flags:
        return (
            f"{rec_label} with a verification score of {score:.1f}/100. "
            f"All checked fields, validation rules, and cross-document checks passed with no open flags."
        )

    top_reasons = "; ".join(f"[{f.severity}] {f.message}" for f in top_flags)
    first_check = top_flags[0].message
    return (
        f"{rec_label} with a verification score of {score:.1f}/100 "
        f"(completeness {components.get('completeness', 0) * 100:.0f}%, "
        f"rules {components.get('rules_score', 0) * 100:.0f}%). "
        f"Key findings: {top_reasons}. "
        f"Check first: {first_check}"
    )


def _call_gemini_explain(prompt_text: str) -> str:
    """Call Gemini REST API with strict 10s timeout so network stalls never block the pipeline."""
    import requests

    api_key = getattr(settings, "GEMINI_API_KEY", "")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured.")

    model_name = getattr(settings, "GEMINI_MODEL", "gemini-4-hydrogen")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
    resp = requests.post(
        url,
        params={"key": api_key},
        json={
            "contents": [{"parts": [{"text": prompt_text}]}],
            "generationConfig": {"temperature": 0.2},
        },
        timeout=10,
    )
    resp.raise_for_status()
    data = resp.json()
    candidates = data.get("candidates") or []
    if candidates:
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts).strip()
        if text:
            return text
    return ""


def generate_explanation(
    case,
    score: float,
    recommendation: str,
    components: dict,
    open_flags: list[Flag],
) -> str:
    """Generate a plain-language officer summary; never fails the pipeline on Gemini errors/429."""
    template_text = build_template_explanation(score, recommendation, components, open_flags)
    api_key = getattr(settings, "GEMINI_API_KEY", "")
    if not api_key:
        return template_text

    payload = {
        "reference_no": case.reference_no,
        "score": round(score, 2),
        "recommendation": recommendation,
        "components": components,
        "open_flags": [
            {"rule_code": f.rule_code, "severity": f.severity, "message": f.message}
            for f in sorted(open_flags, key=lambda x: SEVERITY_ORDER.get(x.severity, 99))[:10]
        ],
    }
    prompt_text = f"{EXPLAIN_INSTRUCTIONS}\n\nInput:\n{json.dumps(payload, indent=2)}"
    model_name = getattr(settings, "GEMINI_MODEL", "gemini-4-hydrogen")
    start = time.monotonic()

    try:
        text = _call_gemini_explain(prompt_text)
        if not text:
            raise RuntimeError("Empty explanation from Gemini.")
        AIRun.objects.create(
            case=case,
            stage=AIRun.Stage.EXPLAIN,
            provider=AIRun.Provider.GEMINI,
            model=model_name,
            input_ref=prompt_text,
            output_raw=text,
            status=AIRun.Status.OK,
            latency_ms=int((time.monotonic() - start) * 1000),
        )
        return text
    except Exception as exc:
        AIRun.objects.create(
            case=case,
            stage=AIRun.Stage.EXPLAIN,
            provider=AIRun.Provider.GEMINI,
            model=model_name,
            input_ref=prompt_text,
            status=AIRun.Status.ERROR,
            error=str(exc),
            latency_ms=int((time.monotonic() - start) * 1000),
        )
        return template_text
