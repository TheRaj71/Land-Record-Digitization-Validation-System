# BhumiSetu — System Architecture

Comprehensive architecture documentation and Mermaid diagrams for the **Land Records Digitisation & Verification Platform**, suitable for technical onboarding and project presentations.

---

## 1. High-Level System & Deployment Architecture

```mermaid
flowchart TB
    Citizen["Citizen / Landowner"]
    Officer["Verification Officer (ADMIN)"]

    subgraph Client["Frontend Layer (Vercel)"]
        ReactApp["React 19 + TypeScript + Vite 8 + Tailwind CSS v4"]
        ClerkSDK["Clerk React SDK (@clerk/react)"]
    end

    ClerkCloud["Clerk Auth Cloud (RS256 JWT + JWKS)"]

    subgraph Backend["Modular Monolith API (Render - Django 6.1 + DRF + Gunicorn)"]
        Auth["accounts: ClerkJWTAuthentication + Role Permissions"]
        Cases["cases: State Machine + Queue + Stats + Search"]
        Docs["documents: Magic-Byte Validation + SHA-256 + Signed URLs"]
        AI["ai: Async 8-Stage Pipeline + Field Catalog + Rules"]
        Lands["lands: Verified LandParcel + Immutable Ownership"]
        Complaints["complaints: Citizen Grievances + AdminRequest"]
        Audit["audit: Append-Only AuditLog"]
    end

    subgraph Data["Data & Object Storage"]
        NeonDB[("Neon PostgreSQL (SQLite locally)")]
        R2[("Cloudflare R2 S3 Storage (local media/ fallback)")]
    end

    subgraph ExternalAI["AI Providers"]
        Sarvam["Sarvam Document AI (parse, classify, extract)"]
        Gemini["Google Gemini API (plain-English explain + OCR fallback)"]
        TypeSafe["TypeSafe System One (complaint triage + keyword fallback)"]
    end

    Citizen --> ReactApp
    Officer --> ReactApp
    ReactApp --> ClerkSDK
    ClerkSDK <--> ClerkCloud

    ReactApp -->|"HTTPS + Bearer JWT (/api/*)"| Auth
    ReactApp <-->|"5-min SigV4 Presigned URLs (PDF/Image Preview)"| R2

    Auth -->|"Verify RS256 Token"| ClerkCloud
    Auth --> Cases
    Auth --> Docs
    Auth --> AI
    Auth --> Lands
    Auth --> Complaints

    Cases --> Audit
    Docs --> Audit
    AI --> Audit
    Lands --> Audit
    Complaints --> Audit

    Cases <--> NeonDB
    Docs <--> NeonDB
    AI <--> NeonDB
    Lands <--> NeonDB
    Complaints <--> NeonDB
    Audit <--> NeonDB

    Docs <-->|"put / get / delete / presign"| R2
    AI -->|"OCR, Classify, Schema Extract"| Sarvam
    AI -->|"Decision Summary + OCR Fallback"| Gemini
    Complaints -->|"Auto-tag Category & Priority"| TypeSafe
```

---

## 2. Document Upload & 8-Stage Verification Pipeline

```mermaid
flowchart TD
    Upload["1. Upload Document (PDF/JPG/PNG <= 10 MB)"]
    ValidateFile["Validate Magic Bytes (puremagic) + Compute SHA-256"]
    StoreR2["Store Privately in Cloudflare R2 / Local Media"]
    Submit["2. Submit Case (DRAFT / NEEDS_INFO -> SUBMITTED)"]

    subgraph Pipeline["Background Pipeline Thread (ai/pipeline.py)"]
        OCR["Stage 1 - OCR: Sarvam doc_ai.parse (Gemini Vision fallback)"]
        Classify["Stage 2 - CLASSIFY: Sarvam doc_ai.classify (6 DocTypes)"]
        Extract["Stage 3 - EXTRACT: Sarvam doc_ai.extract + Confidence Grounding"]
        Rules["Stage 4 - VALIDATE: Single-Doc Rules R00-R09"]
        Cross["Stage 5 - CROSSCHECK: Merge Canonicals + Rules R10-R17"]
        Risk["Stage 6 - RISK: Duplicate/Conflict Checks R20-R23"]
        Decide["Stage 7 - DECIDE: Weighted Score (0-100) + Gemini Summary"]
    end

    Queue["Officer Review Queue (/queue -> /cases/:id)"]
    EditConfirm["Confirm / Edit / Revert Fields + Resolve Flags -> Instant Re-score"]
    ApproveGuard{"Guardrails: Not own case, 0 open CRITICAL, note >= 10 chars if HIGH"}
    CreateParcel["Create or Update LandParcel + Immutable Ownership Timeline"]

    Upload --> ValidateFile --> StoreR2 --> Submit
    Submit --> OCR --> Classify --> Extract --> Rules --> Cross --> Risk --> Decide
    Decide --> Queue --> EditConfirm --> ApproveGuard
    ApproveGuard -->|"APPROVED"| CreateParcel
```

