import io
import json
import time
import zipfile

import requests
from django.conf import settings
from pypdf import PdfReader

from documents import storage
from documents.models import Document

from .models import AIRun

GEMINI_OCR_PROMPT = (
    "Transcribe all text on this page exactly, preserving the original language. "
    "Do not translate."
)
MIN_READABLE_CHARS = 30
RETRY_BACKOFFS = (2, 5)


def _extract_page_text(page_obj: dict) -> str:
    direct = page_obj.get("text") or page_obj.get("markdown") or ""
    if direct:
        return direct
    blocks = page_obj.get("blocks")
    if isinstance(blocks, list):
        ordered = sorted(blocks, key=lambda b: b.get("reading_order", 0) if isinstance(b, dict) else 0)
        return "\n".join(
            str(b.get("text") or "").strip()
            for b in ordered
            if isinstance(b, dict) and b.get("text")
        )
    return ""


def _extract_pages_from_sarvam_zip(zip_bytes: bytes) -> list[dict]:
    """Parse Sarvam Document AI ZIP output into per-page {page, text, avg_confidence}."""
    pages: list[dict] = []
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        names = sorted(zf.namelist())
        json_files = [n for n in names if n.endswith(".json") and "manifest" not in n.lower()]
        md_files = [n for n in names if n.endswith(".md") or n.endswith(".txt")]

        for idx, name in enumerate(json_files, start=1):
            raw = json.loads(zf.read(name).decode("utf-8", errors="replace"))
            text = (
                raw.get("text")
                or raw.get("markdown")
                or raw.get("content")
                or ""
            )
            if not text and isinstance(raw.get("pages"), list):
                for p_idx, p in enumerate(raw["pages"], start=1):
                    p_text = _extract_page_text(p)
                    pages.append(
                        {
                            "page": p.get("page_number") or p.get("page_num") or p_idx,
                            "text": p_text,
                            "avg_confidence": float(p.get("confidence", 0.85)),
                        }
                    )
                continue
            pages.append(
                {
                    "page": raw.get("page_number") or raw.get("page_num") or idx,
                    "text": text,
                    "avg_confidence": float(raw.get("confidence", 0.85)),
                }
            )

        if not pages and md_files:
            for idx, name in enumerate(md_files, start=1):
                text = zf.read(name).decode("utf-8", errors="replace")
                pages.append({"page": idx, "text": text, "avg_confidence": 0.85})

    return pages


def _run_sarvam_ocr(doc: Document, file_bytes: bytes) -> list[dict]:
    """Run Sarvam Document Intelligence OCR with polling and ZIP extraction."""
    from sarvamai import SarvamAI

    api_key = getattr(settings, "SARVAM_API_KEY", "")
    if not api_key:
        raise RuntimeError("SARVAM_API_KEY is not configured.")

    client = SarvamAI(api_subscription_key=api_key)
    job = client.doc_ai.parse(
        file=[(doc.file_name, io.BytesIO(file_bytes), doc.mime_type)],
        language="en-IN",
        output_format="json",
    )

    terminal_states = {"completed", "partially_completed", "failed", "rejected"}
    status_resp = None
    for _ in range(60):
        status_resp = client.doc_ai.get_status(job_id=job.job_id)
        if status_resp.status in terminal_states:
            break
        time.sleep(2)

    if not status_resp or status_resp.status not in ("completed", "partially_completed"):
        raise RuntimeError(f"Sarvam doc_ai job ended with status: {getattr(status_resp, 'status', 'timeout')}")

    dl_resp = client.doc_ai.get_download_url(job_id=job.job_id)
    download_url = dl_resp if isinstance(dl_resp, str) else getattr(dl_resp, "url", None) or str(dl_resp)
    dl = requests.get(download_url, timeout=30)
    dl.raise_for_status()
    return _extract_pages_from_sarvam_zip(dl.content)


