import { lazy, Suspense, useEffect, useState } from 'react'
import { NavLink, Route, Routes } from 'react-router-dom'
import { Activity, AlertTriangle, BarChart3, Info, Inbox, ListChecks, Menu, PhoneCall, Radio, X } from 'lucide-react'
import { api } from './lib/api'
import Today from './pages/Today'

const Simulator = lazy(() => import('./pages/Simulator'))
const Calls = lazy(() => import('./pages/Calls'))
const Escalations = lazy(() => import('./pages/Escalations'))
const Reports = lazy(() => import('./pages/Reports'))
const Outbox = lazy(() => import('./pages/Outbox'))
const About = lazy(() => import('./pages/About'))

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
  const [menuOpen, setMenuOpen] = useState(false)
  useEffect(() => {
    const load = () => api('/api/config').then((c) => { setCfg(c); setOffline(false) }).catch(() => setOffline(true))
    load()
    const t = setInterval(load, 30000)
    return () => clearInterval(t)
  }, [])

  return (
    <div className="min-h-screen lg:flex">
      <a className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:rounded-md focus:bg-white focus:p-3" href="#main-content">Skip to content</a>
      <aside className="sticky top-0 z-20 flex min-w-0 shrink-0 flex-col bg-brand-950 text-brand-100 lg:h-dvh lg:w-[218px]">
        <div className="flex items-center gap-3 px-4 py-3 lg:px-5 lg:py-6">
          <div className="grid size-9 shrink-0 place-items-center rounded-xl bg-brand-300 text-brand-950"><PhoneCall size={18} aria-hidden="true" /></div>
          <div className="min-w-0">
            <div className="text-lg leading-tight font-bold tracking-tight text-white">ShiftCall</div>
            <div className="truncate text-xs text-slate-300">{cfg?.company || 'Aqualine Industries'}</div>
          </div>
          <button type="button" aria-controls="main-navigation" aria-expanded={menuOpen}
            className="btn ml-auto min-h-10 shrink-0 text-slate-100 hover:bg-white/10 lg:hidden"
            onClick={() => setMenuOpen(!menuOpen)}>
            {menuOpen ? <X size={17} aria-hidden="true" /> : <Menu size={17} aria-hidden="true" />} Menu
          </button>
        </div>
        <nav id="main-navigation" aria-label="Main navigation" className={`${menuOpen ? 'flex' : 'hidden'} min-w-0 flex-1 flex-wrap gap-1 border-t border-white/10 px-3 py-2 lg:flex lg:flex-col lg:flex-nowrap lg:py-4`}>
          {NAV.map(([to, name, Icon]) => (
            <NavLink key={to} to={to} end={to === '/'} onClick={() => setMenuOpen(false)}
              className={({ isActive }) => `flex min-h-10 shrink-0 items-center gap-2.5 rounded-lg px-3 py-2 text-sm whitespace-nowrap ${isActive ? 'bg-brand-300/20 font-semibold text-brand-100 ring-1 ring-inset ring-brand-300/35' : 'text-brand-100/80 hover:bg-white/5 hover:text-white'}`}>
              <Icon size={16} aria-hidden="true" /> {name}
            </NavLink>
          ))}
        </nav>
        <div className="hidden border-t border-white/10 px-5 py-4 text-xs text-slate-300 lg:block">
          <div className={`flex items-center gap-2 font-medium ${offline ? 'text-rose-300' : 'text-white'}`} role="status">
            <Radio size={15} aria-hidden="true" /> {offline ? 'Connection unavailable' : cfg ? 'Service connected' : 'Connecting…'}
          </div>
          <div className="mt-1.5">Synthetic staff data</div>
        </div>
      </aside>
      <main id="main-content" className="mx-auto w-full min-w-0 max-w-[1560px] flex-1 px-4 py-5 sm:px-6 lg:px-8 lg:py-8">
        {offline && <p role="alert" className="mb-4 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800 lg:hidden">Connection unavailable</p>}
        <Suspense fallback={<p role="status" className="text-sm text-slate-600">Loading page…</p>}>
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
        </Suspense>
      </main>
    </div>
  )
}
