import io
import json
import re
import time

from dateutil import parser as date_parser
from django.conf import settings
from rapidfuzz import fuzz

from documents import storage
from documents.models import Document

from .field_catalog import build_json_schema_for_doc_type, get_fields_for_doc_type
from .models import AIRun, ExtractedField

TERMINAL_STATES = {"completed", "partially_completed", "failed", "rejected"}

AREA_UNIT_TO_SQM = {
    "SQ_M": 1.0,
    "SQ_FT": 0.092903,
    "ACRE": 4046.8564,
    "HECTARE": 10000.0,
    "GUNTHA": 101.17,
}

UNIT_ALIASES = {
    "acre": "ACRE",
    "acres": "ACRE",
    "ac": "ACRE",
    "hectare": "HECTARE",
    "hectares": "HECTARE",
    "ha": "HECTARE",
    "sq_m": "SQ_M",
    "sqm": "SQ_M",
    "sq m": "SQ_M",
    "sq.m": "SQ_M",
    "square meter": "SQ_M",
    "square meters": "SQ_M",
    "square metre": "SQ_M",
    "square metres": "SQ_M",
    "sq_ft": "SQ_FT",
    "sqft": "SQ_FT",
    "sq ft": "SQ_FT",
    "sq.ft": "SQ_FT",
    "square feet": "SQ_FT",
    "square foot": "SQ_FT",
    "guntha": "GUNTHA",
    "gunthas": "GUNTHA",
    "gunta": "GUNTHA",
    "guntas": "GUNTHA",
    "bigha": "BIGHA",
    "bighas": "BIGHA",
}


def sanitize_id_last4(value) -> str | None:
    """Ensure government ID numbers never store more than the last 4 characters."""
    if value is None:
        return None
    cleaned = re.sub(r"[^A-Za-z0-9]", "", str(value).strip())
    if not cleaned:
        return None
    return cleaned[-4:]


def normalize_area_value(raw_val) -> tuple[dict | None, bool]:
    """Parse single or compound area values (e.g. '2 acre 10 guntha') into sq m.

    Returns (normalized_dict, parse_ok). For state-specific units like BIGHA,
    sets area_sqm=None so R03 flags manual review.
    """
    if raw_val is None or raw_val == "":
        return None, True

    if isinstance(raw_val, dict):
        raw_text = str(raw_val.get("raw_text") or "").strip()
        unit = str(raw_val.get("unit") or "").strip().upper()
        val = raw_val.get("value")
        if not raw_text and not unit and val is None:
            return None, True
        if raw_text and ("+" in raw_text or len(re.findall(r"\d+(?:\.\d+)?\s*[A-Za-z.]+", raw_text)) > 1):
            parsed, ok = normalize_area_value(raw_text)
            if ok:
                return parsed, True
        if unit in AREA_UNIT_TO_SQM and val is not None:
            try:
                num = float(val)
                if num < 0:
                    return {"raw_text": raw_text or str(raw_val), "area_sqm": None}, False
                return {
                    "value": num,
                    "unit": unit,
                    "raw_text": raw_text or f"{num} {unit}",
                    "area_sqm": round(num * AREA_UNIT_TO_SQM[unit], 4),
                }, True
            except (TypeError, ValueError):
                return {"raw_text": raw_text or str(raw_val), "area_sqm": None}, False
        if unit == "BIGHA":
            return {
                "value": val,
                "unit": "BIGHA",
                "raw_text": raw_text or f"{val} BIGHA",
                "area_sqm": None,
                "needs_manual_conversion": True,
            }, True
        if raw_text:
            return normalize_area_value(raw_text)
        return {"raw_text": str(raw_val), "area_sqm": None}, False

    text = str(raw_val).strip()
    matches = re.findall(r"(\d+(?:\.\d+)?)\s*(sq\.?\s*ft|sq\.?\s*m|square\s+feet|square\s+met(?:er|re)s?|acres?|ac|hectares?|ha|gunthas?|guntas?|bighas?)", text, flags=re.IGNORECASE)
    if not matches:
        return {"raw_text": text, "area_sqm": None}, False

    total_sqm = 0.0
    needs_manual = False
    for num_str, unit_str in matches:
        unit_norm = UNIT_ALIASES.get(re.sub(r"\s+", " ", unit_str.lower().strip()), "OTHER")
        if unit_norm == "BIGHA":
            needs_manual = True
        elif unit_norm in AREA_UNIT_TO_SQM:
            total_sqm += float(num_str) * AREA_UNIT_TO_SQM[unit_norm]
        else:
            needs_manual = True

    first_unit = UNIT_ALIASES.get(re.sub(r"\s+", " ", matches[0][1].lower().strip()), "OTHER")
    return {
        "value": float(matches[0][0]) if len(matches) == 1 else None,
        "unit": first_unit if len(matches) == 1 else "COMPOUND",
        "raw_text": text,
        "area_sqm": None if needs_manual else round(total_sqm, 4),
        **({"needs_manual_conversion": True} if needs_manual else {}),
    }, True


