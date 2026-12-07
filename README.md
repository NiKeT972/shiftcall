# ShiftCall

**A multilingual voice agent that phones field staff who haven't marked attendance, finds out why, and tells the right manager.**

[![CI](https://github.com/NiKeT972/shiftcall/actions/workflows/ci.yml/badge.svg)](https://github.com/NiKeT972/shiftcall/actions/workflows/ci.yml)
[![Live demo](https://img.shields.io/badge/live%20demo-Render-0b2545)](https://shiftcall-zhhw.onrender.com)
![Languages](https://img.shields.io/badge/languages-hi%20·%20ta%20·%20te%20·%20ml%20·%20mr%20·%20en-3e7cb1)

Every working day at 11:00 IST, ShiftCall reads the roster of a fictional company (Aqualine Industries:
180 field sales staff, 12 branches), skips anyone on approved leave, a holiday or their weekly off, and
**calls everyone else in their own language** (Hindi, Tamil, Telugu, Malayalam, Marathi or English).
Each reply becomes a validated, structured outcome (reason, expected check-in time, needs help,
confidence). Unanswered calls are retried after 15 minutes, exceptions are escalated to Branch Managers,
Zonal Managers and HR by rules in a YAML file, and daily, weekly and monthly Excel + PDF summaries are e-mailed.

It runs with **no API keys** (rule-based understanding, typed replies, local mail catcher) and gets better
with free ones: Groq Whisper for speech, a Groq LLM for understanding and translation, edge-tts voices,
and optionally a Twilio trial to ring your own phone.

![Today page with the live agent graph](docs/screenshots/today-live.png)

## Quick start

| Windows | macOS / Linux |
|---|---|
| double-click `run.bat` | `./run.sh` |

Needs Python 3.11+ and Node.js 20.19+. The first run creates a virtual environment, installs pinned
packages, copies `.env.example` to `.env`, builds the UI, seeds the synthetic CRM and opens
http://localhost:8000. Press **Run roster check now** on the Today page.

For real speech and the LLM, put a free key from console.groq.com in `.env` as `GROQ_API_KEY=` and restart.
`run.bat test` / `./run.sh test` runs the test suite.

## What you can do in the UI

| Page | What it shows |
|---|---|
| **Today** | The LangGraph run as a live React Flow graph (roster → parallel calls → retry → escalate → alerts), the call queue with queued / ringing / talking / done / escalated, roster counts. |
| **Call simulator** | Be the staff member: the agent calls you in the browser, speaks with neural voices, you answer by microphone (push to talk) or by typing; live transcript in the original language with English underneath, and the structured outcome. With Twilio set up, **Call my phone** rings your own verified number. |
| **Calls log** | Every call, filterable by day, branch, reason, status and source, with transcript. |
| **Escalations** | Open and closed issues with their owner; close with a note or reopen. |
| **Reports** | Late rate by branch, reasons, daily trend, repeat cases; Excel + PDF downloads; e-mail a summary now. |
| **Outbox** | Every e-mail sent (captured locally unless SMTP is configured), rendered, with attachments. |
| **About** | What is live and what is simulated in this deployment, voice test, Twilio how-to, privacy. |

| Call simulator | Reports |
|---|---|
| ![Simulator](docs/screenshots/simulator.png) | ![Reports](docs/screenshots/reports.png) |
| **Escalations** | **Outbox** |
| ![Escalations](docs/screenshots/escalations.png) | ![Outbox](docs/screenshots/outbox.png) |

## Architecture

```mermaid
flowchart LR
    S[APScheduler<br/>11:00 IST Mon-Sat] --> R
    U[Run now button] --> R
    subgraph LG[LangGraph run graph · SQLite checkpoints]
        R[Roster agent<br/>skip leave / off / holiday / already called] -->|Send fan-out| C1[Call]
        R --> C2[Call]
        R --> C3[Call ×N]
        C1 & C2 & C3 --> G[Gather outcomes]
        G -->|unanswered| RT[Retry once<br/>after 15 min]
        G --> E[Escalation agent<br/>config/escalation.yaml]
        RT --> E
        E --> N[Alert e-mails<br/>BM · ZM · HR]
    end
    subgraph CALL[Call graph per person]
        D[dial] --> L[listen] --> UN[understand<br/>Groq LLM or rules → Pydantic]
        UN -->|unclear| AA[ask again] --> L
        UN -->|no time yet| AT[ask time] --> L
        UN --> CL[close politely]
    end
    C1 -.-> CALL
    CH{{Channel: text persona · browser WebSocket · Twilio}} -.-> CALL
    W[Whisper STT] -.-> L
    T[edge-tts] -.-> D
    SUM[Reporting agent<br/>daily BM · weekly ZM · monthly HR] --> X[Excel + PDF] --> M[SMTP or local Outbox]
    DB[(SQLAlchemy<br/>SQLite / Postgres)] --- LG
```

- **Backend:** FastAPI, LangGraph (one graph for the run, one per call, `interrupt()` while waiting for
  the phone), APScheduler, SQLAlchemy (SQLite by default, Postgres via `DATABASE_URL`), Server-Sent
  Events with replay for the live view, WebSockets for the simulator.
- **Calls are idempotent:** each attempt has a unique key `staff:date:attempt`, so a restarted or
  duplicated scheduler run never calls the same person twice.
- **Understanding:** Groq `llama-3.3-70b-versatile` in JSON mode, validated by Pydantic, retried, and
  falling back to a multilingual rule-based extractor if the API fails or no key is set.
- **Speech:** Groq `whisper-large-v3-turbo` (or local faster-whisper), edge-tts neural voices for all six languages.
- **Escalation rules** live in [`config/escalation.yaml`](config/escalation.yaml): sick or emergency → BM + HR,
  unreachable twice → BM, needs help → BM + HR, leave not applied → HR, late 3× this week → BM,
  late 5× this month → ZM, and more. Edit the file; no code change needed.
- **Frontend:** React 19, Vite, Tailwind 4, React Flow, Recharts.

## Results

Measured with [`eval/run_eval.py`](eval/run_eval.py) on 60 hand-written replies (10 per language,
phrased differently from the simulated personas, with code-switching and relative times such as
"in half an hour"). Full output: [`eval/results/results.md`](eval/results/results.md).

**Full-company run, text mode** (180 staff, everyone forced onto the call list, 12 calls in parallel):

| Metric | Value |
|---|---|
| People called | 174 of 180 (6 on approved leave) |
| Calls placed | 198 (24 retries of unanswered calls) |
| Wall-clock time | 9.8 s |
| Reached | 171 |
| Called while on leave | **0** |
| Reason accuracy vs simulated ground truth | 100% |

**Understanding the 60 held-out replies, rule-based fallback (no API key):**

| | English | Hindi | Marathi | Tamil | Telugu | Malayalam | All |
|---|---|---|---|---|---|---|---|
| Reason accuracy | 70% | 60% | 60% | 60% | 60% | 70% | **63%** |
| Check-in time accuracy | 33% | 17% | 17% | 33% | 17% | 17% | **22%** |
| No time invented when none given | 100% | 100% | 100% | 100% | 100% | 100% | 100% |

The rules were written against the persona phrasings, so this is an honest held-out baseline and the
reason the LLM path exists. **Speech (WER per language) and Groq LLM accuracy and per-turn latency**
need a Groq key and internet, which the build environment did not have; run them with:

```bash
python eval/make_audio.py              # 60 edge-tts clips, phone band-pass, 10-20 dB noise
python eval/run_eval.py all            # WER/CER, reason + time accuracy, latency per turn, per language
```

## Configuration

Everything is in `.env` (see [`.env.example`](.env.example), every line commented). Useful switches:

| Variable | Default | Effect |
|---|---|---|
| `GROQ_API_KEY` | empty | Enables Whisper speech-to-text and the LLM. |
| `ROSTER_TIME` | `11:00` | When the daily check runs (IST, Mon–Sat). |
| `CALL_CONCURRENCY` | `12` | Calls in parallel. |
| `MAIL_MODE` | `local` | `smtp` sends real e-mail (Gmail app password works); `MAIL_REDIRECT_TO` catches all of it. |
| `TWILIO_ENABLED` | `false` | Real calls to your own verified phone, see [docs/TWILIO.md](docs/TWILIO.md). |
| `DATABASE_URL` | SQLite | Any SQLAlchemy URL, e.g. Postgres. |
| `STORE_AUDIO` | `false` | Keep reply audio on disk (off: transcripts only). |

## Deploy

One Docker image serves the API and the UI. Click-by-click guide: [docs/DEPLOY.md](docs/DEPLOY.md)
(Hugging Face Spaces, with Render and Vercel as alternatives).

## Limitations

- **Simulated by default.** Staff are scripted personas; real phone calls need a Twilio trial and only
  reach your own verified number. Nothing ever dials the fictional staff numbers.
- **edge-tts is an unofficial, free endpoint** of a public text-to-speech service. Fine for a demo, not
  for production; it sits behind one small interface (`voice/tts.py`) so a paid TTS can replace it.
- **Speech accuracy on noisy Indian phone audio is the hardest part** and is not yet measured here (see Results).
- The rule-based fallback understands common phrasings only; the LLM is needed for real conversations.
- The hosted Docker demo uses manual runs and can sleep when idle. SQLite demo data resets on
  restart. The 11:00 IST schedule is enabled by default when running locally.
- Single process: the scheduler and calls run inside the web server. A real deployment would move
  calls to a worker queue and use Postgres.

## Privacy

- Every call opens with a disclosure: *"This is an automated call from Aqualine HR about today's attendance."*
- Only transcripts are stored. Audio is processed in memory and discarded unless `STORE_AUDIO=true`;
  Twilio recordings are deleted right after transcription.
- All people, phone numbers (`+91 00000 …`) and e-mail addresses (`@aqualine.example`) are synthetic,
  generated from a fixed seed by [`data/generate.py`](data/generate.py).
- Keys live only in `.env`, which is git-ignored.

## Project layout

```
backend/app/   agents/ (roster, call graph, run graph, escalation, LLM)  crm/  voice/  mail/  reports/
backend/tests/ 44 tests, text-test mode, no network
config/        escalation.yaml
frontend/      React + Vite UI
eval/          labelled replies, audio generator, evaluation runner, results
docs/          deploy guide, Twilio guide, screenshots
```

The company, people and data are fictional.
