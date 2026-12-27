<div align="center">

# 🚀 JobPilot AI

### Your personal AI job-search agent for India

**Find jobs → match your CV → tailored resume → personal email to HR → track replies.** All on your own Mac.

![Python](https://img.shields.io/badge/Python-3.9+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?style=for-the-badge&logo=react&logoColor=black)
![Vite](https://img.shields.io/badge/Vite-646CFF?style=for-the-badge&logo=vite&logoColor=white)
![Tailwind](https://img.shields.io/badge/Tailwind-06B6D4?style=for-the-badge&logo=tailwindcss&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?style=for-the-badge&logo=sqlite&logoColor=white)
![Gmail API](https://img.shields.io/badge/Gmail_API-EA4335?style=for-the-badge&logo=gmail&logoColor=white)
![Ollama](https://img.shields.io/badge/Ollama-000000?style=for-the-badge&logo=ollama&logoColor=white)
![Tests](https://img.shields.io/badge/tests-76_passing-2ea44f?style=for-the-badge)

</div>

---

## ✨ Highlights

| | Feature | What it does |
|---|---|---|
| 📋 | **Hr.json / Hr.txt list** | Save your list of hiring posts → each new job gets a tailored resume and an email to HR within 2 minutes |
| 🧠 | **AI matching** | Transparent 0–100 score against your master resumes · **Top picks = 80%+ match** |
| 📄 | **Tailored PDF resume** | One page per job, built only from your real resume content (nothing invented) |
| ✉️ | **Custom_Mail** | Your own email template with blanks like `{company}`, `{job_title}`, `{skills}` |
| 🔍 | **HR email extraction** | Reads emails written in hiring posts (mailto, `[at]`/`[dot]`), rejects footers, no-reply and scams |
| 📊 | **Live dashboard** | Animated agent flow, live logs, voice announcements, mic commands, background music |
| 🌈 | **Colourful Gmail report** | After every run: HR emails sent (HR name, company, role) + top picks table |
| 📈 | **Excel + Google Sheets** | Every job, score, HR email and status, updated each run |
| ⏰ | **Scheduler** | Daily 08:00 IST run, hourly scans, reply tracking, launchd service on macOS |
| 🛡️ | **Safety rails** | Review Mode by default, daily email limit, 30-day cooldown per recruiter, scam guard, no guessed emails |

---

## 🔄 How it works

```mermaid
flowchart LR
    A[📋 Hr.json list]:::src --> D
    B[🔗 LinkedIn alerts in Gmail]:::src --> D
    C[📰 Hiring posts with HR email]:::src --> D
    D{🧠 AI Agent<br/>match vs your CV}:::ai --> E[📄 Tailored resume]:::step
    D --> F[🔍 HR email check]:::step
    E --> G[✉️ Email sender<br/>Custom_Mail + PDF]:::send
    F --> G
    G --> H[💬 Reply tracker]:::out
    G --> I[📊 Excel + Sheet]:::out
    G --> J[🌈 Summary email to you]:::out
    classDef src fill:#dbeafe,stroke:#2563eb,color:#1e3a8a
    classDef ai fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
    classDef step fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef send fill:#fce7f3,stroke:#db2777,color:#831843
    classDef out fill:#dcfce7,stroke:#16a34a,color:#14532d
```

---

## ⚡ Daily workflow (2 minutes)

1. 📋 **Dashboard → Import HR Post → Copy prompt**: paste the master prompt into Claude in your Chrome. You get **Hr.json** with up to 20 hiring posts.
2. 💾 Save it as `~/JobPilot/Hr.json`, or upload or paste it on the page.
3. ▶️ Within 2 minutes (or click **Run Now**), each **new** job gets a match score, a tailored resume and a personal email to HR.
4. 🌈 A colourful summary arrives in your Gmail: who was emailed, and your **80%+ top picks**.

<details>
<summary>📄 <b>Hr.json format</b></summary>

```json
{
  "jobs": [
    {
      "job_title": "Backend Engineer (Java & Spring Boot)",
      "domain": "Java",
      "company": "Example Software",
      "hr_name": "Priya Sharma",
      "location": "Bengaluru",
      "experience": "2-5 years",
      "hr_email": "careers@example.com",
      "post_link": "https://lnkd.in/p/xxxx",
      "description": "Java 17, Spring Boot, Microservices, Kafka. Immediate joiners preferred."
    }
  ]
}
```
Two HR emails? Use a list: `"hr_email": ["a@x.com", "b@y.com"]`. Hr.txt (numbered blocks) works too.
</details>

---

## 📚 Contents

- [What it will and won't do](#what-it-will-and-wont-do)
- [Install on macOS](#install-on-macos)
- [Google Cloud setup (Gmail + Sheets)](#google-cloud-setup-gmail--sheets)
- [First-run checklist](#first-run-checklist)
- [Job sources](#job-sources)
- [How the match score works](#how-the-match-score-works)
- [Email modes and safety rails](#email-modes-and-safety-rails)
- [Scheduling: APScheduler or n8n](#scheduling-apscheduler-or-n8n)
- [AI (Ollama / Gemini)](#ai-ollama--gemini)
- [Backups, dry run, demo data](#backups-dry-run-demo-data)
- [Running tests](#running-tests)
- [Project layout](#project-layout)
- [Troubleshooting](#troubleshooting)
- [Your own HR list (Hr.json / Hr.txt)](#your-own-hr-list-hrtxt)

See [ARCHITECTURE.md](ARCHITECTURE.md) for the design.

> 🔒 **Privacy:** `.env`, `secrets/`, `data/` (database, resumes), `Hr.json`, `Hr.txt` and `Custom_Mail.txt` are git-ignored and never leave your Mac.

---

## What it will and won't do

| Will | Won't |
|---|---|
| Use public ATS APIs (Greenhouse, Lever, Ashby), the Adzuna API, schema.org JSON-LD on official career pages, RSS feeds, and **job-alert emails already in your Gmail** | Scrape LinkedIn, Naukri or Indeed pages, log in to them, or bypass CAPTCHAs, rate limits or robots.txt |
| Leave unknown salary, experience or posting date as *Not disclosed / Unknown* | Estimate or invent salaries, dates, jobs or links |
| Use only recruiter emails **published** in the posting, on official pages, or found published on the web by Hunter.io (authorized API), each with its source URL. Otherwise: *HR Email Not Found* | Guess addresses like `firstname.lastname@company.com`, or use personal (gmail/outlook…) addresses that were not published for job applications |
| Reorder and select content from **your** master resume | Add skills, achievements, certifications or experience you don't have |
| Create Gmail drafts by default and send only after your click, or after you explicitly authorise Auto-Send | Count a draft as an application, or call an email a LinkedIn application. A sent email is status *Emailed* |

---

## Install on macOS

### Option A: Docker Compose (recommended)

1. Install **Docker Desktop for Mac** from https://www.docker.com/products/docker-desktop/ and start it.
2. Open Terminal:

   ```bash
   cd ~/Desktop/Automation/jobpilot
   ./scripts/setup_mac.sh        # creates .env with generated secrets + your admin password hash
   ```
3. Put your Google OAuth client file at `secrets/google_client_secret.json` (see [Google Cloud setup](#google-cloud-setup-gmail--sheets)). You can skip this at first; Gmail features stay disabled until you add it.
4. Start everything:

   ```bash
   docker compose up -d --build
   ```
5. Open **http://localhost:5173** and sign in as `admin` with the password you chose.

Optional services:

```bash
docker compose --profile n8n up -d       # n8n at http://localhost:5678
docker compose --profile ollama up -d    # Ollama in Docker (CPU only on Mac; the native app is faster)
```

Update after code changes: `docker compose up -d --build`. Logs: `docker compose logs -f backend`.

### Option B: Native (no Docker)

Requires Python 3.9+ (`xcode-select --install` provides it) and Node.js 18+ (`brew install node`).

```bash
cd ~/Desktop/Automation/jobpilot
./scripts/setup_mac.sh
./scripts/run_local.sh            # backend :8000 + dashboard :5173
./scripts/install_launchd.sh      # optional: start automatically at login and keep it running
```

### Keep the 8 AM run reliable

- The Mac must be awake. To wake it every morning: `sudo pmset repeat wakeorpoweron MTWRFSU 07:55:00`
- If the Mac was asleep at 08:00, the scheduler catches up (it allows up to 3 hours late). Runs are idempotent: only one scheduled run per day.
- All ports bind to `127.0.0.1`, so the dashboard isn't reachable from your network.

---

## Google Cloud setup (Gmail + Sheets)

This is free and takes about 10 minutes.

1. Go to https://console.cloud.google.com/ and create a project (e.g. "JobPilot").
2. **APIs & Services → Library**: enable the **Gmail API** and the **Google Sheets API**.
3. **APIs & Services → OAuth consent screen**: choose User type **External**, fill in the app name and your email, then add **yourself as a Test user**. Leave the app in *Testing*. That's fine for personal use.
4. **APIs & Services → Credentials → Create credentials → OAuth client ID**:
   - Application type: **Web application**
   - Authorised redirect URI: `http://localhost:5173/api/google/oauth/callback`
5. Download the JSON and save it as `secrets/google_client_secret.json`.
6. Restart the backend (`docker compose restart backend`), then open **Settings → Integrations → Connect Google account**.

Scopes requested: `gmail.readonly` (job alerts + replies), `gmail.compose` (drafts), `gmail.send` (only used after your click or explicit Auto-Send authorisation), `spreadsheets`.
Tokens are encrypted at rest with `TOKEN_ENCRYPTION_KEY`.

> In *Testing* mode Google expires refresh tokens after 7 days. If Gmail steps start failing with an auth error, click **Connect Google account** again.

---

## First-run checklist

1. **Settings → Profile**: enter your name, contact details, and your **Capgemini start date** under *Employment history*. Experience is calculated from these dates, so it's always exact. Review target roles, locations, CTC and notice period. The defaults match your brief.
2. **Resume Manager**: upload your **Java Backend** and **Telecom Layer-2** resumes (PDF/DOCX/TXT). Click **Review** and check the parsed JSON, especially titles, companies and dates. Generated resumes copy these exactly.
3. **Settings → Job Sources**: add Greenhouse/Lever/Ashby boards and career pages for the companies you want (see below).
4. **Dashboard → Dry Run**: runs the whole pipeline with no Gmail or Sheets writes. Check **Automation Logs**.
5. Connect Google, then **Run Automation Now**. Review drafts in **Email Drafts**.

---

## LinkedIn-only mode (default)

LinkedIn's `robots.txt` disallows all automated access and its terms forbid scraping and login automation, so JobPilot **never opens linkedin.com and never logs in to your account**. Instead it reads the **LinkedIn job-alert emails** LinkedIn sends to your Gmail:

1. On LinkedIn, search e.g. *Java Developer* · *India* · *Past 24 hours* · experience *Associate / Entry level*, then click **Set alert** (daily, email). Make a few alerts (Java Backend, Spring Boot, L2 Support, Telecom…).
2. Connect Gmail in *Settings → Integrations*.
3. Each run reads the last 24 h of alert emails and stores the LinkedIn Job ID, title, company, location and link (**max 40 per day**, best first: title fit, ~2-year experience fit, priority company).
4. Alert emails don't include the full description, so these jobs get a **provisional score** (badge shown). Open the job on LinkedIn, copy the description, and paste it in the job drawer (**Paste description → re-score**) for a real score with skills, experience and reasons.
5. The posting date is shown as *date unverified (alert received)*, because the alert time is not the publish date.

HR contacts: first emails published in the job text; then **Hunter.io Domain Search** if `HUNTER_API_KEY` is set (HR/recruiting people only, emails with public sources only, cached 30 days per company). These are *company recruiters*, not necessarily the job poster. If nothing is found the job shows **HR Email Not Found**: apply on LinkedIn yourself and click *I applied on LinkedIn / portal myself*.

Turn LinkedIn-only off in *Settings → Job Sources* to also use the ATS sources below.


## Recruiter Discovery Agent, Integration Health and run summary

**HR email discovery** (`backend/app/services/recruiter_discovery.py`), per shortlisted job:
1. Emails written in the job/post text.
2. Providers in fallback order: **Hunter.io** Domain Search → **Apollo.io** People Search + Match → **Snov.io** Domain Emails.
   Only HR / recruiting / talent-acquisition people; only addresses with a public source. A provider that errors or runs out of quota is skipped for the rest of the run.
3. Every address is checked with the **Hunter Email Verifier** (when `HUNTER_API_KEY` is set). Only a provider-confirmed mailbox is `verified`. A domain match or MX record alone is **not** enough, and only `verified` contacts can be auto-sent.
4. Otherwise the job is marked **HR_EMAIL_NOT_FOUND** and stays in the dashboard with its LinkedIn link (manual application queue).

Results are cached per company for 30 days (also "nothing found"), so credits are not spent twice. Stored per contact: name, designation, company domain, email, LinkedIn URL, source URL, provider, verification result, confidence and timestamp.

**Per-job state and retry:** each job records `contacts / resume / email` step status and errors (`job.pipeline_state`). **Retry steps** in the job drawer reruns only what failed. Emails stuck in `sending` after a crash are reconciled against the Gmail Sent folder, so they are never sent twice. Runs interrupted by a restart are marked `interrupted`.

**Integration Health** page: status, last success, last error, quota and a *Test connection* button for LinkedIn alerts, Gmail, Hunter, Apollo, Snov, Ollama, Gemini, Google Sheets, SQLite and the scheduler. It also has **Send test email to me** (a real Gmail API send with the latest resume PDF attached, to your own address) and **Test HR finder** (a dry lookup).

**Run summary email:** after each run, a colourful HTML "JobPilot AI" email is sent to your own Gmail. It has count tiles, a table of every email sent to HR (company, role, HR email, resume, time, Gmail ID) and the top matches. Hourly scans email only when something new happened. Turn it off with the setting `summary_email.enabled=false`.

## Job sources

| Source | Needs | Notes |
|---|---|---|
| Greenhouse | board token | `boards.greenhouse.io/<token>`. Includes publish date |
| Lever | site name | `jobs.lever.co/<site>`. Includes created date and sometimes INR salary |
| Ashby | board name | `jobs.ashbyhq.com/<board>` |
| Official career pages | URL | Pages exposing schema.org `JobPosting` JSON-LD; robots.txt is checked |
| RSS / Atom | feed URL | Any feed you're permitted to consume |
| Adzuna | free API key | Set `ADZUNA_APP_ID` / `ADZUNA_APP_KEY`, then enable in Settings. Predicted salaries are ignored |
| LinkedIn / Naukri / Indeed alerts | Gmail connected | Reads alert emails you've subscribed to. Alerts rarely include full descriptions, so these jobs score conservatively. Open the link and use **Shortlist** for good ones |

The defaults (`rubrik`, `druva` on Greenhouse; `meesho`, `zeta`, `cred` on Lever; `notion` on Ashby) were confirmed live on 2026-12-09 and are only examples. Replace them with companies that hire for your stack. To find a company's token, open its careers page; if job links go to `boards.greenhouse.io/X` or `jobs.lever.co/X`, then `X` is the token. A wrong token produces a warning in the logs, not a failure.

Many large MNCs (TCS, Infosys, Accenture, Cisco, Qualcomm, Nokia…) use Workday or custom portals with no public API. For those, set up **LinkedIn / Naukri job alerts** to your Gmail and JobPilot will pick them up. Companies in your *Priority companies* list are flagged and listed first in each day's shortlist.

**Posting window:** jobs with a real publish date older than 24 hours are skipped. Sources that only expose an *updated* timestamp are accepted only when new to JobPilot, and are labelled as such.

---

## How the match score works

The score is deterministic and explained per job (Job → detail panel). The AI never sets the score.

| Component | Weight | Rule |
|---|---|---|
| Technical skills | 40 | Matched ÷ detected skills (nice-to-have counts half). The denominator is at least 5, so a posting naming 1–2 skills can't score 40/40 |
| Experience | 25 | Full marks if your experience (from dates) is within the stated range (±0.5 yr below, +1 yr above). Not stated → 18.75 |
| Role & domain | 20 | Title similarity to your target roles (12) + domain fit, e.g. telecom L2 vs Java backend (8) |
| Location | 10 | Preferred city 10 · remote India 9 · other Indian city 7 · unknown 5 |
| Salary | 5 | Meets your CTC 5 · not disclosed **2.5 (neutral, never estimated)** · below 0–2 |

**Automatically rejected:** minimum experience ≥ 5 years (or ≥ 2.5 above yours); Manager/Director/Principal/Architect/Staff titles; Senior/Lead titles requiring more than your experience +1 year; titles unrelated to your target roles; locations outside India.

Every job is scored against **each** master resume, and the best one is chosen. That resume is also used to tailor the PDF.

---

## Email modes and safety rails

- **Review Mode (default):** shortlisted jobs with a published recruiter email get a Gmail **draft** with the tailored resume attached. Nothing is sent until you open *Email Manager → Review Email → Send Email*.
- **Auto-Send Mode:** off until you type the exact authorisation phrase in *Settings → Email*. Even then, only jobs meeting **both** rules are sent: score ≥ the auto-send minimum (default 85) and contact **verified** (published on the company's own mail domain, with an MX record). Everything else stays a draft. Turn it off any time.
- **Daily limit:** 10 sent emails per IST day to start (configurable, max 40). It applies to manual sends too.
- **Subject:** `Application for <Job Role> | <Your Name> | <your matching skills>`. The body mentions the LinkedIn Job ID and link.
- **No duplicates:** one email per job per recipient, no second application to the same company + role, and the same recruiter is not emailed again within 30 days (configurable).
- **Safety stop:** a Gmail quota / rate-limit / suspicious-activity error, or 3 failed sends in a row, stops **all** sending. A red banner appears; press *Resume sending* after checking Gmail.
- **Bounces:** delivery-failure notices mark the email *Bounced* and the contact as bad.
- **Truthful status:** a sent email makes the application *Emailed* (never "applied on LinkedIn"). *Applied* is set only when you click *I applied on LinkedIn / portal myself*. With no reply after the follow-up days, status becomes *No response*.
- **Demo jobs** can never be emailed.

Reply tracking runs after each daily run and every two hours from 10:00 to 22:00 IST. Replies are classified (acknowledgment, recruiter response, interview, assessment, rejected, offer, follow-up required), and every status change links to the original Gmail message. Statuses never move backwards (an acknowledgment won't overwrite *Interview*).

---

## Scheduling: APScheduler or n8n

Choose **one** in `.env`, so the pipeline never runs twice:

- `SCHEDULER_BACKEND=apscheduler` (default): built into the backend, 08:00 Asia/Kolkata.
- `SCHEDULER_BACKEND=n8n`: start the n8n profile, open http://localhost:5678, then **Workflows → Import from file → `n8n/jobpilot_daily_workflow.json`** and activate it. It calls `POST /api/automation/run` with the `AUTOMATION_API_KEY`, waits, checks the status, and flags failed runs.

Even if both fire, the run lock and once-per-day check prevent duplicates. **Pause Automation** stops scheduled runs; **Run Automation Now** always works.

---

## AI (Ollama / Gemini)

AI is optional. Without it, JobPilot uses factual templates for the resume summary and the email.

- **Ollama (local, free):** install from https://ollama.com (the native app uses the Apple GPU), then run `ollama pull llama3.1:8b`. Docker reaches it through `host.docker.internal`.
- **Gemini (optional fallback):** set `GEMINI_API_KEY` (free tier at https://aistudio.google.com).

Guardrails: job descriptions are untrusted, so they're sanitised and fenced in prompts with an instruction to ignore embedded commands. AI resume summaries are **rejected** if they mention any skill, number, proper noun or certification that isn't in your master resume. AI-polished emails are rejected if they add skills or numbers.

---

## Backups, dry run, demo data

- **Backups:** *Settings → Data → Back up now* (SQLite online backup, safe while running; keeps the last 30). Restore from the same screen; the current DB is backed up first. CLI: `./scripts/backup.sh`. Files: `data/backups/`.
- **Dry run:** the *Dry Run* button, or `DRY_RUN=true` / *Settings → Matching & Automation*. Discovery, matching and resume generation run; Gmail drafts, sending and Sheets writes are skipped.
- **Demo data:** only when `DEMO_MODE=true` **and** `APP_ENV` is not `production`. Three fictional jobs on `example.com`, labelled `[DEMO]` everywhere, excluded from reports, never emailed. Remove them from *Settings → Data*.

Data lives in `data/`: `jobpilot.db`, `resumes/YYYY-MM-DD/Company_Role_Resume.pdf`, `exports/`, `uploads/`, `backups/`.

---

## Running tests

```bash
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/pytest            # 34 tests: scoring, dedupe, parsing, resume fidelity, email safety, API, pipeline

cd ../frontend && npm install && npm test
```

Inside Docker: `docker compose exec backend pytest`.

---

## Project layout

```
jobpilot/
├── backend/
│   ├── app/
│   │   ├── main.py              FastAPI app, middleware, startup (migrations + scheduler)
│   │   ├── config.py            settings from environment
│   │   ├── models.py            SQLAlchemy schema        alembic/ → migrations
│   │   ├── security.py          admin auth (JWT), PBKDF2 hashing, Fernet token encryption
│   │   ├── ratelimit.py         API rate limiting
│   │   ├── settings_store.py    runtime settings (+ auto-send authorisation)
│   │   ├── scheduler.py         08:00 IST daily run + reply checks
│   │   ├── routers/             REST API
│   │   ├── sources/             job source adapters (ATS boards, web, Gmail alerts)
│   │   └── services/            pipeline, matching, dedupe, contacts, resume parser/generator,
│   │                            email composer/agent, Gmail, reply tracking, Sheets, Excel, backups
│   └── tests/
├── frontend/                    React + Vite + Tailwind dashboard (11 pages, dark/light)
├── n8n/jobpilot_daily_workflow.json
├── scripts/                     setup_mac.sh · run_local.sh · install_launchd.sh · backup.sh
├── docker-compose.yml
└── .env.example
```

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| Backend refuses to start: "Refusing to start in production" | A secret is missing in `.env`. Re-run `scripts/setup_mac.sh` (delete `.env` first) |
| "GOOGLE_CLIENT_SECRETS_FILE is not configured" | Put the JSON at `secrets/google_client_secret.json` and restart |
| Google redirect error `redirect_uri_mismatch` | The OAuth client's redirect URI must be exactly `http://localhost:5173/api/google/oauth/callback` |
| No jobs shortlisted | Check *Automation Logs*: how many were discovered, older than the window, outside India or rejected. Add sources for companies that hire for your stack |
| A source shows "HTTP 403/429" | It refused automated access; JobPilot skips it for that run, by design |
| Scanned PDF resume won't parse | Upload a DOCX or TXT version |
| Ollama "unreachable" | Start the Ollama app and check `curl http://localhost:11434/api/tags` |

## LinkedIn hiring posts (bulk) and 8 AM LinkedIn tabs

- At the daily 8 AM run, JobPilot opens LinkedIn searches in a new Chrome window: hiring posts from the past 24 h, plus jobs in India from the past 24 h. You can also use **Dashboard → Open LinkedIn searches**.
- JobPilot never logs in to, scrolls or reads LinkedIn by itself. You browse with your own session.
- **Import HR Post → Copy "all posts" bookmark**, then save it as a Chrome bookmark. On a LinkedIn page, click "…more" on the posts and then click the bookmark. Every visible post that has an email comes to JobPilot → **Import all**.
- For each post, JobPilot creates a job with a resume and an email. The email is **auto-sent** only when Auto-Send is authorized in Settings AND the email is on the company's own domain (e.g. hiring@celebaltech.com). Gmail/Yahoo addresses stay as drafts for review.
- API: `POST /api/posts/import-many` `{posts:[{text}], urls:[...]}` · `POST /api/automation/open-linkedin`.

## Your own HR list (HR.txt)

**Import HR Post → Upload HR list.** Numbered blocks:

```
1. Job Title : Full Stack .NET Developer
   Company   : DCS Technosis
   Location  : Jaipur
   Experience: 2-3 years
   HR Email  : hr@example.com
   Post Link : https://lnkd.in/p/xxxx
```

- Each entry gets a match score, a tailored resume and an email. With "Send emails now" ticked, emails go out right away, up to the daily email limit; the rest are saved as Gmail drafts.
- Entries are skipped when they have no email, are a repost (same email/company), or are a big company asking for a personal Gmail address (likely a scam).
- No file, or an empty file → "Empty, skipped".
- You can also drop the file at `data/hr_lists/HR.txt`. The next run processes it and moves it to `data/hr_lists/processed/`. In that case it sends only when Auto-Send is on.
- API: `POST /api/posts/hr-list` (multipart `file`, `send_now`), `POST /api/posts/test-extraction`.