def normalize_date_value(raw_val) -> tuple[str | None, bool]:
    """Parse date strings into ISO YYYY-MM-DD."""
    if raw_val is None or str(raw_val).strip() == "":
        return None, True
    text = str(raw_val).strip()
    try:
        dt = date_parser.parse(text, dayfirst=True)
        return dt.date().isoformat(), True
    except (ValueError, TypeError, OverflowError):
        return text, False


def _estimate_ocr_confidence(doc: Document, source_page: int | None) -> float:
    pages = doc.ocr_pages or []
    if source_page and isinstance(pages, list):
        for p in pages:
            if p.get("page") == source_page and p.get("avg_confidence") is not None:
                return float(p["avg_confidence"])
    if pages and isinstance(pages, list):
        confs = [float(p["avg_confidence"]) for p in pages if p.get("avg_confidence") is not None]
        if confs:
            return sum(confs) / len(confs)

    text = doc.ocr_text or ""
    if not text:
        return 0.85
    non_alnum = sum(1 for ch in text if not ch.isalnum() and not ch.isspace())
    noisy_ratio = non_alnum / max(1, len(text))
    return 0.6 if noisy_ratio > 0.25 else 0.85


def compute_combined_confidence(
    llm_confidence: float,
    ocr_confidence: float,
    source_snippet: str | None,
    ocr_text: str,
) -> float:
    """Compute 0.6*llm + 0.4*ocr, capped at 0.5 if snippet isn't grounded in OCR text."""
    combined = 0.6 * max(0.0, min(1.0, llm_confidence)) + 0.4 * max(0.0, min(1.0, ocr_confidence))
    if ocr_text and source_snippet:
        ratio = fuzz.partial_ratio(source_snippet.lower().strip(), ocr_text.lower())
        if ratio < 80:
            combined = min(combined, 0.5)
    elif ocr_text and not source_snippet:
        combined = min(combined, 0.5)
    return round(combined, 4)


def _run_sarvam_doc_extract(doc: Document, file_bytes: bytes, schema: dict, doc_type: str) -> dict:
    """Run Sarvam Document AI schema-based extraction."""
    from sarvamai import SarvamAI

    api_key = getattr(settings, "SARVAM_API_KEY", "")
    if not api_key:
        raise RuntimeError("SARVAM_API_KEY is not configured.")

    client = SarvamAI(api_subscription_key=api_key)
    job = client.doc_ai.extract(
        file=[(doc.file_name, io.BytesIO(file_bytes), doc.mime_type)],
        schema=json.dumps(schema),
        language="en-IN",
        output_format="json",
        mode="advanced",
    )

    status_resp = None
    for _ in range(60):
        status_resp = client.doc_ai.get_status(job_id=job.job_id)
        if status_resp.status in TERMINAL_STATES:
            break
        time.sleep(2)

    if not status_resp or status_resp.status not in ("completed", "partially_completed"):
        raise RuntimeError(
            f"Sarvam doc_ai.extract ended with status: {getattr(status_resp, 'status', 'timeout')}"
        )

    results = client.doc_ai.get_results(job_id=job.job_id, include="details")
    return results.model_dump() if hasattr(results, "model_dump") else dict(results)


def _extract_provenance(key: str, annotations: dict, source_map: dict) -> tuple[float, int | None, str | None]:
    """Pull confidence, source_page, and source_snippet from Sarvam annotations/source_map."""
    ann = annotations.get(key) if isinstance(annotations, dict) else None
    src = source_map.get(key) if isinstance(source_map, dict) else None

    llm_conf = 0.85
    page = None
    snippet = None

    if isinstance(ann, list) and ann:
        ann = ann[0]

    if isinstance(ann, dict):
        if ann.get("confidence") is not None:
            llm_conf = float(ann["confidence"])
        elif any(isinstance(v, dict) and v.get("confidence") is not None for v in ann.values()):
            confs = [float(v["confidence"]) for v in ann.values() if isinstance(v, dict) and v.get("confidence") is not None]
            if confs:
                llm_conf = sum(confs) / len(confs)
        if ann.get("page") is not None:
            page = int(ann["page"])
        elif isinstance(ann.get("sources"), list) and ann["sources"]:
            s0 = ann["sources"][0]
            if isinstance(s0, dict) and s0.get("page_num") is not None:
                page = int(s0["page_num"])
        if ann.get("snippet") or ann.get("source_snippet"):
            snippet = str(ann.get("snippet") or ann.get("source_snippet"))[:200]

    if isinstance(src, dict):
        if page is None and src.get("page") is not None:
            page = int(src["page"])
        if page is None and src.get("page_number") is not None:
            page = int(src["page_number"])
        if page is None and src.get("page_num") is not None:
            page = int(src["page_num"])
        if snippet is None and (src.get("snippet") or src.get("text")):
            snippet = str(src.get("snippet") or src.get("text"))[:200]
    elif isinstance(src, list) and src:
        first = src[0]
        if isinstance(first, dict):
            if page is None and (first.get("page") is not None or first.get("page_number") is not None or first.get("page_num") is not None):
                page = int(first.get("page") or first.get("page_number") or first.get("page_num"))
            if snippet is None and (first.get("snippet") or first.get("text")):
                snippet = str(first.get("snippet") or first.get("text"))[:200]

    return llm_conf, page, snippet


