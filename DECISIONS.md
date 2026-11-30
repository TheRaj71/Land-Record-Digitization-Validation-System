# Architecture & Implementation Decisions

This file records choices made where `plan.md` allowed flexibility or required a platform-specific adjustment.

## 1. Python Package Management (`uv` + `requirements.txt`)
- **Decision:** Keep `uv` (`pyproject.toml` and `uv.lock`) for local development and also export `backend/requirements.txt` if needed for Render deployment.
- **Reason:** The workspace was initialized with `uv` on Python 3.13+ and Django 6.1.3.

## 2. Database Configuration (Neon Postgres with SQLite Local Fallback)
- **Decision:** Use `dj-database-url` when `DATABASE_URL` is set in `.env` (with `ssl_require=True` and `conn_max_age=600`), and fall back to local SQLite (`backend/db.sqlite3`) when `DATABASE_URL` is empty or unset.
- **Reason:** Allows local development and automated test suites to run without requiring an active Neon connection in every environment, while seamlessly using Neon PostgreSQL whenever `DATABASE_URL` is provided.

## 3. Magic-Byte File Validation (`puremagic`)
- **Decision:** Use `puremagic` instead of `python-magic`.
- **Reason:** `puremagic` is pure Python with no native `libmagic` DLL dependency on Windows or extra OS packages on Linux/Render.

## 4. Shared UUID Base Model (`config.models.BaseModel`)
- **Decision:** Define an abstract `BaseModel` with `id` (`UUIDField`, primary key, default `uuid.uuid4`), `created_at`, and `updated_at` in `config/models.py` for reuse across all apps.
- **Reason:** Enforces the UUID primary key and timestamp convention across every table without duplicating boilerplate.

## 5. Sarvam Document AI Default & Gemini 4 Hydrogen Explainer
- **Decision:** Use Sarvam Document AI (`client.doc_ai.parse`, `client.doc_ai.classify`, `client.doc_ai.extract`) as the default provider for OCR, classification, and schema-based field extraction. Use Gemini (`GEMINI_MODEL=gemini-4-hydrogen` via `google-genai`) for plain-English decision summarization (`explain.py`) and as an optional OCR fallback.
- **Reason:** Sarvam `doc_ai` operates natively on Indian land documents across 22 Indian languages + English and provides layout-aware extraction with source provenance without requiring an extra text LLM pass for parsing/classification/extraction.

## 6. Complaint Box, Inter-Admin Requests & TypeSafe `jev` Triage
- **Decision:** Add a `complaints` app (`Complaint` with predefined categories and `AdminRequest` for internal officer coordination) auto-tagged via TypeSafe AI System One (`model="jev"`) when `TYPESAFE_API_KEY` is set, with a deterministic keyword fallback when unset or unavailable.
- **Reason:** Uses TypeSafe System One's typed `Choice` and `Score` primitives for accurate triage without breaking local/offline workflows, while storing every ticket, AI tag, confidence, and officer response in PostgreSQL.

## 7. Frontend Architecture (React 19 + Vite 8 + Tailwind v4 + Clerk)
- **Decision:** Build the frontend in `frontend/` using React 19, TypeScript, Vite 8, Tailwind CSS v4 (`@tailwindcss/vite`), `react-router-dom`, `lucide-react`, and `@clerk/react`, with Vite proxying `/api` and `/media` to Django in local development.
- **Reason:** Keeps the monorepo structure intact, eliminates CORS friction during local development while preserving explicit `VITE_API_BASE_URL` configurability for production, and binds UI role visibility (`USER` vs `ADMIN`) directly to `/api/me/` rather than client-side heuristics.

## 8. Sarvam Doc AI v1 Compatibility & Local Media Preview
- **Decision:** Extract `dl_resp.url` and ordered `pages[].blocks[].text` from Sarvam `doc_ai.parse` output (`ai/ocr.py`); omit the unsupported `classification` parameter on `doc_ai.extract` (`ai/extract.py`) and provide explicit non-empty `properties` on all `object`/`object_list` fields in `ai/field_catalog.py`; set `X_FRAME_OPTIONS = "SAMEORIGIN"` and serve `MEDIA_URL` in `DEBUG` mode (`config/urls.py`).
- **Reason:** Aligns with Sarvam Document AI v1 SDK schemas (`DocAiDownloadUrlResponse`, `SCHEMA_INVALID`, and `annotations[].sources[].page_num`) and enables same-origin PDF `<iframe>` previews when running with `STORAGE_BACKEND=local`.
