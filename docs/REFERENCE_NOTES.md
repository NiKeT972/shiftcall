# Reference notes

These notes summarise, in my own words, the private reference material that sits in the
git-ignored `_reference/` folder. Nothing in this repo is copied from it: no code, no text,
no names, no data.

## 1. The requirements (a list of internal automation projects)

The list describes two projects that ShiftCall is modelled on.

**Field-staff attendance calling agent.** A system with three cooperating agents. Every
morning, at a fixed time, it looks at the CRM to see which field salespeople have not yet
marked attendance. It phones each of them with an AI voice in their regional language,
learns why, and escalates exceptions to the person's Branch Manager and Zonal Manager. It
also produces daily, weekly and monthly summaries for managers and HR. The headline claims
are speed (a roster of roughly 180 people handled in about 20 minutes), time saved for
managers who used to chase people by phone, and complete visibility of late check-ins.

**Field productivity agent.** Three agents that pull dealer visits from the CRM, reconcile
them against billing, and compute visit-to-sale conversion per salesperson and branch, so
that weak performers are flagged to managers weeks earlier than before.

There is no code for either project, only these outcome-level descriptions. ShiftCall
implements the first project from scratch for a fictional company ("Aqualine Industries"),
and borrows one idea from the second: per-branch trend metrics in the reports.

## 2. The pattern app (an agentic travel-search tool by another author)

A FastAPI + LangGraph + React application. What it does is unrelated to ShiftCall, but its
engineering patterns are useful:

| Pattern | How the reference does it | How ShiftCall uses the idea |
|---|---|---|
| Graph structure | One `StateGraph` with a typed state dict; parallel branches fan out and join; a conditional edge after a human-review step. | Three agents as one parent graph; the calling agent runs as a sub-run per person, many in parallel via the `Send` API with a concurrency cap. |
| Node progress | A decorator around each node emits running / done / error events with timing through LangGraph's custom stream writer. | Same idea, but every event is also written to the database so a page refresh or a second browser shows the true state. |
| Live progress to the browser | Server-Sent Events with a replay index (`since=`), keep-alive pings, and a client that reconnects from the last seen event. | SSE for run progress; WebSockets only for the two-way call simulator audio. |
| Graph view | React Flow (`@xyflow/react`) with custom node components, a longest-path layer layout, and edge colours driven by node status. | Same library and concept, with a simpler top-to-bottom layout and per-call status counters on the calling node. |
| Checkpointing | In-memory saver, so state is lost on restart. | SQLite checkpointer (required), so a run interrupted mid-way can be inspected and resumed. |
| Demo mode | A switch that replaces live scraping with seeded synthetic data. | "Text-test mode": personas reply as text and a rule-based fake LLM can stand in for Groq, so the whole flow runs in CI with no keys and no audio. |
| Email | Gmail SMTP with an App Password, friendly error messages for common failures, and a local SMTP stand-in for tests. | Same approach, but the local stand-in (`aiosmtpd`) is started by the app itself by default and captured mail appears on an **Outbox** page, so no one sends real email by accident. |
| Run scripts | `run.bat` / `run.sh` that create a venv, install once (marker file), copy `.env.example`, build the UI if missing, and open the browser. | Same flow, plus seeding the synthetic CRM on first start. |
| Config | A settings dataclass reading env vars with typed helpers. | `pydantic-settings` with validation, so a typo in `.env` fails loudly at start-up. |

## 3. What ShiftCall does better

- **Persistence.** Runs, calls, transcripts, escalations and emails live in SQL
  (SQLite by default, Postgres via `DATABASE_URL`) instead of JSON files and memory.
- **Idempotency by design.** A unique key on (staff, date) for calls means a second
  "Run now" on the same day never phones anyone twice, and this is covered by tests.
- **Time-zone correctness.** All scheduling and "today" logic uses `Asia/Kolkata`
  explicitly, never the machine's local time.
- **Policy as config.** Escalation rules live in `config/escalation.yaml`, not in code.
- **Structured LLM output.** Call outcomes are validated Pydantic models with a fixed
  reason taxonomy, which makes accuracy measurable.
- **Measured, not claimed.** An evaluation suite reports word error rate, classification
  accuracy and latency per language, and a full 180-person simulated run reports wall time.
- **Privacy defaults.** No audio is stored, every call opens with a disclosure, and all
  data is synthetic.
- **Swappable engines.** TTS, STT, LLM and telephony each sit behind a small interface, so
  the free demo services can be replaced without touching the agents.
