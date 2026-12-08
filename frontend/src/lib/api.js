// Small API client. VITE_API_BASE points the UI at a backend on another host (e.g. Vercel → HF Spaces);
// left empty, the UI talks to the same origin that served it.
export const BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '')

export async function api(path, opts = {}) {
  const res = await fetch(BASE + path, {
    ...opts,
    headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) },
    body: opts.body && typeof opts.body !== 'string' ? JSON.stringify(opts.body) : opts.body,
  })
  if (!res.ok) {
    let msg = res.statusText
    let runId
    try {
      const j = await res.json()
      msg = typeof j.detail === 'string' ? j.detail : j.detail?.message || JSON.stringify(j.detail)
      runId = j.detail?.run_id
    } catch { /* not JSON */ }
    const err = new Error(msg)
    err.status = res.status
    if (runId) err.runId = runId
    throw err
  }
  const ct = res.headers.get('content-type') || ''
  return ct.includes('json') ? res.json() : res.text()
}

export const url = (path) => BASE + path

export function wsUrl(path) {
  const base = BASE || window.location.origin
  return base.replace(/^http/, 'ws') + path
}

// Subscribe to a run's Server-Sent Events. Reconnects with ?since= so nothing is missed or repeated.
export function subscribeRun(runId, onEvent, onEnd) {
  let since = 0
  let es = null
  let closed = false
  const open = () => {
    if (closed) return
    es = new EventSource(url(`/api/runs/${runId}/events?since=${since}`))
    es.onmessage = (m) => {
      const ev = JSON.parse(m.data)
      since = ev.seq + 1
      onEvent(ev)
      if (ev.type === 'status' && ['completed', 'error'].includes(ev.status)) {
        closed = true
        es.close()
        onEnd?.(ev)
      }
    }
    es.onerror = () => {
      es.close()
      if (!closed) setTimeout(open, 1500)
    }
  }
  open()
  return () => { closed = true; es?.close() }
}