def _run_gemini_ocr(doc: Document, file_bytes: bytes) -> list[dict]:
    """Fallback OCR using Gemini vision."""
    from google import genai
    from google.genai import types

    api_key = getattr(settings, "GEMINI_API_KEY", "")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured.")

    model_name = getattr(settings, "GEMINI_MODEL", "gemini-2.5-flash")
    client = genai.Client(api_key=api_key)

    resp = client.models.generate_content(
        model=model_name,
        contents=[
            types.Part.from_bytes(data=file_bytes, mime_type=doc.mime_type),
            GEMINI_OCR_PROMPT,
        ],
    )
    text = (resp.text or "").strip()
    page_count = 1
    if doc.mime_type == "application/pdf":
        try:
            page_count = max(1, len(PdfReader(io.BytesIO(file_bytes)).pages))
        except Exception:
            page_count = 1

    return [{"page": 1, "text": text, "avg_confidence": 0.85}] if page_count == 1 else [
        {"page": i + 1, "text": text if i == 0 else "", "avg_confidence": 0.85}
        for i in range(page_count)
    ]


def ocr_document(doc: Document) -> Document:
    """Run OCR on a single document if not already DONE, logging AIRun rows."""
    if doc.ocr_status == Document.OcrStatus.DONE:
        return doc

    file_bytes = storage.get(doc.file_key)
    pages: list[dict] | None = None
    last_error = ""

    # Primary: Sarvam with 2 retries (2s, 5s backoff)
    for attempt in range(len(RETRY_BACKOFFS) + 1):
        start = time.monotonic()
        try:
            pages = _run_sarvam_ocr(doc, file_bytes)
            latency = int((time.monotonic() - start) * 1000)
            AIRun.objects.create(
                case=doc.case,
                document=doc,
                stage=AIRun.Stage.OCR,
                provider=AIRun.Provider.SARVAM,
                model="doc-ai",
                input_ref=doc.file_key,
                output_raw=json.dumps(pages),
                status=AIRun.Status.OK,
                latency_ms=latency,
            )
            break
        except Exception as exc:
            latency = int((time.monotonic() - start) * 1000)
            last_error = str(exc)
            AIRun.objects.create(
                case=doc.case,
                document=doc,
                stage=AIRun.Stage.OCR,
                provider=AIRun.Provider.SARVAM,
                model="doc-ai",
                input_ref=doc.file_key,
                status=AIRun.Status.ERROR,
                error=last_error,
                latency_ms=latency,
            )
            if attempt < len(RETRY_BACKOFFS):
                time.sleep(RETRY_BACKOFFS[attempt])

    # Fallback: Gemini vision
    if pages is None and getattr(settings, "GEMINI_API_KEY", ""):
        start = time.monotonic()
        try:
            pages = _run_gemini_ocr(doc, file_bytes)
            latency = int((time.monotonic() - start) * 1000)
            AIRun.objects.create(
                case=doc.case,
                document=doc,
                stage=AIRun.Stage.OCR,
                provider=AIRun.Provider.GEMINI,
                model=getattr(settings, "GEMINI_MODEL", "gemini-2.5-flash"),
                input_ref=doc.file_key,
                output_raw=json.dumps(pages),
                status=AIRun.Status.OK,
                latency_ms=latency,
            )
        except Exception as exc:
            latency = int((time.monotonic() - start) * 1000)
            last_error = str(exc)
            AIRun.objects.create(
                case=doc.case,
                document=doc,
                stage=AIRun.Stage.OCR,
                provider=AIRun.Provider.GEMINI,
                model=getattr(settings, "GEMINI_MODEL", "gemini-2.5-flash"),
                input_ref=doc.file_key,
                status=AIRun.Status.ERROR,
                error=last_error,
                latency_ms=latency,
            )

    if pages is None:
        doc.ocr_status = Document.OcrStatus.FAILED
        doc.save(update_fields=["ocr_status", "updated_at"])
        raise RuntimeError(f"OCR failed for document {doc.id}: {last_error}")

    doc.ocr_pages = pages
    doc.page_count = len(pages)
    doc.ocr_text = "\f".join(p.get("text", "") for p in pages)

    all_too_short = all(len((p.get("text") or "").strip()) < MIN_READABLE_CHARS for p in pages)
    doc.ocr_status = Document.OcrStatus.FAILED if all_too_short else Document.OcrStatus.DONE
    doc.save(update_fields=["ocr_pages", "page_count", "ocr_text", "ocr_status", "updated_at"])
    return doc
