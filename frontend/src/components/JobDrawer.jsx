import { useState } from 'react'
import { CheckCircle2, ExternalLink, FileText, Mail, Plus, RefreshCw, Star, StarOff, UserPlus } from 'lucide-react'
import { Badge, Button, DemoBadge, Drawer, Field, ScoreBadge, Spinner, StatusBadge, fmtDate, label, useAsync, useToast } from './ui'
import { api, openExternal, safeUrl } from '../lib/api'

const PARTS = [['technical_skills', 'Technical skills', 40], ['experience', 'Experience', 25], ['role_domain', 'Role & domain', 20], ['location', 'Location', 10], ['salary', 'Salary', 5]]

export function ScoreBreakdown({ match }) {
  if (!match) return <p className="text-sm text-slate-500">Not scored yet. Upload a master resume and run matching.</p>
  return (
    <div className="space-y-2">
      {PARTS.map(([k, name, max]) => (
        <div key={k}>
          <div className="flex justify-between text-xs"><span>{name}</span><span className="tabular-nums">{match.breakdown?.[k] ?? 0} / {max}</span></div>
          <div className="mt-1 h-1.5 rounded bg-slate-100 dark:bg-slate-800"><div className="h-1.5 rounded bg-brand-500" style={{ width: `${((match.breakdown?.[k] ?? 0) / max) * 100}%` }} /></div>
        </div>
      ))}
      {match.breakdown?.salary_unknown && <p className="text-xs text-slate-500">Salary not disclosed: neutral points given, nothing estimated.</p>}
    </div>
  )
}

