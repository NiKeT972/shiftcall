import { useCallback, useEffect, useState } from 'react'
import { Download, FileSpreadsheet, FileText, Mail } from 'lucide-react'
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, url } from '../lib/api'
import { Empty, ErrorNote, PageHeader, Stat } from '../components/ui'

const KINDS = [['daily', 'Today'], ['weekly', 'Last week'], ['monthly', 'Last month'], ['last30', 'Last 30 days']]
const AUDIENCE = { daily: 'each Branch Manager at 1 PM', weekly: 'each Zonal Manager on Monday', monthly: 'HR on the 1st' }
const AXIS_TICK = { fontSize: 11, fill: 'var(--chart-axis)' }

export default function Reports({ cfg }) {
  const [kind, setKind] = useState('last30')
  const [m, setM] = useState(null)
  const [files, setFiles] = useState([])
  const [msg, setMsg] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  const loadFiles = useCallback(() => api('/api/reports/files').then(setFiles).catch(setError), [])
  useEffect(() => { setM(null); api(`/api/reports/metrics?kind=${kind}`).then(setM).catch(setError) }, [kind])
  useEffect(() => { loadFiles() }, [loadFiles])

  const act = async (fn, done) => {
    setBusy(true); setMsg(''); setError(null)
    try { setMsg(done(await fn())); loadFiles() } catch (e) { setError(e) } finally { setBusy(false) }
  }
  const k = m?.kpis
  const sendKind = kind === 'last30' ? 'monthly' : kind

  return (
    <div>
      <PageHeader title="Reports" subtitle={m ? `${m.start} to ${m.end} · all branches` : 'Loading…'}>
        {KINDS.map(([v, l]) => <button key={v} className={kind === v ? 'btn-primary' : 'btn-ghost'} onClick={() => setKind(v)}>{l}</button>)}
      </PageHeader>
      <ErrorNote error={error} />
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-6">
        <Stat label="Staff" value={k?.staff ?? '—'} />
        <Stat label="Staff-days" value={k?.staff_days ?? '—'} />
        <Stat label="Late rate" value={k ? `${k.late_rate}%` : '—'} hint={k ? `${k.late_days} late / unmarked` : ''} />
        <Stat label="Calls" value={k?.calls ?? '—'} />
        <Stat label="Reached" value={k ? `${k.reached_rate}%` : '—'} />
        <Stat label="Escalations" value={k?.escalations ?? '—'} hint={k ? `${k.open_escalations} open` : ''} />
      </div>

      <div className="mb-4 grid gap-4 lg:grid-cols-2">
        <div className="card">
          <div className="card-h">Late rate by branch (%)</div>
          <div className="h-64 p-2">
            {m?.by_branch?.length ? (
              <ResponsiveContainer><BarChart data={m.by_branch} margin={{ left: -10 }}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--chart-grid)" />
                <XAxis dataKey="branch" tick={AXIS_TICK} interval={0} angle={-30} textAnchor="end" height={64} />
                <YAxis tick={AXIS_TICK} /><Tooltip />
                <Bar dataKey="late_rate" name="Late rate %" fill="var(--chart-branch)" radius={[4, 4, 0, 0]} />
              </BarChart></ResponsiveContainer>
            ) : <Empty>No data.</Empty>}
          </div>
        </div>
        <div className="card">
          <div className="card-h">Reasons given on calls</div>
          <div className="h-64 p-2">
            {m?.reasons?.length ? (
              <ResponsiveContainer><BarChart data={m.reasons.slice(0, 8)} layout="vertical" margin={{ left: 30 }}>
                <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke="var(--chart-grid)" />
                <XAxis type="number" tick={AXIS_TICK} /><YAxis type="category" dataKey="label" tick={AXIS_TICK} width={110} /><Tooltip />
                <Bar dataKey="count" name="Calls" fill="var(--chart-reason)" radius={[0, 4, 4, 0]} />
              </BarChart></ResponsiveContainer>
            ) : <Empty>No calls in this period.</Empty>}
          </div>
        </div>
      </div>

      {m?.trend?.length > 1 && (
        <div className="card mb-4">
          <div className="card-h">Daily late rate (%)</div>
          <div className="h-56 p-2">
            <ResponsiveContainer><LineChart data={m.trend} margin={{ left: -10, right: 10 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" />
              <XAxis dataKey="day" tick={AXIS_TICK} tickFormatter={(d) => d.slice(5)} /><YAxis tick={AXIS_TICK} /><Tooltip />
              <Line dataKey="late_rate" name="Late rate %" stroke="var(--chart-trend)" strokeWidth={2.5} dot={false} />
            </LineChart></ResponsiveContainer>
          </div>
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-[1fr_380px]">
        <div className="card overflow-x-auto">
          <div className="card-h">Repeat cases</div>
          {m?.repeat_cases?.length ? (
            <table className="w-full"><thead><tr className="border-b"><th className="th">Staff</th><th className="th">Branch</th><th className="th">Late days</th><th className="th">Calls</th><th className="th">Top reason</th></tr></thead>
              <tbody>{m.repeat_cases.map((r) => (
                <tr key={r.staff_id} className="border-b border-slate-50"><td className="td"><div className="font-medium text-brand-900">{r.name}</div><div className="text-xs text-slate-400">{r.staff_id}</div></td>
                  <td className="td">{r.branch}</td><td className="td">{r.late_days}</td><td className="td">{r.calls}</td><td className="td">{r.top_reason}</td></tr>
              ))}</tbody></table>
          ) : <Empty>No repeat cases.</Empty>}
        </div>

        <div className="card">
          <div className="card-h">Excel + PDF summaries</div>
          <div className="space-y-2 border-b border-slate-100 p-4">
            <p className="text-xs text-slate-500">{cfg?.scheduler
              ? `Scheduled automatically: daily to ${AUDIENCE.daily}, weekly to ${AUDIENCE.weekly}, monthly to ${AUDIENCE.monthly}.`
              : 'Build or send summaries manually in this demo.'}</p>
            <div className="flex flex-wrap gap-2">
              <button className="btn-ghost" disabled={busy} onClick={() => act(() => api(`/api/reports/build?kind=${sendKind}`, { method: 'POST' }), (r) => `Built ${r.files.join(', ')}`)}>
                <Download size={14} /> Build {sendKind}
              </button>
              <button className="btn-primary" disabled={busy} onClick={() => act(() => api('/api/reports/send', { method: 'POST', body: { kind: sendKind } }), (r) => `Sent ${r.emails} ${r.kind} e-mail(s) — see Outbox`)}>
                <Mail size={14} /> E-mail {sendKind} now
              </button>
            </div>
            {msg && <p className="text-xs text-emerald-700">{msg}</p>}
          </div>
          <div className="max-h-80 overflow-y-auto">
            {files.length === 0 ? <Empty>No files yet.</Empty> : files.map((f) => (
              <a key={f.name} href={url(`/api/reports/files/${encodeURIComponent(f.name)}`)} className="flex items-center gap-2 border-b border-slate-50 px-4 py-2 text-sm hover:bg-brand-50">
                {f.type === 'pdf' ? <FileText size={15} className="text-rose-700" /> : <FileSpreadsheet size={15} className="text-emerald-700" />}
                <span className="flex-1 truncate">{f.name}</span><span className="text-xs text-slate-400">{f.size_kb} KB</span>
              </a>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}
