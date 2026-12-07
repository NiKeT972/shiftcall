import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Play, RotateCcw, Users } from 'lucide-react'
import { api, subscribeRun } from '../lib/api'
import { LANGS, reasonLabel, time } from '../lib/format'
import RunGraph from '../components/RunGraph'
import { Empty, ErrorNote, PageHeader, Pill, Stat } from '../components/ui'

export default function Today({ cfg }) {
  const [topology, setTopology] = useState(null)
  const [roster, setRoster] = useState(null)
  const [runId, setRunId] = useState(null)
  const [run, setRun] = useState(null) // {status, stats}
  const [states, setStates] = useState({})
  const [calls, setCalls] = useState({}) // call_id -> row
  const [escCount, setEscCount] = useState(0)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const unsub = useRef(null)

  const loadRoster = useCallback(() => api('/api/roster/today').then(setRoster).catch(setError), [])

  const onEvent = useCallback((ev) => {
    switch (ev.type) {
      case 'status':
        setRun((r) => ({ ...r, status: ev.status, stats: ev.stats || r?.stats, error: ev.error }))
        if (ev.status === 'running') setStates((s) => ({ ...s, __start__: { status: 'done' } }))
        if (ev.status === 'completed') setStates((s) => ({ ...s, __end__: { status: 'done' } }))
        break
      case 'node':
        setStates((s) => ({ ...s, [ev.node]: { ...s[ev.node], ...ev } }))
        break
      case 'progress':
        setStates((s) => ({ ...s, [ev.node]: { ...s[ev.node], done: ev.done,
          detail: `${ev.done}/${s[ev.node]?.total ?? '?'} calls` } }))
        break
      case 'roster':
        setCalls((c) => {
          const next = { ...c }
          for (const q of ev.queue) next[q.call_id] = { ...q, status: 'queued', attempt: 1 }
          return next
        })
        break
      case 'call':
        setCalls((c) => ({ ...c, [ev.call_id]: { ...(c[ev.call_id] || { attempt: ev.attempt || 1 }), ...ev,
          name: ev.name || c[ev.call_id]?.name, status: ev.status } }))
        break
      case 'turn':
      case 'translation':
        if (ev.text_en) setCalls((c) => c[ev.call_id] ? { ...c, [ev.call_id]: { ...c[ev.call_id], last: `${ev.speaker === 'agent' ? 'Agent' : 'Staff'}: ${ev.text_en}` } } : c)
        break
      case 'escalation':
        setEscCount((n) => n + 1)
        setCalls((c) => {
          const next = { ...c }
          for (const [k, v] of Object.entries(next)) if (v.staff_id === ev.staff_id) next[k] = { ...v, escalated: true }
          return next
        })
        break
      default:
    }
  }, [])

  const follow = useCallback((id) => {
    unsub.current?.()
    setRunId(id); setStates({}); setCalls({}); setEscCount(0); setRun({ status: 'running' })
    unsub.current = subscribeRun(id, onEvent, () => loadRoster())
  }, [onEvent, loadRoster])

  useEffect(() => {
    api('/api/graph').then(setTopology).catch(setError)
    loadRoster()
    api('/api/runs?limit=1').then((r) => {
      const id = r.active || r.runs[0]?.id
      if (id) follow(id)
    }).catch(setError)
    return () => unsub.current?.()
  }, [follow, loadRoster])

  // Catch scheduled runs that start while the page is open.
  useEffect(() => {
    if (run?.status === 'running') return
    const t = setInterval(() => api('/api/runs?limit=1').then((r) => { if (r.active && r.active !== runId) follow(r.active) }).catch(() => {}), 10000)
    return () => clearInterval(t)
  }, [run?.status, runId, follow])

  const start = async (body) => {
    setBusy(true); setError(null)
    try {
      const r = await api('/api/runs', { method: 'POST', body })
      follow(r.run_id)
    } catch (e) {
      if (e.status === 409) setError(new Error('A run is already in progress — following it.'))
      else setError(e)
    } finally { setBusy(false) }
  }

  const rows = Object.values(calls).sort((a, b) => (b.attempt || 1) - (a.attempt || 1) || (b.priority || 0) - (a.priority || 0))
  const live = rows.filter((r) => ['ringing', 'talking'].includes(r.status)).length
  const finished = rows.filter((r) => !['queued', 'ringing', 'talking'].includes(r.status)).length
  const c = roster?.counts
  const running = run?.status === 'running'
  const schedule = cfg?.scheduler ? `roster check at ${cfg.roster_time} IST (Mon–Sat)` : 'manual roster check'

  return (
    <div>
      <PageHeader title="Today" subtitle={`${roster?.day || ''} · ${schedule} · retries once${cfg?.call_mode === 'twilio' ? ' after 15 minutes' : ' with a short simulation delay'}`}>
        <button className="btn-ghost" disabled={busy || running} onClick={() => start({ reset_today: true })} title="Forget today's calls and call everyone who still hasn't checked in">
          <RotateCcw size={15} /> Reset &amp; run again
        </button>
        <button className="btn-ghost" disabled={busy || running} onClick={() => start({ force_all: true, reset_today: true })} title="Call every working person (stress test)">
          <Users size={15} /> Call everyone working
        </button>
        <button className="btn-primary" disabled={busy || running} onClick={() => start({})}>
          <Play size={15} /> Run roster check now
        </button>
      </PageHeader>
      <ErrorNote error={error} />

      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-6">
        <Stat label="Staff" value={c?.total ?? '—'} />
        <Stat label="Checked in" value={c?.checked_in ?? '—'} hint={`by ${roster?.as_of || '11:00'}`} />
        <Stat label="On leave" value={c?.on_leave ?? '—'} hint="never called" />
        <Stat label="Weekly off" value={c?.weekly_off ?? '—'} />
        <Stat label="Still to call" value={c?.to_call ?? '—'} hint={roster?.holiday ? `Holiday: ${roster.holiday}` : ''} />
        <Stat label="This run" value={rows.length ? `${finished}/${rows.length}` : '—'} hint={`${live} live · ${escCount} escalated`} />
      </div>

      <div className="card mb-4">
        <div className="card-h">
          <span>Agent graph {runId && <span className="ml-2 font-normal text-slate-400">{runId}</span>}</span>
          {run?.status && <Pill value={run.status === 'completed' ? 'done' : run.status === 'running' ? 'talking' : 'failed'}>{run.status}</Pill>}
        </div>
        <RunGraph topology={topology} states={states} />
        {run?.stats && run.status === 'completed' && (
          <div className="flex flex-wrap gap-x-6 gap-y-1 border-t border-slate-100 px-4 py-2 text-xs text-slate-600">
            <span>Finished in <b>{run.stats.seconds}s</b></span>
            <span>People called <b>{run.stats.people_called}</b></span>
            <span>Calls made <b>{run.stats.calls_made}</b> ({run.stats.retries} retries)</span>
            <span>Reached <b>{run.stats.reached}</b></span>
            <span>Escalations <b>{run.stats.escalations}</b></span>
            <span>Called while on leave <b>{run.stats.called_on_leave?.length ?? 0}</b></span>
          </div>
        )}
        {run?.error && <div className="border-t px-4 py-2 text-xs text-rose-700">{run.error}</div>}
      </div>

      <div className="card">
        <div className="card-h">
          <span>Call queue</span>
          <Link to="/calls" className="text-xs font-normal text-navy-600 hover:underline">Open calls log →</Link>
        </div>
        {rows.length === 0 ? <Empty>No calls in this run yet. Press “Run roster check now”.</Empty> : (
          <div className="max-h-[480px] overflow-y-auto">
            <table className="w-full">
              <thead className="sticky top-0 bg-white"><tr className="border-b">
                <th className="th">Staff</th><th className="th">Branch</th><th className="th">Language</th>
                <th className="th">Status</th><th className="th">Reason</th><th className="th">Back by</th><th className="th">Latest line</th>
              </tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.call_id} className="border-b border-slate-50">
                    <td className="td"><div className="font-medium text-navy-900">{r.name}</div><div className="text-xs text-slate-400">{r.staff_id}{r.attempt > 1 ? ' · retry' : ''}</div></td>
                    <td className="td">{r.branch}</td>
                    <td className="td">{LANGS[r.language] || r.language}</td>
                    <td className="td">
                      <span className="flex items-center gap-1">
                        {['ringing', 'talking'].includes(r.status) && <span className="pulse-dot h-1.5 w-1.5 rounded-full bg-sky-500" />}
                        <Pill value={r.status} />
                        {r.escalated && <Pill value="escalated" />}
                      </span>
                    </td>
                    <td className="td">{r.reason ? reasonLabel(r.reason) : '—'}</td>
                    <td className="td">{r.expected_checkin || '—'}</td>
                    <td className="td max-w-xs truncate text-xs text-slate-500" title={r.last}>{r.last || ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      <p className="mt-3 text-xs text-slate-400">Last refresh {time(cfg?.now_ist)} IST. Calls in text mode are simulated conversations with synthetic staff personas.</p>
    </div>
  )
}