### Confidence Grounding & Scoring Formula
- **Extraction Confidence (`ai/extract.py`):** `0.6 * llm_confidence + 0.4 * ocr_confidence`, capped at `0.5` if `source_snippet` is missing or has `< 80` fuzzy match against OCR text. Government IDs (`id_last4`) are sanitized to the last 4 characters only.
- **Weighted Verification Score (`ai/decision.py`):**
  - `25%` Required field completeness
  - `25%` Average field confidence
  - `30%` Deterministic validation rules score (`R00–R09`)
  - `20%` Cross-document consistency (`R10–R17`)
  - Minus penalties: `-10` per open `HIGH` flag (capped at `-30`)
- **Recommendations:**
  - `RECOMMEND_APPROVE`: Score `>= 85`, `0` open `HIGH`/`CRITICAL` flags, `100%` completeness
  - `RECOMMEND_REJECT`: Any open `CRITICAL` flag or score `< 55`
  - `NEEDS_REVIEW`: All other cases

---

## 3. Case Status State Machine (`cases/services.py`)

```mermaid
stateDiagram-v2
    [*] --> DRAFT
    DRAFT --> SUBMITTED: Applicant submits (>=1 doc)
    SUBMITTED --> PROCESSING: Pipeline starts
    PROCESSING --> AI_REVIEWED: Pipeline DONE
    PROCESSING --> FAILED: Pipeline error
    FAILED --> PROCESSING: Admin re-runs pipeline
    AI_REVIEWED --> UNDER_REVIEW: Officer claims case
    UNDER_REVIEW --> AI_REVIEWED: Officer releases case
    UNDER_REVIEW --> APPROVED: Officer approves (guardrails pass)
    UNDER_REVIEW --> REJECTED: Officer rejects
    UNDER_REVIEW --> NEEDS_INFO: Officer requests info
    NEEDS_INFO --> SUBMITTED: Applicant updates and resubmits
    APPROVED --> [*]
    REJECTED --> [*]
```

---

## 4. Database Entity-Relationship Diagram

```mermaid
erDiagram
    USER ||--o{ CASE : submits
    USER ||--o{ CASE : reviews
    USER ||--o{ DOCUMENT : uploads
    USER ||--o{ COMPLAINT : files
    USER ||--o{ AUDIT_LOG : triggers

    CASE ||--|{ DOCUMENT : contains
    CASE ||--o{ EXTRACTED_FIELD : holds
    CASE ||--o{ CANONICAL_FIELD : merges
    CASE ||--o{ FLAG : raises
    CASE ||--o{ DECISION : scores
    CASE ||--o{ FINAL_DECISION : records
    CASE ||--o{ AI_RUN : logs
    CASE ||--o{ COMPLAINT : links
    CASE }o--|| LAND_PARCEL : creates_or_updates

    DOCUMENT ||--o{ EXTRACTED_FIELD : yields
    EXTRACTED_FIELD ||--o{ FIELD_REVISION : tracks

    LAND_PARCEL ||--|{ OWNERSHIP : maintains
    LAND_PARCEL ||--o{ COMPLAINT : links
```

---

## 5. Deterministic Validation & Risk Rule Catalog

