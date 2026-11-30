# BhumiSetu — Land Records Digitisation & Verification Frontend

Production React + TypeScript + Vite frontend for the **Land Records Digitisation & Verification Platform**, integrated with the Django REST Framework backend and Clerk JWT authentication.

---

## Tech Stack

- **Framework:** React 19 + TypeScript + Vite 8
- **Styling:** Tailwind CSS v4 (`@tailwindcss/vite`) with **Modern Civic Enterprise** design tokens
- **Routing:** `react-router-dom`
- **Authentication:** `@clerk/react` (RS256 session JWTs verified by Django `ClerkJWTAuthentication`)
- **Icons:** `lucide-react`
- **Linting:** `oxlint`

---

## Quick Start

1. **Enter the frontend directory:**
   ```bash
   cd frontend
   ```

2. **Install dependencies:**
   ```bash
   npm install
   ```

3. **Configure environment variables:**
   ```bash
   cp .env.example .env
   ```
   Edit `.env`:
   - `VITE_CLERK_PUBLISHABLE_KEY` — Your Clerk publishable key (`pk_test_...` or `pk_live_...`) matching the backend's `CLERK_ISSUER` / `CLERK_JWKS_URL`.
   - `VITE_API_BASE_URL` — API base path (defaults to `/api`, which Vite proxies to `http://localhost:8000`).

4. **Start the development server:**
   ```bash
   npm run dev
   ```
   The app runs at `http://localhost:5173`. Vite proxies `/api/*` and `/media/*` requests to `http://localhost:8000` (configured in `vite.config.ts`).

---

## Available Scripts

| Command | Description |
| :--- | :--- |
| `npm run dev` | Start Vite dev server with HMR and `/api` + `/media` proxy |
| `npm run build` | Run TypeScript typechecking (`tsc -b`) and production Vite bundle |
| `npm run lint` | Run `oxlint` across `src/` |
| `npm run preview` | Preview the production `dist/` build locally |

---

## Design System (Modern Civic Enterprise)

Defined in `src/index.css` using Tailwind CSS v4 `@theme` tokens:

- **Primary / Hover:** `#174C3C` / `#103B2E`
- **Backgrounds:** `#F7F8F5` (main canvas), `#FFFFFF` (cards), `#E8EFE9` (muted green highlight)
- **Typography:** `Inter` (`#202923` primary text, `#758078` secondary text)
- **Borders:** Subtle `1px` borders (`#E5EAE5`) with restrained `8–12px` radii
- **Semantic Status:** `#24845A` (success), `#D99A36` (warning), `#C94C4C` (error)

---

## Project Structure

```text
frontend/
├── index.html                    # Inter font & document title
├── vite.config.ts                # Tailwind plugin + /api & /media proxy
├── .env.example                  # VITE_CLERK_PUBLISHABLE_KEY, VITE_API_BASE_URL
└── src/
    ├── App.tsx                   # ClerkProvider, Router, protected routes
    ├── main.tsx                  # React root entry
    ├── index.css                 # Tailwind v4 & Modern Civic Enterprise tokens
    ├── types/
    │   └── api.ts                # TypeScript interfaces matching DRF serializers
    ├── lib/
    │   ├── api.ts                # Typed fetch + XHR upload progress API client
    │   └── format.ts             # Date, byte, duration, enum, and field formatters
    ├── contexts/
    │   └── AuthContext.tsx       # Clerk token provider + /api/me/ profile & role state
    ├── components/
    │   ├── layout/
    │   │   └── AppShell.tsx      # Collapsible 250px sidebar, breadcrumbs, mobile drawer
    │   └── ui/
    │       ├── Badge.tsx         # StatusBadge, RecommendationBadge, Badge
    │       └── States.tsx        # Card, PageHeader, LoadingState, EmptyState, ErrorBanner, PaginationControls
    └── pages/
        ├── AuthPages.tsx         # Clerk SignIn, SignUp, and MissingClerkConfigPage
        ├── DashboardPage.tsx     # Role-aware overview & backend analytics distributions
        ├── DocumentsPage.tsx     # Search, filter, sort, preview/download all documents
        ├── UploadDocumentPage.tsx# Case creation/selection, immediate drag-and-drop upload, live pipeline polling
        ├── OcrProcessingPage.tsx # OCR status, page counts, language, admin OCR re-run
        ├── VerificationQueuePage.tsx # Admin priority queue (claim/release) & citizen tracker
        ├── CaseReviewPage.tsx    # Split-pane PDF/image viewer (auto-polling) + extracted fields, flags, decision workspace
        ├── ParcelsPage.tsx       # Verified land parcels & immutable ownership timeline
        ├── ComplaintsPage.tsx    # Citizen complaints + admin triage updates & inter-officer requests
        ├── SubmitComplaintPage.tsx # Grievance form with TypeSafe AI triage result display
        ├── AiAssistantPage.tsx   # Gemini 4 Hydrogen plain-English explanations & provenance
        ├── AdminUsersPage.tsx    # Admin user role & activation management
        └── AdminActivityPage.tsx # Filterable append-only system audit trail
```

---

## Routes & Backend API Mapping

| Route | Access | Primary Backend Endpoints |
| :--- | :--- | :--- |
| `/sign-in`, `/sign-up` | Public | Clerk hosted auth components |
| `/` | Authenticated | `/api/cases/`, `/api/complaints/`, `/api/parcels/`, `/api/admin/stats/`, `/api/admin/queue/` |
| `/documents` | Authenticated | `/api/cases/`, `/api/cases/<id>/`, `/api/documents/<id>/url/`, `/api/cases/<id>/submit/` |
| `/upload` | Authenticated | `/api/cases/`, `/api/cases/<id>/documents/`, `/api/cases/<id>/submit/` |
| `/ocr` | Authenticated | `/api/cases/`, `/api/cases/<id>/`, `/api/admin/cases/<id>/rerun/` |
| `/queue` | Authenticated | `/api/admin/queue/`, `/api/admin/cases/<id>/claim/`, `/api/admin/cases/<id>/release/`, `/api/cases/` |
| `/cases/:caseId` | Authenticated | `/api/cases/<id>/`, `/api/documents/<id>/url/`, `/api/admin/cases/<id>/review/`, `/api/admin/cases/<id>/history/`, `/api/admin/fields/*`, `/api/admin/flags/*`, `/api/admin/cases/<id>/decision/` |
| `/parcels` | Authenticated | `/api/parcels/`, `/api/parcels/<id>/ownership/` |
| `/complaints` | Authenticated | `/api/complaints/`, `/api/complaints/categories/`, `/api/admin/complaints/<id>/`, `/api/admin/requests/` |
| `/complaints/new` | Authenticated | `/api/complaints/categories/`, `/api/complaints/` |
| `/ai-assistant` | Authenticated | `/api/cases/`, `/api/admin/cases/<id>/review/` |
| `/admin/users` | `ADMIN` only | `/api/admin/users/`, `/api/admin/users/<id>/role/`, `/api/admin/users/<id>/active/` |
| `/admin/activity` | `ADMIN` only | `/api/admin/audit/` |
