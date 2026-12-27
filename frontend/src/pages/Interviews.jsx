import { useState } from 'react'
import { CalendarCheck, Plus, Trash2 } from 'lucide-react'
import { Button, Card, Empty, Field, Modal, PageHeader, Spinner, StatusBadge, Table, fmtDate, useAsync, useToast } from '../components/ui'
import { api } from '../lib/api'

const BLANK = { application_id: '', round_name: 'Round 1', scheduled_at: '', mode: 'Video call', status: 'scheduled', notes: '' }

export default function Interviews() {
  const toast = useToast()
  const list = useAsync(() => api.get('/interviews'), [])
  const apps = useAsync(() => api.get('/applications'), [])
  const [form, setForm] = useState(null)

  const save = async () => {
    try {
      const body = { ...form, application_id: Number(form.application_id), scheduled_at: form.scheduled_at ? new Date(form.scheduled_at).toISOString() : null }
      if (form.id) await api.put(`/interviews/${form.id}`, body)
      else await api.post('/interviews', body)
      setForm(null)
      list.reload()
    } catch (e) { toast(e.message, 'error') }
  }

  return (
    <div>
      <PageHeader title="Interview Tracker" subtitle="Invitations detected in Gmail replies are added automatically. Add or update rounds manually."
        actions={<Button icon={Plus} onClick={() => setForm(BLANK)} disabled={!apps.data?.length}>Add interview</Button>} />
      <Card padded={false}>
        {list.loading && !list.data ? <div className="flex justify-center py-16"><Spinner /></div> : (
          <Table rows={list.data} empty={<Empty icon={CalendarCheck} title="No interviews yet">Interview invitations from recruiters appear here automatically.</Empty>}
            columns={[
              { key: 'job', title: 'Company / role', render: (i) => <div><div className="font-medium">{i.company}</div><div className="text-xs text-slate-500">{i.job_title}</div></div> },
              { key: 'round', title: 'Round', render: (i) => i.round_name },
              { key: 'when', title: 'Scheduled', render: (i) => (i.scheduled_at ? fmtDate(i.scheduled_at, true) : <span className="text-slate-400">Not scheduled</span>) },
              { key: 'mode', title: 'Mode', render: (i) => i.mode || '—' },
              { key: 'status', title: 'Status', render: (i) => <StatusBadge status={i.status} /> },
              { key: 'notes', title: 'Notes', render: (i) => <span className="line-clamp-2 max-w-xs text-xs">{i.notes || '—'}</span> },
              { key: 'a', title: '', render: (i) => (
                <div className="flex gap-1">
                  <Button size="sm" variant="secondary" onClick={() => setForm({ ...i, scheduled_at: i.scheduled_at ? i.scheduled_at.slice(0, 16) : '' })}>Edit</Button>
                  <Button size="sm" variant="ghost" icon={Trash2} onClick={async () => { if (window.confirm('Delete interview?')) { await api.del(`/interviews/${i.id}`); list.reload() } }} />
                </div>) },
            ]} />
        )}
      </Card>
      <Modal open={!!form} onClose={() => setForm(null)} title={form?.id ? 'Edit interview' : 'Add interview'}
        footer={<><Button variant="secondary" onClick={() => setForm(null)}>Cancel</Button><Button onClick={save}>Save</Button></>}>
        {form && (
          <div className="grid grid-cols-2 gap-3">
            {!form.id && (
              <Field label="Application"><select className="input" value={form.application_id} onChange={(e) => setForm({ ...form, application_id: e.target.value })}>
                <option value="">Select…</option>
                {apps.data?.map((a) => <option key={a.id} value={a.id}>{a.company} · {a.job_title}</option>)}
              </select></Field>
            )}
            <Field label="Round"><input className="input" value={form.round_name} onChange={(e) => setForm({ ...form, round_name: e.target.value })} /></Field>
            <Field label="Date & time"><input type="datetime-local" className="input" value={form.scheduled_at} onChange={(e) => setForm({ ...form, scheduled_at: e.target.value })} /></Field>
            <Field label="Mode"><input className="input" value={form.mode || ''} onChange={(e) => setForm({ ...form, mode: e.target.value })} /></Field>
            <Field label="Status"><select className="input" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
              {['invited', 'scheduled', 'completed', 'cancelled'].map((s) => <option key={s}>{s}</option>)}
            </select></Field>
            <div className="col-span-2"><Field label="Notes"><textarea className="input h-24" value={form.notes || ''} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></Field></div>
          </div>
        )}
      </Modal>
    </div>
  )
}