| Group | Code | Severity | What It Checks |
| :--- | :--- | :--- | :--- |
| **Single-Doc** | `R00_UNREADABLE_DOCUMENT` | `HIGH` | OCR failed or `< 30` readable chars per page |
| **Single-Doc** | `R01_MISSING_REQUIRED_FIELD` | `HIGH`/`MEDIUM` | Required catalog field missing for detected `doc_type` |
| **Single-Doc** | `R02_INVALID_SURVEY_FORMAT` | `MEDIUM` | Survey/Khasra number fails regex validation |
| **Single-Doc** | `R03_UNIT_NEEDS_REVIEW` | `MEDIUM` | State-specific unit (`BIGHA`) or unparsed area text |
| **Single-Doc** | `R04_INVALID_DATE` | `HIGH` | Future date or EC `period_to < period_from` |
| **Single-Doc** | `R05_AGE_OR_DOB_INVALID` | `MEDIUM` | Registration before DOB or party under 18 |
| **Single-Doc** | `R06_MISSING_STAMP_DUTY` | `LOW` | Consideration `> 0` with zero/missing stamp duty |
| **Single-Doc** | `R07_LOW_CONSIDERATION` | `MEDIUM` | Consideration below `Rs 1,000` |
| **Single-Doc** | `R08_STALE_EC` | `LOW` | Encumbrance Certificate older than `12` months |
| **Single-Doc** | `R09_ACTIVE_LIEN` | `HIGH` | EC reports active liens/mortgages or `is_nil = False` |
| **Cross-Doc** | `R10_SURVEY_MISMATCH` | `HIGH` | Survey number differs across docs or applicant claim |
| **Cross-Doc** | `R11_LOCATION_MISMATCH` | `MEDIUM` | Village/Tehsil/District/State fuzzy mismatch (`< 85`) |
| **Cross-Doc** | `R12_AREA_MISMATCH` | `MEDIUM`/`HIGH` | Normalized `area_sqm` differs `> 5%` (`> 15%` = `HIGH`) |
| **Cross-Doc** | `R13_DOC_TYPE_MISMATCH` | `LOW` | User doc type differs from AI classification (`>= 0.7`) |
| **Cross-Doc** | `R14_APPLICANT_ROR_MISMATCH` | `HIGH` | Claimed owner doesn't match Record of Rights owner |
| **Cross-Doc** | `R15_APPLICANT_ID_MISMATCH` | `HIGH` | Claimed owner doesn't match ID proof holder name |
| **Cross-Doc** | `R16_BUYER_ROR_STALE` | `MEDIUM` | Sale Deed buyer doesn't overlap with RoR owner |
| **Cross-Doc** | `R17_ENCUMBRANCE_WITHOUT_EC` | `LOW` | RoR notes encumbrances without an uploaded EC |
| **Risk** | `R20_DUPLICATE_FILE` | `HIGH` | Matching SHA-256 hash already exists on another case |
| **Risk** | `R21_EXISTING_VERIFIED_PARCEL` | `HIGH`/`CRITICAL` | Verified `LandParcel` already exists (`CRITICAL` if owner differs) |
| **Risk** | `R22_CONCURRENT_OPEN_CASE` | `MEDIUM` | Another open case claims the same parcel |
| **Risk** | `R23_REPEAT_REJECTED_APPLICANT` | `MEDIUM` | Applicant has `>= 3` previously rejected cases |

---

## 6. Monorepo Map

```text
Land-Record-Digitization-Validation-System/
├── ARCHITECTURE.md               # This architecture overview & diagrams
├── README.md                     # Setup instructions (Backend + Frontend)
├── DECISIONS.md                  # Key engineering & architecture decisions
├── seed/                         # Sample redacted PDFs for testing & demos
├── backend/                      # Django 6.1 + DRF modular monolith
│   ├── config/                   # Settings, URLs, WSGI/ASGI, BaseModel (UUID)
│   ├── accounts/                 # ClerkJWTAuthentication, User, RBAC permissions
│   ├── cases/                    # Case workflow, queue, stats, search, FinalDecision
│   ├── documents/                # Upload validation, storage.py (R2/S3 + local)
│   ├── ai/                       # Pipeline, Sarvam Doc AI, Gemini, rules R00-R23
│   ├── lands/                    # Verified LandParcel & Ownership timeline
│   ├── complaints/               # Complaint box, AdminRequest, TypeSafe triage
│   ├── audit/                    # Append-only AuditLog
│   └── tests/                    # Stage 0-8 automated test suite
└── frontend/                     # React 19 + TypeScript + Vite 8 + Tailwind v4
    ├── vercel.json               # SPA catch-all rewrite for Vercel
    └── src/
        ├── App.tsx               # ClerkProvider, Router, protected routes
        ├── contexts/             # AuthContext (/api/me/ + Clerk token getter)
        ├── lib/                  # Typed API client (fetch + XHR progress) & formatters
        ├── components/           # AppShell sidebar/header, Badges, States
        └── pages/                # Dashboard, Documents, Upload, OCR, Queue, Review, Parcels, Complaints, AI Assistant, Admin
```
