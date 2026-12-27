import { useState } from 'react'
import { Link, useOutletContext } from 'react-router-dom'
import {
  AlertTriangle, Briefcase, CalendarCheck, ExternalLink, FileSpreadsheet, FileText, FlaskConical, MailCheck, MessageSquare,
  Pause, Play, PlayCircle, Send, Target, UserCheck,
} from 'lucide-react'
import { Badge, Button, Card, DemoBadge, Empty, PageHeader, ScoreBadge, Spinner, StatusBadge, fmtDate, label, useAsync, useToast } from '../components/ui'
import { api, downloadFile, openExternal, qs } from '../lib/api'
import AutomationFlow from '../components/AutomationFlow'

const METRICS = [
  ['jobs_discovered', 'LinkedIn jobs today', Briefcase, 'text-brand-600', (d) => (d.today.max_jobs_target ? `of max ${d.today.max_jobs_target}` : 'no daily limit')],
  ['eligible_jobs', 'Eligible (technical fit)', Target, 'text-emerald-600', (d) => `${d.today.matched_jobs} shortlisted`],
  ['recruiters_identified', 'Recruiters identified', UserCheck, 'text-sky-600'],
  ['hr_emails_collected', 'HR emails collected', UserCheck, 'text-green-600', (m) => `${m.hr_from_list || 0} from Hr.txt · ${m.verified_hr_emails || 0} mailbox-verified`],
  ['hr_not_found', 'HR email not found', AlertTriangle, 'text-slate-500', () => 'apply on LinkedIn'],
  ['resumes_generated', 'Resumes generated', FileText, 'text-violet-600'],
  ['emails_drafted', 'Emails drafted', MailCheck, 'text-amber-600', (d) => `${d.today.pending_emails} pending review`],
  ['emails_sent', 'Emails sent', Send, 'text-teal-600'],
  ['failed_emails', 'Emails failed / bounced', AlertTriangle, 'text-rose-600'],
  ['recruiter_replies', 'Recruiter replies', MessageSquare, 'text-orange-600'],
  ['interview_invitations', 'Interview invitations', CalendarCheck, 'text-blue-600'],
  ['failed_tasks', 'Automation errors today', AlertTriangle, 'text-rose-600'],
]

