import { useState } from 'react'
import { Ban, ExternalLink, Mail, MailPlus, Paperclip, Send } from 'lucide-react'
import { Badge, Button, Card, Empty, Field, Modal, PageHeader, ScoreBadge, Spinner, StatusBadge, Table, Tabs, fmtDate, useAsync, useToast } from '../components/ui'
import { api, openExternal, qs } from '../lib/api'

const TABS = [['drafts', 'Pending review'], ['sent', 'Sent'], ['failed', 'Failed / bounced']]

export default function Emails() {
  const toast = useToast()
  const [mode, setMode] = useState('drafts')
  const sent = mode === 'sent'
  const { data, loading, reload } = useAsync(() => api.get(`/emails${qs({ status: mode })}`), [mode])
  const [open, setOpen] = useState(null)

  const columns = [
    { key: 'job', title: 'Job', render: (e) => <div><div className="font-medium">{e.job_title}</div><div className="text-xs text-slate-500">{e.company}</div></div> },
    { key: 'to', title: 'To', render: (e) => e.to_email },
    { key: 'subject', title: 'Subject', render: (e) => <span className="line-clamp-2 max-w-sm">{e.subject}</span> },
    { key: 'score', title: 'Match', render: (e) => <ScoreBadge score={e.match_score} /> },
    { key: 'status', title: 'Status', render: (e) => <div className="space-y-1"><StatusBadge status={e.status} />{e.error && <div className="max-w-[12rem] text-[11px] text-rose-500">{e.error}</div>}</div> },
    sent
      ? { key: 'gmail', title: 'Gmail message ID', render: (e) => <code className="text-xs">{e.gmail_message_id}</code> }
      : { key: 'resume', title: 'Attachment', render: (e) => (e.resume_id ? <Badge tone="green"><Paperclip className="h-3 w-3" />Resume</Badge> : <Badge tone="yellow">No resume</Badge>) },
    { key: 'when', title: sent ? 'Sent' : 'Created', render: (e) => <span className="whitespace-nowrap text-xs">{fmtDate(sent ? e.sent_at : e.created_at, true)}</span> },
    { key: 'a', title: '', render: (e) => <Button size="sm" variant="secondary" icon={Mail} onClick={() => setOpen(e)}>{sent ? 'View' : 'Review Email'}</Button> },
  ]

  return (
    <div>
      <PageHeader title="Email Manager"
        subtitle={sent ? 'Only messages Gmail confirmed as sent (with a real message ID) appear here. Sending an email is not a LinkedIn application.'
          : `Review Mode: nothing is sent without your click. Sent today: ${data?.sent_today ?? '…'}`} />
      <Tabs tabs={TABS} value={mode} onChange={setMode} />
      <Card padded={false}>
        {loading && !data ? <div className="flex justify-center py-16"><Spinner /></div> :
          <Table columns={columns} rows={data?.items}
            empty={<Empty icon={Mail} title={sent ? 'No emails sent yet' : mode === 'failed' ? 'No failed emails' : 'No drafts waiting'}>
              {sent ? 'Approved emails appear here once Gmail confirms delivery.' : 'Emails are prepared for shortlisted jobs that have a published recruiter email.'}</Empty>} />}
      </Card>
      {open && <Review email={open} readOnly={sent || open.status === 'sent'} onClose={() => setOpen(null)} onDone={() => { setOpen(null); reload() }} toast={toast} />}
    </div>
  )
}

function Review({ email, readOnly, onClose, onDone, toast }) {
  const [subject, setSubject] = useState(email.subject)
  const [body, setBody] = useState(email.body)
  const [busy, setBusy] = useState('')
  const dirty = subject !== email.subject || body !== email.body

  const run = async (key, fn, msg) => {
    setBusy(key)
    try {
      if (dirty && key !== 'cancel') await api.put(`/emails/${email.id}`, { subject, body })
      await fn()
      toast(msg, 'success')
      onDone()
    } catch (e) { toast(e.message, 'error') } finally { setBusy('') }
  }

  return (
    <Modal open wide onClose={onClose} title={readOnly ? 'Sent email' : 'Review application email'}
      footer={readOnly ? <Button variant="secondary" onClick={onClose}>Close</Button> : <>
        <Button variant="ghost" icon={Ban} loading={busy === 'cancel'} onClick={() => run('cancel', () => api.post(`/emails/${email.id}/cancel`), 'Email cancelled')}>Cancel email</Button>
        <Button variant="secondary" icon={MailPlus} loading={busy === 'draft'} onClick={() => run('draft', () => api.post(`/emails/${email.id}/draft`), 'Gmail draft created. Not sent.')}>
          {email.gmail_draft_id && !dirty ? 'Draft exists in Gmail' : 'Save as Gmail Draft'}</Button>
        <Button variant="success" icon={Send} loading={busy === 'send'}
          onClick={() => window.confirm(`Send this email to ${email.to_email} now?`) && run('send', () => api.post(`/emails/${email.id}/send`), 'Email sent and recorded')}>Send Email</Button>
      </>}>
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-slate-500">To:</span><b>{email.to_email}</b>
          <StatusBadge status={email.status} />
          {email.resume_id ? <Badge tone="green"><Paperclip className="h-3 w-3" />Tailored resume attached</Badge> : <Badge tone="yellow">No resume attached</Badge>}
          {email.gmail_thread_id && <Button size="sm" variant="ghost" icon={ExternalLink} onClick={() => openExternal(`https://mail.google.com/mail/u/0/#all/${email.gmail_thread_id}`)}>Open in Gmail</Button>}
        </div>
        <Field label="Subject"><input className="input" value={subject} readOnly={readOnly} onChange={(e) => setSubject(e.target.value)} /></Field>
        <Field label="Body"><textarea className="input h-80 font-mono text-[13px]" value={body} readOnly={readOnly} onChange={(e) => setBody(e.target.value)} /></Field>
        {email.error && <p className="text-sm text-rose-600">Last error: {email.error}</p>}
        {!readOnly && <p className="text-xs text-slate-500">Sending enforces the daily limit and duplicate checks. The application is marked <b>applied</b> only after Gmail returns a sent message ID.</p>}
      </div>
    </Modal>
  )
}
