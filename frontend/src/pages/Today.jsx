import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Activity, ArrowRight, CalendarDays, ChevronDown, GitBranch, PhoneCall, Play, RotateCcw, Users } from 'lucide-react'
import { api, subscribeRun } from '../lib/api'
import { LANGS, reasonLabel } from '../lib/format'
import { Empty, ErrorNote, Pill, Stat } from '../components/ui'

const RunGraph = lazy(() => import('../components/RunGraph'))
const FILTERS = [['all', 'All attempts'], ['active', 'In progress'], ['escalated', 'Escalated']]
const ACTIVE_STATUSES = ['queued', 'ringing', 'talking']
const DAY_FORMAT = new Intl.DateTimeFormat('en-IN', { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'UTC' })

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
  const [filter, setFilter] = useState('all')
  const [runOption, setRunOption] = useState(null)
  const [graphOpen, setGraphOpen] = useState(false)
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
    setRunId(id); setStates({}); setCalls({}); setEscCount(0); setFilter('all'); setRun({ status: 'running' })
    unsub.current = subscribeRun(id, onEvent, () => loadRoster())
  }, [onEvent, loadRoster])

  useEffect(() => {
    loadRoster()
    api('/api/runs?limit=1').then((r) => {
      const id = r.active || r.runs[0]?.id
      if (id) follow(id)
    }).catch(setError)
    return () => unsub.current?.()
  }, [follow, loadRoster])

  useEffect(() => {
    if (!graphOpen || topology) return
    const controller = new AbortController()
    api('/api/graph', { signal: controller.signal }).then(setTopology)
      .catch((error) => { if (!controller.signal.aborted) setError(error) })
    return () => controller.abort()
  }, [graphOpen, topology])

  // Catch scheduled runs that start while the page is open.
  useEffect(() => {
    if (run?.status === 'running') return
    const t = setInterval(() => api('/api/runs?limit=1').then((r) => { if (r.active && r.active !== runId) follow(r.active) }).catch(() => {}), 10000)
    return () => clearInterval(t)
  }, [run?.status, runId, follow])

  const start = async (body) => {
    setBusy(true); setError(null); setRunOption(null)
    try {
      const r = await api('/api/runs', { method: 'POST', body })
      follow(r.run_id)
    } catch (e) {
      if (e.runId) follow(e.runId)
      else setError(e)
    } finally { setBusy(false) }
  }

  const rows = Object.values(calls).sort((a, b) => (b.attempt || 1) - (a.attempt || 1) || (b.priority || 0) - (a.priority || 0))
  const activeRows = rows.filter((r) => ACTIVE_STATUSES.includes(r.status))
  const escalatedRows = rows.filter((r) => r.escalated)
  const visibleRows = { all: rows, active: activeRows, escalated: escalatedRows }[filter]
  const finished = rows.length - activeRows.length
  const c = roster?.counts
  const running = run?.status === 'running'
  const stats = run?.status === 'completed' ? run.stats : null
  const day = roster?.day ? DAY_FORMAT.format(new Date(`${roster.day}T00:00:00Z`)) : null
  const schedule = cfg?.scheduler ? `Scheduled at ${cfg.roster_time} IST, Mon–Sat` : 'Manual roster checks'

  return (
    <div>
      <header className="mb-5 grid overflow-hidden rounded-2xl bg-brand-950 text-white sm:grid-cols-[1fr_auto]">
        <div className="bg-[radial-gradient(ellipse_at_top_left,var(--color-brand-800)_0%,transparent_70%)] p-5 sm:p-7">
          <div className="mb-3 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-brand-100/90">
            <CalendarDays size={15} aria-hidden="true" />
            {day ? `${day} · ${schedule}` : schedule}
          </div>
          <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">Today’s attendance</h1>
          <p className="mt-2 max-w-lg text-sm leading-relaxed text-slate-300">
            {roster?.holiday ? `${roster.holiday}. No roster calls today.` : c
              ? c.to_call ? `${c.to_call} ${c.to_call === 1 ? 'person needs' : 'people need'} attendance follow-up.` : 'No attendance follow-up pending.'
              : 'Loading the attendance roster…'}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 px-5 pb-5 sm:max-w-[270px] sm:flex-col sm:items-stretch sm:justify-center sm:border-l sm:border-white/10 sm:p-6">
          <button className="btn min-h-11 bg-brand-300 px-4 font-semibold text-brand-950 hover:bg-brand-200" disabled={busy || running} onClick={() => start({})}>
            <Play size={16} aria-hidden="true" /> {running ? 'Roster check running' : busy ? 'Starting…' : 'Run roster check now'}
          </button>
          <Link to="/simulator" className="btn min-h-10 text-brand-100 hover:bg-white/10">
            <PhoneCall size={15} aria-hidden="true" /> Open call simulator <ArrowRight size={14} aria-hidden="true" />
          </Link>
        </div>
      </header>
      <ErrorNote error={error} />

      <section aria-label="Roster totals" className="mb-5 grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
        <Stat label="Staff" value={c?.total ?? '—'} hint="Active roster" />
        <Stat label="Checked in" value={c?.checked_in ?? '—'} hint={roster ? `By ${roster.as_of} IST` : undefined} />
        <Stat label="On leave" value={c?.on_leave ?? '—'} hint="Approved leave" />
        <Stat label="Weekly off" value={c?.weekly_off ?? '—'} />
        <Stat label="Already called" value={c?.already_called ?? '—'} />
        <Stat label="Still to call" value={c?.to_call ?? '—'} />
      </section>

      <section className="card mb-5" aria-labelledby="run-heading">
        <div className="card-h flex-wrap gap-2">
          <h2 id="run-heading" className="flex items-center gap-2 text-base"><Activity size={18} className="text-brand-600" aria-hidden="true" /> Latest run</h2>
          <div className="flex flex-wrap items-center gap-2">
            {runId && <span className="font-mono text-[11px] font-normal text-slate-500">{runId}</span>}
            <Pill value={stats ? 'done' : running ? 'talking' : run?.error ? 'failed' : 'queued'}>
              {stats ? 'Completed' : running ? 'Running' : run?.error ? 'Failed' : 'Ready'}
            </Pill>
          </div>
        </div>
        <div className="px-4 py-4 sm:px-5" role="status">
          {stats ? (
            <>
              <p className="text-sm font-medium text-brand-900">{stats.calls_made ? `Finished in ${stats.seconds}s` : 'Roster check completed with no calls.'}</p>
              <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-4">
                {[['People called', stats.people_called], ['Call attempts', stats.calls_made], ['Retries', stats.retries], ['Escalations', stats.escalations]].map(([label, value]) => (
                  <div key={label} className="border-l-2 border-slate-200 pl-3"><dt className="text-xs text-slate-600">{label}</dt><dd className="text-xl font-semibold text-brand-900 tabular-nums">{value}</dd></div>
                ))}
              </dl>
            </>
          ) : running ? (
            <>
              <p className="text-sm font-medium text-brand-900">{rows.length ? `${finished} of ${rows.length} attempts finished · ${escCount} escalations` : 'Checking the roster…'}</p>
              <progress aria-label="Call attempts finished" className="mt-2 h-2 w-full accent-brand-600" max={rows.length || 1} value={rows.length ? finished : undefined} />
            </>
          ) : <p className="text-sm text-slate-600">{run?.error || 'Start a roster check to see call progress and outcomes here.'}</p>}
        </div>
        <details className="group border-t border-slate-100" onToggle={(event) => setGraphOpen(event.currentTarget.open)}>
          <summary className="flex cursor-pointer list-none items-center gap-2 px-4 py-3 text-sm font-medium text-brand-900 hover:bg-slate-50 [&::-webkit-details-marker]:hidden">
            <GitBranch size={15} aria-hidden="true" /> Agent graph <ChevronDown size={15} className="ml-auto group-open:rotate-180" aria-hidden="true" />
          </summary>
          {graphOpen && <Suspense fallback={<Empty>Loading the agent graph…</Empty>}><RunGraph topology={topology} states={states} /></Suspense>}
        </details>
      </section>

      <section className="card" aria-labelledby="queue-heading">
        <div className="card-h flex-wrap gap-2">
          <h2 id="queue-heading" className="text-base">Call queue</h2>
          <Link to="/calls" className="flex items-center gap-1 text-sm font-medium text-brand-700 hover:underline">Open calls log <ArrowRight size={14} aria-hidden="true" /></Link>
        </div>
        {!!rows.length && (
          <div aria-label="Filter call queue" role="group" className="flex flex-wrap gap-2 border-b border-slate-100 px-4 py-3">
            {FILTERS.map(([key, label]) => (
              <button key={key} type="button" aria-pressed={filter === key} onClick={() => setFilter(key)}
                className={`rounded-lg px-3 py-2 text-xs font-semibold ${filter === key ? 'bg-brand-100 text-brand-950' : 'text-slate-600 hover:bg-brand-50'}`}>
                {label} <span className="ml-1 tabular-nums">{{ all: rows.length, active: activeRows.length, escalated: escalatedRows.length }[key]}</span>
              </button>
            ))}
          </div>
        )}
        {visibleRows.length === 0 ? <Empty>{rows.length ? 'No call attempts match this filter.' : stats ? 'No calls were placed in this run.' : 'Call attempts will appear here when a roster check runs.'}</Empty> : (
          <div className="max-h-[420px] overflow-auto">
            <table className="w-full min-w-[320px]">
              <thead className="sticky top-0 bg-white"><tr className="border-b">
                <th className="th" scope="col">Staff</th><th className="th" scope="col">Status</th><th className="th" scope="col">Outcome</th>
                <th className="th hidden lg:table-cell" scope="col">Latest line</th>
              </tr></thead>
              <tbody>
                {visibleRows.map((r) => (
                  <tr key={r.call_id} className="border-b border-slate-100 last:border-b-0 hover:bg-slate-50/75">
                    <td className="td">
                      <Link to={`/calls?call=${encodeURIComponent(r.call_id)}`} className="font-semibold text-brand-900 hover:underline">{r.name}</Link>
                      <div className="mt-0.5 text-xs text-slate-500">{[r.branch, LANGS[r.language] || r.language, r.attempt > 1 ? 'Retry' : null].filter(Boolean).join(' · ')}</div>
                    </td>
                    <td className="td">
                      <span className="flex flex-wrap items-center gap-1">
                        {['ringing', 'talking'].includes(r.status) && <span className="pulse-dot h-1.5 w-1.5 rounded-full bg-sky-500" />}
                        <Pill value={r.status} />
                        {r.escalated && <Pill value="escalated" />}
                      </span>
                    </td>
                    <td className="td"><div>{reasonLabel(r.reason)}</div>{r.expected_checkin && <div className="text-xs text-slate-500">By {r.expected_checkin} IST</div>}</td>
                    <td className="td hidden max-w-[240px] truncate text-xs text-slate-600 lg:table-cell" title={r.last}>{r.last || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <details className="group mt-4">
        <summary className="flex w-fit cursor-pointer list-none items-center gap-1.5 rounded-md px-1 py-2 text-sm font-medium text-slate-700 hover:text-brand-900 [&::-webkit-details-marker]:hidden">
          Run options <ChevronDown size={15} className="group-open:rotate-180" aria-hidden="true" />
        </summary>
        <div className="card space-y-3 p-4">
          {runOption ? (
            <>
              <h3 className="font-semibold text-brand-900">{runOption === 'reset' ? 'Reset today’s calls?' : 'Call everyone working today?'}</h3>
              <p className="text-sm text-slate-600">Today’s call log and escalations will be cleared before the run. {runOption === 'all' && 'Staff who already checked in will also be called.'}</p>
              <div className="flex flex-wrap gap-2">
                <button className="btn-ghost" onClick={() => setRunOption(null)}>Cancel</button>
                <button className="btn bg-rose-700 text-white hover:bg-rose-800" disabled={busy || running} onClick={() => start({ reset_today: true, force_all: runOption === 'all' })}>Confirm and run</button>
              </div>
            </>
          ) : (
            <div className="flex flex-wrap gap-2">
              <button className="btn-ghost" disabled={busy || running} onClick={() => setRunOption('reset')}><RotateCcw size={15} aria-hidden="true" /> Reset &amp; run again</button>
              <button className="btn-ghost" disabled={busy || running} onClick={() => setRunOption('all')}><Users size={15} aria-hidden="true" /> Call everyone working</button>
            </div>
          )}
        </div>
      </details>
    </div>
  )
}
