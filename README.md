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
