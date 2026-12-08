import { useEffect, useId, useRef } from 'react'
import { statusClass, label } from '../lib/format'

export function Pill({ value, children }) {
  return <span className={`pill ${statusClass(value)}`}>{children ?? label(value)}</span>
}

export function PageHeader({ title, subtitle, children }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-brand-900 sm:text-3xl">{title}</h1>
        {subtitle && <p className="mt-0.5 text-sm text-slate-500">{subtitle}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </div>
  )
}

export function Stat({ label, value, hint }) {
  return (
    <div className="card min-w-0 px-4 py-3">
      <div className="text-sm font-medium text-slate-600">{label}</div>
      <div className="mt-1 text-2xl font-bold tracking-tight text-brand-900 tabular-nums">{value}</div>
      {hint && <div className="text-xs text-slate-500">{hint}</div>}
    </div>
  )
}

export function Empty({ children }) {
  return <div className="px-4 py-10 text-center text-sm text-slate-400">{children}</div>
}

export function ErrorNote({ error }) {
  if (!error) return null
  return <div role="alert" className="mb-4 rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800">{String(error.message || error)}</div>
}

export function Drawer({ open, onClose, title, children }) {
  const dialog = useRef(null)
  const titleId = useId()
  useEffect(() => {
    const panel = dialog.current
    if (!open || !panel) return
    panel.showModal()
    return () => panel.close()
  }, [open])

  if (!open) return null
  return (
    <dialog ref={dialog} aria-labelledby={titleId}
      onCancel={(event) => { event.preventDefault(); onClose() }}
      onClick={(event) => { if (event.target === event.currentTarget) onClose() }}
      className="fixed inset-y-0 right-0 left-auto ml-auto h-dvh max-h-none w-full max-w-xl overflow-y-auto bg-white shadow-xl backdrop:bg-brand-950/45">
      <div className="min-h-full">
        <div className="sticky top-0 flex items-center justify-between gap-3 border-b border-slate-200 bg-white px-5 py-3">
          <h2 id={titleId} className="font-semibold text-brand-900">{title}</h2>
          <button type="button" className="btn-ghost" onClick={onClose}>Close</button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </dialog>
  )
}
