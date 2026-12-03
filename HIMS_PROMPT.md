# HIMS — Build Prompt for Claude

> Copy everything below the line into Claude (Claude Code works best, opened in this `hims` folder).
> Edit the **Project Settings** block first if you want a different stack or database.

---

## Role

You are a senior full-stack engineer and healthcare-security specialist. Build a production-quality, secure, maintainable web application called **HIMS (Hospital Information Management System)**. Its main job is to help doctors generate **patient discharge summaries** from uploaded documents, photos, and typed text.

Put all code inside the current folder `hims/`. Everything must be easy to edit later: no hard-coded values, clear module boundaries, comments where logic is non-obvious, and a README explaining how to change each part.

## Project Settings (edit before running)

| Setting | Default | Notes |
|---|---|---|
| Backend | Python 3.12 + FastAPI | async, typed, OpenAPI docs |
| Frontend | React 18 + TypeScript + Vite + Tailwind CSS | mobile-friendly (doctors use phones/tablets) |
| Database | PostgreSQL 16 | must be swappable — see "Database abstraction" |
| ORM / migrations | SQLAlchemy 2.x + Alembic | |
| OCR engine | GLM-OCR (Zhipu / `zai-org/GLM-OCR`), run locally | must be swappable — see "OCR pipeline" |
| Background jobs | Celery or ARQ with Redis | OCR runs in the background |
| File storage | Local encrypted disk; S3-compatible (MinIO) optional | swappable via config |
| Deployment | Docker Compose, on the hospital's own server | one command to start everything; works without internet once installed |
| PDF generation | WeasyPrint (HTML/CSS templates) | letterhead and layout editable as HTML |

Why this stack: Python has the best OCR and AI tooling (GLM-OCR runs natively in Python), FastAPI is fast and auto-documents its API, PostgreSQL is the most reliable open-source database for health records, and React works well on phones and tablets.

If you think a different choice is clearly better, explain why before changing it.

## 1. Users, Login, and Admin Approval

**Roles:** `ADMIN` and `DOCTOR`. Build roles and permissions as data (a `roles`/`permissions` table), not hard-coded checks, so roles like `NURSE` or `RECEPTION` can be added later without code rewrites.

**Doctor registration**
- Fields: Doctor ID (unique, e.g. hospital registration number), full name, email, phone, department/speciality, password, confirm password.
- New accounts start with status `PENDING`. They **cannot log in** until an admin approves them.
- Login screen for a pending account shows: "Your account is awaiting administrator approval."

**Admin panel**
- Lists pending, approved, rejected, and suspended doctors.
- Approve / reject (with reason) / suspend / reactivate / reset password.
- Every admin action is written to the audit log.
- The **first admin** is created from the command line (e.g. `python -m app.cli create-admin`), never through a public signup page.

**Login**
- Doctor ID + password.
- Passwords hashed with **Argon2id**. Enforce a strong password policy (min 12 chars, mixed character types, check against a common-password list).
- **TOTP two-factor authentication** (Google Authenticator, Microsoft Authenticator etc.), **mandatory by default** for all users; doctors set it up on first login after approval. Provide one-time backup codes. Admin can relax this in settings.
- Lock the account for 15 minutes after 5 failed attempts. Rate-limit login per IP.
- Sessions: short-lived access token (15 min) + rotating refresh token, both in **HttpOnly, Secure, SameSite=Strict cookies** (no tokens in localStorage). Auto-logout after 15 minutes of inactivity (configurable).
- "Forgot password" goes through admin reset (no public email reset unless configured).

## 2. Doctor Home Screen

After login the doctor sees two big options:

1. **Add Patient**
2. **Patients** (list of their patients)

### 2a. Add Patient

**Patient details form**
- Name (required)
- Age (number, 0–130)
- Gender (dropdown: Male, Female, Other)
- Type of admission (dropdown: **Ward**, **ER**, **ICU**)
- Bed No
- Severity (dropdown: **Stable**, **Moderate**, **Severe**)
- UHID / MRN (hospital patient number, optional; warn if it already exists to avoid duplicate patients)
- Contact number (optional)
- Admission date/time (auto-filled with now, editable)
- Discharge date/time (filled at discharge)
- Auto-filled: attending doctor (logged-in doctor), department, unique admission ID.

One patient can have several admissions over time; keep patient and admission as separate records.

**Clinical sections.** Each section below has three input methods, usable together:
- **Upload** files (JPG, PNG, HEIC, PDF; multiple files per section)
- **Take photo** with the device camera (use `<input capture>` / `getUserMedia`)
- **Type text** directly in a rich-text box

