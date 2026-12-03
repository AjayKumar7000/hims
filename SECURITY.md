# HIMS security overview

HIMS stores patient health information. This page lists what the software does
to protect it, and what **you** must still do when deploying it.

## What is built in

| Area | Protection |
|---|---|
| Accounts | Doctors self-register as **PENDING**; they cannot sign in until an admin approves. First admin is created only from the command line. |
| Passwords | Argon2id hashing; min 12 chars, 3 character types, common-password and personal-info checks. |
| Two-step sign-in | TOTP (authenticator app) with 10 one-time backup codes; replayed codes rejected. **Required for administrators** by default. **Off for doctors** by default (Doctor ID + password only) — turn on in *Admin › Settings* for stronger protection. |
| Brute force | Account locked 15 min after 5 failures; per-IP rate limits on sign-in, registration, uploads, verification. Unknown IDs get the same message and timing as wrong passwords. |
| Sessions | 15-min access token + rotating refresh token, both in `HttpOnly; Secure; SameSite=Strict` cookies (nothing in localStorage). Reusing an old refresh token ends the whole session (theft detection). Signed out after 15 min of inactivity and after 12 h in total. Changing a password ends all other sessions. |
| CSRF | Double-submit token on every state-changing request, plus SameSite=Strict. |
| Access control | Permission checks on **every** endpoint plus ownership checks: a doctor can only open their own patients (optional read-only department sharing). Other patients return 404, so IDs can't be probed. UUIDs, not sequential IDs. Admins manage accounts but **cannot read clinical data**. |
| Encryption at rest | Patient name, UHID, contact, all clinical text, OCR text, medications, summary snapshots and 2FA secrets are encrypted in the database (AES-256-GCM, key IDs for rotation). Uploaded files and signatures are encrypted on disk with per-file keys (envelope encryption). Exact-match search uses HMAC "blind indexes". |
| Encryption in transit | Caddy provides HTTPS with HSTS; HTTP is redirected. |
| Uploads | File type checked from content (magic bytes), size limit, images re-encoded to strip EXIF/GPS metadata, PDFs with JavaScript refused, stored outside the web root, served only to authorised users with `no-store` and a sandbox CSP. |
| OCR / AI | GLM-OCR runs **locally** (Ollama). AI tidy-up is off by default, local-only, and every change must be accepted by the doctor. The **AI summary agent** is off by default and also runs **locally** (Llama 3.1 in Ollama; non-local URLs are refused); notes are de-identified anyway (name, UHID, contact replaced; doctor never included), suggestions are never saved without the doctor's Accept, invented numbers are flagged, and each run is audited. |
| Audit log | Sign-ins, failures, views, edits, uploads, exports, finalisations and admin actions are recorded with user, time and IP. Append-only (database trigger) and hash-chained: *Admin › Audit log › Check integrity* detects tampering. No clinical data in the log. |
| Logging | Application logs record method, route pattern and status only — no query strings, bodies, IDs or patient data. Secrets are redacted as a safety net. |
| Browser | Strict Content-Security-Policy, no framing, no referrer, camera allowed only for this site. API responses are `no-store`. Offline drafts are encrypted with a non-extractable browser key and wiped at sign-out. |
| Integrity | Finalised summaries are locked and versioned; old versions are kept. Each PDF has a QR / verification code that confirms authenticity without revealing clinical data. |
| Production guard | The server refuses to start in production with missing/weak secrets, SQLite, or insecure cookies. |

## What you must do before going live

1. **Secrets** — run `python -m app.cli gen-keys`, put the values in `.env`, and store a copy of `HIMS_DATA_KEYS` in a password manager / vault. **If you lose it, encrypted data cannot be recovered.**
2. **HTTPS** — set `HIMS_DOMAIN` to a real hostname (or use `tls internal` on an intranet). Never expose port 8000 directly.
3. **Network** — keep the server on the hospital network or behind a VPN; allow only ports 80/443.
4. **Backups** — schedule `scripts/backup.ps1` or `scripts/backup.sh`, store copies off-site, and **test a restore** every quarter.
5. **Updates** — run `pip-audit -r backend/requirements.txt` and `npm audit` monthly; apply OS and Docker image updates.
6. **Accounts** — review the Doctors list monthly; suspend leavers the same day. Doctors sign in with a password only, so consider turning on *two-step sign-in for doctors* if HIMS is reachable from outside the hospital network.
7. **Legal** — confirm the deployment meets your local rules (e.g. India DPDP Act 2023, HIPAA, GDPR), including patient consent, data retention, and breach notification. Have a security professional review before handling real patient data.

## Key rotation

Add the new key **first** in `HIMS_DATA_KEYS`, keep the old one after it:
`HIMS_DATA_KEYS=k2:NEWKEY,k1:OLDKEY`. New data uses `k2`; old data still decrypts with `k1`.

## Reporting a problem

If you find a security issue, report it privately to the system owner. Do not open a public issue.
