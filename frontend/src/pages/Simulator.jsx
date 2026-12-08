import { useEffect, useRef, useState } from 'react'
import { Mic, PhoneCall, PhoneOff, Send, Smartphone, Square } from 'lucide-react'
import { api, wsUrl } from '../lib/api'
import { LANGS, reasonLabel } from '../lib/format'
import Transcript from '../components/Transcript'
import { ErrorNote, PageHeader, Pill } from '../components/ui'

const QUICK = {
  hi: ['मैं डीलर विज़िट पर हूँ, एक बजे तक ऑफिस पहुँचूँगा', 'तबीयत ठीक नहीं है, बुखार है'],
  ta: ['டீலர் கடைக்கு வந்திருக்கேன், 12 மணிக்கு வருவேன்', 'காய்ச்சல், இன்று வர முடியாது'],
  te: ['డీలర్ దగ్గర ఉన్నాను, ఒంటి గంటకి వస్తాను', 'ఒంట్లో బాలేదు, జ్వరం'],
  ml: ['ഡീലറുടെ അടുത്താണ്, 12 മണിക്ക് എത്തും', 'പനിയാണ്, ഇന്ന് വരാൻ പറ്റില്ല'],
  mr: ['मी डीलरकडे आहे, एक वाजेपर्यंत येतो', 'बरं नाही, ताप आहे'],
  en: ['I forgot to mark attendance, I am in the office', 'Stuck in traffic, will reach by 12:30'],
}

function b64ToBlob(b64, mime) {
  const bin = atob(b64)
  const arr = new Uint8Array(bin.length)
  for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i)
  return new Blob([arr], { type: mime || 'audio/mpeg' })
}

