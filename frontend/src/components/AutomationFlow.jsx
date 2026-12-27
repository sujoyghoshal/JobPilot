import { useEffect, useRef, useState } from 'react'
import { Bot, Check, FileSpreadsheet, FileUser, Filter, Linkedin, Mail, MessageSquareReply, Send, UserSearch, Volume2, VolumeX, FileText, PenLine } from 'lucide-react'
import { api } from '../lib/api'
import { sentenceFor, setVoiceEnabled, speak, voiceEnabled } from '../lib/voice'
import AssistantBar from './AssistantBar'

// Node positions are percentages of the panel (x, y).
const NODES = [
  { id: 'linkedin', label: 'LinkedIn alerts', icon: Linkedin, x: 8, y: 26, step: 'discovery', stat: (s) => s.sources?.linkedin_alerts, unit: 'found' },
  { id: 'gmail', label: 'Gmail inbox', icon: Mail, x: 8, y: 74, step: 'discovery', stat: (s) => s.discovered, unit: 'read' },
  { id: 'hrtxt', label: 'Hr.txt list', icon: FileText, x: 8, y: 50, step: 'hr_list', stat: (s) => s.hr_list ?? 0, unit: 'from your list' },
  { id: 'filter', label: 'India · 2 yrs exp', icon: Filter, x: 27, y: 50, step: 'discovery', stat: (s) => s.new_jobs, unit: 'new jobs' },
  { id: 'ai', label: 'AI Agent', icon: Bot, x: 47, y: 50, step: 'matching', big: true, stat: (s) => s.shortlisted, unit: 'tech fits' },
  { id: 'hr', label: 'HR email finder', icon: UserSearch, x: 67, y: 18, step: 'contacts', stat: (s) => s.contacts_found, unit: 'HR found' },
  { id: 'resume', label: 'Resume builder', icon: FileUser, x: 67, y: 50, step: 'resumes', stat: (s) => s.resumes, unit: 'resumes' },
  { id: 'email', label: 'Email sender', icon: Send, x: 67, y: 82, step: 'emails', stat: (s) => (s.sent || 0) + (s.drafts || 0), unit: 'emails' },
  { id: 'custommail', label: 'Custom_Mail', icon: PenLine, x: 47, y: 86, step: 'emails', stat: () => '✓', unit: 'your template' },
  { id: 'replies', label: 'Reply tracker', icon: MessageSquareReply, x: 89, y: 32, step: 'replies', stat: (s) => s.replies, unit: 'replies' },
  { id: 'reports', label: 'Excel + Sheet', icon: FileSpreadsheet, x: 89, y: 70, step: 'reports' },
]
const EDGES = [['linkedin', 'filter'], ['gmail', 'filter'], ['hrtxt', 'filter'], ['custommail', 'email'], ['filter', 'ai'], ['ai', 'hr'], ['ai', 'resume'], ['ai', 'email'],
  ['hr', 'email'], ['resume', 'email'], ['email', 'replies'], ['email', 'reports']]
const ORDER = ['hr_list', 'hiring_posts', 'discovery', 'matching', 'shortlist', 'contacts', 'resumes', 'emails', 'replies', 'reports']
const byId = Object.fromEntries(NODES.map((n) => [n.id, n]))

function nodeState(node, run, doneSteps, running) {
  const step = node.id === 'ai' ? ['matching', 'shortlist'] : [node.step]
  if (step.every((s) => doneSteps.has(s))) return 'done'
  if (!running) return run ? 'done' : 'idle'
  // Logs are written when a step finishes, so the running step is the first one without logs.
  const current = ORDER.find((s) => !doneSteps.has(s))
  return step.includes(current) ? 'active' : 'idle'
}

