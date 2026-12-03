export const LANGS = { hi: 'Hindi', ta: 'Tamil', te: 'Telugu', ml: 'Malayalam', mr: 'Marathi', en: 'English' }

export const REASONS = {
  forgot_to_mark: 'Forgot to mark', dealer_visit: 'Dealer visit', travelling: 'Travelling', sick: 'Sick',
  personal_emergency: 'Personal emergency', leave_not_applied: 'Leave not applied', no_answer: 'No answer',
  refused: 'Refused', other: 'Other',
}

const STATUS_STYLE = {
  queued: 'bg-slate-100 text-slate-600',
  ringing: 'bg-amber-100 text-amber-800',
  talking: 'bg-sky-100 text-sky-800',
  done: 'bg-emerald-100 text-emerald-800',
  escalated: 'bg-rose-100 text-rose-800',
  no_answer: 'bg-slate-200 text-slate-700',
  voicemail: 'bg-slate-200 text-slate-700',
  wrong_person: 'bg-orange-100 text-orange-800',
  failed: 'bg-rose-100 text-rose-800',
  open: 'bg-rose-100 text-rose-800',
  closed: 'bg-emerald-100 text-emerald-800',
  captured: 'bg-sky-100 text-sky-800',
  sent: 'bg-emerald-100 text-emerald-800',
  error: 'bg-rose-100 text-rose-800',
  high: 'bg-rose-100 text-rose-800',
  medium: 'bg-amber-100 text-amber-800',
  low: 'bg-slate-100 text-slate-600',
}

export const statusClass = (s) => STATUS_STYLE[s] || 'bg-slate-100 text-slate-600'
export const label = (s) => (s || '').replace(/_/g, ' ')
export const reasonLabel = (r) => REASONS[r] || label(r) || '—'
export const time = (iso) => (iso ? iso.slice(11, 16) : '—')
export const dateTime = (iso) => (iso ? `${iso.slice(0, 10)} ${iso.slice(11, 16)}` : '—')