export default function JobDrawer({ jobId, onClose, onChanged }) {
  const toast = useToast()
  const { data: job, loading, reload } = useAsync(() => (jobId ? api.get(`/jobs/${jobId}`) : Promise.resolve(null)), [jobId])
  const [busy, setBusy] = useState('')
  const [addContact, setAddContact] = useState(false)
  const [contact, setContact] = useState({ name: '', designation: '', email: '', source_url: '', profile_url: '' })

  const act = async (key, fn, msg) => {
    setBusy(key)
    try { await fn(); toast(msg, 'success'); reload(); onChanged?.() } catch (e) { toast(e.message, 'error') } finally { setBusy('') }
  }
  const saveContact = () => act('contact', async () => {
    const body = { ...contact }
    if (!body.profile_url) delete body.profile_url
    await api.post(`/jobs/${jobId}/contacts`, body)
    setAddContact(false)
    setContact({ name: '', designation: '', email: '', source_url: '', profile_url: '' })
  }, 'Contact added')

  return (
    <Drawer open={!!jobId} onClose={onClose} title={job ? `${job.title} · ${job.company}` : 'Job'}>
      {loading || !job ? <div className="flex justify-center py-20"><Spinner /></div> : (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center gap-2">
            <ScoreBadge score={job.match?.score} />
            {job.is_demo && <DemoBadge />}
            {job.match?.shortlisted && <Badge tone="green"><Star className="h-3 w-3" />Shortlisted</Badge>}
            {job.match?.rejected && <Badge tone="red">Rejected: {job.match.rejection_reason}</Badge>}
            {job.is_mnc && <Badge tone="blue">Priority company</Badge>}
            <StatusBadge status={job.application_status} />
            <Badge>{label(job.source)}</Badge>
            {job.source === 'linkedin_alert' && <Badge tone="gray">LinkedIn Job ID {job.external_id.split(':').pop()}</Badge>}
            {job.match?.breakdown?.provisional && <Badge tone="yellow">Provisional score (JD not accessible)</Badge>}
            {job.posted_at_source === 'alert_received' && <Badge tone="gray">Posting date unverified</Badge>}
          </div>
          {Object.keys(job.pipeline_state || {}).length > 0 && (
            <div className="flex flex-wrap gap-1.5 text-xs">
              {Object.entries(job.pipeline_state).map(([step, st]) => (
                <Badge key={step} tone={st.status === 'failed' ? 'red' : st.status === 'not_found' ? 'gray' : 'green'}>
                  {step}: {st.status === 'not_found' ? 'HR_EMAIL_NOT_FOUND' : st.status}{st.error ? ` (${st.error.slice(0, 60)})` : ''}
                </Badge>
              ))}
            </div>
          )}

          <div className="flex flex-wrap gap-2">
            {job.match && !job.match.rejected && <Button variant="secondary" icon={RefreshCw} loading={busy === 'retry'}
              onClick={() => act('retry', async () => { const r = await api.post(`/jobs/${job.id}/retry`); toast(r.steps.join(' · ') || 'Nothing to retry', 'success') }, 'Retry finished')}>Retry steps</Button>}
            <Button icon={ExternalLink} onClick={() => openExternal(job.apply_url)} disabled={!safeUrl(job.apply_url)}>{job.source === 'linkedin_alert' ? 'Open LinkedIn Job' : 'Open Application Link'}</Button>
            <Button variant="secondary" icon={FileText} loading={busy === 'resume'} disabled={!job.match}
              onClick={() => act('resume', () => api.post(`/jobs/${job.id}/resume`), 'Tailored resume generated. See Resume Manager.')}>Generate Resume</Button>
            <Button variant="secondary" icon={RefreshCw} loading={busy === 'rematch'} onClick={() => act('rematch', () => api.post(`/jobs/${job.id}/rematch`), 'Re-scored')}>Re-score</Button>
            {job.match && (
              <Button variant="secondary" icon={job.match.shortlisted ? StarOff : Star} loading={busy === 'sl'}
                onClick={() => act('sl', () => api.post(`/jobs/${job.id}/shortlist`, { shortlisted: !job.match.shortlisted }), 'Updated')}>
                {job.match.shortlisted ? 'Remove from shortlist' : 'Shortlist'}
              </Button>
            )}
            {job.application_status === 'not_applied' && !job.is_demo && (
              <Button variant="secondary" icon={CheckCircle2} loading={busy === 'applied'}
                onClick={() => window.confirm('Confirm that YOU applied for this job on the official portal?') &&
                  act('applied', () => api.post(`/jobs/${job.id}/mark-applied`, {}), 'Marked as applied (self-reported)')}>I applied on LinkedIn / portal myself</Button>
            )}
          </div>

          <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-sm">
            {[['Location', job.location || 'Not specified'], ['Employment type', job.employment_type || 'Not specified'],
              ['Experience required', job.experience_text || 'Not stated'],
              ['Salary', job.salary_text || (job.salary_max_lpa ? `${job.salary_min_lpa ?? ''}–${job.salary_max_lpa} LPA` : 'Not disclosed')],
              ['Posted', job.posted_at ? `${fmtDate(job.posted_at, true)} (${label(job.posted_at_source)})` : 'Unknown'],
              ['Discovered', fmtDate(job.discovered_at, true)], ['Job ID', job.external_id]].map(([k, v]) => (
              <div key={k}><dt className="text-xs text-slate-500">{k}</dt><dd className="break-words">{v}</dd></div>
            ))}
          </dl>

          <section>
            <h4 className="mb-2 text-sm font-semibold">Match analysis</h4>
            <ScoreBreakdown match={job.match} />
            {job.match && (
              <div className="mt-4 space-y-3 text-sm">
                <div><span className="text-xs text-slate-500">Matched skills</span>
                  <div className="mt-1 flex flex-wrap gap-1">{job.match.matched_skills.length ? job.match.matched_skills.map((s) => <Badge key={s} tone="green">{s}</Badge>) : '—'}</div></div>
                <div><span className="text-xs text-slate-500">Missing skills</span>
                  <div className="mt-1 flex flex-wrap gap-1">{job.match.missing_skills.length ? job.match.missing_skills.map((s) => <Badge key={s} tone="red">{s}</Badge>) : '—'}</div></div>
                {job.match.concerns.length > 0 && (
                  <div><span className="text-xs text-slate-500">Eligibility concerns</span>
                    <ul className="mt-1 list-disc space-y-0.5 pl-5 text-amber-700 dark:text-amber-400">{job.match.concerns.map((c) => <li key={c}>{c}</li>)}</ul></div>
                )}
                <div><span className="text-xs text-slate-500">Score reasons</span>
                  <ul className="mt-1 list-disc space-y-0.5 pl-5 text-slate-600 dark:text-slate-300">{job.match.reasons.map((r) => <li key={r}>{r}</li>)}</ul></div>
              </div>
            )}
          </section>

          <section>
            <div className="mb-2 flex items-center justify-between">
              <h4 className="text-sm font-semibold">HR contacts</h4>
              <Button size="sm" variant="ghost" icon={UserPlus} onClick={() => setAddContact(!addContact)}>Add published contact</Button>
            </div>
            {addContact && (
              <div className="mb-3 grid grid-cols-2 gap-2 rounded-lg border border-dashed border-slate-300 p-3 dark:border-slate-700">
                <Field label="Name"><input className="input" value={contact.name} onChange={(e) => setContact({ ...contact, name: e.target.value })} /></Field>
                <Field label="Designation"><input className="input" value={contact.designation} onChange={(e) => setContact({ ...contact, designation: e.target.value })} /></Field>
                <Field label="Professional email *"><input className="input" value={contact.email} onChange={(e) => setContact({ ...contact, email: e.target.value })} /></Field>
                <Field label="Where it is published (URL) *"><input className="input" value={contact.source_url} onChange={(e) => setContact({ ...contact, source_url: e.target.value })} /></Field>
                <Field label="Public profile URL"><input className="input" value={contact.profile_url} onChange={(e) => setContact({ ...contact, profile_url: e.target.value })} /></Field>
                <div className="flex items-end"><Button icon={Plus} loading={busy === 'contact'} onClick={saveContact}>Save contact</Button></div>
              </div>
            )}
            {job.contacts.length === 0 ? <p className="text-sm text-slate-500">Contact search runs for shortlisted jobs.</p> : (
              <ul className="space-y-2">
                {job.contacts.map((c) => (
                  <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 p-3 text-sm dark:border-slate-800">
                    <div className="min-w-0">
                      <div className="font-medium">{c.email || 'HR Email Not Found'} {c.name && <span className="font-normal text-slate-500">· {c.name}{c.designation ? `, ${c.designation}` : ''}</span>}</div>
                      {(c.provider || c.verification_detail) && <div className="text-xs text-slate-500">{c.provider && `via ${c.provider}`}{c.confidence != null && ` · confidence ${c.confidence}`}{c.verification_detail && ` · ${c.verification_detail}`}{c.profile_url && <> · <a className="text-brand-600 hover:underline" href={safeUrl(c.profile_url) || undefined} target="_blank" rel="noreferrer">LinkedIn</a></>}</div>}
                      <div className="truncate text-xs text-slate-500">Source: {c.source_url || '—'}</div>
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusBadge status={c.verification_status} />
                      {c.email && !job.is_demo && (
                        <Button size="sm" variant="secondary" icon={Mail} loading={busy === `mail${c.id}`}
                          onClick={() => act(`mail${c.id}`, () => api.post('/emails/prepare', { job_id: job.id, contact_id: c.id }), 'Email prepared. Review it in Email Drafts.')}>Prepare email</Button>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section>
            <h4 className="mb-2 text-sm font-semibold">Job description</h4>
            {!job.description_complete && <PasteJD job={job} busy={busy === 'jd'} onSave={(text) => act('jd', () => api.put(`/jobs/${job.id}/description`, { description: text }), 'Description saved and job re-scored')} />}
            {/* Untrusted text: rendered as plain text only */}
            <pre className="max-h-96 overflow-y-auto whitespace-pre-wrap rounded-lg bg-slate-50 p-3 font-sans text-sm text-slate-700 dark:bg-slate-950 dark:text-slate-300">{job.description || '—'}</pre>
          </section>
        </div>
      )}
    </Drawer>
  )
}


function PasteJD({ job, busy, onSave }) {
  const [text, setText] = useState('')
  return (
    <div className="mb-3 space-y-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs dark:border-amber-500/40 dark:bg-amber-500/10">
      <p className="text-amber-800 dark:text-amber-200">The LinkedIn alert email has only the title, company and location, and JobPilot does not open linkedin.com.
        Open the job, copy the full description, and paste it here to get a real score.</p>
      <textarea className="input h-32 w-full font-sans" placeholder="Paste the full job description…" value={text} onChange={(e) => setText(e.target.value)} />
      <Button size="sm" loading={busy} disabled={text.trim().length < 80} onClick={() => onSave(text)}>Save description and re-score</Button>
    </div>
  )
}
