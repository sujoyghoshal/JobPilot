import { useState } from 'react'
import { Briefcase, ExternalLink, FileSpreadsheet, RotateCcw, Search } from 'lucide-react'
import JobDrawer from '../components/JobDrawer'
import { Badge, Button, Card, DemoBadge, Empty, PageHeader, ScoreBadge, Spinner, StatusBadge, Tabs, fmtDate, label, useAsync, useToast } from '../components/ui'
import { api, downloadFile, openExternal, qs } from '../lib/api'

const EMPTY = { date_from: '', date_to: '', q: '', role: '', location: '', min_score: '', status: '', source: '' }
const STATUSES = ['not_applied', 'emailed', 'no_response', 'applied', 'acknowledged', 'recruiter_response', 'assessment', 'interview', 'rejected', 'offer', 'follow_up_required']

export function Filters({ value, onChange, showScore = true }) {
  const set = (k) => (e) => onChange({ ...value, [k]: e.target.value })
  return (
    <div className="grid grid-cols-2 gap-2 md:grid-cols-4 xl:grid-cols-8">
      <input type="date" className="input" title="From" value={value.date_from} onChange={set('date_from')} />
      <input type="date" className="input" title="To" value={value.date_to} onChange={set('date_to')} />
      <div className="relative"><Search className="absolute left-2.5 top-2.5 h-4 w-4 text-slate-400" />
        <input className="input pl-8" placeholder="Company" value={value.q} onChange={set('q')} /></div>
      <input className="input" placeholder="Role" value={value.role} onChange={set('role')} />
      <input className="input" placeholder="Location" value={value.location} onChange={set('location')} />
      {showScore ? (
        <select className="input" value={value.min_score} onChange={set('min_score')}>
          <option value="">Any score</option>
          {[90, 80, 70, 60, 50].map((s) => <option key={s} value={s}>≥ {s}%</option>)}
        </select>
      ) : <div />}
      <select className="input" value={value.status} onChange={set('status')}>
        <option value="">Any status</option>
        {STATUSES.map((s) => <option key={s} value={s}>{label(s)}</option>)}
      </select>
      <select className="input" value={value.source} onChange={set('source')}>
        <option value="">All sources</option>
        {['greenhouse', 'lever', 'ashby', 'adzuna', 'careers', 'rss', 'linkedin_alert', 'linkedin_post', 'naukri_alert', 'indeed_alert', 'demo'].map((s) => <option key={s} value={s}>{label(s)}</option>)}
      </select>
    </div>
  )
}

export default function JobsPage() {
  const toast = useToast()
  const [mode, setMode] = useState('matched')
  const matched = mode === 'matched'
  const [filters, setFilters] = useState(EMPTY)
  const [selected, setSelected] = useState(null)
  const { data, loading, reload } = useAsync(
    () => api.get(`/jobs${qs({ ...filters, shortlisted: matched, limit: 300 })}`), [JSON.stringify(filters), matched])

  const columns = [
    { key: 'title', title: 'Role', render: (j) => (
      <div className="min-w-[14rem]"><div className="font-medium">{j.title}</div>
        <div className="text-xs text-slate-500">{j.company} {j.is_demo && <DemoBadge />} {j.is_mnc && <Badge tone="blue">Priority</Badge>}</div>
        <div className="mt-0.5 flex flex-wrap gap-1">
          {j.description_complete === false && <Badge tone="yellow">JD not accessible · provisional score</Badge>}
          {j.posted_at_source === 'alert_received' && <Badge tone="gray">Date unverified (alert received)</Badge>}
        </div></div>) },
    { key: 'location', title: 'Location', render: (j) => j.location || <span className="text-slate-400">Not specified</span> },
    { key: 'exp', title: 'Experience', render: (j) => j.experience_text || <span className="text-slate-400">Not stated</span> },
    { key: 'salary', title: 'Salary', render: (j) => j.salary_text || <span className="text-slate-400">Not disclosed</span> },
    { key: 'score', title: 'Match', render: (j) => (
      <div className="flex flex-col gap-1"><ScoreBadge score={j.match?.score} />{j.match?.rejected && <span className="text-[11px] text-rose-500">Rejected</span>}</div>) },
    ...(matched ? [{ key: 'skills', title: 'Matched / missing', render: (j) => (
      <div className="flex max-w-xs flex-wrap gap-1">
        {j.match?.matched_skills.slice(0, 5).map((s) => <Badge key={s} tone="green">{s}</Badge>)}
        {j.match?.missing_skills.slice(0, 3).map((s) => <Badge key={s} tone="red">{s}</Badge>)}
      </div>) }] : []),
    { key: 'contacts', title: 'HR', render: (j) => (j.contacts_count ? <Badge tone="green">{j.contacts_count}</Badge> : <span className="text-slate-400">—</span>) },
    { key: 'status', title: 'Status', render: (j) => <StatusBadge status={j.application_status} /> },
    { key: 'posted', title: 'Discovered', render: (j) => <span className="whitespace-nowrap text-xs">{fmtDate(j.discovered_at, true)}<br /><span className="text-slate-400">{label(j.source)}</span></span> },
    { key: 'open', title: '', render: (j) => (
      <Button size="sm" variant="ghost" icon={ExternalLink} title="Open LinkedIn job" onClick={(e) => { e.stopPropagation(); openExternal(j.apply_url) }} />) },
  ]

  return (
    <div>
      <PageHeader title="LinkedIn Jobs"
        subtitle={matched ? 'Shortlisted roles (≥ threshold, best role per company per day). Click a row for the score breakdown or to paste the full job description.' : 'Every job from your LinkedIn job-alert emails, newest first. Duplicates are removed automatically.'}
        actions={<>
          <Button variant="secondary" icon={RotateCcw} onClick={() => setFilters(EMPTY)}>Reset filters</Button>
          <Button variant="secondary" icon={FileSpreadsheet} onClick={() => downloadFile(`/reports/excel${qs({ date_from: filters.date_from, date_to: filters.date_to, all_jobs: !matched, include_demo: true })}`, 'JobPilot_Jobs.xlsx').catch((e) => toast(e.message, 'error'))}>Export Excel</Button>
        </>} />
      <Tabs tabs={[['matched', 'Matched (shortlist)'], ['latest', 'All discovered']]} value={mode} onChange={setMode} />
      <Card className="mb-4"><Filters value={filters} onChange={setFilters} /></Card>
      <Card padded={false} title={data ? `${data.total} jobs` : ''}>
        {loading && !data ? <div className="flex justify-center py-16"><Spinner /></div> : (
          <JobTable rows={data?.items} columns={columns} onRowClick={(j) => setSelected(j.id)} matched={matched} />
        )}
      </Card>
      <JobDrawer jobId={selected} onClose={() => setSelected(null)} onChanged={reload} />
    </div>
  )
}

function JobTable({ rows, columns, onRowClick, matched }) {
  if (!rows?.length) {
    return <Empty icon={Briefcase} title={matched ? 'No matched jobs' : 'No jobs found'}>
      {matched ? 'Jobs scoring at or above your threshold appear here after an automation run.' : 'Run the automation or widen your filters.'}
    </Empty>
  }
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full divide-y divide-slate-200 dark:divide-slate-800">
        <thead className="bg-slate-50 dark:bg-slate-900/60"><tr>{columns.map((c) => <th key={c.key} className="th">{c.title}</th>)}</tr></thead>
        <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
          {rows.map((r) => (
            <tr key={r.id} onClick={() => onRowClick(r)} className="cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/40">
              {columns.map((c) => <td key={c.key} className="td">{c.render(r)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