export default function AutomationFlow({ status: outer }) {
  const [status, setStatus] = useState(outer)
  const [logs, setLogs] = useState([])
  const [name, setName] = useState('')
  const seen = useRef(new Set())
  const spoken = useRef(null) // ids already announced (null until the first load, which stays silent)
  const nameRef = useRef('')
  const [voiceOn, setVoiceOn] = useState(voiceEnabled())
  nameRef.current = name

  const announce = async (list) => {
    if (spoken.current === null) { spoken.current = new Set(list.map((l) => l.id)); return }
    const fresh = list.filter((l) => !spoken.current.has(l.id)).sort((a, b) => a.id - b.id)
    for (const l of fresh) {
      spoken.current.add(l.id)
      let extra = {}
      if (l.step === 'shortlist') {
        try {
          const d = new Date(), today = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
          const r = await api.get(`/jobs?shortlisted=true&limit=50&date_from=${today}`)
          extra.companies = [...new Set((r.items || []).sort((a, b) => (b.match?.score || 0) - (a.match?.score || 0)).map((j) => j.company))]
        } catch { /* ignore */ }
      }
      speak(sentenceFor(l, nameRef.current, extra))
    }
  }

  useEffect(() => { api.get('/profile').then((p) => setName((p.full_name || '').split(' ')[0])).catch(() => {}) }, [])
  useEffect(() => { if (outer) setStatus(outer) }, [outer])

  const running = !!status?.running
  const run = status?.last_run
  useEffect(() => {
    let stop = false
    const tick = async () => {
      try {
        const s = await api.get('/automation/status')
        if (stop) return
        setStatus(s)
        if (s.last_run) {
          const list = await api.get(`/automation/logs?run_id=${s.last_run.id}&limit=40`)
          if (stop) return
          setLogs(list)
          announce(list)
        }
      } catch { /* ignore */ }
    }
    tick()
    const t = setInterval(tick, running ? 2500 : 12000)
    return () => { stop = true; clearInterval(t) }
  }, [running])

  const doneSteps = new Set(logs.map((l) => l.step))
  if (run && run.status !== 'running') ORDER.forEach((s) => doneSteps.add(s))
  const stats = run?.stats || {}
  const states = Object.fromEntries(NODES.map((n) => [n.id, nodeState(n, run, doneSteps, running)]))

  return (
    <div className="mb-5 overflow-hidden rounded-2xl border border-sky-900/60 bg-[#06122b] text-slate-200 shadow-xl">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-sky-900/50 px-5 py-3">
        <div>
          <div className="text-base font-semibold text-white">{name ? `${name}'s` : 'Your'} Job Automation</div>
          <div className="text-xs text-sky-300/70">LinkedIn → AI matching → tailored resume → HR email · scans every hour 08:30–22:30 IST</div>
        </div>
        <div className="flex items-center gap-2 text-xs">
          <span className={`inline-flex items-center gap-2 rounded-full px-3 py-1 font-medium ${running ? 'bg-emerald-500/15 text-emerald-300' : status?.paused ? 'bg-amber-500/15 text-amber-300' : 'bg-sky-500/15 text-sky-300'}`}>
            <span className="relative flex h-2.5 w-2.5">
              <span className={`absolute inline-flex h-full w-full animate-ping rounded-full opacity-75 ${running ? 'bg-emerald-400' : status?.paused ? 'bg-amber-400' : 'bg-sky-400'}`} />
              <span className={`relative inline-flex h-2.5 w-2.5 rounded-full ${running ? 'bg-emerald-400' : status?.paused ? 'bg-amber-400' : 'bg-sky-400'}`} />
            </span>
            {running ? 'LIVE · running now' : status?.paused ? 'Paused' : 'Active · waiting for next scan'}
          </span>
          <button onClick={() => { const on = !voiceOn; setVoiceOn(on); setVoiceEnabled(on); if (on) speak(`Hi ${name || 'there'}, voice updates are on. I will tell you about every step of your job search.`, { force: true }) }}
            title={voiceOn ? 'Voice updates on (click to mute)' : 'Voice updates off (click to turn on)'}
            className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 font-medium ${voiceOn ? 'bg-violet-500/20 text-violet-200' : 'bg-slate-700/50 text-slate-400'}`}>
            {voiceOn ? <Volume2 className="h-3.5 w-3.5" /> : <VolumeX className="h-3.5 w-3.5" />}{voiceOn ? 'Voice on' : 'Voice off'}
          </button>
          {voiceOn && <button onClick={() => speak(`Hi ${name || 'there'}, this is your job assistant. ${run?.stats?.shortlisted ? run.stats.shortlisted + ' technical jobs match your profile today.' : ''}`, { force: true })}
            className="rounded-full bg-white/5 px-3 py-1 text-slate-300 hover:bg-white/10">Test voice</button>}
          {run && !running && <span className="rounded-full bg-emerald-500/15 px-3 py-1 text-emerald-300">Last run: {run.status} · {new Date(run.finished_at || run.started_at).toLocaleTimeString()}</span>}
        </div>
      </div>

      <AssistantBar name={name} status={status} onChanged={() => { seen.current = new Set(); setLogs([]); api.get('/automation/status').then(setStatus).catch(() => {}) }} />
      <div className="grid gap-0 lg:grid-cols-[1fr_320px]">
        <div className="relative h-[340px] min-w-[640px] overflow-hidden"
          style={{ backgroundImage: 'radial-gradient(circle at 47% 50%, rgba(56,189,248,0.12), transparent 55%), linear-gradient(rgba(56,189,248,0.05) 1px, transparent 1px), linear-gradient(90deg, rgba(56,189,248,0.05) 1px, transparent 1px)', backgroundSize: 'auto, 28px 28px, 28px 28px' }}>
          <svg className="absolute inset-0 h-full w-full" viewBox="0 0 100 100" preserveAspectRatio="none">
            {EDGES.map(([a, b]) => {
              const A = byId[a], B = byId[b]
              const lit = states[b] === 'done' || states[b] === 'active'
              const mx = (A.x + B.x) / 2
              const d = `M ${A.x} ${A.y} C ${mx} ${A.y}, ${mx} ${B.y}, ${B.x} ${B.y}`
              return (
                <g key={a + b}>
                  <path d={d} fill="none" stroke="rgba(56,189,248,0.18)" strokeWidth="2" vectorEffect="non-scaling-stroke" />
                  <path d={d} fill="none" stroke={lit ? (states[b] === 'active' ? '#34d399' : '#38bdf8') : 'rgba(148,163,184,0.35)'}
                    strokeWidth="2" strokeDasharray="6 8" vectorEffect="non-scaling-stroke"
                    className={running || lit ? 'jp-flow' : ''} style={{ filter: lit ? 'drop-shadow(0 0 3px #38bdf8)' : 'none' }} />
                </g>
              )
            })}
          </svg>
          {NODES.map((n) => <Node key={n.id} n={n} state={states[n.id]} value={n.stat ? n.stat(stats) : undefined} />)}
        </div>

        <div className="border-t border-sky-900/50 lg:border-l lg:border-t-0">
          <div className="flex items-center justify-between px-4 py-2 text-xs font-semibold uppercase tracking-wide text-sky-300/80">
            Live log {running && <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-400" />}
          </div>
          <ul className="h-[300px] space-y-1.5 overflow-y-auto px-4 pb-4 font-mono text-[11px]">
            {logs.length === 0 && <li className="text-slate-500">No activity yet. Click Run Now.</li>}
            {logs.map((l) => {
              const fresh = !seen.current.has(l.id)
              seen.current.add(l.id)
              return (
                <li key={l.id} className={`rounded border-l-2 bg-white/[0.03] px-2 py-1 ${fresh ? 'jp-fade' : ''} ${l.level === 'ERROR' ? 'border-rose-400 text-rose-300' : l.level === 'WARNING' ? 'border-amber-400 text-amber-200' : 'border-emerald-400 text-slate-300'}`}>
                  <span className="text-slate-500">{new Date(l.created_at + (l.created_at.endsWith('Z') ? '' : 'Z')).toLocaleTimeString()}</span>{' '}
                  <span className="text-sky-300">{l.step}</span> {l.message}
                </li>
              )
            })}
          </ul>
        </div>
      </div>
    </div>
  )
}

function Node({ n, state, value }) {
  const Icon = n.icon
  const size = n.big ? 'h-20 w-20' : 'h-14 w-14'
  const tone = state === 'active' ? 'border-emerald-400 text-emerald-300 shadow-[0_0_24px_rgba(52,211,153,0.55)]'
    : state === 'done' ? 'border-sky-400 text-sky-200 shadow-[0_0_18px_rgba(56,189,248,0.45)]'
      : 'border-sky-800 text-sky-400/60'
  return (
    <div className="absolute flex -translate-x-1/2 -translate-y-1/2 flex-col items-center" style={{ left: `${n.x}%`, top: `${n.y}%` }}>
      <div className={`relative flex ${size} items-center justify-center rounded-xl border-2 bg-[#0b1d3f] transition ${tone} ${state === 'active' ? 'jp-pulse' : ''}`}>
        {state === 'active' && <span className="absolute -inset-1.5 animate-spin rounded-2xl border-2 border-transparent border-t-emerald-400 border-r-emerald-400" />}
        {n.big ? <div className="text-center leading-none"><Icon className="mx-auto mb-1 h-6 w-6" /><span className="text-[10px] font-bold tracking-wider">AI AGENT</span></div> : <Icon className="h-6 w-6" />}
        {state === 'done' && <span className="absolute -right-1.5 -top-1.5 flex h-4 w-4 items-center justify-center rounded-full bg-emerald-500 text-white"><Check className="h-3 w-3" /></span>}
      </div>
      <div className="mt-1.5 whitespace-nowrap text-center text-[11px] font-medium text-slate-300">{n.label}</div>
      {value !== undefined && value !== null && <div className="text-[11px] tabular-nums text-sky-300">{value} {n.unit}</div>}
    </div>
  )
}