export default function Dashboard() {
  const toast = useToast()
  const { status } = useOutletContext()
  const [day, setDay] = useState('')
  const [includeDemo, setIncludeDemo] = useState(false)
  const { data, loading, reload } = useAsync(() => api.get(`/automation/dashboard${qs({ day, include_demo: includeDemo })}`), [day, includeDemo])
  const [busy, setBusy] = useState('')

  const act = async (key, fn, ok) => {
    setBusy(key)
    try { const r = await fn(); toast(typeof ok === 'function' ? ok(r) : ok, 'success'); setTimeout(reload, 1500) } catch (e) { toast(e.message, 'error') } finally { setBusy('') }
  }
  const run = (dry) => act(dry ? 'dry' : 'run', () => api.post('/automation/run', { dry_run: dry }),
    (r) => (r.started ? `Automation started${dry ? ' (dry run)' : ''}. Watch Automation Logs for progress.` : r.reason))

  const maxTrend = Math.max(1, ...(data?.trend || []).map((t) => t.discovered))

  return (
    <div>
      <PageHeader title="Dashboard Overview"
        subtitle={status ? `Daily run: ${status.schedule}${status.next_run ? ` · next ${fmtDate(status.next_run, true)}` : ''} · scheduler: ${status.scheduler_backend}` : ''}
        actions={<>
          <Button icon={PlayCircle} loading={busy === 'run'} onClick={() => run(false)} disabled={status?.running}>Run Now</Button>
          <Button variant="secondary" icon={FlaskConical} loading={busy === 'dry'} onClick={() => run(true)} disabled={status?.running}>Dry Run</Button>
          {status?.paused
            ? <Button variant="success" icon={Play} loading={busy === 'resume'} onClick={() => act('resume', () => api.post('/automation/resume'), 'Automation resumed')}>Resume Automation</Button>
            : <Button variant="secondary" icon={Pause} loading={busy === 'pause'} onClick={() => act('pause', () => api.post('/automation/pause'), 'Automation paused')}>Pause Automation</Button>}
          <Button variant="secondary" icon={Send} loading={busy === 'tg'} onClick={() => { if (window.confirm('Send a test email with the latest resume PDF to your own Gmail?')) act('tg', () => api.post('/integrations/gmail/test-email'), (r) => `Test email sent · Gmail id ${r.gmail_message_id}`) }}>Test Gmail</Button>
          <Link to="/health" className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200">Test HR Finder</Link>
          <Button variant="secondary" icon={ExternalLink} loading={busy === 'li'} onClick={() => act('li', () => api.post('/automation/open-linkedin'), (r) => `Opened ${r.opened.length} LinkedIn searches in ${r.browser}`)}>Open LinkedIn searches</Button>
          <Button variant="secondary" icon={FileSpreadsheet} onClick={() => downloadFile('/reports/excel', 'JobPilot_Report.xlsx').catch((e) => toast(e.message, 'error'))}>Export Excel</Button>
        </>} />

      <div className="overflow-x-auto"><AutomationFlow status={status} /></div>
      <div className="mb-4 flex flex-wrap items-center gap-3 text-sm">
        <input type="date" className="input w-auto" value={day} onChange={(e) => setDay(e.target.value)} />
        {day && <Button variant="ghost" size="sm" onClick={() => setDay('')}>Today</Button>}
        <label className="flex items-center gap-2 text-slate-600 dark:text-slate-400">
          <input type="checkbox" checked={includeDemo} onChange={(e) => setIncludeDemo(e.target.checked)} /> Include demo data
        </label>
      </div>

      {loading && !data ? <div className="flex justify-center py-20"><Spinner /></div> : data && (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
            {METRICS.map(([k, title, Icon, color, sub]) => (
              <div key={k} className="card p-4">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-medium text-slate-500">{title}</span>
                  <Icon className={`h-4 w-4 ${color}`} />
                </div>
                <div className="mt-2 text-2xl font-semibold tabular-nums">{data.today[k]}</div>
                {sub && <div className="text-[11px] text-slate-400">{sub(data)}</div>}
              </div>
            ))}
          </div>
          <Controls status={status} toast={toast} />

          <div className="mt-5 grid gap-5 lg:grid-cols-3">
            <Card title="Discovery trend (14 days)" className="lg:col-span-2">
              <div className="flex h-44 items-end gap-1.5">
                {data.trend.map((t) => (
                  <div key={t.date} className="group flex flex-1 flex-col items-center gap-1" title={`${t.date}: ${t.discovered} discovered, ${t.shortlisted} shortlisted`}>
                    <div className="relative flex w-full flex-1 items-end">
                      <div className="w-full rounded-t bg-brand-200 dark:bg-brand-500/30" style={{ height: `${(t.discovered / maxTrend) * 100}%` }} />
                      <div className="absolute bottom-0 w-full rounded-t bg-emerald-500" style={{ height: `${(t.shortlisted / maxTrend) * 100}%` }} />
                    </div>
                    <span className="text-[10px] text-slate-400">{t.date.slice(8)}</span>
                  </div>
                ))}
              </div>
              <div className="mt-3 flex gap-4 text-xs text-slate-500">
                <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm bg-brand-200 dark:bg-brand-500/30" />Discovered</span>
                <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-sm bg-emerald-500" />Shortlisted</span>
              </div>
            </Card>

            <Card title="Application pipeline">
              {Object.keys(data.status_breakdown).length === 0 ? <Empty title="No applications yet" /> : (
                <ul className="space-y-2">
                  {Object.entries(data.status_breakdown).sort((a, b) => b[1] - a[1]).map(([s, n]) => (
                    <li key={s} className="flex items-center justify-between"><StatusBadge status={s} /><span className="font-semibold tabular-nums">{n}</span></li>
                  ))}
                </ul>
              )}
              <div className="mt-4 grid grid-cols-2 gap-2 border-t border-slate-200 pt-3 text-xs dark:border-slate-800">
                <div>Total jobs: <b>{data.totals.jobs}</b></div>
                <div>Emails sent: <b>{data.totals.emails_sent}</b></div>
                <div>Interviews: <b>{data.totals.interviews}</b></div>
                <div>Offers: <b>{data.totals.offers}</b></div>
              </div>
            </Card>
          </div>

          <Card title={`Top matches · ${fmtDate(data.day)}`} className="mt-5" padded={false}>
            {data.top_matches.length === 0 ? (
              <Empty icon={Target} title="No shortlisted jobs for this day">Run the automation, or check Settings → Job Sources and make sure a master resume is uploaded.</Empty>
            ) : (
              <ul className="divide-y divide-slate-100 dark:divide-slate-800">
                {data.top_matches.map((j) => (
                  <li key={j.id} className="flex items-center justify-between gap-3 px-4 py-3">
                    <div className="min-w-0">
                      <div className="truncate font-medium">{j.title} {j.is_demo && <DemoBadge />}</div>
                      <div className="truncate text-xs text-slate-500">{j.company} · {j.location || 'Location not specified'}</div>
                    </div>
                    <div className="flex items-center gap-2">
                      <ScoreBadge score={j.score} />
                      <Button size="sm" variant="ghost" icon={ExternalLink} onClick={() => openExternal(j.apply_url)}>Open</Button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          {status?.last_run && (
            <Card title="Last automation run" className="mt-5">
              <div className="flex flex-wrap items-center gap-3 text-sm">
                <StatusBadge status={status.last_run.status} />
                <span>#{status.last_run.id} · {label(status.last_run.trigger)} · {fmtDate(status.last_run.started_at, true)}</span>
                {status.last_run.dry_run && <Badge tone="purple">Dry run</Badge>}
                {status.last_run.error && <span className="text-rose-600">{status.last_run.error}</span>}
              </div>
              {status.last_run.stats && (
                <div className="mt-3 flex flex-wrap gap-2 text-xs">
                  {Object.entries(status.last_run.stats).filter(([k]) => k !== 'sources').map(([k, v]) => <Badge key={k}>{label(k)}: {v}</Badge>)}
                </div>
              )}
            </Card>
          )}
        </>
      )}
    </div>
  )
}


function Controls({ status, toast }) {
  const [jobs, setJobs] = useState('')
  const [thr, setThr] = useState('')
  const [busy, setBusy] = useState(false)
  if (!status) return null
  const save = async (patch, msg) => {
    setBusy(true)
    try { await api.put('/settings', patch); toast(msg, 'success'); window.dispatchEvent(new Event('jobpilot:status')) } catch (e) { toast(e.message, 'error') } finally { setBusy(false) }
  }
  const disableAuto = async () => {
    setBusy(true)
    try { await api.post('/settings/auto-send/revoke'); toast('Auto email turned OFF. Review Mode active.', 'success'); window.dispatchEvent(new Event('jobpilot:status')) } catch (e) { toast(e.message, 'error') } finally { setBusy(false) }
  }
  return (
    <div className="card mt-4 flex flex-wrap items-end gap-4 p-4 text-sm">
      <div>
        <div className="mb-1 text-xs font-medium text-slate-500">Auto email</div>
        {status.auto_send_enabled
          ? <Button variant="danger" size="sm" loading={busy} onClick={disableAuto}>Turn OFF auto email</Button>
          : <Link to="/settings#email" className="inline-flex rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800">OFF (Review Mode) · enable in Settings</Link>}
      </div>
      <div>
        <div className="mb-1 text-xs font-medium text-slate-500">Daily job limit (0 = no limit)</div>
        <div className="flex gap-2">
          <input type="number" min="0" className="input w-20" placeholder={status.max_jobs_per_day || 'none'} value={jobs} onChange={(e) => setJobs(e.target.value)} />
          <Button size="sm" variant="secondary" disabled={!jobs || busy} onClick={() => save({ max_jobs_per_day: Number(jobs), max_shortlist_per_day: Number(jobs) }, 'Daily job limit saved').then(() => setJobs(''))}>Save</Button>
        </div>
      </div>
      <div>
        <div className="mb-1 text-xs font-medium text-slate-500">Match threshold %</div>
        <div className="flex gap-2">
          <input type="number" min="50" max="100" className="input w-20" placeholder={status.match_threshold} value={thr} onChange={(e) => setThr(e.target.value)} />
          <Button size="sm" variant="secondary" disabled={!thr || busy} onClick={() => save({ match_threshold: Number(thr) }, 'Match threshold saved').then(() => setThr(''))}>Save</Button>
        </div>
      </div>
      <div className="text-xs text-slate-500">Emails per day: <b>{status.daily_email_limit}</b> (change in Settings, up to 40)</div>
    </div>
  )
}
