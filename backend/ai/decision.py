"""Deterministic decision scoring engine (Section 12)."""

from django.db.models import Max

from cases.models import Case

from .config import (
    APPROVE_MIN_SCORE,
    HIGH_FLAG_PENALTY,
    MAX_HIGH_FLAG_PENALTY,
    REJECT_BELOW_SCORE,
    RULE_SEVERITY_WEIGHTS,
    SCORE_WEIGHTS,
)
from .crosscheck import rebuild_canonical_fields, run_crosschecks, sync_flags
from .explain import generate_explanation
from .field_catalog import get_fields_for_doc_type
from .models import Decision, ExtractedField, Flag
from .risk import run_risk_checks
from .rules import VALIDATION_RULES, run_validation_rules


def compute_decision_metrics(case: Case, cross_metrics: dict | None = None) -> tuple[float, str, dict]:
    """Compute score, recommendation, and score components deterministically."""
    docs = list(case.documents.all())
    fields = list(ExtractedField.objects.filter(case=case).select_related("document"))

    # 1. completeness & avg_confidence over required catalog fields
    required_total = 0
    required_present = 0
    present_confidences: list[float] = []

    fields_by_doc: dict = {}
    for ef in fields:
        fields_by_doc.setdefault(ef.document_id, {})[ef.key] = ef

    for doc in docs:
        dt = doc.effective_doc_type
        req_defs = [f for f in get_fields_for_doc_type(dt) if f.get("required")]
        doc_map = fields_by_doc.get(doc.id, {})
        for fdef in req_defs:
            required_total += 1
            ef = doc_map.get(fdef["key"])
            if ef and ef.status != ExtractedField.Status.MISSING and ef.current_value not in (None, "", [], {}):
                required_present += 1
                present_confidences.append(float(ef.confidence or 0.0))

    completeness = (required_present / required_total) if required_total > 0 else 0.0
    avg_confidence = (
        sum(present_confidences) / len(present_confidences)
        if present_confidences
        else 0.0
    )

    # 2. rules_score across all non-INFO flags
    all_flags = list(Flag.objects.filter(case=case))
    open_flags = [f for f in all_flags if f.status == Flag.Status.OPEN]

    failed_weight = sum(
        RULE_SEVERITY_WEIGHTS.get(f.severity, 0)
        for f in open_flags
        if f.severity != Flag.Severity.INFO
    )
    # Denominator includes all rules run (base validation rules * 2 weight + any raised flags' weight)
    baseline_weight = max(1, len(VALIDATION_RULES) * RULE_SEVERITY_WEIGHTS["MEDIUM"])
    total_weight = max(baseline_weight, failed_weight + sum(
        RULE_SEVERITY_WEIGHTS.get(f.severity, 0)
        for f in all_flags
        if f.status != Flag.Status.OPEN and f.severity != Flag.Severity.INFO
    ))
    rules_score = max(0.0, 1.0 - (failed_weight / total_weight))

    # 3. consistency from cross-check metrics (fallback: count open cross-check flags)
    if cross_metrics and cross_metrics.get("checks_run", 0) > 0:
        consistency = cross_metrics["checks_passed"] / cross_metrics["checks_run"]
    else:
        cross_open = sum(1 for f in open_flags if f.rule_code.startswith("R1"))
        consistency = 1.0 if cross_open == 0 else max(0.0, 1.0 - 0.25 * cross_open)

    base_score = 100.0 * (
        SCORE_WEIGHTS["completeness"] * completeness
        + SCORE_WEIGHTS["avg_confidence"] * avg_confidence
        + SCORE_WEIGHTS["rules_score"] * rules_score
        + SCORE_WEIGHTS["consistency"] * consistency
    )

    open_high_count = sum(1 for f in open_flags if f.severity == Flag.Severity.HIGH)
    has_open_critical = any(f.severity == Flag.Severity.CRITICAL for f in open_flags)
    penalties = min(MAX_HIGH_FLAG_PENALTY, HIGH_FLAG_PENALTY * open_high_count)
    score = round(max(0.0, base_score - penalties), 2)

    if has_open_critical or score < REJECT_BELOW_SCORE:
        recommendation = Decision.Recommendation.RECOMMEND_REJECT
    elif score >= APPROVE_MIN_SCORE and open_high_count == 0 and completeness == 1.0:
        recommendation = Decision.Recommendation.RECOMMEND_APPROVE
    else:
        recommendation = Decision.Recommendation.NEEDS_REVIEW

    components = {
        "completeness": round(completeness, 4),
        "avg_confidence": round(avg_confidence, 4),
        "rules_score": round(rules_score, 4),
        "consistency": round(consistency, 4),
        "penalties": penalties,
    }
    return score, recommendation, components


def create_decision(
    case: Case,
    triggered_by: str = Decision.TriggeredBy.PIPELINE,
    cross_metrics: dict | None = None,
) -> Decision:
    """Compute deterministic score + recommendation, generate explanation, and persist Decision."""
    score, recommendation, components = compute_decision_metrics(case, cross_metrics=cross_metrics)
    open_flags = list(Flag.objects.filter(case=case, status=Flag.Status.OPEN))
    explanation = generate_explanation(case, score, recommendation, components, open_flags)

    max_ver = case.decisions.aggregate(m=Max("version")).get("m") or 0
    return Decision.objects.create(
        case=case,
        version=max_ver + 1,
        score=score,
        recommendation=recommendation,
        components=components,
        explanation=explanation,
        triggered_by=triggered_by,
    )


def run_risk_and_decision(
    case: Case,
    triggered_by: str = Decision.TriggeredBy.FIELD_EDIT,
) -> tuple[list[Flag], Decision]:
    """Full deterministic re-evaluation: canonicals -> validate -> crosscheck -> risk -> decision."""
    rebuild_canonical_fields(case)
    val_specs, _ = run_validation_rules(case)
    cross_specs, cross_metrics = run_crosschecks(case)
    risk_specs = run_risk_checks(case)
    flags = sync_flags(case, val_specs + cross_specs + risk_specs)
    decision = create_decision(case, triggered_by=triggered_by, cross_metrics=cross_metrics)
    return flags, decision
