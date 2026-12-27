import { Fragment, useState } from 'react'
import { ChevronDown, ChevronRight, ClipboardList, ExternalLink, MailSearch, Search } from 'lucide-react'
import { Badge, Button, Card, DemoBadge, Empty, PageHeader, ScoreBadge, Spinner, StatusBadge, fmtDate, label, useAsync, useToast } from '../components/ui'
import { api, openExternal, qs } from '../lib/api'

const STATUSES = ['emailed', 'no_response', 'applied', 'acknowledged', 'recruiter_response', 'follow_up_required', 'assessment', 'interview', 'rejected', 'offer', 'withdrawn']

export default function Applications() {
  const toast = useToast()
  const [status, setStatus] = useState('')
  const [q, setQ] = useState('')
  const [expanded, setExpanded] = useState({})
  const [checking, setChecking] = useState(false)
  const { data, loading, reload } = useAsync(() => api.get(`/applications${qs({ status, q })}`), [status, q])

  const update = async (a, patch) => {
    try { await api.put(`/applications/${a.id}`, patch); reload() } catch (e) { toast(e.message, 'error') }
  }
  const checkReplies = async () => {
    setChecking(true)
    try { const r = await api.post('/replies/check'); toast(`${r.new_replies} new replies · ${r.updated_applications} applications updated`, 'success'); reload() } catch (e) { toast(e.message, 'error') } finally { setChecking(false) }
  }

  return (
    <div>
      <PageHeader title="Application History" subtitle="Emailed = you sent an email to a recruiter (not a LinkedIn application). Statuses update from Gmail replies; no reply after the follow-up date becomes No response."
        actions={<Button variant="secondary" icon={MailSearch} loading={checking} onClick={checkReplies}>Check replies now</Button>} />
      <Card className="mb-4">
        <div className="flex flex-wrap gap-2">
          <div className="relative w-64"><Search className="absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
            <input className="input pl-8" placeholder="Company" value={q} onChange={(e) => setQ(e.target.value)} /></div>
          <select className="input w-56" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All statuses</option>
            {STATUSES.map((s) => <option key={s} value={s}>{label(s)}</option>)}
          </select>
        </div>
      </Card>
      <Card padded={false}>
        {loading && !data ? <div className="flex justify-center py-16"><Spinner /></div> : !data?.length ? (
          <Empty icon={ClipboardList} title="No applications yet">An application appears here once an email is actually sent, or when you confirm you applied on a portal.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 dark:divide-slate-800">
              <thead className="bg-slate-50 dark:bg-slate-900/60">
                <tr>{['', 'Company / role', 'Match', 'Channel', 'Applied', 'Status', 'Recruiter response', 'Follow-up', ''].map((h, i) => <th key={i} className="th">{h}</th>)}</tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {data.map((a) => (
                  <Fragment key={a.id}>
                    <tr className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                      <td className="td">
                        {a.replies.length > 0 && (
                          <button onClick={() => setExpanded({ ...expanded, [a.id]: !expanded[a.id] })}>
                            {expanded[a.id] ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                          </button>)}
                      </td>
                      <td className="td"><div className="font-medium">{a.job_title}</div><div className="text-xs text-slate-500">{a.company} · {a.location || '—'} {a.is_demo && <DemoBadge />}</div></td>
                      <td className="td"><ScoreBadge score={a.match_score} /></td>
                      <td className="td"><Badge>{label(a.channel || '—')}</Badge></td>
                      <td className="td whitespace-nowrap text-xs">{fmtDate(a.applied_at)}</td>
                      <td className="td">
                        <select className="input w-44 py-1 text-xs" value={a.status} onChange={(e) => update(a, { status: e.target.value })}>
                          {STATUSES.map((s) => <option key={s} value={s}>{label(s)}</option>)}
                        </select>
                      </td>
                      <td className="td max-w-xs text-xs">{a.recruiter_response || '—'} {a.replies.length > 0 && <Badge tone="blue">{a.replies.length} repl{a.replies.length > 1 ? 'ies' : 'y'}</Badge>}</td>
                      <td className="td"><input type="date" className="input w-36 py-1 text-xs" value={a.follow_up_date || ''} onChange={(e) => update(a, { follow_up_date: e.target.value || null })} /></td>
                      <td className="td"><Button size="sm" variant="ghost" icon={ExternalLink} title="Open application link" onClick={() => openExternal(a.apply_url)} /></td>
                    </tr>
                    {expanded[a.id] && (
                      <tr><td colSpan={9} className="bg-slate-50 px-10 py-3 dark:bg-slate-950/50">
                        <ul className="space-y-2">
                          {a.replies.map((r) => (
                            <li key={r.id} className="flex flex-wrap items-start justify-between gap-2 text-sm">
                              <div className="min-w-0">
                                <div className="flex items-center gap-2"><StatusBadge status={r.category === 'interview_invitation' ? 'interview' : r.category === 'rejected' ? 'rejected' : 'recruiter_response'} />
                                  <span className="font-medium">{label(r.category)}</span><span className="text-xs text-slate-400">({Math.round(r.confidence * 100)}% confidence)</span></div>
                                <div className="mt-0.5 text-xs text-slate-500">{r.from_email} · {fmtDate(r.received_at, true)} · “{r.subject}”</div>
                                <div className="mt-1 text-xs text-slate-600 dark:text-slate-400">{r.snippet}</div>
                              </div>
                              <Button size="sm" variant="secondary" icon={ExternalLink} onClick={() => openExternal(r.gmail_link)}>Original email</Button>
                            </li>
                          ))}
                        </ul>
                      </td></tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  )
}
