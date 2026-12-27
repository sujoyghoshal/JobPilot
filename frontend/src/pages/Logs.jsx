import { useState } from 'react'
import { RefreshCw, ScrollText } from 'lucide-react'
import { Badge, Button, Card, Empty, PageHeader, Spinner, StatusBadge, fmtDate, label, useAsync } from '../components/ui'
import { api, qs } from '../lib/api'

export default function Logs() {
  const [runId, setRunId] = useState('')
  const [level, setLevel] = useState('')
  const [open, setOpen] = useState(null)
  const runs = useAsync(() => api.get('/automation/runs?limit=30'), [])
  const logs = useAsync(() => api.get(`/automation/logs${qs({ run_id: runId, level, limit: 500 })}`), [runId, level])

  return (
    <div>
      <PageHeader title="Automation Logs" subtitle="Every step, warning and failure of every run."
        actions={<Button variant="secondary" icon={RefreshCw} onClick={() => { runs.reload(); logs.reload() }}>Refresh</Button>} />
      <div className="grid gap-5 lg:grid-cols-3">
        <Card title="Runs" padded={false}>
          {runs.loading && !runs.data ? <div className="flex justify-center py-10"><Spinner /></div> : !runs.data?.length ? <Empty title="No runs yet" /> : (
            <ul className="max-h-[70vh] divide-y divide-slate-100 overflow-y-auto dark:divide-slate-800">
              <li><button className={`w-full px-4 py-2.5 text-left text-sm ${runId === '' ? 'bg-brand-50 dark:bg-brand-500/10' : ''}`} onClick={() => setRunId('')}>All logs</button></li>
              {runs.data.map((r) => (
                <li key={r.id}>
                  <button className={`w-full px-4 py-2.5 text-left ${String(runId) === String(r.id) ? 'bg-brand-50 dark:bg-brand-500/10' : 'hover:bg-slate-50 dark:hover:bg-slate-800/40'}`} onClick={() => setRunId(r.id)}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-medium">#{r.id} · {label(r.trigger)}</span><StatusBadge status={r.status} />
                    </div>
                    <div className="mt-0.5 text-xs text-slate-500">{fmtDate(r.started_at, true)} {r.dry_run && <Badge tone="purple">dry run</Badge>}</div>
                    {r.stats && <div className="mt-1 text-[11px] text-slate-500">{r.stats.new_jobs ?? 0} new · {r.stats.shortlisted ?? 0} shortlisted · {r.stats.drafts ?? 0} drafts · {r.stats.sent ?? 0} sent · {r.stats.failed_tasks ?? 0} failed</div>}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card title="Log entries" className="lg:col-span-2" padded={false}
          actions={<select className="input w-36 py-1 text-xs" value={level} onChange={(e) => setLevel(e.target.value)}>
            <option value="">All levels</option><option>INFO</option><option>WARNING</option><option>ERROR</option></select>}>
          {logs.loading && !logs.data ? <div className="flex justify-center py-10"><Spinner /></div> : !logs.data?.length ? <Empty icon={ScrollText} title="No log entries" /> : (
            <ul className="max-h-[70vh] divide-y divide-slate-100 overflow-y-auto font-mono text-xs dark:divide-slate-800">
              {logs.data.map((l) => (
                <li key={l.id} className="px-4 py-2">
                  <button className="flex w-full items-start gap-3 text-left" onClick={() => setOpen(open === l.id ? null : l.id)}>
                    <span className="shrink-0 text-slate-400">{fmtDate(l.created_at, true)}</span>
                    <StatusBadge status={l.level} />
                    <span className="shrink-0 text-brand-600">{l.step}</span>
                    <span className="break-words">{l.message}</span>
                  </button>
                  {open === l.id && Object.keys(l.details || {}).length > 0 && (
                    <pre className="mt-2 overflow-x-auto whitespace-pre-wrap rounded bg-slate-50 p-2 dark:bg-slate-950">{JSON.stringify(l.details, null, 2)}</pre>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  )
}