Sections:
1. **Discharge Diagnosis**
2. **Co-morbidities**
3. **Brief History and Examination Findings on Admission**, split into three sub-sections, each with its own upload/photo/text:
   - Current Issue
   - Clinical Examination
   - Laboratory Reports
4. **Course in Hospital**
5. **Any New Issue During Hospital Stay**
6. **Drug History**
7. **Post-Discharge Instructions**

**Structured medication table.** In *Drug History* and *Post-Discharge Instructions*, besides free text, offer a table: drug name, dose, route, frequency, duration, notes. After OCR, try to fill this table from the extracted text and let the doctor confirm or correct each row. Discharge medications appear as a clean table in the summary.

**Extra fields at discharge:** condition at discharge (Stable / Improved / Referred / LAMA / Expired), follow-up date, and follow-up department/doctor.

**Handwriting:** many hospital notes are handwritten. Show OCR confidence clearly and highlight uncertain words so the doctor checks them.

**Behaviour**
- After an image or PDF is uploaded, it is sent to the OCR pipeline automatically. Show a progress state per file (queued, processing, done, failed with retry).
- The extracted text appears in that section's editable text box, next to a thumbnail of the original image, so the doctor can **check and correct** it. Never silently overwrite text the doctor typed — append OCR text and mark where it came from.
- Auto-save drafts every few seconds; the doctor can leave and come back.
- Validation messages are clear and shown next to the field.

### 2b. Patients

- Searchable, filterable, paginated list (by name, bed no, admission type, severity, status, date).
- Status per patient: `Draft`, `In Progress`, `Ready for Review`, `Finalised`, `Discharged`.
- Open a patient to view or edit all sections, see the original uploaded images, and re-run OCR.
- A doctor only sees their own patients unless the admin grants shared access (e.g. same department).

## 3. Discharge Summary Generation

- A **Generate Discharge Summary** button combines the patient details and all seven sections into a formatted discharge summary.
- Before generating, show a checklist of empty or unreviewed sections (e.g. "Course in Hospital is empty", "2 OCR results not yet reviewed"). The doctor can still continue, but must confirm.
- Layout: hospital letterhead (name, logo, address, phone — all set by the admin in Settings), patient details block, each section with a heading, medication table, condition at discharge, follow-up, attending doctor name, Doctor ID, date, and signature line. Doctors can upload a signature image that is placed on finalised PDFs.
- Each PDF has a footer with the summary ID, version, page numbers, and a QR code / verification ID that can be checked in HIMS to confirm the document is genuine.
- Preview screen where the doctor can edit before finalising.
- **Finalise** locks the summary (read-only), stores a version, and records who finalised it and when. Any later change creates a new version; old versions are kept.
- Export as **PDF** (and printable view). Optionally DOCX.
- Optional, **off by default**: an AI "tidy up" step that turns OCR text into clean clinical prose. If enabled, it must run on a local or explicitly approved model, show a diff, and require the doctor to accept the changes. **The doctor is always the final reviewer; nothing is finalised automatically.**

## 4. OCR Pipeline (GLM-OCR)

- Use **GLM-OCR** running **locally** so patient data never leaves the server.
- On first start, a setup script (`scripts/setup_ocr.py` or `.ps1`/`.sh`) checks whether GLM-OCR is installed. If it is not, it downloads it automatically from its official source (Hugging Face `zai-org/GLM-OCR`, or the Ollama model `glm-ocr` if Ollama is chosen in config), verifies the download, and caches it. Look up the current official install instructions before writing this script, and pin the version.
- Detect GPU (CUDA) and use it if available; fall back to CPU with a warning about speed.
- Run OCR in a **background worker**, not in the web request.
- Pre-process images: auto-rotate (EXIF), deskew, contrast boost, resize. Convert PDF pages to images first.
- Hide the engine behind an interface, e.g. `OCRProvider.extract(image) -> OCRResult(text, confidence, blocks)`, so it can be swapped later (Tesseract, PaddleOCR, a cloud API) by changing one config value. Ship a Tesseract fallback provider.
- Store the raw OCR output and the doctor-edited text separately.
- Flag low-confidence text for review.

## 5. Security (treat as health data: HIPAA / India DPDP Act / GDPR-level)

