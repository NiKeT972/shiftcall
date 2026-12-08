import { LANGS } from '../lib/format'

// Chat-style transcript: original language on top, English underneath when they differ.
export default function Transcript({ turns }) {
  if (!turns?.length) return <p className="text-sm text-slate-400">No transcript.</p>
  return (
    <div className="space-y-3">
      {turns.map((t, i) => {
        const agent = t.speaker === 'agent'
        return (
          <div key={i} className={`flex ${agent ? 'justify-start' : 'justify-end'}`}>
            <div className={`max-w-[85%] rounded-lg px-3 py-2 text-sm ${agent ? 'bg-brand-100 text-brand-950' : 'bg-brand-900 text-white'}`}>
              <div className="mb-0.5 text-[11px] font-medium opacity-70">
                {agent ? 'ShiftCall' : 'Staff'} · {LANGS[t.language] || t.language || '—'}
                {t.latency_ms ? ` · ${t.latency_ms} ms` : ''}
              </div>
              <div>{t.text}</div>
              {t.text_en && t.text_en !== t.text && (
                <div className={`mt-1 border-t pt-1 text-xs italic ${agent ? 'border-brand-600/20 text-slate-600' : 'border-white/20 text-brand-100'}`}>
                  {t.text_en}
                </div>
              )}
            </div>
          </div>
        )
      })}
    </div>
  )
}