def _is_missing_value(val) -> bool:
    if val is None or val == "" or val == [] or val == {}:
        return True
    if isinstance(val, dict):
        return all(_is_missing_value(v) for v in val.values())
    return False


def extract_document_fields(doc: Document) -> list[ExtractedField]:
    """Extract catalog fields for a document via Sarvam Doc AI, post-process, and store rows."""
    doc_type = doc.effective_doc_type
    catalog_fields = [f for f in get_fields_for_doc_type(doc_type) if f.get("ai_extract", True)]
    if not catalog_fields:
        return []

    schema = build_json_schema_for_doc_type(doc_type)
    file_bytes = storage.get(doc.file_key)
    start = time.monotonic()
    raw_payload: dict = {}

    try:
        raw_payload = _run_sarvam_doc_extract(doc, file_bytes, schema, doc_type)
        AIRun.objects.create(
            case=doc.case,
            document=doc,
            stage=AIRun.Stage.EXTRACT,
            provider=AIRun.Provider.SARVAM,
            model="doc-ai-extract-advanced",
            input_ref=json.dumps({"file_key": doc.file_key, "doc_type": doc_type}),
            output_raw=json.dumps(raw_payload, default=str),
            status=AIRun.Status.OK,
            latency_ms=int((time.monotonic() - start) * 1000),
        )
    except Exception as exc:
        AIRun.objects.create(
            case=doc.case,
            document=doc,
            stage=AIRun.Stage.EXTRACT,
            provider=AIRun.Provider.SARVAM,
            model="doc-ai-extract-advanced",
            input_ref=json.dumps({"file_key": doc.file_key, "doc_type": doc_type}),
            output_raw=json.dumps(raw_payload, default=str),
            status=AIRun.Status.ERROR,
            error=str(exc),
            latency_ms=int((time.monotonic() - start) * 1000),
        )
        raise

    result_data = raw_payload.get("result") or {}
    annotations = raw_payload.get("annotations") or {}
    source_map = raw_payload.get("source_map") or {}

    saved_fields: list[ExtractedField] = []
    for field_def in catalog_fields:
        key = field_def["key"]
        raw_val = result_data.get(key)
        value_en = result_data.get(f"{key}_en")

        llm_conf, source_page, source_snippet = _extract_provenance(key, annotations, source_map)

        # Post-processing in code
        parse_ok = True
        if key == "id_last4" or field_def.get("sensitive"):
            raw_val = sanitize_id_last4(raw_val)
        elif field_def["type"] == "date":
            raw_val, parse_ok = normalize_date_value(raw_val)
        elif field_def["type"] == "area":
            raw_val, parse_ok = normalize_area_value(raw_val)

        if _is_missing_value(raw_val):
            final_val = None
            field_status = ExtractedField.Status.MISSING
            confidence = 0.0
        else:
            final_val = raw_val
            field_status = ExtractedField.Status.AI_EXTRACTED
            ocr_conf = _estimate_ocr_confidence(doc, source_page)
            confidence = compute_combined_confidence(
                llm_conf,
                ocr_conf,
                source_snippet,
                doc.ocr_text or "",
            )
            if not parse_ok:
                confidence = min(confidence, 0.3)

        existing = ExtractedField.objects.filter(document=doc, key=key).first()
        if existing is None:
            obj = ExtractedField.objects.create(
                document=doc,
                case=doc.case,
                key=key,
                ai_value=final_val,
                current_value=final_val,
                value_en=value_en,
                confidence=confidence,
                source_page=source_page,
                source_snippet=source_snippet,
                status=field_status,
            )
        else:
            # Never overwrite ai_value after creation or overwrite admin edits
            if existing.status not in (
                ExtractedField.Status.EDITED,
                ExtractedField.Status.CONFIRMED,
            ):
                existing.current_value = final_val
                existing.value_en = value_en
                existing.confidence = confidence
                existing.source_page = source_page
                existing.source_snippet = source_snippet
                existing.status = field_status
                existing.save(
                    update_fields=[
                        "current_value",
                        "value_en",
                        "confidence",
                        "source_page",
                        "source_snippet",
                        "status",
                        "updated_at",
                    ]
                )
            obj = existing
        saved_fields.append(obj)

    return saved_fields
