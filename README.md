# HIMS — Hospital Information Management System

Generates **patient discharge summaries** from typed notes, uploaded documents
and phone photos. Images are read locally with **GLM-OCR**, the doctor checks
and corrects the text, and HIMS produces a signed, verifiable PDF.

> **Status:** built and tested on a local development machine. **Not deployed.**
> See [Deploying](#deploying-when-you-decide-to) when you are ready.

---

## What it does

**Doctors**
- Register with Doctor ID + password → **wait for admin approval** → sign in with Doctor ID + password (no phone code; an admin can turn two-step sign-in on for doctors in *Settings*).
- Home has two options: **Add Patient** and **Patients**.
- **Add Patient:** name, age, gender, UHID (duplicate warning), contact, type of admission (Ward / ER / ICU), bed no, severity (Stable / Moderate / Severe), admission time.
- Seven clinical sections, each with **Upload**, **Take photo** and **typing**:
  1. Discharge Diagnosis
  2. Co-morbidities
  3. Brief History and Examination Findings on Admission → Current Issue, Clinical Examination, Laboratory Reports
  4. Course in Hospital
  5. Any New Issue During Hospital Stay
  6. Drug History
  7. Post-Discharge Instructions
- Uploads are read by GLM-OCR in the background and the text **appears in the section automatically** (added at the end, never overwriting typed text), with a confidence score and the words it was unsure about.
- Prescriptions in Drug History / Post-Discharge Instructions are also turned into a **medicine table** (drug, dose, route, frequency, duration) for the doctor to confirm.
- **Discharge summary:** live preview, checklist of missing items, draft PDF, **Finalise** (locks it), **Amend** (new version, old kept), **Mark discharged**. PDFs carry the hospital letterhead, the doctor's signature and a QR code anyone can scan to confirm the document is genuine.
- Auto-save, live updates across devices, conflict handling, and offline drafts.

**Administrators**
- Approve / reject / suspend / reactivate doctors, reset passwords and two-step sign-in.
- Audit log with integrity check and CSV export.
- Settings: hospital details, logo, time zone, dropdown options, two-step requirement (admins / doctors separately), inactivity timeout, department sharing, optional AI tidy-up.

---

## Project layout

```
hims/
  backend/                  Python 3.12 + FastAPI
    app/
      api/                  HTTP endpoints (thin)
      core/                 config, encryption, security, permissions, logging
      models/               database tables (SQLAlchemy)
      repositories/         ALL database access (swap DB here)
      schemas/              request/response validation (Pydantic)
      services/             business logic (auth, patients, summaries, uploads, storage, AI)
      ocr/                  OCR engines behind one interface (GLM-OCR, Tesseract, mock)
      workers/ocr_worker.py background OCR jobs
      templates/            discharge summary PDF template (HTML — edit freely)
      cli.py                admin commands
    migrations/             Alembic database migrations
    tests/                  pytest suite
  frontend/                 React 18 + TypeScript + Vite + Tailwind
    src/pages/              screens
    src/components/         reusable parts (SectionEditor, MedicationTable, …)
    src/api/                API client + types
    src/lib/                helpers (offline drafts, merge, diff, formatting)
  scripts/                  setup_ocr.py, backup.ps1, backup.sh
  docker-compose.yml        production stack (PostgreSQL, Ollama, API, Caddy HTTPS)
  .env.example              every setting, documented
  SECURITY.md               security features and go-live checklist
  HIMS_PROMPT.md            the original build prompt
```

---

## Run it on Windows (VS Code) — development

Prerequisites: **Python 3.12**, **Node.js 20+**, **Ollama** (https://ollama.com/download).

Open the `hims` folder in VS Code, then in a PowerShell terminal:

```powershell
# 1. Backend
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# 2. Local settings (development only)
.\.venv\Scripts\python.exe -m app.cli gen-keys     # copy the 3 lines into ..\.env
#   also add to ..\.env:
#   HIMS_ENV=development
#   HIMS_COOKIE_SECURE=false
#   HIMS_DATABASE_URL=sqlite:///C:/path/to/hims/backend/hims.db

# 3. Database + roles + first admin
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m app.cli create-admin
#   (optional, FAKE data for trying it out)
.\.venv\Scripts\python.exe -m app.cli demo-data

# 4. GLM-OCR (downloads ~2.7 GB once)
.\.venv\Scripts\python.exe ..\scripts\setup_ocr.py

# 5. Start the API (http://127.0.0.1:8000, docs at /api/docs)
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

In a second terminal:

```powershell
cd frontend
npm install
npm run dev        # open http://localhost:5173
```

Doctors sign in with Doctor ID + password. Administrators also set up two-step sign-in
(authenticator app) at their first sign-in. Both can be changed in *Admin › Settings*.

### Tests

```powershell
cd backend;  .\.venv\Scripts\python.exe -m pytest      # 43 tests
cd frontend; npm test                                   # 9 tests
npm run lint; npx tsc -b                                # lint + type check
```

---

## How to change things

| I want to… | Change |
|---|---|
| **Switch database** | Set `HIMS_DATABASE_URL` in `.env` (examples inside), install the driver (`pymysql`, `pyodbc`…), run `alembic upgrade head`. No code changes: all queries go through `backend/app/repositories/`. To move existing data, export/import with your DB tools — encrypted columns move as-is (keep the same keys). |
| Change dropdown options (admission type, severity, gender, discharge condition) | *Admin › Settings* — no code. |
| Change the PDF layout | `backend/app/templates/discharge_summary.html` (HTML + CSS). |
| Hospital name / logo / time zone | *Admin › Settings*. |
| Add or rename a clinical section | `SECTIONS` in `backend/app/models/enums.py` (new sections are created for new admissions). |
| Use another OCR engine | Set `HIMS_OCR_PROVIDER` (`glm-ollama`, `glm-transformers`, `tesseract`), or add a class in `backend/app/ocr/` and register it in `factory.py`. |
| Add a role (e.g. NURSE) | Add it to `DEFAULT_ROLES` in `backend/app/core/permissions.py`, run `python -m app.cli seed`. |
| Session / lockout / upload limits | `.env` (see `.env.example`). |
| Store files in S3 / MinIO | `HIMS_STORAGE_BACKEND=s3` + S3 settings, `pip install boto3`. Files are still encrypted by HIMS first. |
| Run OCR on a separate machine/process | `HIMS_OCR_WORKER_MODE=external` and run `python -m app.workers.ocr_worker` (as many as you like). |
| UI colours | `frontend/tailwind.config.js` (`brand` colours). |

---

## OCR notes

- Engine: **GLM-OCR** (`zai-org/GLM-OCR`) through **Ollama**, model `glm-ocr`. Tested on this machine: a printed drug chart was read exactly in ~20 s on CPU with 99.9 % confidence.
- A GPU makes it much faster; CPU works.
- **English only:** OCR output keeps only English text. Lines in other scripts (Hindi, Telugu, Chinese…) are removed, accents are simplified (é → e), and medical symbols (° µ ± ≥ → β) are kept. The section is labelled *non-English text removed* when this happens. Turn off with `HIMS_OCR_ENGLISH_ONLY=false`; the filter is in `backend/app/ocr/language.py`.
- Handwriting: accuracy varies. Low-confidence words are highlighted and the section is marked *not checked* until the doctor ticks **I have checked this text**.
- Fallback: if GLM-OCR is unavailable and Tesseract is installed, Tesseract is used; otherwise the job retries.
- Tips for photos: flat page, good light, fill the frame, no shadows.

---

## AI summary agent (optional, off by default, local)

An **"AI draft"** button on the *Discharge summary* tab. A local model (**Llama 3.1 8B in Ollama**, on this server) reads **all sections together** and returns, for the doctor to review:

- a cleaned-up version of each section (OCR mistakes fixed, duplicates removed, same facts),
- **missing** items (for example an empty Course in Hospital or no follow-up advice),
- **conflicts** between sections (for example a discharge drug that isn't in the drug history).

Safety: notes never leave the server (a non-local model URL is refused unless `HIMS_AI_ALLOW_REMOTE=true`); nothing is saved until the doctor clicks **Accept** for a section; numbers in a suggestion that aren't in the notes are flagged as possibly made up; the patient's name, UHID and contact are still replaced with placeholders, and the doctor's identity is never included; every run is in the audit log (model and token counts, no text). An 8B model is much weaker than a large cloud model — it can miss conflicts and occasionally rephrase wrongly, so the doctor's review matters.

To turn it on:
1. `ollama pull llama3.1:8b` (about 5 GB) and make sure Ollama is running.
2. *Admin › Settings* → **Enable AI summary agent**.
3. Optional check on fake notes: `backend\.venv\Scripts\python.exe scripts\summary_agent_check.py`

Speed: on a CPU-only machine (16 GB RAM, no GPU) one draft takes about 5–15 minutes depending on how much text there is; a GPU makes it much faster.

Code: `backend/app/services/summary_agent.py` (prompt, output layout, de-identification, numbers check) and `frontend/src/components/AiDraftDialog.tsx`. Settings: `HIMS_SUMMARY_AGENT_MODEL` (default `llama3.1:8b`), `HIMS_SUMMARY_AGENT_NUM_CTX` (default `16384`), `HIMS_SUMMARY_AGENT_TIMEOUT_SECONDS` (default `1800`).

---

## Deploying (when you decide to)

Nothing has been deployed. When ready (Linux server with Docker recommended):

1. `cp .env.example .env`, fill in secrets (`python -m app.cli gen-keys`), set `POSTGRES_PASSWORD`, `HIMS_PUBLIC_BASE_URL`, `HIMS_DOMAIN`.
2. `docker compose up -d --build`
3. `docker compose exec ollama ollama pull glm-ocr`
4. `docker compose exec api python -m app.cli create-admin`
5. Sign in, set hospital details/logo/time zone in *Admin › Settings*.
6. Go through the checklist in [SECURITY.md](SECURITY.md).

### Backups and restore

- Windows: `scripts\backup.ps1` (needs `pg_dump` and 7-Zip; set `HIMS_PGDUMP_URL`, `HIMS_BACKUP_PASSPHRASE`).
- Linux/Docker: `scripts/backup.sh` (set `HIMS_BACKUP_PASSPHRASE`), e.g. daily via cron.
- **Restore:** decrypt the archive → `pg_restore --clean -d hims hims.dump` → copy `storage/` back → start with the **same** `HIMS_DATA_KEYS` and `HIMS_INDEX_KEY`.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| "Your account is awaiting administrator approval" | An admin must approve you in *Doctor accounts*. |
| Uploads stay at "Waiting to read" | Ollama not running, or model missing → run `scripts/setup_ocr.py`. Check `GET /api/public/health?deep=true`. |
| "Security check failed. Please reload the page." | CSRF cookie missing — reload. In development make sure `HIMS_COOKIE_SECURE=false` when using http. |
| Signed out often | Inactivity timeout (default 15 min) — change in *Admin › Settings*. |
| Camera doesn't open on desktop | Browser needs camera permission, and camera access needs HTTPS (or localhost). |
| PDF times look wrong | Set the time zone in *Admin › Settings* (e.g. `Asia/Kolkata`). |
| Server refuses to start in production | It prints which secret/setting is unsafe; fix `.env`. |
