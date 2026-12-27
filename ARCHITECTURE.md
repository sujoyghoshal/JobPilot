# JobPilot AI — Architecture & Implementation Plan

## 1. High-level architecture

```
                ┌──────────────────────────── macOS (Docker Compose) ────────────────────────────┐
                │                                                                                 │
  Browser ────▶ │  frontend (React+Vite+Tailwind, served by nginx :5173)                          │
                │        │  /api/* (JWT admin auth)                                               │
                │        ▼                                                                        │
                │  backend (FastAPI :8000) ──── SQLite (data/jobpilot.db, SQLAlchemy + Alembic)   │
                │   ├─ APScheduler (08:00 Asia/Kolkata)  ◀── or ── n8n Cron (:5678) POST /run     │
                │   ├─ Pipeline orchestrator                                                       │
                │   │    1 Discovery  → sources/* adapters (Greenhouse, Lever, Ashby, Adzuna,      │
                │   │                   JSON-LD career pages, RSS, Gmail job-alert emails)         │
                │   │    2 Dedupe     → job_id / canonical URL / company+role fingerprint          │
                │   │    3 Matching   → deterministic weighted score (40/25/20/10/5)               │
                │   │    4 Shortlist  → score ≥ 80, best role per company per day                  │
                │   │    5 Contacts   → only emails published in the posting / official pages      │
                │   │    6 Resumes    → ReportLab one-page PDF from master resume (no fabrication) │
                │   │    7 Emails     → Gmail drafts (Review) or send (Auto-Send, opt-in, limited) │
                │   │    8 Replies    → Gmail polling + classifier → application status            │
                │   │    9 Reports    → Google Sheets daily tab + Excel export                     │
                │   ├─ AI layer: Ollama (local) → Gemini (optional) → rule-based fallback          │
                │   └─ Automation logs, run locks, retries (tenacity), rate limiting, backups      │
                │                                                                                 │
                │  ollama (:11434, optional container or native macOS app)                        │
                └─────────────────────────────────────────────────────────────────────────────────┘
```

## 2. Key design decisions

| Concern | Decision |
|---|---|
| Truthfulness | Jobs come only from adapters that return real postings. Missing fields stay `NULL` (salary, posting date) and are shown as "Not disclosed"/"Unknown". Demo data only exists when `DEMO_MODE=true` **and** `APP_ENV != production`, and every demo row has `is_demo=1` and a `[DEMO]` label. |
| Match score | Deterministic and explainable (rule-based), so every point can be traced. The LLM is used for text (summaries, email wording, reply classification), never for the score. |
| Resume fidelity | Master resumes are parsed into structured JSON that you can edit. Tailoring only **reorders and selects** existing content. The LLM-written summary is validated: if it mentions a skill, company, number or certification that isn't in the master resume, it is discarded and a template summary is used instead. |
| Recruiter contacts | Emails are taken only from text published in the job posting or the official job/career page. Emails are never guessed from name patterns. Free-mail domains are excluded. Each contact records its source URL and verification status (`domain_match`, `mx_valid`, `unverified`). |
| Email safety | Review Mode is the default (Gmail drafts only). Auto-Send needs (a) a settings toggle, (b) a typed confirmation phrase recorded with a timestamp, (c) category rules (minimum score, verified contacts only), and (d) a daily limit (default 10). A unique key on (job, recipient) blocks duplicates. A draft is never counted as an application. |
| Untrusted input | Job descriptions are converted to plain text, stripped of control characters and truncated. Inside LLM prompts they are fenced as data, and React renders them only as text. |
| Scheduling | `SCHEDULER_BACKEND=apscheduler` (default) or `n8n`. A DB run lock plus a per-day idempotency key stops runs from overlapping or repeating. |
| Secrets | `.env` only. OAuth tokens are encrypted at rest with Fernet (`TOKEN_ENCRYPTION_KEY`). The admin password is stored as a PBKDF2 hash. |

## 3. Data model (SQLite)

- `candidate_profile`: one row. Preferences, employment history (dates), target roles, locations, CTC, notice period.
- `master_resume`: uploaded file, extracted text, structured JSON, track (java_backend / telecom_l2 / general).
- `job`: discovered posting with source fields, `fingerprint`, `canonical_url`, `external_id`, `is_demo`.
- `job_match`: score breakdown, matched/missing skills, concerns, reasons, `shortlisted`, chosen resume.
- `hr_contact`: name, designation, email, profile URL, source URL, verification status.
- `generated_resume`: job, master resume, file path, keywords used.
- `email_message`: job, contact, subject/body, mode, Gmail draft id / message id / thread id, status, error.
- `application`: job, status (`not_applied` → `applied` → `acknowledged`/`interview`/…), applied_at, follow-up date.
- `reply_event`: gmail message id, thread id, category, snippet, received_at, application id.
- `interview`: application, round, scheduled_at, mode, notes.
- `automation_run` / `automation_log`: run status, step, level, message, payload.
- `app_setting`: key/value JSON (automation paused, auto-send config, daily limit, sources config…).
- `oauth_token`: encrypted Google credentials.

## 4. Implementation steps

1. Backend core: config, DB, models, Alembic migration, auth, rate limit, logging.
2. Candidate profile + experience calculator + master resume upload/parse.
3. Source adapters + dedupe + discovery step.
4. Matching engine + shortlist rules.
5. Contact finder.
6. Resume generator (ReportLab).
7. Gmail OAuth, drafts/sends, reply tracking.
8. Sheets + Excel reporting.
9. Pipeline orchestrator, scheduler, n8n workflow, backup/restore, dry-run.
10. React dashboard (11 pages, dark/light theme, filters, actions).
11. Docker Compose, `.env.example`, README with macOS setup, tests.
