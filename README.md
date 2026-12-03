# ShiftCall

**A multilingual voice-AI agent that phones field staff who haven't marked attendance, finds out why, and escalates what matters.**

> Work in progress — built phase by phase. See `CLAUDE.md` for progress.

Every working day at 11:00 IST, ShiftCall checks the CRM roster of a fictional company
(Aqualine Industries, 180 field sales staff), skips anyone on leave, a holiday or their weekly
off, and calls everyone else in their own language: Hindi, Tamil, Telugu, Malayalam, Marathi or
English. Each reply becomes a structured outcome (reason, expected check-in time, needs help,
confidence). Exceptions go to Branch and Zonal Managers and HR; daily, weekly and monthly
summaries go out as Excel + PDF.

## Quick start
| Windows | macOS / Linux |
|---|---|
| double-click `run.bat` | `./run.sh` |

Needs Python 3.11+ (and Node.js 20.19+ for the web UI). The first run creates a virtual
environment, installs pinned packages, copies `.env.example` to `.env`, seeds the synthetic CRM
and opens http://localhost:8000. No API keys are needed for demo mode.

## Data
All data is synthetic and generated from a seed (`data/generate.py`): 180 staff, 12 branches,
12 Branch Managers, 4 Zonal Managers, 2 HR partners, 90 days of attendance with punctual,
habitually late, forgetful and worsening patterns, leave and a holiday calendar. Phone numbers
start with `+91 00000` and emails use the reserved `.example` domain.
