import { useEffect, useState } from 'react'
import { Paperclip } from 'lucide-react'
import { api, url } from '../lib/api'
import { dateTime } from '../lib/format'
import { Empty, ErrorNote, PageHeader, Pill } from '../components/ui'

export default function Outbox() {
  const [rows, setRows] = useState([])
  const [sel, setSel] = useState(null)
  const [error, setError] = useState(null)
  const load = () => api('/api/outbox').then((r) => { setRows(r); setSel((s) => s ?? r[0]?.id ?? null) }).catch(setError)
  useEffect(() => { load() }, [])

  const cur = rows.find((r) => r.id === sel)
  return (
    <div>
      <PageHeader title="Outbox" subtitle="Every e-mail ShiftCall sent. In local mode they are captured here instead of leaving the machine.">
        <button className="btn-ghost" onClick={load}>Refresh</button>
      </PageHeader>
      <ErrorNote error={error} />
      <div className="grid gap-4 lg:grid-cols-[380px_1fr]">
        <div className="card max-h-[75vh] overflow-y-auto">
          {rows.length === 0 ? <Empty>No e-mails yet. Run the roster check or send a report.</Empty> : rows.map((m) => (
            <button key={m.id} onClick={() => setSel(m.id)} className={`block w-full border-b border-slate-100 px-4 py-2.5 text-left ${sel === m.id ? 'bg-brand-50' : 'hover:bg-slate-50'}`}>
              <div className="flex items-center justify-between gap-2">
                <span className="truncate text-sm font-medium text-brand-900">{m.to_name || m.to}</span>
                <span className="shrink-0 text-[11px] text-slate-400">{dateTime(m.created_at)}</span>
              </div>
              <div className="truncate text-xs text-slate-600">{m.subject}</div>
              <div className="mt-1 flex items-center gap-1"><Pill value={m.kind}>{m.kind}</Pill><Pill value={m.status} />{m.attachments?.length > 0 && <Paperclip size={12} className="text-slate-400" />}</div>
            </button>
          ))}
        </div>
        <div className="card min-h-[60vh] overflow-hidden">
          {cur ? (
            <>
              <div className="border-b border-slate-100 px-4 py-3 text-sm">
                <div className="font-semibold text-brand-900">{cur.subject}</div>
                <div className="text-xs text-slate-500">To {cur.to_name} &lt;{cur.to}&gt; · {cur.status}{cur.detail ? ` · ${cur.detail}` : ''}</div>
                {cur.attachments?.length > 0 && (
                  <div className="mt-1 flex flex-wrap gap-2 text-xs">
                    {cur.attachments.map((a) => <a key={a} className="text-brand-600 hover:underline" href={url(`/api/reports/files/${encodeURIComponent(a)}`)}><Paperclip size={11} className="inline" /> {a}</a>)}
                  </div>
                )}
              </div>
              <iframe title="email" sandbox="" className="h-[65vh] w-full" src={url(`/api/outbox/${cur.id}/html`)} />
            </>
          ) : <Empty>Select an e-mail.</Empty>}
        </div>
      </div>
    </div>
  )
}
