import { useState } from 'react'
import { ExternalLink, Search, Trash2, Users } from 'lucide-react'
import JobDrawer from '../components/JobDrawer'
import { Button, Card, DemoBadge, Empty, PageHeader, Spinner, StatusBadge, Table, fmtDate, useAsync, useToast } from '../components/ui'
import { api, openExternal, qs, safeUrl } from '../lib/api'

export default function Contacts() {
  const toast = useToast()
  const [q, setQ] = useState('')
  const [status, setStatus] = useState('')
  const [jobId, setJobId] = useState(null)
  const { data, loading, reload } = useAsync(() => api.get(`/contacts${qs({ q, status })}`), [q, status])

  const remove = async (c) => {
    if (!window.confirm(`Delete contact ${c.email || ''}?`)) return
    try { await api.del(`/contacts/${c.id}`); reload() } catch (e) { toast(e.message, 'error') }
  }

  const columns = [
    { key: 'company', title: 'Company / role', render: (c) => (
      <button className="text-left" onClick={() => setJobId(c.job_id)}>
        <div className="font-medium hover:underline">{c.company} {c.is_demo && <DemoBadge />}</div>
        <div className="text-xs text-slate-500">{c.job_title}</div>
      </button>) },
    { key: 'name', title: 'HR name', render: (c) => (c.name ? <div>{c.name}<div className="text-xs text-slate-500">{c.designation}</div></div> : '—') },
    { key: 'email', title: 'Email', render: (c) => c.email || <span className="italic text-slate-400">HR Email Not Found</span> },
    { key: 'status', title: 'Verification', render: (c) => <StatusBadge status={c.verification_status} /> },
    { key: 'source', title: 'Source', render: (c) => (safeUrl(c.source_url)
      ? <button className="inline-flex max-w-[14rem] items-center gap-1 truncate text-xs text-brand-600 hover:underline" onClick={() => openExternal(c.source_url)}><ExternalLink className="h-3 w-3 shrink-0" /><span className="truncate">{new URL(c.source_url).hostname}</span></button>
      : '—') },
    { key: 'profile', title: 'Profile', render: (c) => (safeUrl(c.profile_url) ? <Button size="sm" variant="ghost" icon={ExternalLink} onClick={() => openExternal(c.profile_url)} /> : '—') },
    { key: 'created', title: 'Found', render: (c) => <span className="text-xs">{fmtDate(c.created_at)}</span> },
    { key: 'apply', title: '', render: (c) => (
      <div className="flex gap-1">
        {!c.email && <Button size="sm" variant="secondary" icon={ExternalLink} onClick={() => openExternal(c.apply_url)}>Apply link</Button>}
        <Button size="sm" variant="ghost" icon={Trash2} onClick={() => remove(c)} />
      </div>) },
  ]

  return (
    <div>
      <PageHeader title="HR Contacts" subtitle="Only addresses published in the posting or on official pages. Emails are never guessed. Each contact keeps its source URL." />
      <Card className="mb-4">
        <div className="flex flex-wrap gap-2">
          <div className="relative w-64"><Search className="absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
            <input className="input pl-8" placeholder="Company, name or email" value={q} onChange={(e) => setQ(e.target.value)} /></div>
          <select className="input w-52" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">Any verification</option>
            <option value="verified">Verified (company domain + MX)</option>
            <option value="domain_match">Domain match</option>
            <option value="unverified">Unverified</option>
            <option value="not_found">HR Email Not Found</option>
          </select>
        </div>
      </Card>
      <Card padded={false}>
        {loading && !data ? <div className="flex justify-center py-16"><Spinner /></div> :
          <Table columns={columns} rows={data} empty={<Empty icon={Users} title="No contacts yet">Contact search runs automatically for shortlisted jobs. You can also add a contact you found published, from a job's detail panel.</Empty>} />}
      </Card>
      <JobDrawer jobId={jobId} onClose={() => setJobId(null)} onChanged={reload} />
    </div>
  )
}
