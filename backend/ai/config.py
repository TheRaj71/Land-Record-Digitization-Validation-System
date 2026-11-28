"""Configurable thresholds, regex patterns, and scoring weights for the AI pipeline."""

DEFAULT_SURVEY_REGEX = r"^\d{1,5}([/-][A-Za-z0-9]{1,5})*$"

STATE_SURVEY_REGEX: dict[str, str] = {
    # Extend per state as needed; falls back to DEFAULT_SURVEY_REGEX.
}

NAME_MATCH_THRESHOLD = 85
LOCATION_MATCH_THRESHOLD = 85
AREA_TOLERANCE_MEDIUM = 0.05  # 5%
AREA_TOLERANCE_HIGH = 0.15    # 15%
EC_MAX_AGE_MONTHS = 12
MIN_CONSIDERATION_INR = 1000
DOC_TYPE_MISMATCH_CONFIDENCE = 0.7

# Decision engine weights & thresholds (used in Stage 6)
SCORE_WEIGHTS = {
    "completeness": 0.25,
    "avg_confidence": 0.25,
    "rules_score": 0.30,
    "consistency": 0.20,
}

RULE_SEVERITY_WEIGHTS = {
    "INFO": 0,
    "LOW": 1,
    "MEDIUM": 2,
    "HIGH": 4,
    "CRITICAL": 8,
}

HIGH_FLAG_PENALTY = 10
MAX_HIGH_FLAG_PENALTY = 30
APPROVE_MIN_SCORE = 85.0
REJECT_BELOW_SCORE = 55.0
