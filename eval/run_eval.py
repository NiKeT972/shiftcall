"""ShiftCall evaluation.

    python eval/run_eval.py understanding   # reason + time accuracy on the 60 labelled replies (offline OK)
    python eval/run_eval.py audio           # + speech: WER/CER per language on eval/audio (run make_audio.py first)
    python eval/run_eval.py stress          # full 180-person text-mode run: time, calls, escalations, leave check
    python eval/run_eval.py all

Uses whatever the .env switches on: with GROQ_API_KEY it measures the Groq LLM and Whisper; without
one it measures the rule-based fallback. Results are merged into eval/results/results.json and
eval/results/results.md.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import statistics
import sys
import tempfile
import time
import unicodedata
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
sys.path.insert(0, str(HERE.parent / "backend"))

# The stress run must not touch the real database: point everything at a temp folder first.
_TMP = Path(tempfile.mkdtemp(prefix="shiftcall-eval-"))
os.environ.update({"DATABASE_URL": f"sqlite:///{(_TMP / 'eval.db').as_posix()}", "CHECKPOINT_DB": str(_TMP / "ck.db"),
                   "VAR_DIR_PATH": str(_TMP / "var"), "ENABLE_SCHEDULER": "false", "MAIL_MODE": "local",
                   "LOCAL_SMTP_PORT": "0", "SIM_TURN_DELAY_MS": "0", "SIM_RETRY_WAIT_SECONDS": "0", "CALL_MODE": "text"})

from app.config import settings  # noqa: E402

LANG_NAMES = {"en": "English", "hi": "Hindi", "mr": "Marathi", "ta": "Tamil", "te": "Telugu", "ml": "Malayalam"}
NOW = datetime(2026, 3, 18, 11, 0)  # the reference clock the labels assume (a Wednesday, 11:00 IST)


def load_replies() -> list[dict]:
    return [json.loads(x) for x in (HERE / "replies.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]


def norm(s: str) -> str:
    s = unicodedata.normalize("NFC", s.lower())
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


async def understand(text: str, lang: str) -> tuple[dict, int, str]:
    from app.agents.llm import get_extractor
    from app.agents.scripts import line
    from app.timeutil import IST
    greet, greet_en = line("greet", lang, "there")
    history = [{"speaker": "agent", "text": greet, "text_en": greet_en, "lang": lang},
               {"speaker": "staff", "text": text, "lang": lang}]
    t0 = time.perf_counter()
    a = await get_extractor().analyse(history, lang, NOW.replace(tzinfo=IST))
    ms = int((time.perf_counter() - t0) * 1000)
    if a.outcome is None:  # nothing understood: on a call the agent would ask again
        return {"reason": "unknown", "expected_checkin": None}, ms, a.backend
    out = a.outcome.model_dump()
    out["reason"] = getattr(out["reason"], "value", out["reason"])
    return out, ms, a.backend


def score(rows: list[dict]) -> dict:
    by = defaultdict(list)
    for r in rows:
        by[r["lang"]].append(r)
    table = {}
    for lang in [*LANG_NAMES, "all"]:
        rs = rows if lang == "all" else by.get(lang, [])
        if not rs:
            continue
        timed = [r for r in rs if r["expected_checkin"]]
        table[lang] = {
            "n": len(rs),
            "reason_acc": round(sum(r["pred_reason"] == r["reason"] for r in rs) / len(rs), 3),
            "time_acc": round(sum(r["pred_time"] == r["expected_checkin"] for r in timed) / len(timed), 3) if timed else None,
            "no_false_time": round(sum(r["pred_time"] is None for r in rs if not r["expected_checkin"])
                                   / max(1, sum(not r["expected_checkin"] for r in rs)), 3),
            "llm_ms_median": int(statistics.median(r["llm_ms"] for r in rs)),
        }
        if any("wer" in r for r in rs):
            table[lang]["wer"] = round(statistics.mean(r["wer"] for r in rs), 3)
            table[lang]["cer"] = round(statistics.mean(r["cer"] for r in rs), 3)
            table[lang]["stt_ms_median"] = int(statistics.median(r["stt_ms"] for r in rs))
    return table


async def run_understanding() -> dict:
    rows = []
    for r in load_replies():
        out, ms, backend = await understand(r["text"], r["lang"])
        rows.append({**r, "pred_reason": out["reason"], "pred_time": out["expected_checkin"], "llm_ms": ms,
                     "backend": backend})
    misses = [{k: r[k] for k in ("id", "lang", "reason", "pred_reason", "expected_checkin", "pred_time")}
              for r in rows if r["pred_reason"] != r["reason"] or (r["expected_checkin"] and r["pred_time"] != r["expected_checkin"])]
    return {"backend": rows[0]["backend"], "model": settings.groq_model if settings.llm_backend == "groq" else "rules",
            "per_language": score(rows), "misses": misses}


async def run_audio() -> dict:
    import jiwer
    from app.voice.stt import get_stt
    from app.voice.tts import get_tts
    stt = get_stt()
    if stt.name == "none":
        sys.exit("No speech-to-text engine: set GROQ_API_KEY (or STT_ENGINE=local)")
    audio_dir = HERE / "audio"
    if not audio_dir.exists():
        sys.exit("Run python eval/make_audio.py first")
    rows = []
    for r in load_replies():
        wav = (audio_dir / f"{r['id']}.wav").read_bytes()
        res = await stt.transcribe(wav, "reply.wav")
        ref, hyp = norm(r["text"]), norm(res["text"]) or "∅"
        out, ms, backend = await understand(res["text"], r["lang"])
        rows.append({**r, "hyp": res["text"], "wer": min(1.0, jiwer.wer(ref, hyp)), "cer": min(1.0, jiwer.cer(ref, hyp)),
                     "stt_ms": res["ms"], "pred_reason": out["reason"], "pred_time": out["expected_checkin"],
                     "llm_ms": ms, "backend": backend})
        print(r["id"], r["lang"], f"WER {rows[-1]['wer']:.2f}", res["text"][:60])
    tts_ms = {}
    for lang in LANG_NAMES:  # time to synthesise the agent's follow-up question
        from app.agents.scripts import line
        t0 = time.perf_counter()
        await get_tts().synthesize(line("ask_time", lang, "")[0], lang)
        tts_ms[lang] = int((time.perf_counter() - t0) * 1000)
    table = score(rows)
    for lang, ms in tts_ms.items():
        if lang in table:
            table[lang]["tts_ms"] = ms
            table[lang]["turn_ms"] = table[lang]["stt_ms_median"] + table[lang]["llm_ms_median"] + ms
    return {"stt": f"{stt.name}", "backend": rows[0]["backend"], "per_language": table,
            "transcripts": [{k: r[k] for k in ("id", "lang", "text", "hyp", "wer")} for r in rows]}


async def run_stress() -> dict:
    from app import db, runs, timeutil
    from app.crm.seed import seed_database
    from sqlalchemy import select
    day = date(2026, 3, 18)
    db.configure(settings.resolved_database_url)
    timeutil.set_now(datetime(2026, 3, 18, 11, 0))
    seed_database(seed=settings.data_seed, today=day, force=True)
    t0 = time.perf_counter()
    rid = runs.start_run(kind="eval", force_all=True)
    await runs.wait(rid)
    wall = time.perf_counter() - t0
    with db.session_scope() as s:
        stats = s.get(db.Run, rid).stats
        on_leave = set(s.scalars(select(db.Leave.staff_id).where(db.Leave.status == "approved", db.Leave.start <= day,
                                                                  db.Leave.end >= day)))
        called = set(s.scalars(select(db.Call.staff_id).where(db.Call.run_id == rid)))
    from app.agents.checkpoint import close_checkpointer
    await close_checkpointer()
    return {"concurrency": settings.call_concurrency, "seconds": round(wall, 1), "people_called": stats["people_called"],
            "calls_made": stats["calls_made"], "retries": stats["retries"], "reached": stats["reached"],
            "escalations": stats["escalations"], "on_leave_today": len(on_leave),
            "called_while_on_leave": len(on_leave & called), "reason_accuracy_vs_persona_truth": stats.get("reason_accuracy"),
            "note": "Simulated personas, no audio, 0 ms artificial delays; measures orchestration, not speech."}


def write_md(res: dict) -> None:
    L = ["# ShiftCall evaluation results", "", f"Generated {datetime.now().strftime('%Y-%m-%d %H:%M')}.", ""]
    for key, title in (("audio", "Speech + understanding (60 noisy TTS replies)"),
                       ("understanding", "Understanding only (60 labelled replies, text input)")):
        if key not in res:
            continue
        r = res[key]
        L += [f"## {title}", "", f"Understanding backend: `{r['backend']}`" + (f" · STT: `{r['stt']}`" if "stt" in r else ""), ""]
        cols = ["n", "reason_acc", "time_acc", "no_false_time", "llm_ms_median"] + (["wer", "cer", "stt_ms_median", "tts_ms", "turn_ms"] if key == "audio" else [])
        L.append("| Language | " + " | ".join(cols) + " |")
        L.append("|---" * (len(cols) + 1) + "|")
        for lang, row in r["per_language"].items():
            L.append(f"| {LANG_NAMES.get(lang, 'All')} | " + " | ".join(
                ("—" if row.get(c) is None else f"{row[c]:.0%}" if c.endswith("acc") or c == "no_false_time" else str(row[c]))
                for c in cols) + " |")
        L.append("")
    if "stress" in res:
        s = res["stress"]
        L += ["## Full-company run (text mode)", "", "| Metric | Value |", "|---|---|"]
        L += [f"| {k.replace('_', ' ')} | {v} |" for k, v in s.items() if k != "note"] + ["", s["note"], ""]
    (RESULTS / "results.md").write_text("\n".join(L), encoding="utf-8")


async def main(what: str) -> None:
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / "results.json"
    res = json.loads(path.read_text()) if path.exists() else {}
    if what in ("understanding", "all"):
        res["understanding"] = await run_understanding()
    if what in ("audio", "all"):
        res["audio"] = await run_audio()
    if what in ("stress", "all"):
        res["stress"] = await run_stress()
    path.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    write_md(res)
    print((RESULTS / "results.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "understanding"))
