import { useEffect, useState } from 'react'
import { NavLink, Route, Routes } from 'react-router-dom'
import { Activity, AlertTriangle, BarChart3, Info, Inbox, ListChecks, PhoneCall } from 'lucide-react'
import { api } from './lib/api'
import Today from './pages/Today'
import Simulator from './pages/Simulator'
import Calls from './pages/Calls'
import Escalations from './pages/Escalations'
import Reports from './pages/Reports'
import Outbox from './pages/Outbox'
import About from './pages/About'

const NAV = [
  ['/', 'Today', Activity],
  ['/simulator', 'Call simulator', PhoneCall],
  ['/calls', 'Calls log', ListChecks],
  ['/escalations', 'Escalations', AlertTriangle],
  ['/reports', 'Reports', BarChart3],
  ['/outbox', 'Outbox', Inbox],
  ['/about', 'About', Info],
]

export default function App() {
  const [cfg, setCfg] = useState(null)
  const [offline, setOffline] = useState(false)
  useEffect(() => {
    const load = () => api('/api/config').then((c) => { setCfg(c); setOffline(false) }).catch(() => setOffline(true))
    load()
    const t = setInterval(load, 30000)
    return () => clearInterval(t)
  }, [])

  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 flex h-screen w-56 shrink-0 flex-col bg-navy-900 text-navy-100">
        <div className="border-b border-white/10 px-5 py-4">
          <div className="flex items-center gap-2 text-lg font-semibold text-white">
            <PhoneCall size={20} /> ShiftCall
          </div>
          <div className="text-xs text-navy-100/70">{cfg?.company || 'Aqualine Industries'} · HR</div>
        </div>
        <nav className="flex-1 space-y-0.5 px-2 py-3">
          {NAV.map(([to, name, Icon]) => (
            <NavLink key={to} to={to} end={to === '/'}
              className={({ isActive }) => `flex items-center gap-2.5 rounded-md px-3 py-2 text-sm ${isActive ? 'bg-white/10 font-medium text-white' : 'hover:bg-white/5'}`}>
              <Icon size={16} /> {name}
            </NavLink>
          ))}
        </nav>
        <div className="border-t border-white/10 px-5 py-3 text-[11px] leading-relaxed text-navy-100/70">
          {offline ? <span className="text-rose-300">Backend not reachable</span> : cfg ? (
            <>
              <div>IST {cfg.now_ist.slice(11, 16)} · roster {cfg.roster_time}</div>
              <div>LLM: {cfg.llm} · STT: {cfg.stt}</div>
              <div>Calls: {cfg.call_mode}{cfg.twilio ? ' + Twilio' : ''} · Mail: {cfg.mail_mode}</div>
            </>
          ) : 'Connecting…'}
          <div className="mt-1 text-navy-100/50">Synthetic demo data</div>
        </div>
      </aside>
      <main className="min-w-0 flex-1 px-6 py-6">
        <Routes>
          <Route path="/" element={<Today cfg={cfg} />} />
          <Route path="/simulator" element={<Simulator cfg={cfg} />} />
          <Route path="/calls" element={<Calls />} />
          <Route path="/escalations" element={<Escalations />} />
          <Route path="/reports" element={<Reports cfg={cfg} />} />
          <Route path="/outbox" element={<Outbox />} />
          <Route path="/about" element={<About cfg={cfg} />} />
          <Route path="*" element={<Today cfg={cfg} />} />
        </Routes>
      </main>
    </div>
  )
}
