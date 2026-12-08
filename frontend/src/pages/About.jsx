import { useState } from 'react'
import { Volume2 } from 'lucide-react'
import { url } from '../lib/api'
import { LANGS } from '../lib/format'
import { PageHeader } from '../components/ui'

const SAMPLE = {
  hi: 'नमस्ते, यह एक्वालाइन एचआर की ओर से स्वचालित कॉल है।', ta: 'வணக்கம், இது அக்வாலைன் HR இலிருந்து ஒரு தானியங்கி அழைப்பு.',
  te: 'నమస్తే, ఇది ఆక్వాలైన్ HR నుండి ఆటోమేటెడ్ కాల్.', ml: 'നമസ്കാരം, ഇത് അക്വാലൈൻ HR-ൽ നിന്നുള്ള ഓട്ടോമേറ്റഡ് കോളാണ്.',
  mr: 'नमस्कार, हा अ‍ॅक्वालाइन एचआरकडून स्वयंचलित कॉल आहे.', en: 'Hello, this is an automated call from Aqualine HR about today\'s attendance.',
}

function Row({ name, real, how }) {
  return (
    <tr className="border-b border-slate-50">
      <td className="td font-medium text-brand-900">{name}</td>
      <td className="td"><span className={`pill ${real ? 'bg-emerald-100 text-emerald-800' : 'bg-amber-100 text-amber-800'}`}>{real ? 'Live' : 'Simulated'}</span></td>
      <td className="td text-xs text-slate-600">{how}</td>
    </tr>
  )
}

