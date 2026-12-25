# Land Records Digitisation & Verification Platform

Modular monolith built with **Django + DRF**, **Neon PostgreSQL + Neon S3 Storage**, **Clerk JWT Auth**, **Sarvam Document AI** (OCR, classification, schema extraction), **Gemini** (`gemini-4-hydrogen` explanation), **TypeSafe System One** (`jev-latest` complaint/request triage), and **React + Vite**.

## Backend Setup (Numbered Steps)

1. **Enter the backend directory:**
   ```bash
   cd backend
   ```

2. **Create `.env` from `.env.example` and fill in your credentials:**
   ```bash
   cp .env.example .env
   ```
   Required environment variables:
   - `DATABASE_URL` (Neon PostgreSQL connection string; leave empty to use local SQLite)
   - `CLERK_SECRET_KEY`, `CLERK_ISSUER`, `CLERK_JWKS_URL`, `CLERK_AUTHORIZED_PARTIES`, `BOOTSTRAP_ADMIN_EMAILS`
   - `STORAGE_BACKEND` (`s3` for Neon Object Storage or `local` for `media/`)
   - `AWS_ENDPOINT_URL_S3`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`, `S3_BUCKET`
   - `SARVAM_API_KEY`
   - `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-4-hydrogen`
   - `TYPESAFE_API_KEY`, `TYPESAFE_MODEL=jev-latest`

3. **Install dependencies with `uv`:**
   ```bash
   uv sync
   ```

4. **Apply database migrations:**
   ```bash
   uv run python manage.py migrate
   ```

5. **Seed demo data and sample redacted PDFs (optional):**
   ```bash
   uv run python manage.py seed_demo
   ```

6. **Run the automated backend test suite:**
   ```bash
   uv run python manage.py test tests
   ```

7. **Start the development server:**
   ```bash
   uv run python manage.py runserver
   ```
   Health check: `GET http://localhost:8000/api/health/` -> `{"status": "ok"}`.

## Frontend Setup (Numbered Steps)

1. **Enter the frontend directory:**
   ```bash
   cd frontend
   ```

2. **Create `.env` from `.env.example` and set your Clerk publishable key:**
   ```bash
   cp .env.example .env
   ```
   - `VITE_CLERK_PUBLISHABLE_KEY` (must match the Clerk instance configured in `backend/.env`)
   - `VITE_API_BASE_URL=/api` (proxied to `http://localhost:8000` by Vite in development)

3. **Install dependencies:**
   ```bash
   npm install
   ```

4. **Run TypeScript & lint checks:**
   ```bash
   npm run build && npm run lint
   ```

5. **Start the frontend development server:**
   ```bash
   npm run dev
   ```
   Open `http://localhost:5173`. See [frontend/README.md](frontend/README.md) for full frontend documentation, routes, and architecture.

---

## [OVERVIEW] Project at a Glance

**BhumiSetu** is a land-record digitisation and verification platform. It helps applicants submit land-record documents and track a case, while giving authorised officers a structured way to review extracted information, resolve inconsistencies, and record a final decision.

The system combines automated document processing and deterministic checks with a human review workflow. Automated scores and recommendations are decision-support signals; they do not replace an officer's decision or an authoritative government record.

| Label | Details |
| :--- | :--- |
| **Project** | Land Records Digitisation & Verification Platform |
| **Architecture** | Modular monolith API and single-page web application |
| **Backend** | Python 3.13+, Django, Django REST Framework |
| **Frontend** | React 19, TypeScript, Vite |
| **Authentication** | Clerk session JWTs, verified by the backend |
| **Database** | SQLite for local development; PostgreSQL when `DATABASE_URL` is configured |
| **Document storage** | Local media storage or S3-compatible object storage |
| **Automated processing** | Sarvam Document AI, deterministic rules, optional Gemini and TypeSafe integrations |
| **API root** | `/api/` |
| **Health endpoint** | `GET /api/health/` |

## [CAPABILITIES] What the Platform Does

### Applicant workflows

- Create a land-verification case with claimed parcel and owner information.
- Upload supporting PDF, JPEG, or PNG files to a case.
- Submit a case for processing and follow case and processing status.
- View documents and their extracted information, and respond to requests for more information.
- File complaints or service requests and follow their status.
- View verified parcels and ownership history available to the signed-in user.

