import { useEffect, useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import {
  Activity, BarChart3, Briefcase, ClipboardPaste, CalendarCheck, ClipboardList, FileText, LogOut, Mail, Menu, Moon, ScrollText,
  Settings, Sparkles, Sun, Users, OctagonAlert,
} from 'lucide-react'
import { api } from '../lib/api'
import { toggleTheme } from '../lib/theme'

const NAV = [
  { to: '/', label: 'Dashboard', icon: BarChart3, end: true },
  { to: '/jobs', label: 'LinkedIn Jobs', icon: Briefcase },
  { to: '/import-post', label: 'Import HR Post', icon: ClipboardPaste },
  { to: '/contacts', label: 'HR Contacts', icon: Users },
  { to: '/resumes', label: 'Resume Manager', icon: FileText },
  { to: '/emails', label: 'Email Manager', icon: Mail },
  { to: '/applications', label: 'Application History', icon: ClipboardList },
  { to: '/interviews', label: 'Interview Tracker', icon: CalendarCheck },
  { to: '/logs', label: 'Automation Logs', icon: ScrollText },
  { to: '/health', label: 'Integration Health', icon: Activity },
  { to: '/settings', label: 'Settings', icon: Settings },
]

export default function Layout({ onLogout }) {
  const [open, setOpen] = useState(false)
  const [dark, setDark] = useState(document.documentElement.classList.contains('dark'))
  const [status, setStatus] = useState(null)

  useEffect(() => {
    const load = () => api.get('/automation/status').then(setStatus).catch(() => {})
    load()
    const t = setInterval(load, 15000)
    window.addEventListener('jobpilot:status', load)
    return () => { clearInterval(t); window.removeEventListener('jobpilot:status', load) }
  }, [])

  return (
    <div className="flex min-h-screen">
      <aside className={`fixed inset-y-0 left-0 z-30 w-64 transform border-r border-slate-200 bg-white transition dark:border-slate-800 dark:bg-slate-900 lg:static lg:translate-x-0 ${open ? 'translate-x-0' : '-translate-x-full'}`}>
        <div className="flex h-16 items-center gap-2 border-b border-slate-200 px-5 dark:border-slate-800">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand-600 text-white"><Sparkles className="h-4 w-4" /></div>
          <div>
            <div className="font-semibold leading-tight">JobPilot AI</div>
            <div className="text-[11px] text-slate-500">Personal job search agent</div>
          </div>
        </div>
        <nav className="space-y-0.5 p-3">
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end} onClick={() => setOpen(false)}
              className={({ isActive }) => `flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition ${isActive
                ? 'bg-brand-50 text-brand-700 dark:bg-brand-500/10 dark:text-brand-400'
                : 'text-slate-600 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800'}`}>
              <Icon className="h-4 w-4" />{label}
            </NavLink>
          ))}
        </nav>
      </aside>
      {open && <div className="fixed inset-0 z-20 bg-slate-900/40 lg:hidden" onClick={() => setOpen(false)} />}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-10 flex h-16 items-center justify-between gap-3 border-b border-slate-200 bg-white/80 px-4 backdrop-blur dark:border-slate-800 dark:bg-slate-900/80 lg:px-8">
          <button className="rounded p-2 hover:bg-slate-100 dark:hover:bg-slate-800 lg:hidden" onClick={() => setOpen(true)}><Menu className="h-5 w-5" /></button>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            {status && (
              <>
                <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 font-medium ${status.running ? 'bg-blue-100 text-blue-700 dark:bg-blue-500/15 dark:text-blue-300'
                  : status.paused ? 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300' : 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300'}`}>
                  <span className={`h-1.5 w-1.5 rounded-full ${status.running ? 'animate-pulse bg-blue-500' : status.paused ? 'bg-amber-500' : 'bg-emerald-500'}`} />
                  {status.running ? 'Running' : status.paused ? 'Paused' : 'Active'}
                </span>
                <span className={`rounded-full px-2.5 py-1 font-medium ${status.email_mode === 'auto' ? 'bg-rose-100 text-rose-700 dark:bg-rose-500/15 dark:text-rose-300' : 'bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300'}`}>
                  {status.email_mode === 'auto' ? 'Auto-Send ON' : 'Review Mode'}
                </span>
                {status.dry_run && <span className="rounded-full bg-violet-100 px-2.5 py-1 font-medium text-violet-700 dark:bg-violet-500/15 dark:text-violet-300">Dry run</span>}
                {status.demo_mode && <span className="rounded-full bg-violet-100 px-2.5 py-1 font-medium text-violet-700 dark:bg-violet-500/15 dark:text-violet-300">Demo mode enabled</span>}
              </>
            )}
          </div>
          <div className="flex items-center gap-1">
            <button title="Toggle theme" className="rounded-lg p-2 hover:bg-slate-100 dark:hover:bg-slate-800" onClick={() => setDark(toggleTheme())}>
              {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
            <button title="Log out" className="rounded-lg p-2 hover:bg-slate-100 dark:hover:bg-slate-800" onClick={onLogout}><LogOut className="h-4 w-4" /></button>
          </div>
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 p-4 lg:p-8">
          {status?.sending_halted && <HaltBanner halted={status.sending_halted} />}
          <Outlet context={{ status }} />
        </main>
      </div>
    </div>
  )
}


function HaltBanner({ halted }) {
  const [busy, setBusy] = useState(false)
  const resume = async () => {
    if (!window.confirm('Resume email sending? Make sure the Gmail problem is fixed first.')) return
    setBusy(true)
    try { await api.post('/settings/sending/resume') } finally { setBusy(false); window.dispatchEvent(new Event('jobpilot:status')) }
  }
  return (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-rose-300 bg-rose-50 p-3 text-sm text-rose-800 dark:border-rose-500/40 dark:bg-rose-500/10 dark:text-rose-200">
      <div className="flex items-start gap-2"><OctagonAlert className="mt-0.5 h-4 w-4 shrink-0" />
        <div><b>Email sending stopped for safety.</b> {halted.reason}. No emails will be sent until you resume.</div></div>
      <button disabled={busy} onClick={resume} className="rounded-lg bg-rose-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-rose-700">Resume sending</button>
    </div>
  )
}