export default function About({ cfg }) {
  const [lang, setLang] = useState('hi')
  const [ttsMsg, setTtsMsg] = useState('')
  const testTts = async () => {
    setTtsMsg('Synthesising…')
    try {
      const res = await fetch(url(`/api/tts?lang=${lang}&text=${encodeURIComponent(SAMPLE[lang])}`))
      if (!res.ok) throw new Error((await res.json()).detail)
      const a = new Audio(URL.createObjectURL(await res.blob()))
      await a.play(); setTtsMsg('Playing.')
    } catch (e) { setTtsMsg(String(e.message || e)) }
  }

  return (
    <div className="max-w-5xl">
      <PageHeader title="About ShiftCall" subtitle="A multilingual voice agent that phones field staff who haven't marked attendance, and tells the right manager what it learned." />

      <div className="card mb-4 p-5 text-sm leading-relaxed">
        <h2 className="mb-2 font-semibold text-brand-900">How it works</h2>
        <ol className="list-decimal space-y-1 pl-5">
          <li><b>Roster agent</b> (11:00 IST, Mon–Sat) reads the CRM and lists who hasn't checked in — skipping weekly offs, approved leave, holidays and anyone already called today.</li>
          <li><b>Calling agent</b> phones everyone in parallel in their own language (Hindi, Tamil, Telugu, Malayalam, Marathi, English). Each call opens with a disclosure, asks why, asks when they'll check in, and closes politely. A LangGraph state machine per call, checkpointed in SQLite.</li>
          <li>Replies are transcribed (Whisper), understood and translated (LLM, with a rule-based fallback), and validated into a structured outcome: reason, expected check-in time, needs help, confidence.</li>
          <li>Unanswered calls are retried once after 15 minutes.</li>
          <li><b>Escalation agent</b> applies the rules in <code>config/escalation.yaml</code> (sick or emergency → BM + HR, unreachable twice → BM, late 3× this week → BM, 5× this month → ZM, …) and e-mails the owner.</li>
          <li><b>Reporting agent</b> sends Excel + PDF summaries: daily to each BM, weekly to each ZM, monthly to HR.</li>
        </ol>
        <pre className="mt-4 overflow-x-auto rounded bg-brand-950 p-3 text-[11px] leading-snug text-brand-100">{`APScheduler 11:00 IST ─▶ Roster ─▶ Calling ×N (parallel) ─▶ Gather ─▶ Retry (15 min) ─▶ Escalate ─▶ Alert e-mails
                                         │  Whisper STT · LLM / rules · edge-tts                │
Browser simulator (WebSocket) ───────────┘                          Daily / weekly / monthly reports ─▶ SMTP / Outbox
FastAPI · LangGraph · SQLAlchemy (SQLite / Postgres) · React + React Flow · SSE live updates`}</pre>
      </div>

      <div className="card mb-4 overflow-x-auto">
        <div className="card-h">What is real and what is simulated right now</div>
        <table className="w-full"><tbody>
          <Row name="Company, staff, attendance" real={false} how="Synthetic CRM: 180 fictional staff in 12 branches with 90 days of history (fixed seed). Phone numbers are not real." />
          <Row name="Scheduled calling" real={cfg?.scheduler} how={cfg?.scheduler ? `Roster check at ${cfg.roster_time} IST, Mon–Sat.` : 'Use Run roster check now on the Today page.'} />
          <Row name="Phone calls" real={!!cfg?.twilio} how={cfg?.twilio ? 'Twilio is on: “Call my phone” dials your verified number.' : 'Text mode: each staff member is a persona that replies like a real person (code-switching, vague times, voicemail).'} />
          <Row name="Understanding replies" real={cfg?.llm === 'groq'} how={cfg?.llm === 'groq' ? `Groq ${cfg.llm_model}, JSON mode, validated with Pydantic.` : 'Rule-based multilingual extractor (add GROQ_API_KEY to use the LLM).'} />
          <Row name="Speech-to-text" real={cfg?.stt && cfg.stt !== 'none'} how={cfg?.stt === 'none' ? 'Off: type replies in the simulator. Add GROQ_API_KEY or STT_ENGINE=local.' : `Whisper (${cfg?.stt}).`} />
          <Row name="Text-to-speech" real={cfg?.tts === 'edge'} how="edge-tts neural voices (unofficial free service, fine for a demo; swappable behind one interface)." />
          <Row name="E-mail" real={cfg?.mail_mode === 'smtp'} how={cfg?.mail_mode === 'smtp' ? 'Real SMTP (demo recipients redirected to MAIL_REDIRECT_TO).' : 'Captured by a local SMTP server and shown on the Outbox page.'} />
        </tbody></table>
      </div>

      <div className="mb-4 grid gap-4 md:grid-cols-2">
        <div className="card p-5 text-sm">
          <h2 className="mb-2 font-semibold text-brand-900">Try the voices</h2>
          <div className="flex gap-2">
            <select className="input" value={lang} onChange={(e) => setLang(e.target.value)}>
              {Object.entries(LANGS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
            <button className="btn-primary" onClick={testTts}><Volume2 size={14} /> Play greeting</button>
          </div>
          <p className="mt-2 text-xs text-slate-600">{SAMPLE[lang]}</p>
          {ttsMsg && <p className="mt-1 text-xs text-slate-500">{ttsMsg}</p>}
        </div>
        <div className="card p-5 text-sm">
          <h2 className="mb-2 font-semibold text-brand-900">Privacy</h2>
          <ul className="list-disc space-y-1 pl-5 text-xs text-slate-600">
            <li>Every call starts with: “This is an automated call from Aqualine HR about today's attendance.”</li>
            <li>Only transcripts are kept. Audio is processed in memory and discarded (STORE_AUDIO=false).</li>
            <li>Twilio recordings are deleted right after transcription.</li>
            <li>All people and numbers in this demo are fictional.</li>
          </ul>
        </div>
      </div>

      <div className="card p-5 text-sm">
        <h2 className="mb-2 font-semibold text-brand-900">Calling a real phone (optional, Twilio trial)</h2>
        <ol className="list-decimal space-y-1 pl-5 text-xs text-slate-600">
          <li>Create a free Twilio trial account, buy the free trial number, and verify your own mobile number (trials can only call verified numbers and play a short trial notice first).</li>
          <li>Expose the backend publicly (the deployed Space URL, or <code>cloudflared tunnel --url http://localhost:8000</code>) and set <code>PUBLIC_BASE_URL</code>.</li>
          <li>In <code>.env</code> set <code>TWILIO_ENABLED=true</code>, <code>TWILIO_ACCOUNT_SID</code>, <code>TWILIO_AUTH_TOKEN</code>, <code>TWILIO_FROM_NUMBER</code> and <code>TWILIO_TEST_TO_NUMBER</code> (your verified number), plus <code>GROQ_API_KEY</code> for speech recognition.</li>
          <li>Restart. The simulator shows a “Call my phone” option: whichever staff member you pick, the call goes to your verified number only.</li>
        </ol>
        <p className="mt-2 text-xs text-slate-500">Languages: {cfg ? Object.values(cfg.languages || {}).join(', ') : Object.values(LANGS).join(', ')}.</p>
      </div>
    </div>
  )
}
