import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../lib/api'
import { LANGS, REASONS, dateTime, reasonLabel } from '../lib/format'
import Transcript from '../components/Transcript'
import { Drawer, Empty, ErrorNote, PageHeader, Pill } from '../components/ui'

const STATUSES = ['done', 'no_answer', 'voicemail', 'wrong_person', 'failed']

export default function Calls() {
  const today = new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' })
  const [f, setF] = useState({ day: today, branch: '', reason: '', status: '', source: '' })
  const [branches, setBranches] = useState([])
  const [rows, setRows] = useState([])
  const [open, setOpen] = useState(null)
  const [params, setParams] = useSearchParams()
  const selectedCall = params.get('call')
  const [error, setError] = useState(null)

  useEffect(() => { api('/api/branches').then(setBranches).catch(setError) }, [])
  useEffect(() => {
    const q = new URLSearchParams(Object.entries(f).filter(([, v]) => v))
    api(`/api/calls?${q}`).then(setRows).catch(setError)
  }, [f])

  useEffect(() => {
    setOpen(null)
    if (!selectedCall) return
    const controller = new AbortController()
    api(`/api/calls/${encodeURIComponent(selectedCall)}`, { signal: controller.signal })
      .then(setOpen).catch((error) => { if (!controller.signal.aborted) setError(error) })
    return () => controller.abort()
  }, [selectedCall])

  const show = (id) => setParams((current) => {
    const next = new URLSearchParams(current)
    if (id) next.set('call', id)
    else next.delete('call')
    return next
  }, { replace: !id })
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })

  return (
    <div>
      <PageHeader title="Calls log" subtitle="Select a staff name to read the transcript and outcome." />
      <ErrorNote error={error} />
      <div className="card mb-4 flex flex-wrap items-end gap-3 p-3">
        <label className="text-xs text-slate-500">Day<br /><input type="date" className="input" value={f.day} onChange={set('day')} /></label>
        <label className="text-xs text-slate-500">Branch<br />
          <select className="input" value={f.branch} onChange={set('branch')}><option value="">All</option>{branches.map((b) => <option key={b.code} value={b.code}>{b.city}</option>)}</select></label>
        <label className="text-xs text-slate-500">Reason<br />
          <select className="input" value={f.reason} onChange={set('reason')}><option value="">All</option>{Object.entries(REASONS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
        <label className="text-xs text-slate-500">Status<br />
          <select className="input" value={f.status} onChange={set('status')}><option value="">All</option>{STATUSES.map((s) => <option key={s} value={s}>{s.replace('_', ' ')}</option>)}</select></label>
        <label className="text-xs text-slate-500">Source<br />
          <select className="input" value={f.source} onChange={set('source')}><option value="">All</option><option value="text">Agent run</option><option value="simulator">Simulator</option><option value="twilio">Phone (Twilio)</option></select></label>
        <span className="ml-auto text-sm text-slate-500">{rows.length} calls</span>
      </div>
      <div className="card overflow-x-auto">
        {rows.length === 0 ? <Empty>No calls match these filters.</Empty> : (
          <table className="w-full">
            <thead><tr className="border-b">
              <th className="th">Time</th><th className="th">Staff</th><th className="th">Branch</th><th className="th">Lang</th>
              <th className="th">Status</th><th className="th">Reason</th><th className="th">Back by</th><th className="th">Summary</th>
            </tr></thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id} className="border-b border-slate-50 hover:bg-brand-50">
                  <td className="td whitespace-nowrap text-xs text-slate-500">{dateTime(c.started_at)}{c.attempt > 1 && <div>retry</div>}</td>
                  <td className="td"><button type="button" onClick={() => show(c.id)} className="text-left font-semibold text-brand-900 hover:underline">{c.name}</button><div className="text-xs text-slate-500">{c.staff_id} · {c.source}</div></td>
                  <td className="td">{c.branch}</td>
                  <td className="td">{LANGS[c.language] || c.language}</td>
                  <td className="td"><Pill value={c.status} /> {c.escalated && <Pill value="escalated" />}</td>
                  <td className="td">{reasonLabel(c.reason)}</td>
                  <td className="td">{c.expected_checkin || '—'}</td>
                  <td className="td max-w-sm truncate text-xs text-slate-600" title={c.summary_en}>{c.summary_en}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      <Drawer open={!!open} onClose={() => show(null)} title={open ? `${open.name} · ${open.date}` : ''}>
        {open && (
          <>
            <dl className="mb-4 grid grid-cols-[130px_1fr] gap-y-1 text-sm">
              <dt className="text-slate-500">Status</dt><dd><Pill value={open.status} /> {open.escalated && <Pill value="escalated" />}</dd>
              <dt className="text-slate-500">Reason</dt><dd>{reasonLabel(open.reason)}</dd>
              <dt className="text-slate-500">Expected check-in</dt><dd>{open.expected_checkin || '—'}</dd>
              <dt className="text-slate-500">Needs help</dt><dd>{open.needs_help ? 'Yes' : 'No'}</dd>
              <dt className="text-slate-500">Confidence</dt><dd>{open.confidence != null ? `${Math.round(open.confidence * 100)}%` : '—'}</dd>
              <dt className="text-slate-500">Summary</dt><dd>{open.summary_en}</dd>
              <dt className="text-slate-500">Understood by</dt><dd>{open.meta?.llm || (open.meta?.backfilled ? 'historical (simulated)' : '—')}</dd>
              <dt className="text-slate-500">Attempt</dt><dd>{open.attempt} · {open.source}</dd>
            </dl>
            <h3 className="mb-2 text-sm font-semibold text-brand-900">Transcript</h3>
            <Transcript turns={open.turns} />
            {open.meta?.backfilled && <p className="mt-2 text-xs text-slate-400">Historical record generated with the demo data, so there is no transcript.</p>}
          </>
        )}
      </Drawer>
    </div>
  )
}
