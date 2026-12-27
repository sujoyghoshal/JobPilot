import { useState } from 'react'
import { Activity, CheckCircle2, CircleDashed, Mail, PlugZap, UserSearch, XCircle } from 'lucide-react'
import { Badge, Button, Card, PageHeader, Spinner, fmtDate, useAsync, useToast } from '../components/ui'
import { api } from '../lib/api'

const STATE = {
  connected: ['green', CheckCircle2, 'Connected'], configured: ['blue', CircleDashed, 'Configured (not tested yet)'],
  failed: ['red', XCircle, 'Failed'], not_configured: ['gray', CircleDashed, 'Not configured'],
}
const HOW = {
  hunter: 'Add HUNTER_API_KEY to ~/JobPilot/.env (free at hunter.io → API).',
  apollo: 'Add APOLLO_API_KEY to .env (apollo.io → Settings → API keys; email reveal uses credits).',
  snov: 'Add SNOV_CLIENT_ID and SNOV_CLIENT_SECRET to .env (snov.io → Account → API).',
  gemini: 'Optional: add GEMINI_API_KEY to .env.',
  gmail: 'Settings → Integrations → Connect Google.', linkedin: 'Connect Gmail and create LinkedIn job alerts.',
  sheets: 'Connect Google.',
}

export default function Health() {
  const toast = useToast()
  const { data, loading, reload } = useAsync(() => api.get('/integrations'), [])
  const [busy, setBusy] = useState('')
  const [hr, setHr] = useState(null)

  const test = async (name) => {
    setBusy(name)
    try {
      const r = await api.post(`/integrations/${name}/test`)
      toast(r.ok ? r.detail || 'OK' : r.error, r.ok ? 'success' : 'error')
      reload()
    } catch (e) { toast(e.message, 'error') } finally { setBusy('') }
  }
  const testEmail = async () => {
    if (!window.confirm('Send a test email (with the latest resume PDF attached) to your own Gmail address?')) return
    setBusy('email')
    try {
      const r = await api.post('/integrations/gmail/test-email')
      toast(`Sent to ${r.to} · Gmail id ${r.gmail_message_id}${r.attachment ? ' · ' + r.attachment : ''}`, 'success')
      reload()
    } catch (e) { toast(e.message, 'error') } finally { setBusy('') }
  }
  const testHR = async () => {
    setBusy('hr')
    try { setHr(await api.post('/integrations/hr-finder/test', {})); reload() } catch (e) { toast(e.message, 'error') } finally { setBusy('') }
  }

  return (
    <div>
      <PageHeader title="Integration Health" subtitle="Real status of every connection. Test buttons make a real request; secrets are never shown."
        actions={<>
          <Button icon={Mail} loading={busy === 'email'} onClick={testEmail}>Send test email to me</Button>
          <Button variant="secondary" icon={UserSearch} loading={busy === 'hr'} onClick={testHR}>Test HR finder</Button>
        </>} />
      {hr && (
        <Card title={`HR finder test · ${hr.job}`} className="mb-5">
          <div className="text-sm">Providers: <b>{hr.providers.join(' → ') || 'none configured'}</b> · Result: <Badge tone={hr.result === 'found' ? 'green' : 'gray'}>{hr.result}</Badge></div>
          {hr.found.map((f) => <div key={f.email} className="mt-2 text-sm">{f.email} · {f.name || '—'} · {f.designation || ''} · <Badge tone={f.verification === 'verified' ? 'green' : 'yellow'}>{f.verification}</Badge> <span className="text-xs text-slate-500">{f.provider} · {f.detail}</span></div>)}
          {hr.log.map((l, i) => <div key={i} className="mt-1 font-mono text-xs text-amber-600">{l}</div>)}
        </Card>
      )}
      {loading && !data ? <div className="flex justify-center py-16"><Spinner /></div> : (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {data?.map((i) => {
            const [tone, Icon, label] = STATE[i.state] || STATE.not_configured
            return (
              <div key={i.name} className="card p-4">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2 font-medium"><PlugZap className="h-4 w-4 text-brand-600" />{i.label}</div>
                  <Badge tone={tone}><Icon className="h-3 w-3" />{label}</Badge>
                </div>
                <dl className="mt-3 space-y-1 text-xs text-slate-600 dark:text-slate-400">
                  {i.detail && <div>{i.detail}</div>}
                  <div>Last success: {i.last_ok ? fmtDate(i.last_ok + 'Z', true) : '—'}</div>
                  {i.last_error && <div className="text-rose-600">Last error: {i.last_error}</div>}
                  {i.quota && <div>Quota: {Object.entries(i.quota).filter(([, v]) => v != null).map(([k, v]) => `${k.replace(/_/g, ' ')} ${v}`).join(' · ')}</div>}
                  {i.state === 'not_configured' && HOW[i.name] && <div className="text-amber-600">{HOW[i.name]}</div>}
                </dl>
                <Button className="mt-3" size="sm" variant="secondary" icon={Activity} loading={busy === i.name}
                  disabled={i.state === 'not_configured'} onClick={() => test(i.name)}>Test connection</Button>
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
