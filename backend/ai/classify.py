import io
import json
import time

from django.conf import settings

from documents import storage
from documents.models import Document

from .models import AIRun

LAND_DOC_CATEGORIES = [
    {
        "type": "SALE_DEED",
        "description": "Registered sale deed, conveyance deed, or transfer deed showing seller, buyer, registration number, survey number, consideration, and stamp duty.",
    },
    {
        "type": "RECORD_OF_RIGHTS",
        "description": "Indian land Record of Rights extract such as 7/12 (Satbara), Khata, Khatauni, Jamabandi, Patta, or Pahani listing survey/khasra number, owner/khatedar names, area, and mutation entries.",
    },
    {
        "type": "ID_PROOF",
        "description": "Government-issued personal identity card such as Aadhaar, PAN card, Voter ID, Driving License, or Passport.",
    },
    {
        "type": "ENCUMBRANCE_CERT",
        "description": "Encumbrance Certificate (EC) or Non-Encumbrance Certificate issued by Sub-Registrar showing search period, nil status, or mortgages/liens.",
    },
    {
        "type": "SITE_MAP",
        "description": "Land parcel sketch, FMB (Field Measurement Book), Tippan, Naksha, or survey site map showing plot boundaries and dimensions.",
    },
    {
        "type": "OTHER",
        "description": "Any other supporting document that does not fit the land document categories above.",
    },
]

TERMINAL_STATES = {"completed", "partially_completed", "failed", "rejected"}


def _run_sarvam_doc_classify(doc: Document, file_bytes: bytes) -> dict:
    """Classify the uploaded document directly using Sarvam Document AI classify."""
    from sarvamai import SarvamAI
    from sarvamai.types import (
        DocAiClassifyCategory,
        DocAiClassifyConfig,
        DocAiClassifyJobRequest,
        DocAiClassifyOutput,
    )

    api_key = getattr(settings, "SARVAM_API_KEY", "")
    if not api_key:
        raise RuntimeError("SARVAM_API_KEY is not configured.")

    client = SarvamAI(api_subscription_key=api_key)
    categories = [
        DocAiClassifyCategory(type=c["type"], description=c["description"])
        for c in LAND_DOC_CATEGORIES
    ]
    req = DocAiClassifyJobRequest(
        config=DocAiClassifyConfig(
            categories=categories,
            unmatched_behavior="other",
            label_mode="single",
        ),
        max_pages=3,
        language="en-IN",
        output=DocAiClassifyOutput(include_evidence=True),
    )
    accepted = client.doc_ai.classify(
        request=req,
        file=[(doc.file_name, io.BytesIO(file_bytes), doc.mime_type)],
    )

    status_resp = None
    for _ in range(60):
        status_resp = client.doc_ai.get_status(job_id=accepted.job_id)
        if status_resp.status in TERMINAL_STATES:
            break
        time.sleep(2)

    if not status_resp or status_resp.status not in ("completed", "partially_completed"):
        raise RuntimeError(
            f"Sarvam doc_ai.classify ended with status: {getattr(status_resp, 'status', 'timeout')}"
        )

    results = client.doc_ai.get_results(job_id=accepted.job_id, include="details")
    res_obj = getattr(results, "result", None)
    doc_type = getattr(res_obj, "type", None) or Document.DocType.OTHER
    if doc_type not in Document.DocType.values:
        doc_type = Document.DocType.OTHER

    return {
        "doc_type": doc_type,
        "confidence": getattr(res_obj, "confidence", None),
        "reason": getattr(res_obj, "reasoning", None),
        "classification_status": getattr(res_obj, "classification_status", None),
        "raw": results.model_dump() if hasattr(results, "model_dump") else str(results),
    }


def classify_document(doc: Document) -> Document:
    """Classify a document using Sarvam Document AI (primary) and save doc_type_ai."""
    file_bytes = storage.get(doc.file_key)
    start = time.monotonic()
    raw_output = ""

    try:
        res = _run_sarvam_doc_classify(doc, file_bytes)
        raw_output = json.dumps(res.get("raw", res), default=str)
        doc_type = res.get("doc_type") or Document.DocType.OTHER
        if doc_type not in Document.DocType.values:
            doc_type = Document.DocType.OTHER

        doc.doc_type_ai = doc_type
        doc.save(update_fields=["doc_type_ai", "updated_at"])

        AIRun.objects.create(
            case=doc.case,
            document=doc,
            stage=AIRun.Stage.CLASSIFY,
            provider=AIRun.Provider.SARVAM,
            model="doc-ai-classify",
            input_ref=doc.file_key,
            output_raw=raw_output,
            status=AIRun.Status.OK,
            latency_ms=int((time.monotonic() - start) * 1000),
        )
    except Exception as exc:
        AIRun.objects.create(
            case=doc.case,
            document=doc,
            stage=AIRun.Stage.CLASSIFY,
            provider=AIRun.Provider.SARVAM,
            model="doc-ai-classify",
            input_ref=doc.file_key,
            output_raw=raw_output,
            status=AIRun.Status.ERROR,
            error=str(exc),
            latency_ms=int((time.monotonic() - start) * 1000),
        )
        raise

    return doc
