import { useCallback, useEffect, useState } from 'react'
import { api } from '../lib/api'
import { dateTime } from '../lib/format'
import { Empty, ErrorNote, PageHeader, Pill } from '../components/ui'

export default function Escalations() {
  const [status, setStatus] = useState('open')
  const [rows, setRows] = useState([])
  const [notes, setNotes] = useState({})
  const [error, setError] = useState(null)

  const load = useCallback(() => api(`/api/escalations?status=${status}`).then(setRows).catch(setError), [status])
  useEffect(() => { load() }, [load])

  const close = async (id) => { await api(`/api/escalations/${id}/close`, { method: 'POST', body: { note: notes[id] || '' } }).catch(setError); load() }
  const reopen = async (id) => { await api(`/api/escalations/${id}/reopen`, { method: 'POST' }).catch(setError); load() }

  return (
    <div>
      <PageHeader title="Escalations" subtitle="Raised by the rules in config/escalation.yaml. Each one has an owner who is e-mailed.">
        {['open', 'closed'].map((s) => (
          <button key={s} className={status === s ? 'btn-primary' : 'btn-ghost'} onClick={() => setStatus(s)}>{s === 'open' ? 'Open' : 'Closed'}</button>
        ))}
      </PageHeader>
      <ErrorNote error={error} />
      <div className="card overflow-x-auto">
        {rows.length === 0 ? <Empty>No {status} escalations.</Empty> : (
          <table className="w-full">
            <thead><tr className="border-b">
              <th className="th">Raised</th><th className="th">Issue</th><th className="th">Staff</th><th className="th">Severity</th>
              <th className="th">Owner</th><th className="th">Detail</th><th className="th"></th>
            </tr></thead>
            <tbody>
              {rows.map((e) => (
                <tr key={e.id} className="border-b border-slate-50 align-top">
                  <td className="td whitespace-nowrap text-xs text-slate-500">{dateTime(e.created_at)}</td>
                  <td className="td"><div className="font-medium text-brand-900">{e.title}</div><div className="text-xs text-slate-400">{e.rule_id} → {e.levels.join(' + ')}</div></td>
                  <td className="td"><div>{e.name}</div><div className="text-xs text-slate-400">{e.staff_id} · {e.branch}</div></td>
                  <td className="td"><Pill value={e.severity} /></td>
                  <td className="td"><div>{e.owner}</div><div className="text-xs text-slate-400">{e.owner_role}</div></td>
                  <td className="td max-w-xs text-xs text-slate-600">{e.detail}{e.note && <div className="mt-1 text-emerald-700">Note: {e.note}</div>}</td>
                  <td className="td w-56">
                    {e.status === 'open' ? (
                      <div className="flex gap-1">
                        <input className="input w-32 text-xs" placeholder="Note (optional)" value={notes[e.id] || ''} onChange={(ev) => setNotes({ ...notes, [e.id]: ev.target.value })} />
                        <button className="btn-primary" onClick={() => close(e.id)}>Close</button>
                      </div>
                    ) : (
                      <div className="text-xs text-slate-500">Closed {dateTime(e.closed_at)}<br /><button className="mt-1 text-brand-600 hover:underline" onClick={() => reopen(e.id)}>Reopen</button></div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}
