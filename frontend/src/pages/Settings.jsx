import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { AlertTriangle, Database, Download, Link2, Plus, RotateCcw, Save, ShieldAlert, ShieldCheck, Trash2, Unlink } from 'lucide-react'
import { Badge, Button, Card, Field, PageHeader, Spinner, useAsync, useToast } from '../components/ui'
import { api, downloadFile } from '../lib/api'

const TABS = ['Profile', 'Matching & Automation', 'Email', 'Job Sources', 'Integrations', 'Data']
const lines = (arr) => (arr || []).join('\n')
const toList = (s) => s.split('\n').map((x) => x.trim()).filter(Boolean)

export default function SettingsPage() {
  const [tab, setTab] = useState(window.location.hash === '#email' ? 'Email' : TABS[0])
  const [params] = useSearchParams()
  const toast = useToast()
  useEffect(() => {
    if (params.get('google') === 'connected') { setTab('Integrations'); toast('Google account connected', 'success') }
    if (params.get('google') === 'error') { setTab('Integrations'); toast('Google connection failed. See Automation Logs.', 'error') }
  }, [params, toast])
  const settings = useAsync(() => api.get('/settings'), [])

  const saveSettings = async (patch, msg = 'Settings saved') => {
    try { await api.put('/settings', patch); toast(msg, 'success'); settings.reload() } catch (e) { toast(e.message, 'error') }
  }

  return (
    <div>
      <PageHeader title="Settings" />
      <div className="mb-5 flex flex-wrap gap-1 border-b border-slate-200 dark:border-slate-800">
        {TABS.map((t) => (
          <button key={t} onClick={() => setTab(t)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium ${tab === t ? 'border-brand-600 text-brand-700 dark:text-brand-400' : 'border-transparent text-slate-500 hover:text-slate-700'}`}>{t}</button>
        ))}
      </div>
      {tab === 'Profile' && <ProfileTab />}
      {settings.loading && !settings.data ? <Spinner /> : settings.data && (
        <>
          {tab === 'Matching & Automation' && <MatchingTab s={settings.data.settings} save={saveSettings} />}
          {tab === 'Email' && <EmailTab s={settings.data.settings} phrase={settings.data.auto_send_phrase} save={saveSettings} reload={settings.reload} />}
          {tab === 'Job Sources' && <SourcesTab s={settings.data.settings} save={saveSettings} />}
          {tab === 'Integrations' && <IntegrationsTab s={settings.data.settings} save={saveSettings} />}
          {tab === 'Data' && <DataTab />}
        </>
      )}
    </div>
  )
}

function ProfileTab() {
  const toast = useToast()
  const { data, loading, reload } = useAsync(() => api.get('/profile'), [])
  const [p, setP] = useState(null)
  useEffect(() => { if (data) setP({ ...data, roles: lines(data.target_roles), locs: lines(data.preferred_locations), prio: lines(data.priority_companies) }) }, [data])
  if (loading || !p) return <Spinner />
  const set = (k) => (e) => setP({ ...p, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })
  const setJob = (i, k, v) => setP({ ...p, employment_history: p.employment_history.map((j, idx) => (idx === i ? { ...j, [k]: v } : j)) })
  const save = async () => {
    try {
      await api.put('/profile', {
        full_name: p.full_name, email: p.email, phone: p.phone, linkedin_url: p.linkedin_url, github_url: p.github_url,
        current_company: p.current_company, current_designation: p.current_designation,
        employment_history: p.employment_history.map((j) => ({ ...j, end: j.end || null })),
        target_exp_min: Number(p.target_exp_min), target_exp_max: Number(p.target_exp_max), expected_ctc_lpa: Number(p.expected_ctc_lpa),
        accept_all_india: p.accept_all_india, notice_period_days: Number(p.notice_period_days),
        target_roles: toList(p.roles), preferred_locations: toList(p.locs), priority_companies: toList(p.prio),
      })
      toast('Profile saved', 'success')
      reload()
    } catch (e) { toast(e.message, 'error') }
  }
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Card title="Personal details (used on resumes and emails)">
        <div className="grid grid-cols-2 gap-3">
          {[['full_name', 'Full name'], ['email', 'Email'], ['phone', 'Phone'], ['linkedin_url', 'LinkedIn URL'], ['github_url', 'GitHub URL'],
            ['current_company', 'Current company'], ['current_designation', 'Current designation']].map(([k, l]) => (
            <Field key={k} label={l}><input className="input" value={p[k] || ''} onChange={set(k)} /></Field>
          ))}
          <Field label="Notice period (days)"><input type="number" className="input" value={p.notice_period_days} onChange={set('notice_period_days')} /></Field>
        </div>
      </Card>
      <Card title={`Employment history · total ${p.experience_label}`}
        actions={<Button size="sm" variant="ghost" icon={Plus} onClick={() => setP({ ...p, employment_history: [...p.employment_history, { company: '', title: '', start: '', end: '' }] })}>Add</Button>}>
        <p className="mb-3 text-xs text-slate-500">Experience is calculated from these dates (overlaps merged). Leave the end date empty for your current job.</p>
        {p.employment_history.length === 0 && <p className="text-sm text-amber-600">Add your Capgemini start date so your experience is calculated accurately.</p>}
        <div className="space-y-2">
          {p.employment_history.map((j, i) => (
            <div key={i} className="grid grid-cols-12 items-end gap-2 rounded-lg border border-slate-200 p-3 dark:border-slate-800">
              <div className="col-span-6"><Field label="Company"><input className="input" value={j.company} onChange={(e) => setJob(i, 'company', e.target.value)} /></Field></div>
              <div className="col-span-6"><Field label="Title"><input className="input" value={j.title || ''} onChange={(e) => setJob(i, 'title', e.target.value)} /></Field></div>
              <div className="col-span-4"><Field label="Start"><input type="date" className="input" value={j.start || ''} onChange={(e) => setJob(i, 'start', e.target.value)} /></Field></div>
              <div className="col-span-4"><Field label="End (empty = present)"><input type="date" className="input" value={j.end || ''} onChange={(e) => setJob(i, 'end', e.target.value)} /></Field></div>
              <label className="col-span-3 flex items-center gap-1.5 pb-2.5 text-xs" title="Exclude from total, e.g. an internship"><input type="checkbox" checked={!!j.exclude} onChange={(e) => setJob(i, 'exclude', e.target.checked)} />Exclude</label>
              <div className="col-span-1 pb-1"><Button size="sm" variant="ghost" icon={Trash2} onClick={() => setP({ ...p, employment_history: p.employment_history.filter((_, idx) => idx !== i) })} /></div>
            </div>
          ))}
        </div>
      </Card>
      <Card title="Job preferences">
        <div className="grid grid-cols-3 gap-3">
          <Field label="Min experience (yrs)"><input type="number" step="0.5" className="input" value={p.target_exp_min} onChange={set('target_exp_min')} /></Field>
          <Field label="Max experience (yrs)"><input type="number" step="0.5" className="input" value={p.target_exp_max} onChange={set('target_exp_max')} /></Field>
          <Field label="Expected CTC (LPA)"><input type="number" step="0.5" className="input" value={p.expected_ctc_lpa} onChange={set('expected_ctc_lpa')} /></Field>
        </div>
        <label className="mt-3 flex items-center gap-2 text-sm"><input type="checkbox" checked={p.accept_all_india} onChange={set('accept_all_india')} /> Accept all Indian cities (preferred cities score higher)</label>
        <div className="mt-3"><Field label="Preferred locations (one per line)"><textarea className="input h-32" value={p.locs} onChange={set('locs')} /></Field></div>
      </Card>
      <Card title="Target roles & priority companies">
        <div className="grid grid-cols-2 gap-3">
          <Field label="Target roles (one per line)"><textarea className="input h-64" value={p.roles} onChange={set('roles')} /></Field>
          <Field label="Priority companies / MNCs (one per line)" hint="Listed first in daily shortlists"><textarea className="input h-64" value={p.prio} onChange={set('prio')} /></Field>
        </div>
      </Card>
      <div className="lg:col-span-2"><Button icon={Save} onClick={save}>Save profile</Button></div>
    </div>
  )
}

function MatchingTab({ s, save }) {
  const [v, setV] = useState({ match_threshold: s.match_threshold, posting_window_hours: s.posting_window_hours, max_jobs_per_day: s.max_jobs_per_day, max_shortlist_per_day: s.max_shortlist_per_day, dry_run: s.dry_run })
  return (
    <Card title="Matching & automation">
      <div className="grid max-w-3xl grid-cols-4 gap-3">
        <Field label="Daily job limit (0 = no limit)" hint="Best jobs are kept when there are more"><input type="number" min="0" className="input" value={v.max_jobs_per_day} onChange={(e) => setV({ ...v, max_jobs_per_day: Number(e.target.value) })} /></Field>
        <Field label="Shortlist threshold (%)"><input type="number" className="input" value={v.match_threshold} onChange={(e) => setV({ ...v, match_threshold: Number(e.target.value) })} /></Field>
        <Field label="Posting window (hours)"><input type="number" className="input" value={v.posting_window_hours} onChange={(e) => setV({ ...v, posting_window_hours: Number(e.target.value) })} /></Field>
        <Field label="Max shortlist per day (0 = no limit)"><input type="number" min="0" className="input" value={v.max_shortlist_per_day} onChange={(e) => setV({ ...v, max_shortlist_per_day: Number(e.target.value) })} /></Field>
      </div>
      <label className="mt-4 flex items-center gap-2 text-sm"><input type="checkbox" checked={v.dry_run} onChange={(e) => setV({ ...v, dry_run: e.target.checked })} />
        Dry-run mode for all runs (no Gmail drafts, no sending, no Sheets writes)</label>
      <p className="mt-3 max-w-2xl text-xs text-slate-500">Score weights are fixed and transparent: technical skills 40, experience 25, role/domain 20, location 10, salary 5. An undisclosed salary gets a neutral 2.5 and is never estimated.</p>
      <Button className="mt-4" icon={Save} onClick={() => save(v)}>Save</Button>
    </Card>
  )
}

function EmailTab({ s, phrase, save, reload }) {
  const toast = useToast()
  const e = s.email
  const [v, setV] = useState({ daily_limit: e.daily_limit, auto_send_min_score: e.auto_send_min_score, auto_send_require_verified_contact: e.auto_send_require_verified_contact, follow_up_days: e.follow_up_days, recruiter_cooldown_days: e.recruiter_cooldown_days })
  const [typed, setTyped] = useState('')
  const authorize = async () => {
    try { await api.post('/settings/auto-send/authorize', { confirmation_phrase: typed }); toast('Auto-send authorized', 'success'); setTyped(''); reload() } catch (err) { toast(err.message, 'error') }
  }
  const revoke = async () => { await api.post('/settings/auto-send/revoke'); toast('Back to Review Mode', 'success'); reload() }
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Card title="Sending rules">
        <div className="grid grid-cols-2 gap-3">
          <Field label="Daily email limit (max 40)" hint="Start with 10; counts emails actually sent today (IST)"><input type="number" min="0" max="40" className="input" value={v.daily_limit} onChange={(x) => setV({ ...v, daily_limit: Number(x.target.value) })} /></Field>
          <Field label="Do not email same recruiter again for (days)"><input type="number" min="0" className="input" value={v.recruiter_cooldown_days} onChange={(x) => setV({ ...v, recruiter_cooldown_days: Number(x.target.value) })} /></Field>
          <Field label="Follow-up reminder / no-response after (days)"><input type="number" className="input" value={v.follow_up_days} onChange={(x) => setV({ ...v, follow_up_days: Number(x.target.value) })} /></Field>
          <Field label="Auto-send: minimum match score"><input type="number" className="input" value={v.auto_send_min_score} onChange={(x) => setV({ ...v, auto_send_min_score: Number(x.target.value) })} /></Field>
        </div>
        <label className="mt-3 flex items-center gap-2 text-sm"><input type="checkbox" checked={v.auto_send_require_verified_contact} onChange={(x) => setV({ ...v, auto_send_require_verified_contact: x.target.checked })} />
          Auto-send only to <b>verified</b> contacts (company domain + MX record)</label>
        <Button className="mt-4" icon={Save} onClick={() => save({ email: v })}>Save rules</Button>
      </Card>
      <Card title="Mode">
        {e.auto_send_enabled ? (
          <div className="space-y-3">
            <div className="flex items-center gap-2 text-rose-600"><ShieldAlert className="h-5 w-5" /><b>Auto-Send Mode is ON</b></div>
            <p className="text-sm text-slate-600 dark:text-slate-400">Authorized {new Date(e.auto_send_authorized_at).toLocaleString()}. Jobs scoring ≥ {e.auto_send_min_score}% with {e.auto_send_require_verified_contact ? 'verified' : 'any'} contacts are sent automatically, up to {e.daily_limit} per day. Everything else stays a draft.</p>
            <Button variant="danger" onClick={revoke}>Turn off: return to Review Mode</Button>
          </div>
        ) : (
          <div className="space-y-3">
            <div className="flex items-center gap-2 text-emerald-600"><ShieldCheck className="h-5 w-5" /><b>Review Mode (default)</b></div>
            <p className="text-sm text-slate-600 dark:text-slate-400">Emails are prepared as Gmail drafts. Nothing is sent until you click Send.</p>
            <div className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm dark:border-amber-700 dark:bg-amber-500/10">
              <div className="mb-2 flex items-center gap-2 font-medium"><AlertTriangle className="h-4 w-4" />Enable Auto-Send</div>
              <p className="mb-2 text-xs">To let JobPilot send emails from your Gmail without asking each time, type this exactly:</p>
              <code className="mb-2 block select-all rounded bg-white px-2 py-1 text-xs dark:bg-slate-900">{phrase}</code>
              <input className="input" value={typed} onChange={(x) => setTyped(x.target.value)} placeholder="Type the phrase" />
              <Button className="mt-2" variant="danger" disabled={typed !== phrase} onClick={authorize}>Authorize Auto-Send</Button>
            </div>
          </div>
        )}
      </Card>
    </div>
  )
}

function SourcesTab({ s, save }) {
  const src = s.sources
  const [v, setV] = useState({
    greenhouse: lines(src.greenhouse_boards), lever: lines(src.lever_companies), ashby: lines(src.ashby_boards),
    careers: lines(src.career_pages), rss: lines((src.rss_feeds || []).map((f) => (typeof f === 'string' ? f : f.url))),
    alerts: src.gmail_alerts, adzuna: src.adzuna.enabled, adzunaQ: lines(src.adzuna.queries), linkedinOnly: !!src.linkedin_only,
  })
  const area = (k, l, hint) => <Field label={l} hint={hint}><textarea className="input h-32 font-mono text-xs" value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })} /></Field>
  return (
    <Card title="Permitted job sources">
      <label className="mb-3 flex max-w-3xl items-start gap-2 rounded-lg border border-brand-200 bg-brand-50 p-3 text-sm dark:border-brand-500/30 dark:bg-brand-500/10">
        <input type="checkbox" className="mt-1" checked={v.linkedinOnly} onChange={(e) => setV({ ...v, linkedinOnly: e.target.checked })} />
        <span><b>LinkedIn only</b> (recommended for you): jobs come only from LinkedIn job-alert emails in your Gmail. JobPilot never logs in to
          LinkedIn and never opens linkedin.com pages (LinkedIn does not allow bots). Set alerts on LinkedIn: Jobs → search → "Set alert", India, daily.
          When this is on, the other sources below are ignored.</span>
      </label>
      <p className="mb-4 max-w-3xl text-sm text-slate-500">Only public APIs, your own Gmail job-alert emails, and official career pages that allow automated access (robots.txt is checked). CAPTCHAs, logins and rate limits are never bypassed. A source that refuses access is skipped for that run.</p>
      <div className="grid gap-4 md:grid-cols-3">
        {area('greenhouse', 'Greenhouse board tokens', 'boards.greenhouse.io/<token>')}
        {area('lever', 'Lever company sites', 'jobs.lever.co/<site>')}
        {area('ashby', 'Ashby job boards', 'jobs.ashbyhq.com/<board>')}
        {area('careers', 'Official career page URLs', 'Pages with schema.org JobPosting data')}
        {area('rss', 'RSS / Atom job feeds', 'Feeds you are permitted to use')}
        {area('adzunaQ', 'Adzuna search queries', 'Needs ADZUNA_APP_ID/KEY in .env')}
      </div>
      <div className="mt-4 flex flex-wrap gap-5 text-sm">
        {['linkedin', 'naukri', 'indeed'].map((k) => (
          <label key={k} className="flex items-center gap-2"><input type="checkbox" checked={!!v.alerts[k]} onChange={(e) => setV({ ...v, alerts: { ...v.alerts, [k]: e.target.checked } })} />
            Read {k[0].toUpperCase() + k.slice(1)} job-alert emails</label>
        ))}
        <label className="flex items-center gap-2"><input type="checkbox" checked={v.adzuna} onChange={(e) => setV({ ...v, adzuna: e.target.checked })} />Adzuna API</label>
      </div>
      <Button className="mt-4" icon={Save} onClick={() => save({ sources: {
        greenhouse_boards: toList(v.greenhouse), lever_companies: toList(v.lever), ashby_boards: toList(v.ashby), career_pages: toList(v.careers),
        rss_feeds: toList(v.rss), gmail_alerts: v.alerts, linkedin_only: v.linkedinOnly, adzuna: { enabled: v.adzuna, queries: toList(v.adzunaQ) } } })}>Save sources</Button>
    </Card>
  )
}

function IntegrationsTab({ s, save }) {
  const toast = useToast()
  const g = useAsync(() => api.get('/google/status'), [])
  const ai = useAsync(() => api.get('/ai/status'), [])
  const connect = async () => {
    try { const { auth_url } = await api.post('/google/connect'); window.location.href = auth_url } catch (e) { toast(e.message, 'error') }
  }
  const sync = async () => {
    try { const r = await api.post('/reports/sheets'); toast(`Sheet updated: ${r.rows} rows`, 'success'); window.open(r.url, '_blank', 'noopener') } catch (e) { toast(e.message, 'error') }
  }
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Card title="Google (Gmail + Sheets)">
        {g.loading ? <Spinner /> : g.data && (
          <div className="space-y-3 text-sm">
            {!g.data.client_configured && <p className="text-amber-600">GOOGLE_CLIENT_SECRETS_FILE is not configured. See README → Google Cloud setup.</p>}
            {g.data.connected ? (
              <>
                <div className="flex items-center gap-2"><Badge tone="green">Connected</Badge><span>{g.data.account_email}</span></div>
                <p className="text-xs text-slate-500">OAuth tokens are encrypted at rest. Scopes: Gmail read (alerts & replies), compose, send, Sheets.</p>
                <Button variant="secondary" icon={Unlink} onClick={async () => { await api.post('/google/disconnect'); g.reload() }}>Disconnect</Button>
              </>
            ) : <Button icon={Link2} onClick={connect} disabled={!g.data.client_configured}>Connect Google account</Button>}
          </div>
        )}
        <div className="mt-5 border-t border-slate-200 pt-4 dark:border-slate-800">
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={s.reports.google_sheets_enabled}
            onChange={(e) => save({ reports: { google_sheets_enabled: e.target.checked } })} /> Update the Google Sheet after each daily run</label>
          <Button className="mt-3" variant="secondary" onClick={sync} disabled={!g.data?.connected}>Sync today's sheet now</Button>
        </div>
      </Card>
      <Card title="AI provider">
        {ai.loading ? <Spinner /> : ai.data && (
          <dl className="space-y-2 text-sm">
            <div className="flex justify-between"><dt>Provider</dt><dd><Badge>{ai.data.provider}</Badge></dd></div>
            <div className="flex justify-between"><dt>Ollama model</dt><dd>{ai.data.ollama_model}</dd></div>
            <div className="flex justify-between"><dt>Ollama reachable</dt><dd><Badge tone={ai.data.ollama_reachable ? 'green' : 'red'}>{ai.data.ollama_reachable ? 'Yes' : 'No'}</Badge></dd></div>
            {ai.data.ollama_models && <div className="text-xs text-slate-500">Installed: {ai.data.ollama_models.join(', ') || 'none'}</div>}
            <div className="flex justify-between"><dt>Gemini configured</dt><dd><Badge tone={ai.data.gemini_configured ? 'green' : 'gray'}>{ai.data.gemini_configured ? 'Yes' : 'No'}</Badge></dd></div>
            <p className="pt-2 text-xs text-slate-500">AI is optional. Without it, summaries and emails use factual templates. Match scores never depend on AI.</p>
          </dl>
        )}
      </Card>
    </div>
  )
}

function DataTab() {
  const toast = useToast()
  const b = useAsync(() => api.get('/backups'), [])
  const act = async (fn, msg) => { try { const r = await fn(); toast(typeof msg === 'function' ? msg(r) : msg, 'success'); b.reload() } catch (e) { toast(e.message, 'error') } }
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Card title="Database backups" actions={<Button size="sm" icon={Database} onClick={() => act(() => api.post('/backups'), (r) => `Backup created: ${r.name}`)}>Back up now</Button>}>
        {b.loading ? <Spinner /> : !b.data?.length ? <p className="text-sm text-slate-500">No backups yet.</p> : (
          <ul className="divide-y divide-slate-100 text-sm dark:divide-slate-800">
            {b.data.map((n) => (
              <li key={n} className="flex items-center justify-between py-2">
                <code className="text-xs">{n}</code>
                <div className="flex gap-1">
                  <Button size="sm" variant="ghost" icon={Download} onClick={() => downloadFile(`/backups/${n}`, n)} />
                  <Button size="sm" variant="secondary" icon={RotateCcw}
                    onClick={() => window.confirm(`Restore ${n}? The current database is backed up first.`) && act(() => api.post('/backups/restore', { name: n }), 'Restored. Reload the page.')}>Restore</Button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <Card title="Demonstration data">
        <p className="text-sm text-slate-500">Adds 3 clearly fictional jobs labelled <Badge tone="purple">[DEMO]</Badge> on example.com so you can explore the UI. Demo jobs are never emailed and are excluded from reports. Only available when DEMO_MODE=true and APP_ENV is not production.</p>
        <div className="mt-3 flex gap-2">
          <Button variant="secondary" onClick={() => act(() => api.post('/demo/seed'), (r) => `Seeded ${r.seeded} demo jobs`)}>Load demo data</Button>
          <Button variant="ghost" icon={Trash2} onClick={() => act(() => api.post('/demo/clear'), (r) => `Removed ${r.deleted} demo jobs`)}>Remove demo data</Button>
        </div>
      </Card>
    </div>
  )
}