### Officer workflows

- View queue and dashboard statistics; search and claim cases for review.
- Inspect document previews, OCR output, extracted fields, provenance, flags, and AI-generated explanations.
- Confirm, edit, add, or revert extracted fields; resolve flags and rerun processing when appropriate.
- Record a final human decision, request additional information, or reject a case.
- Review complaints, coordinate using internal admin requests, manage user roles and activation, and inspect the audit trail.

Access is enforced by backend authentication and permissions. Hiding a control in the frontend is not a substitute for server-side access control.

## [ARCHITECTURE] System Layout

```mermaid
flowchart LR
    Applicant["Applicant"]
    Officer["Verification officer"]
    Web["React + TypeScript web app"]
    Clerk["Clerk authentication"]
    API["Django REST API"]
    DB[("SQLite locally / PostgreSQL")]
    Storage[("Local files / S3-compatible object storage")]
    Sarvam["Sarvam Document AI"]
    Gemini["Gemini: explanation and optional OCR fallback"]
    TypeSafe["TypeSafe: complaint triage"]

    Applicant --> Web
    Officer --> Web
    Web <--> Clerk
    Web -->|"Bearer session JWT"| API
    API -->|"Verify JWT using Clerk JWKS"| Clerk
    API <--> DB
    API <--> Storage
    API --> Sarvam
    API -. optional .-> Gemini
    API -. optional .-> TypeSafe
```

The backend is organized as Django applications in one deployable API rather than as independently deployed microservices. Each app owns a product area:

| Backend app | Responsibility |
| :--- | :--- |
| `accounts` | Clerk JWT authentication, user profiles, role permissions, user administration |
| `cases` | Case records, status transitions, submission, officer queue, decisions and statistics |
| `documents` | Document metadata, upload validation, object storage and signed preview URLs |
| `ai` | OCR and extraction orchestration, field catalog, validation, cross-checks, risk checks and scoring |
| `lands` | Verified parcel records and ownership history |
| `complaints` | Applicant complaints and officer-to-officer requests |
| `audit` | Administrative audit events and audit-trail API |
| `config` | Django settings, URL configuration, shared model base and WSGI/ASGI entry points |

## [PROCESS] Case Lifecycle and Verification

### Case status

```mermaid
stateDiagram-v2
    [*] --> DRAFT
    DRAFT --> SUBMITTED: Applicant submits documents
    SUBMITTED --> PROCESSING: Processing starts
    PROCESSING --> AI_REVIEWED: Pipeline completes
    PROCESSING --> FAILED: Pipeline fails
    FAILED --> PROCESSING: Officer reruns processing
    AI_REVIEWED --> UNDER_REVIEW: Officer claims case
    UNDER_REVIEW --> AI_REVIEWED: Officer releases case
    UNDER_REVIEW --> APPROVED: Officer approves
    UNDER_REVIEW --> REJECTED: Officer rejects
    UNDER_REVIEW --> NEEDS_INFO: More information requested
    NEEDS_INFO --> SUBMITTED: Applicant resubmits
    APPROVED --> [*]
    REJECTED --> [*]
```

### Document processing stages

After a case is submitted, its documents pass through the following ordered pipeline. Progress and failure are represented by the case pipeline status.

```mermaid
flowchart LR
    A["Upload and validate"] --> B["OCR"]
    B --> C["Document classification"]
    C --> D["Field extraction"]
    D --> E["Single-document validation"]
    E --> F["Cross-document checks"]
    F --> G["Risk checks"]
    G --> H["Score and recommendation"]
    H --> I["Officer review"]
    I --> J["Human decision"]
    J --> K["Verified parcel and ownership history"]
```

1. **Upload validation:** Check actual file content (magic bytes), supported format, size, and per-case file limit. Compute a SHA-256 digest and store the file.
2. **OCR:** Extract text and page information using Sarvam Document AI; Gemini can be configured as an OCR fallback.
3. **Classification:** Determine the document type.
4. **Extraction:** Extract schema-based fields, confidence, and source information for officer verification.
5. **Validation:** Apply deterministic document-level rules to detect missing or implausible information.
6. **Cross-checking:** Compare normalized fields and applicant claims across submitted documents.
7. **Risk checks:** Check for duplicate uploads, existing verified parcels, concurrent open cases, and repeated rejected applicants.
8. **Scoring:** Generate a deterministic score and recommendation, with an optional plain-language explanation.
9. **Human review:** An officer inspects the evidence, edits or confirms data, resolves flags, and records the final decision.
10. **Parcel creation/update:** Approved cases may create or update a parcel and its ownership timeline.