export default function Simulator({ cfg }) {
  const [staff, setStaff] = useState([])
  const [staffId, setStaffId] = useState('')
  const [answer, setAnswer] = useState('answered')
  const [lang, setLang] = useState('')
  const [phase, setPhase] = useState('idle') // idle | ringing | agent | listening | thinking | ended
  const [info, setInfo] = useState(null)
  const [turns, setTurns] = useState([])
  const [outcome, setOutcome] = useState(null)
  const [timing, setTiming] = useState({})
  const [text, setText] = useState('')
  const [recording, setRecording] = useState(false)
  const [error, setError] = useState(null)
  const ws = useRef(null)
  const rec = useRef(null)
  const audioQ = useRef(Promise.resolve())
  const poll = useRef(null)
  const [phoneMsg, setPhoneMsg] = useState('')

  useEffect(() => () => clearInterval(poll.current), [])

  // Real phone (Twilio): the call rings your own verified number; follow it by polling the call record.
  const callPhone = async () => {
    setError(null); setTurns([]); setOutcome(null); setInfo(null); setPhase('ringing')
    try {
      const r = await api('/api/twilio/call', { method: 'POST', body: { staff_id: staffId, language: lang || undefined } })
      setPhoneMsg(`Calling your verified number ${r.to}. Answer and play ${person?.name}.`)
      clearInterval(poll.current)
      poll.current = setInterval(async () => {
        const c = await api(`/api/calls/${r.call_id}`).catch(() => null)
        if (!c) return
        setTurns(c.turns)
        if (c.status === 'talking') setPhase('listening')
        if (!['queued', 'ringing', 'talking'].includes(c.status)) {
          clearInterval(poll.current)
          setPhase('ended')
          setOutcome({ status: c.status, outcome: { reason: c.reason, expected_checkin: c.expected_checkin, needs_help: c.needs_help, confidence: c.confidence, summary_en: c.summary_en }, escalations: [] })
        }
      }, 2000)
    } catch (e) { setError(e); setPhase('idle') }
  }

  useEffect(() => {
    api('/api/staff').then((s) => { setStaff(s); setStaffId((id) => id || s[0]?.id || '') }).catch(setError)
    return () => ws.current?.close()
  }, [])

  const person = staff.find((s) => s.id === staffId)
  const callLang = lang || person?.language || 'en'

  const play = (b64, mime) => {
    audioQ.current = audioQ.current.then(() => new Promise((resolve) => {
      const a = new Audio(URL.createObjectURL(b64ToBlob(b64, mime)))
      a.onended = resolve; a.onerror = resolve
      a.play().catch(resolve)
    }))
  }

  const start = () => {
    setError(null); setTurns([]); setOutcome(null); setTiming({}); setInfo(null); setPhase('ringing')
    const sock = new WebSocket(wsUrl('/ws/simulator'))
    ws.current = sock
    sock.onopen = () => sock.send(JSON.stringify({ type: 'start', staff_id: staffId, answer, language: lang || undefined }))
    sock.onmessage = (m) => {
      const ev = JSON.parse(m.data)
      switch (ev.type) {
        case 'call': setInfo(ev); break
        case 'ringing': setPhase('ringing'); break
        case 'agent':
          setPhase('agent')
          setTurns((t) => [...t, { speaker: 'agent', language: ev.lang, text: ev.text, text_en: ev.text_en }])
          if (ev.audio && ev.tts_ms) setTiming((x) => ({ ...x, tts: ev.tts_ms }))
          if (ev.audio) play(ev.audio, ev.mime)
          break
        case 'listening': setPhase('listening'); break
        case 'transcript':
          setPhase('thinking')
          setTurns((t) => [...t, { speaker: 'staff', language: ev.lang, text: ev.text }])
          if (ev.stt_ms) setTiming((x) => ({ ...x, stt: ev.stt_ms }))
          break
        case 'translation':
          setTurns((t) => {
            const copy = [...t]
            for (let i = copy.length - 1; i >= 0; i--) if (copy[i].speaker === 'staff') { copy[i] = { ...copy[i], text_en: ev.text_en, language: ev.lang || copy[i].language }; break }
            return copy
          })
          setTiming((x) => ({ ...x, llm: ev.llm_ms, backend: ev.llm }))
          break
        case 'outcome': setOutcome(ev); setPhase('ended'); break
        case 'error': setError(new Error(ev.message)); break
        default:
      }
    }
    sock.onclose = () => setPhase((p) => (p === 'ended' ? p : 'ended'))
  }

  const hangup = () => {
    if (ws.current?.readyState === 1) ws.current.send(JSON.stringify({ type: 'hangup' }))
    else { clearInterval(poll.current); setPhase('ended') }
  }

  const sendText = (t) => {
    const v = (t ?? text).trim()
    if (!v || phase !== 'listening') return
    ws.current.send(JSON.stringify({ type: 'text', text: v }))
    setText(''); setPhase('thinking')
  }

  const toggleMic = async () => {
    if (recording) { rec.current?.stop(); return }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const mr = new MediaRecorder(stream)
      const chunks = []
      mr.ondataavailable = (e) => chunks.push(e.data)
      mr.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop())
        setRecording(false)
        const blob = new Blob(chunks, { type: mr.mimeType })
        const buf = new Uint8Array(await blob.arrayBuffer())
        let s = ''
        for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode(...buf.subarray(i, i + 0x8000))
        ws.current.send(JSON.stringify({ type: 'audio', data: btoa(s), mime: mr.mimeType }))
        setPhase('thinking')
      }
      rec.current = mr
      mr.start()
      setRecording(true)
    } catch (e) { setError(new Error(`Microphone not available: ${e.message}`)) }
  }

  const inCall = !['idle', 'ended'].includes(phase)
  const sttOn = info ? info.stt : cfg?.stt !== 'none'
  const o = outcome?.outcome

  return (
    <div>
      <PageHeader title="Call simulator" subtitle="Choose a staff member, start a simulated call, and reply in their language." />
      <ErrorNote error={error} />
      <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
        <div className="space-y-4">
          <div className="card p-4">
            <label htmlFor="simulator-staff" className="mb-1 block text-sm font-medium text-slate-700">Staff member</label>
            <select id="simulator-staff" className="input w-full" value={staffId} disabled={inCall} onChange={(e) => setStaffId(e.target.value)}>
              {staff.map((s) => <option key={s.id} value={s.id}>{s.id} · {s.name} · {s.branch} · {LANGS[s.language]}</option>)}
            </select>
            <label htmlFor="simulator-language" className="mb-1 mt-3 block text-sm font-medium text-slate-700">Language</label>
            <select id="simulator-language" className="input w-full" value={lang} disabled={inCall} onChange={(e) => setLang(e.target.value)}>
              <option value="">Their preferred ({LANGS[person?.language] || '—'})</option>
              {Object.entries(LANGS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
            <p id="simulator-answer" className="mb-1 mt-3 text-sm font-medium text-slate-700">When the phone rings</p>
            <div role="group" aria-labelledby="simulator-answer" className="flex flex-wrap gap-1">
              {[['answered', 'Answer'], ['no_answer', 'Ignore'], ['voicemail', 'Voicemail']].map(([k, v]) => (
                <button key={k} disabled={inCall} aria-pressed={answer === k} className={answer === k ? 'btn-primary' : 'btn-ghost'} onClick={() => setAnswer(k)}>{v}</button>
              ))}
            </div>
            <div className="mt-4 flex gap-2">
              {!inCall ? (
                <>
                  <button className="btn-primary flex-1 justify-center" disabled={!staffId} onClick={start}><PhoneCall size={15} /> Start call</button>
                  {cfg?.twilio && <button className="btn-ghost" disabled={!staffId} onClick={callPhone} title="Ring your own verified phone through Twilio"><Smartphone size={15} /> Call my phone</button>}
                </>
              ) : (
                <button className="btn w-full justify-center bg-rose-700 text-white hover:bg-rose-800" onClick={hangup}><PhoneOff size={15} /> Hang up</button>
              )}
            </div>
            {phoneMsg && <p className="mt-2 text-xs text-emerald-700">{phoneMsg}</p>}
            {person && <p className="mt-3 text-xs text-slate-500">Reports to {person.bm} (BM) · {person.zm} (ZM). Phone numbers are fictional; nothing is dialled.</p>}
          </div>

          <div className="card p-4 text-xs text-slate-600">
            <div className="mb-2 font-semibold text-brand-900">Pipeline</div>
            <div>Speech-to-text: <b>{sttOn ? (cfg?.stt || 'on') : 'off — type replies'}</b>{timing.stt ? ` · ${timing.stt} ms` : ''}</div>
            <div>Understanding: <b>{timing.backend || cfg?.llm || '—'}</b>{timing.llm ? ` · ${timing.llm} ms` : ''}</div>
            <div>Text-to-speech: <b>{info ? (info.tts ? cfg?.tts : 'off') : cfg?.tts}</b>{timing.tts ? ` · ${timing.tts} ms` : ''}</div>
            <div className="mt-2 text-slate-400">Audio is processed in memory and not stored.</div>
          </div>
        </div>

        <div className="space-y-4">
          <div className="card">
            <div className="card-h">
              <span>Live transcript {info?.staff && <span className="ml-1 font-normal text-slate-400">{info.staff.name} · {LANGS[callLang]}</span>}</span>
              <div role="status"><Pill value={phase === 'listening' ? 'talking' : phase === 'ringing' ? 'ringing' : phase === 'ended' ? 'done' : 'queued'}>{phase === 'agent' ? 'Agent speaking' : phase === 'listening' ? 'Your turn' : phase}</Pill></div>
            </div>
            <div className="min-h-[280px] p-4">
              {turns.length ? <Transcript turns={turns} /> : <p className="text-sm text-slate-400">{phase === 'ringing' ? 'Ringing…' : 'Start a call to see the conversation here, in the original language with an English translation.'}</p>}
            </div>
            <div className="border-t border-slate-100 p-3">
              <div className="flex flex-wrap gap-2">
                {sttOn && <button className={recording ? 'btn bg-rose-700 text-white' : 'btn-ghost'} disabled={phase !== 'listening'} onClick={toggleMic}>
                  {recording ? <><Square size={14} aria-hidden="true" /> Stop recording</> : <><Mic size={14} aria-hidden="true" /> Speak</>}
                </button>}
                <input className="input min-w-[130px] flex-1" aria-label="Type a reply" placeholder={phase === 'listening' ? 'Type a reply in any language…' : 'Wait for the agent…'} value={text}
                  disabled={phase !== 'listening'} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && sendText()} />
                <button className="btn-primary" aria-label="Send reply" disabled={phase !== 'listening' || !text.trim()} onClick={() => sendText()}><Send size={14} aria-hidden="true" /></button>
              </div>
              <div className="mt-2 flex flex-wrap gap-1">
                {(QUICK[callLang] || QUICK.en).map((q) => (
                  <button key={q} disabled={phase !== 'listening'} onClick={() => sendText(q)} className="rounded-full border border-slate-200 px-2 py-0.5 text-xs text-slate-600 hover:bg-brand-50 disabled:opacity-40">{q}</button>
                ))}
              </div>
            </div>
          </div>

          {outcome && (
            <div className="card">
              <div className="card-h"><span>Structured outcome</span><Pill value={outcome.status} /></div>
              <div className="grid gap-4 p-4 md:grid-cols-2">
                <dl className="grid grid-cols-[120px_1fr] gap-y-1 text-sm">
                  <dt className="text-slate-500">Reason</dt><dd className="font-medium">{reasonLabel(o?.reason)}</dd>
                  <dt className="text-slate-500">Back by</dt><dd>{o?.expected_checkin || '—'}</dd>
                  <dt className="text-slate-500">Needs help</dt><dd>{o?.needs_help ? 'Yes' : 'No'}</dd>
                  <dt className="text-slate-500">Confidence</dt><dd>{o?.confidence != null ? `${Math.round(o.confidence * 100)}%` : '—'}</dd>
                  <dt className="text-slate-500">Summary</dt><dd>{o?.summary_en}</dd>
                </dl>
                <div>
                  <div className="mb-1 text-xs font-medium text-slate-500">Escalations raised</div>
                  {outcome.escalations?.length ? outcome.escalations.map((e) => (
                    <div key={e.id} className="mb-1 rounded border border-rose-100 bg-rose-50 px-2 py-1 text-xs text-rose-900">{e.title} → {(e.levels || []).join(' + ')}</div>
                  )) : <div className="text-xs text-slate-400">None</div>}
                  <pre className="mt-3 overflow-x-auto rounded bg-slate-50 p-2 text-[11px] text-slate-600">{JSON.stringify(o, null, 2)}</pre>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