- **Encryption in transit:** HTTPS/TLS 1.2+ everywhere, HSTS. Nginx or Caddy reverse proxy in Docker Compose.
- **Encryption at rest:** encrypt sensitive patient fields (name, clinical text) at the application level (AES-256-GCM, envelope encryption). Encrypt uploaded files on disk. Keys come from environment variables or a secrets manager, **never** from the code or the repo.
- **Access control:** role-based plus ownership checks on **every** endpoint (a doctor cannot open another doctor's patient by changing an ID in the URL). Use UUIDs, not sequential IDs.
- **Audit log:** append-only record of logins, failed logins, every view/create/edit/export/delete of patient data, and admin actions (who, what, when, IP). Admins can view and export it; nobody can edit it.
- **Input safety:** validate all input with Pydantic; parameterised queries only; sanitise rich text to prevent XSS; CSRF protection; strict Content Security Policy and security headers.
- **Uploads:** check real file type (magic bytes, not just extension), size limits, strip EXIF/GPS metadata, store outside the web root, serve only through authorised endpoints.
- **Rate limiting** on login and upload endpoints.
- **Secrets:** `.env.example` with placeholders; `.env` in `.gitignore`.
- **Backups:** scheduled, encrypted database + file backups, with a documented restore procedure.
- **Dependencies:** pin versions; add `pip-audit` / `npm audit` to the checks.
- **Logging:** application logs must never contain patient data, passwords, or tokens.
- Soft-delete patient records (admin-only hard delete with audit entry).

## 6. Database Abstraction (must be changeable later)

- All database access goes through a **repository layer** (`app/repositories/`). No raw SQL or ORM calls in routes or business logic.
- Database connection is a single `DATABASE_URL` in `.env`. Switching between PostgreSQL, MySQL/MariaDB, SQL Server, or SQLite (for local dev) should need only a URL change and a migration run. Avoid vendor-specific SQL features unless wrapped in the repository layer.
- All schema changes through Alembic migrations.
- Document in the README exactly how to switch databases.

Suggested tables: `users`, `roles`, `permissions`, `patients`, `admissions`, `medications`, `clinical_sections`, `attachments`, `ocr_results`, `discharge_summaries`, `summary_versions`, `audit_logs`, `settings`.

## 7. Data Synchronisation and Reliability

- The server is the single source of truth.
- **Optimistic locking** (version column) on patient records and sections: if two devices edit the same section, the second save is rejected with a clear "this was changed elsewhere — review and merge" screen instead of silently overwriting.
- Live updates (WebSocket or Server-Sent Events) so OCR results and edits appear on other open devices without a refresh.
- Frontend as a **PWA**: if the network drops while the doctor is typing, keep the draft locally (encrypted) and sync automatically when back online, with conflict handling as above.
- Database transactions for every multi-step write; idempotent upload/OCR jobs (safe to retry).

## 8. Project Structure

```
hims/
  backend/
    app/
      api/            # route handlers (thin)
      core/           # config, security, encryption, logging
      models/         # SQLAlchemy models
      schemas/        # Pydantic request/response models
      repositories/   # all DB access (swappable DB)
      services/       # business logic (auth, patients, summaries)
      ocr/            # OCRProvider interface + GLM-OCR + Tesseract providers
      workers/        # background jobs
      templates/      # discharge summary PDF templates
      cli.py          # create-admin and other admin commands
    migrations/       # Alembic
    tests/
  frontend/
    src/
      pages/  components/  hooks/  api/  store/  utils/
  scripts/            # setup_ocr, backup, restore
  docker-compose.yml
  .env.example
  README.md
  SECURITY.md
```

All configurable values (hospital name, logo, session timeout, password policy, OCR engine, storage backend, dropdown options such as admission types and severity levels) live in config or the `settings` table, **not** in code.

## 9. Quality

- Backend tests (pytest): auth and approval flow, permission checks (doctor A cannot read doctor B's patient), OCR pipeline with a mock provider, summary generation, optimistic-locking conflicts.
- Frontend tests (Vitest + React Testing Library) for forms and the upload flow.
- Linting/formatting: ruff + black (Python), ESLint + Prettier (TypeScript).
- Seed script with **fake** demo data only (never real patient data).
- README: setup on Windows (VS Code), running with Docker, running without Docker, creating the first admin, installing GLM-OCR, switching database, backups, and troubleshooting.

## 10. How to Work

Build in phases. At the end of each phase, run the app and tests, show me what works, and wait for my go-ahead before the next phase:

1. Project skeleton, Docker Compose, config, database models and migrations.
2. Auth: registration, admin approval, login, 2FA, sessions, audit log.
3. Add Patient form and Patients list.
4. Uploads, camera capture, and the GLM-OCR pipeline (including auto-download setup).
5. Discharge summary preview, finalise, versioning, PDF export.
6. Sync, offline drafts, conflict handling.
7. Security hardening review, tests, documentation.

Do NOT deploy anything until I explicitly say so; build and test locally only.

Use the defaults in this prompt without asking. Only stop to ask if something is truly blocking (for example, a missing hardware requirement for GLM-OCR). Before you start Phase 1, list the assumptions you are making in a short note, then continue.