The pipeline is sequential and resumable by stage. Its current asynchronous launcher uses a background thread in the Django process; it is not a durable distributed job queue. For production use, account for worker restarts and long-running job reliability when selecting deployment infrastructure.

### Score and recommendation

The score is calculated from four weighted components:

| Component | Weight |
| :--- | ---: |
| Required-field completeness | 25% |
| Average extraction confidence | 25% |
| Deterministic validation-rule score | 30% |
| Cross-document consistency | 20% |

Open high-severity flags incur an additional penalty, capped at 30 points. The recommendation is `RECOMMEND_APPROVE` when the score is at least 85, all required fields are present, and no high-severity flags remain open. An open critical flag or a score below 55 results in `RECOMMEND_REJECT`; other cases are marked `NEEDS_REVIEW`. A recommendation is not a final case decision: an authorised officer records the human decision.

The detailed rule catalog, scoring implementation notes, entity relationships, and architecture diagrams are in [ARCHITECTURE.md](ARCHITECTURE.md).

## [API] Main Endpoint Groups

All application API routes are under `/api/`. UUID values below are resource identifiers. The backend uses authenticated access by default; health check is public. Exact field schemas and permission rules are defined by the Django views and serializers.

| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/health/` | Service health check |
| `GET` | `/api/me/` | Current authenticated user profile and role |
| `GET`, `POST` | `/api/cases/` | List the caller's cases or create a case |
| `GET` | `/api/cases/{case_id}/` | Retrieve case details |
| `POST` | `/api/cases/{case_id}/submit/` | Submit a case |
| `POST` | `/api/cases/{case_id}/documents/` | Upload a document to a case |
| `GET` | `/api/documents/{document_id}/url/` | Obtain a time-limited document preview/download URL |
| `GET` | `/api/admin/queue/` | Officer case queue |
| `GET` | `/api/admin/stats/` | Administrative dashboard statistics |
| `GET` | `/api/admin/search/` | Administrative global search |
| `POST` | `/api/admin/cases/{case_id}/claim/` | Claim a case for review |
| `POST` | `/api/admin/cases/{case_id}/release/` | Release a claimed case |
| `POST` | `/api/admin/cases/{case_id}/decision/` | Record an officer decision |
| `GET` | `/api/admin/cases/{case_id}/review/` | Retrieve the review workspace data |
| `GET` | `/api/admin/cases/{case_id}/history/` | Retrieve case review history |
| `POST` | `/api/admin/cases/{case_id}/rerun/` | Rerun the AI pipeline |
| `GET` | `/api/ai/field-catalog/` | Retrieve supported extraction field definitions |
| `GET` | `/api/parcels/` | List visible verified parcels |
| `GET` | `/api/parcels/{parcel_id}/ownership/` | Retrieve parcel ownership history |
| `GET`, `POST` | `/api/complaints/` | List or file complaints |
| `GET` | `/api/complaints/categories/` | Retrieve complaint categories |
| `GET`, `POST` | `/api/admin/requests/` | List or create officer coordination requests |
| `GET` | `/api/admin/audit/` | Retrieve administrative audit events |
| `GET`, `PATCH` | `/api/admin/users/` | List users; administer roles and account activation through user-specific routes |

Additional routes support field edits and confirmation/reversion, flag resolution, parcel administration, complaint updates, and specific user role or activation changes. See the route declarations under `backend/*/urls.py` and the frontend route/API reference in [frontend/README.md](frontend/README.md).

## [SETUP] Local Development

### Prerequisites

- Python **3.13 or newer** and [`uv`](https://docs.astral.sh/uv/).
- Node.js and npm compatible with the versions required by the Vite 8 toolchain.
- A Clerk application for authenticated end-to-end use.
- Optional provider credentials for document AI, Gemini, and TypeSafe features.

### 1. Configure the backend

```bash
cd backend
cp .env.example .env
```

Edit `backend/.env`. At minimum, set a unique `SECRET_KEY` for the environment and configure Clerk values for authenticated use. Leave `DATABASE_URL` empty to use local SQLite. For a complete end-to-end setup, provide credentials for the configured storage and AI providers.

Install, migrate, and (optionally) seed:

```bash
uv sync
uv run python manage.py migrate
uv run python manage.py seed_demo
```

Run the API:

```bash
uv run python manage.py runserver
```

The local API is available at `http://localhost:8000`. Check it with:

```bash
curl http://localhost:8000/api/health/
```

Expected response:

```json
{"status":"ok"}
```

### 2. Configure the frontend

In a second terminal:

```bash
cd frontend
cp .env.example .env
```

Set `VITE_CLERK_PUBLISHABLE_KEY` to the publishable key for the same Clerk instance configured by the backend, then install and run:

```bash
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api` and `/media` requests to `http://localhost:8000`; `VITE_API_BASE_URL` defaults to `/api`.

### 3. Validate changes

Backend tests:

```bash
cd backend
uv run python manage.py test tests
```

Frontend typecheck/build and lint:

```bash
cd frontend
npm run build
npm run lint
```

The backend uses SQLite for tests by default, even if `DATABASE_URL` is set. Set `USE_POSTGRES_FOR_TESTS=1` to explicitly run tests against the configured PostgreSQL database.

## [CONFIGURATION] Environment Variables

Create local `.env` files from the checked-in examples. Do not commit populated environment files or expose secret provider keys in frontend variables. Only variables prefixed with `VITE_` are intended to be embedded in the browser bundle.

### Backend (`backend/.env`)

| Variable | Purpose | Default / notes |
| :--- | :--- | :--- |
| `SECRET_KEY` | Django signing and cryptographic secret | Development fallback exists; set a strong secret outside local development |
| `DEBUG` | Enable Django debug behavior | Defaults to `True`; disable in production |
| `ALLOWED_HOSTS` | Comma-separated allowed hostnames | `localhost,127.0.0.1,testserver` |
| `DATABASE_URL` | PostgreSQL connection URL | Empty selects SQLite at `backend/db.sqlite3` |
| `USE_POSTGRES_FOR_TESTS` | Opt in to PostgreSQL for tests when a URL is set | Set to `1` to enable |
| `CORS_ALLOWED_ORIGINS` | Comma-separated trusted browser origins | Defaults to `http://localhost:5173` |
| `CLERK_SECRET_KEY` | Clerk backend secret key | Required for Clerk-backed operation |
| `CLERK_ISSUER` | Expected Clerk JWT issuer | Must match the Clerk application |
| `CLERK_JWKS_URL` | Clerk JSON Web Key Set URL for JWT verification | Must match the Clerk application |
| `CLERK_AUTHORIZED_PARTIES` | Comma-separated authorized frontend origins | Defaults to `http://localhost:5173` |
| `BOOTSTRAP_ADMIN_EMAILS` | Comma-separated email addresses eligible for bootstrap admin role | Empty by default |
| `STORAGE_BACKEND` | Document storage implementation | `local` by default; configure `s3` for S3-compatible storage |
| `AWS_ENDPOINT_URL_S3` | S3-compatible endpoint | Required by the chosen object-storage service |
| `AWS_ACCESS_KEY_ID` | S3-compatible access key | Keep private |
| `AWS_SECRET_ACCESS_KEY` | S3-compatible secret key | Keep private |
| `AWS_REGION` | S3-compatible region | Defaults to `us-east-2` |
| `S3_BUCKET` | Object-storage bucket name | Defaults to `files` |
| `SARVAM_API_KEY` | Sarvam Document AI credentials | Needed for the Sarvam document processing integration |
| `GEMINI_API_KEY` | Google Gemini credentials | Used for explanations and optional OCR fallback |
| `GEMINI_MODEL` | Gemini model name | Defaults to `gemini-4-hydrogen` |
| `TYPESAFE_API_KEY` | TypeSafe credentials | Optional complaint triage integration |
| `TYPESAFE_MODEL` | TypeSafe model name | Defaults to `jev-latest` |

### Frontend (`frontend/.env`)

| Variable | Purpose | Default / notes |
| :--- | :--- | :--- |
| `VITE_CLERK_PUBLISHABLE_KEY` | Clerk browser SDK configuration | Must correspond to backend Clerk configuration |
| `VITE_API_BASE_URL` | Backend API base path | Defaults to `/api`; use the deployment's API URL when not same-origin |

Provider model names and optional integration behavior are also documented in [DECISIONS.md](DECISIONS.md). Never put `CLERK_SECRET_KEY`, database credentials, storage secrets, or AI provider secrets in frontend configuration.

## [DOCUMENTS] Upload Rules and Storage

- Accepted content types are PDF, JPEG, and PNG. Content is checked by file signature, not trusted from the filename extension.
- Maximum upload size is **10 MiB per document** and **10 documents per case**.
- Uploads are available to case owners while a case is `DRAFT` or `NEEDS_INFO`; administrators have elevated permissions.
- The backend computes a SHA-256 digest and records document metadata for integrity and duplicate checks.
- Files are stored locally under backend media storage when `STORAGE_BACKEND=local`, or via an S3-compatible backend when configured.
- Document previews/downloads are served using signed URLs that expire after five minutes.

Treat uploaded records as sensitive personal information. Use synthetic or properly redacted material for development and demos; restrict production storage access and configure retention, backups, and access policies for your organization.

## [DEMO] Seed Data

`uv run python manage.py seed_demo` creates demo users, a verified parcel, sample cases, a complaint, and an officer request. It also creates sample PDFs in the repository's `seed/` directory and stores demo files through the configured document storage backend. The command is intended for demos and development, not production data initialization.

Sample scenarios include a clean case, survey-number mismatch, owner mismatch, area mismatch, and duplicate parcel. Seeded identity and land-record content is fabricated demo data; do not use it as official evidence.

## [TESTING] Test and Quality Checks

| Scope | Command | Coverage |
| :--- | :--- | :--- |
| Backend | `cd backend && uv run python manage.py test tests` | Backend test suite organized by processing stages and audit behavior |
| Frontend build/typecheck | `cd frontend && npm run build` | TypeScript project build and Vite production bundle |
| Frontend lint | `cd frontend && npm run lint` | Oxlint checks on the frontend source |

There is no separate root-level test runner; run checks from the relevant application directory.

## [SECURITY] Operational Guidance

- Use HTTPS for deployed frontend/API traffic and secure production values for `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, CORS, and Clerk configuration.
- Keep all server-side API keys and credentials in the backend environment or deployment secret manager.
- Do not store real land documents or personal identifiers in source control, issues, logs, or demo fixtures.
- The API authenticates requests using Clerk JWTs and applies role/object permissions. Configure the Clerk issuer, JWKS URL, and authorized parties consistently.
- Document endpoints issue short-lived signed URLs. Treat the returned URL as a temporary bearer credential.
- The pipeline performs automated extraction and consistency checks, which can be wrong. Officers must inspect source documents and make the final decision.
- This software is an administrative decision-support tool; it does not establish legal title, replace official land records, or provide legal advice.

## [REPOSITORY] Directory Guide

```text
.
├── README.md                 # Project onboarding and operating guide
├── ARCHITECTURE.md           # Detailed diagrams, rules, scoring, and data model
├── DECISIONS.md              # Recorded implementation and provider decisions
├── seed/                     # Generated/sample demo PDFs
├── backend/
│   ├── accounts/             # User profiles, Clerk auth, and roles
│   ├── ai/                   # OCR, extraction, pipeline, validation, scoring
│   ├── audit/                # Append-only audit events and API
│   ├── cases/                # Cases, workflow, queue, and demo seed command
│   ├── complaints/           # Complaints and officer coordination
│   ├── config/               # Django settings, URLs, and entry points
│   ├── documents/            # Uploads, file storage, document APIs
│   ├── lands/                # Parcels and ownership history
│   └── tests/                # Backend test suite
└── frontend/
    └── src/
        ├── components/       # Shared layout and interface components
        ├── contexts/         # Authentication and user context
        ├── lib/              # Typed API client and formatters
        ├── pages/            # Applicant and officer screens
        └── types/            # API response and application types
```

## [DOCUMENTATION] Further Reading

- [System architecture, pipeline details, validation rule catalog, and data model](ARCHITECTURE.md)
- [Architecture and implementation decisions](DECISIONS.md)
- [Frontend routes, scripts, design system, and page structure](frontend/README.md)

## [LICENSE] License

No license file is currently present in this repository. Unless a license is added, the repository should be treated as having no granted open-source reuse license.
