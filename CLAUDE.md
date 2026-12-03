# CLAUDE.md — ShiftCall

## Project summary
ShiftCall is a multilingual voice-AI attendance agent for a **fictional** company, Aqualine
Industries (~180 field sales staff, 12 branches, 4 zones). Every working day at 11:00 IST a
LangGraph **roster agent** finds staff who have not marked attendance in the (synthetic) CRM,
skipping anyone on approved leave, a holiday or their weekly off. A **calling agent** phones each
one in their own language (Hindi, Tamil, Telugu, Malayalam, Marathi or English), asks why, and
turns the reply into a structured outcome (Pydantic). An **escalation & reporting agent** applies
YAML rules to alert Branch/Zonal Managers and HR, and sends daily/weekly/monthly Excel + PDF
summaries. Calls run as text (CI/demo), through a browser call simulator (mic + WebSocket), or
optionally as real Twilio trial calls.

## Stack
- Backend: Python 3.11/3.12, FastAPI, LangGraph (SQLite checkpointer), APScheduler,
  SQLAlchemy 2 + SQLite (Postgres via `DATABASE_URL`), WebSockets, reportlab, openpyxl,
  SMTP with a built-in `aiosmtpd` catcher (Outbox page).
- AI: Groq (chat LLM + hosted Whisper STT), edge-tts (TTS). Rule-based fallbacks for no-key demo.
- Frontend: React + Vite + Tailwind, React Flow for the live graph.
- Tests: pytest (+ pytest-asyncio).

## Folder layout
```
backend/app/
  config.py        settings from .env (pydantic-settings)
  timeutil.py      IST clock (freezable in tests)
  db.py            SQLAlchemy models + sessions
  crm/             synthetic CRM generator + seeding
  agents/          roster, calling (call graph), escalation, LLM extraction, personas, run graph
  voice/           TTS, STT, browser simulator WebSocket, Twilio
  reports/         metrics, Excel, PDF
  mail/            mailer + local SMTP catcher
  main.py, api_*.py  FastAPI app and routers
backend/tests/     pytest suite
config/escalation.yaml   escalation rules
data/generate.py   writes the synthetic CRM to data/generated/ (git-ignored)
frontend/          React app
eval/              evaluation scripts and results
docs/              reference notes, deployment guide
_reference/        private reference material (git-ignored, never commit)
```

## Run / test
| | Windows | macOS / Linux |
|---|---|---|
| Start app | `run.bat` | `./run.sh` |
| Tests | `run.bat test` | `./run.sh test` |
| Tests (manual) | `cd backend && .venv\Scripts\activate && python -m pytest -q` | `cd backend && source .venv/bin/activate && python -m pytest -q` |
| Frontend dev | `cd frontend && npm run dev` (proxies to :8000) | same |
| Regenerate data | `python data\generate.py` | `python data/generate.py` |

App: http://localhost:8000 (API under `/api`, docs at `/docs`).

## Rules (every phase)
- Never copy code or text from `_reference/`. Never use the real company names from it or any
  real person's name, email or phone anywhere in the repo. All data is fictional
  (phones `+91 00000 …`, emails `@aqualine.example`).
- Never commit secrets, `.env`, `_reference/`, generated data or audio. Run `git status` and
  check what is staged before every commit.
- End of each phase: run tests, start the app and fix errors, update Progress below, commit with
  a clear professional message, push.
- Pin dependency versions. Check installed library docs instead of guessing APIs.
- The repo is public: every push is visible.
- Privacy: transcripts only, no audio stored by default; every call opens with a disclosure.

## Progress
- [x] Phase 0 — `.gitignore`, reference notes, CLAUDE.md, `.env.example`
- [x] Phase 1 — skeleton, run scripts, synthetic CRM data, README
- [x] Phase 2 — roster agent + scheduler + leave/holiday checks (idempotency, Asia/Kolkata)
- [x] Phase 3 — calling agent in text-test mode with structured outcomes
- [x] Phase 4 — voice: TTS + STT + browser call simulator over WebSockets
- [x] Phase 5 — escalation & reporting agent + emails + reports
- [x] Phase 6 — frontend pages and live graph
- [x] Phase 7 — optional Twilio real-call path
- [x] Phase 8 — evaluation, README, Dockerfile, deployment guide, resume bullets

## Notes for the next session
- Container used for development had no access to Groq / edge-tts endpoints; code paths for
  them are written against the installed SDKs and fall back cleanly when unreachable.
- Still to measure with a Groq key + internet: `python eval/make_audio.py` then
  `python eval/run_eval.py all` (WER per language, LLM reason/time accuracy, per-turn latency);
  paste the new numbers into the README Results section.
- Rule-based baseline on the held-out set is 63% reason / 22% time. Do not tune the rules on
  `eval/replies.jsonl` (it is the test set); add new phrasings to the personas instead.
- After deploying the Space, update the Live demo badge link in README.md.
- Docker image verified locally (build + run + roster run). CI runs tests, eval and UI build.
