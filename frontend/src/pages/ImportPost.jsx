import { useEffect, useState } from 'react'
import { ClipboardPaste, FileText, Mail, Send, Wand2 } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Badge, Button, Card, Field, PageHeader, ScoreBadge, useToast } from '../components/ui'
import { api } from '../lib/api'
import { speak } from '../lib/voice'

const EMPTY = { text: '', post_url: '', title: '', company: '', location: '' }

export default function ImportPost() {
  const toast = useToast()
  const [v, setV] = useState(EMPTY)
  const [busy, setBusy] = useState('')
  const [results, setResults] = useState([])
  const set = (k) => (e) => setV({ ...v, [k]: e.target.value })

  // Filled in by the "Send to JobPilot" bookmark: #text=...&url=...
  const [bulk, setBulk] = useState(null)
  const [bulkRes, setBulkRes] = useState(null)
  useEffect(() => {
    const h = new URLSearchParams(window.location.hash.slice(1))
    const many = h.get('posts')
    if (many) {
      window.history.replaceState(null, '', window.location.pathname)
      try { const list = JSON.parse(many); setBulk(list.map((p) => ({ ...p, pick: true }))) } catch { toast('Could not read the posts', 'error') }
      return
    }
    const text = h.get('text')
    if (!text) return
    const url = h.get('url') || ''
    window.history.replaceState(null, '', window.location.pathname)
    const post_url = /^https:\/\/(www\.)?linkedin\.com\//.test(url) && !/\/feed\/?$/.test(url.split('?')[0]) ? url : ''
    api.post('/posts/guess', { text }).then((g) => setV({ ...EMPTY, text, post_url, title: g.title || '', company: g.company || '', location: g.location || '' }))
      .catch(() => setV({ ...EMPTY, text, post_url }))
  }, [])

  const guess = async () => {
    setBusy('guess')
    try {
      const g = await api.post('/posts/guess', { text: v.text })
      setV({ ...v, title: v.title || g.title || '', company: v.company || g.company || '', location: v.location || g.location || '' })
      if (!g.title || !g.company) toast('Could not read everything: please type the missing fields', 'error')
    } catch (e) { toast(e.message, 'error') } finally { setBusy('') }
  }
  const submit = async (sendNow) => {
    if (sendNow && !window.confirm(`Send the application email now to the HR email written in this post?`)) return
    setBusy(sendNow ? 'send' : 'import')
    try {
      const body = { ...Object.fromEntries(Object.entries(v).filter(([, x]) => x.trim())), send_now: !!sendNow }
      const r = await api.post('/posts/import', body)
      setResults([r, ...results])
      setV(EMPTY)
      speak(r.email_status === 'sent' ? `Email sent to ${r.company}. Your tailored resume was attached.`
        : r.resume ? `Resume created for ${r.company}.${r.email_id ? ' The email draft is ready for your review.' : ''}` : `${r.company} job added.`)
      toast(r.email_status === 'sent' ? `Resume made and email SENT to ${r.contacts[0]}`
        : r.email_id ? 'Job added, resume made, email draft ready for review' : 'Job added', r.email_status === 'failed' ? 'error' : 'success')
    } catch (e) { toast(e.message, 'error') } finally { setBusy('') }
  }

  return (
    <div>
      <PageHeader title="Import HR Post"
        subtitle={'Saw a hiring post on LinkedIn ("share your resume at …")? Copy the whole post and paste it here. JobPilot reads the role, skills, experience and the email written in the post, makes a tailored resume and an email draft for you to review.'} />
      <MasterPrompt />
      <CustomMail />
      <HrListUpload />
      <ExtractionTest />
      <Bookmarklet />
      {bulk && <BulkPosts posts={bulk} setPosts={setBulk} result={bulkRes} setResult={setBulkRes} toast={toast} />}
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Paste the post">
          <div className="space-y-3">
            <textarea className="input h-56 w-full font-sans text-sm" placeholder="Paste the full hiring post text here…" value={v.text} onChange={set('text')} />
            <Field label="Post link (optional)"><input className="input" placeholder="https://www.linkedin.com/posts/…" value={v.post_url} onChange={set('post_url')} /></Field>
            <Button variant="secondary" size="sm" icon={Wand2} loading={busy === 'guess'} disabled={v.text.trim().length < 40} onClick={guess}>Read role & company from post</Button>
            <div className="grid grid-cols-3 gap-2">
              <Field label="Job title"><input className="input" value={v.title} onChange={set('title')} /></Field>
              <Field label="Company"><input className="input" value={v.company} onChange={set('company')} /></Field>
              <Field label="Location"><input className="input" value={v.location} onChange={set('location')} /></Field>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button icon={Send} loading={busy === 'send'} disabled={v.text.trim().length < 40} onClick={() => submit(true)}>Import & Send email now</Button>
              <Button variant="secondary" icon={ClipboardPaste} loading={busy === 'import'} disabled={v.text.trim().length < 40} onClick={() => submit(false)}>Import as draft (review first)</Button>
            </div>
            <p className="text-xs text-slate-500">Only the email written in the post is used. "Import & Send" sends right away with the tailored resume attached (daily limit and no-duplicate rules apply); "draft" waits in Email Manager.
              Your real experience is used in the resume and email; it is never increased to match the post.</p>
          </div>
        </Card>
        <Card title="Imported today">
          {results.length === 0 ? <p className="text-sm text-slate-500">Nothing imported yet.</p> : (
            <ul className="space-y-3">
              {results.map((r) => (
                <li key={r.job_id} className="rounded-lg border border-slate-200 p-3 text-sm dark:border-slate-800">
                  <div className="flex items-center justify-between gap-2"><b>{r.title} · {r.company}</b><ScoreBadge score={r.score} /></div>
                  <div className="mt-1 text-xs text-slate-500">{r.location || 'Location not stated'}</div>
                  <div className="mt-2 flex flex-wrap gap-1">
                    {r.contacts.length ? r.contacts.map((c) => <Badge key={c} tone="green">{c}</Badge>) : <Badge tone="gray">HR Email Not Found</Badge>}
                    {r.resume && <Badge tone="blue"><FileText className="h-3 w-3" />Resume ready</Badge>}
                    {r.email_id && <Badge tone="yellow"><Mail className="h-3 w-3" />Draft: {r.email_status}</Badge>}
                  </div>
                  {r.notes.map((n) => <div key={n} className="mt-1 text-xs text-amber-600">{n}</div>)}
                  {r.email_id && <Link to="/emails" className="mt-2 inline-block text-xs font-medium text-brand-600 hover:underline">Review and send in Email Manager →</Link>}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  )
}

const ORIGIN = window.location.origin
const BOOKMARK = "javascript:(()=>{const t=String(getSelection()).trim();if(t.length<40){alert('JobPilot: first select (highlight) the whole post text, then click this bookmark.');return;}" +
  "window.open('" + ORIGIN + "/import-post#'+new URLSearchParams({text:t.slice(0,6000),url:location.href}).toString(),'jobpilot');})()"
// Reads only the posts already visible on the page YOU are viewing; it does not scroll, click or open anything.
const BOOKMARK_ALL = "javascript:(()=>{const E=/[\\w.+-]+@[\\w-]+\\.[a-z]{2,}/i;const nodes=[...document.querySelectorAll('[data-urn^=\"urn:li:activity\"],[data-id^=\"urn:li:activity\"]')];" +
  "const seen=new Set(),out=[];for(const n of nodes){if(n.parentElement&&n.parentElement.closest('[data-urn^=\"urn:li:activity\"],[data-id^=\"urn:li:activity\"]'))continue;" +
  "const urn=n.getAttribute('data-urn')||n.getAttribute('data-id')||'';const t=(n.innerText||'').trim();if(!t||!E.test(t)||seen.has(urn))continue;seen.add(urn);" +
  "out.push({text:t.slice(0,6000),url:urn?'https://www.linkedin.com/feed/update/'+urn+'/':''});}" +
  "if(!out.length){alert('JobPilot: no posts with an email address are visible. Scroll a little and click \"…more\" on posts, then click again.');return;}" +
  "window.open('" + ORIGIN + "/import-post#posts='+encodeURIComponent(JSON.stringify(out.slice(0,60))),'jobpilot');})()"

function Bookmarklet() {
  const toast = useToast()
  const copy = (code) => navigator.clipboard.writeText(code).then(() => toast('Copied. Now create the bookmark (steps below).', 'success'))
  const openLI = () => api.post('/automation/open-linkedin').then((r) => toast(`Opened ${r.opened.length} LinkedIn searches in ${r.browser}`, 'success')).catch((e) => toast(e.message, 'error'))
  return (
    <Card title="One-click from your LinkedIn feed" className="mb-5">
      <ol className="list-decimal space-y-1 pl-5 text-sm text-slate-600 dark:text-slate-300">
        <li>Click <b>Copy "all posts" bookmark</b> (and optionally the single-post one).</li>
        <li>In Chrome press <b>Cmd + D</b> on any page → <b>More…</b> → Name: <code>Send hiring posts to JobPilot</code> → paste the code into <b>URL</b> → Save (keep it on the bookmarks bar).</li>
        <li>Click <b>Open LinkedIn searches</b> (also opens automatically at 8 AM): hiring posts + jobs from the last 24 h in India.</li>
        <li>Scroll through the posts, click <b>"…more"</b> on interesting ones so the email is visible, then click the bookmark.
          Every visible post with an email comes here → <b>Import all</b>. Resumes and emails are made (and sent automatically if Auto-Send is on).</li>
      </ol>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button size="sm" onClick={openLI}>Open LinkedIn searches</Button>
        <Button size="sm" variant="secondary" onClick={() => copy(BOOKMARK_ALL)}>Copy "all posts" bookmark</Button>
        <Button size="sm" variant="ghost" onClick={() => copy(BOOKMARK)}>Copy single-post bookmark</Button>
      </div>
      <p className="mt-2 text-xs text-slate-500">The bookmark only reads posts already on your screen when you click it. JobPilot never logs in to, scrolls or reads LinkedIn by itself.</p>
    </Card>
  )
}

function BulkPosts({ posts, setPosts, result, setResult, toast }) {
  const [busy, setBusy] = useState(false)
  const picked = posts.filter((p) => p.pick)
  const run = async () => {
    setBusy(true)
    try {
      const r = await api.post('/posts/import-many', { posts: picked.map((p) => ({ text: p.text })), urls: picked.map((p) => p.url || null) })
      setResult(r)
      speak(`${r.imported} hiring posts imported.${r.sent ? ` ${r.sent} emails were sent automatically.` : ''}`)
      toast(`${r.imported} imported · ${r.sent} sent`, 'success')
    } catch (e) { toast(e.message, 'error') } finally { setBusy(false) }
  }
  return (
    <Card title={`${posts.length} posts with an email from LinkedIn`} className="mb-5">
      {!result ? (
        <>
          <ul className="max-h-96 space-y-2 overflow-y-auto">
            {posts.map((p, i) => (
              <li key={i} className="flex gap-2 rounded-lg border border-slate-200 p-2 text-xs dark:border-slate-800">
                <input type="checkbox" checked={p.pick} onChange={(e) => setPosts(posts.map((x, j) => (j === i ? { ...x, pick: e.target.checked } : x)))} />
                <div className="min-w-0"><div className="line-clamp-3 whitespace-pre-wrap text-slate-700 dark:text-slate-300">{p.text.slice(0, 400)}</div>
                  <div className="mt-1 font-medium text-emerald-700">{(p.text.match(/[\w.+-]+@[\w-]+\.[\w.-]+/g) || []).slice(0, 2).join(', ')}</div></div>
              </li>
            ))}
          </ul>
          <Button className="mt-3" icon={ClipboardPaste} loading={busy} disabled={!picked.length} onClick={run}>Import all ({picked.length})</Button>
        </>
      ) : (
        <ul className="space-y-1.5 text-sm">
          {result.results.map((r, i) => (
            <li key={i} className={r.ok ? '' : 'text-slate-500'}>
              {r.ok ? <><b>{r.company}</b> · {r.title} · {r.contacts.join(', ') || 'no email'} · <Badge tone={r.email_status === 'sent' ? 'green' : 'yellow'}>{r.email_status || 'no email'}</Badge>
                {r.notes.map((n) => <span key={n} className="ml-2 text-xs text-amber-600">{n}</span>)}</>
                : <>Skipped: {r.skipped || r.error} — <span className="text-xs">{r.preview}</span></>}
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

function ExtractionTest() {
  const toast = useToast()
  const [text, setText] = useState('')
  const [url, setUrl] = useState('')
  const [r, setR] = useState(null)
  const [busy, setBusy] = useState('')
  const go = async (save) => {
    setBusy(save ? 'save' : 'test')
    try { setR(await api.post('/posts/test-extraction', { text: text || null, url: url || null, save })) } catch (e) { toast(e.message, 'error') } finally { setBusy('') }
  }
  const Row = ({ k, v }) => <div className="flex gap-2 text-sm"><span className="w-32 shrink-0 text-slate-500">{k}</span><span className="font-medium">{v || <i className="text-slate-400">not found</i>}</span></div>
  return (
    <Card title="Test HR Email Extraction" className="mb-5">
      <p className="mb-2 text-xs text-slate-500">Paste a hiring post (and its link). JobPilot shows exactly what it reads and why each email is used or rejected.</p>
      <input className="mb-2 w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-900" placeholder="LinkedIn post URL (optional)" value={url} onChange={(e) => setUrl(e.target.value)} />
      <textarea className="h-32 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-900" placeholder="Paste the full post text here" value={text} onChange={(e) => setText(e.target.value)} />
      <div className="mt-2 flex gap-2">
        <Button size="sm" loading={busy === 'test'} disabled={!text && !url} onClick={() => go(false)}>Test extraction</Button>
        <Button size="sm" variant="secondary" loading={busy === 'save'} disabled={!text} onClick={() => go(true)}>Test & save to database</Button>
      </div>
      {r && (
        <div className="mt-3 space-y-1 rounded-lg bg-slate-50 p-3 dark:bg-slate-800/50">
          {r.access && <div className="text-sm text-amber-600">{r.access}</div>}
          {r.retrieved && <>
            <Row k="Post type" v={r.post_type} /><Row k="Company" v={r.company} /><Row k="Job role" v={r.role} />
            <Row k="Experience" v={r.experience} /><Row k="Location" v={r.location} />
            <div className="pt-2 text-sm font-semibold">Emails found: {r.emails.length}</div>
            {r.emails.map((e) => (
              <div key={e.email} className="rounded border border-slate-200 p-2 text-xs dark:border-slate-700">
                <b className={e.accepted ? 'text-emerald-700' : 'text-red-600'}>{e.email}</b> · {e.accepted ? 'ACCEPTED' : 'REJECTED'} · {e.reason}
                {e.verification && <div>Verification: {e.verification}</div>}
                <div className="text-slate-500">Context: …{e.context}…</div>
              </div>
            ))}
            {r.saved && <div className={'pt-1 text-sm ' + (r.saved.ok ? 'text-emerald-700' : 'text-red-600')}>
              Database: {r.saved.ok ? `saved as job #${r.saved.job_id} · email ${r.saved.email_status || 'not created'}` : r.saved.error}</div>}
          </>}
        </div>
      )}
    </Card>
  )
}

function HrListUpload() {
  const toast = useToast()
  const [file, setFile] = useState(null)
  const [paste, setPaste] = useState('')
  const [hf, setHf] = useState(null)
  const [sendNow, setSendNow] = useState(true)
  const loadHf = () => api.get('/posts/hr-file').then(setHf).catch(() => {})
  useEffect(() => { loadHf() }, [])
  const processFile = async () => {
    if (!window.confirm('Process Hr.json / Hr.txt now and send emails for the NEW entries?')) return
    setBusy(true)
    try { const out = await api.post('/posts/hr-file/process'); setR(out); loadHf()
      speak(`${out.imported} new jobs from Hr dot t x t. ${out.sent} emails sent.`) } catch (e) { toast(e.message, 'error') } finally { setBusy(false) }
  }
  const [busy, setBusy] = useState(false)
  const [r, setR] = useState(null)
  const go = async () => {
    if (sendNow && !window.confirm('Send the emails to the HR addresses in this file now? (within your daily email limit; the rest become Gmail drafts)')) return
    const fd = new FormData()
    if (file) fd.append('file', file)
    else fd.append('text', paste)
    fd.append('send_now', sendNow ? 'true' : 'false')
    setBusy(true)
    try {
      const out = await api.upload('/posts/hr-list', fd)
      setR(out)
      if (out.empty) { toast('HR list is empty: skipped', 'info'); return }
      speak(`${out.imported} jobs from your HR list imported. ${out.sent} emails sent.`)
      toast(`${out.imported} of ${out.total} imported · ${out.sent} sent`, 'success')
    } catch (e) { toast(e.message, 'error') } finally { setBusy(false) }
  }
  return (
    <Card title="Upload HR list (Hr.json or Hr.txt)" className="mb-5">
      <p className="mb-2 text-xs text-slate-500">
        File format: numbered blocks with <code>Job Title :</code> <code>Company :</code> <code>Location :</code> <code>Experience:</code> <code>HR Email :</code> <code>Post Link :</code>.
        Each entry gets a tailored resume and an email. Reposts, entries without an email and big-company posts asking for a personal Gmail (scams) are skipped.
        No file or an empty file = skipped. You can also put the file at <code>~/JobPilot/data/hr_lists/HR.txt</code>; the next run picks it up.
      </p>
      <div className="flex flex-wrap items-center gap-3">
        <input type="file" accept=".json,.txt,application/json,text/plain" onChange={(e) => setFile(e.target.files[0] || null)} className="text-sm" />
        <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={sendNow} onChange={(e) => setSendNow(e.target.checked)} /> Send emails now</label>
        <Button size="sm" icon={Send} loading={busy} onClick={go}>{file ? 'Upload & process' : 'Process pasted list'}</Button>
      </div>
      <textarea className="mt-2 h-28 w-full rounded-lg border border-slate-300 p-2 font-mono text-xs dark:border-slate-700 dark:bg-slate-900"
        placeholder="…or paste the Hr.json (or Hr.txt) content here" value={paste} onChange={(e) => setPaste(e.target.value)} />
      {hf && (
        <div className="mt-2 flex flex-wrap items-center gap-2 rounded-lg bg-emerald-50 p-2 text-xs dark:bg-emerald-900/20">
          <span>Watched file <code>{hf.path}</code>: {hf.exists ? 'found' : 'not found'} · edit & save it and new entries are processed within 2 minutes
            {hf.send_on_file_change ? ' (emails sent)' : ' (drafts only)'}.
            {hf.last?.at && <> Last: {new Date(hf.last.at + 'Z').toLocaleString()} · {hf.last.imported ?? 0} new · {hf.last.sent ?? 0} sent</>}</span>
          {hf.exists && <Button size="sm" variant="secondary" loading={busy} onClick={processFile}>Process now</Button>}
        </div>
      )}
      {r && !r.empty && (
        <ul className="mt-3 space-y-1 text-sm">
          {r.results.map((x, i) => (
            <li key={i} className={x.ok ? '' : 'text-slate-500'}>
              <b>{x.company}</b> · {x.title} · {(x.contacts || x.emails || []).join(', ') || 'no email'}{' '}
              {x.ok ? <Badge tone={x.email_status === 'sent' ? 'green' : 'yellow'}>{x.email_status || 'no email'}</Badge> : <span className="text-xs">— skipped: {x.skipped || x.error}</span>}
              {(x.notes || []).map((n) => <span key={n} className="ml-2 text-xs text-amber-600">{n}</span>)}
            </li>
          ))}
        </ul>
      )}
      {r && r.empty && <div className="mt-2 text-sm text-slate-500">Empty: skipped.</div>}
    </Card>
  )
}

function MasterPrompt() {
  const toast = useToast()
  const [text, setText] = useState('')
  const [edit, setEdit] = useState(false)
  const [open, setOpen] = useState(false)
  useEffect(() => { api.get('/posts/master-prompt').then((r) => setText(r.text)).catch(() => {}) }, [])
  const copy = () => navigator.clipboard.writeText(text).then(() => toast('Master prompt copied', 'success'))
  const save = () => api.put('/posts/master-prompt', { text }).then(() => { setEdit(false); toast('Saved to masterprompt_claude.txt', 'success') }).catch((e) => toast(e.message, 'error'))
  const download = () => {
    const a = document.createElement('a')
    a.href = URL.createObjectURL(new Blob([text], { type: 'text/plain' }))
    a.download = 'masterprompt_claude.txt'
    a.click()
  }
  return (
    <Card title="Master prompt for Claude (makes Hr.json)" className="mb-5">
      <p className="mb-2 text-xs text-slate-500">Copy this, paste it to Claude in your Chrome, get <b>Hr.json</b>, save it as <code>~/JobPilot/Hr.json</code> (or upload / paste it below).</p>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" icon={ClipboardPaste} onClick={copy} disabled={!text}>Copy prompt</Button>
        <Button size="sm" variant="secondary" onClick={() => setOpen(!open)}>{open ? 'Hide' : 'Show'}</Button>
        {open && !edit && <Button size="sm" variant="ghost" onClick={() => setEdit(true)}>Edit</Button>}
        {edit && <Button size="sm" variant="success" onClick={save}>Save</Button>}
        <Button size="sm" variant="ghost" icon={FileText} onClick={download} disabled={!text}>Download .txt</Button>
      </div>
      {open && (edit
        ? <textarea className="mt-3 h-96 w-full rounded-lg border border-slate-300 p-2 font-mono text-xs dark:border-slate-700 dark:bg-slate-900" value={text} onChange={(e) => setText(e.target.value)} />
        : <pre className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap rounded-lg bg-slate-50 p-3 text-xs dark:bg-slate-800/50">{text}</pre>)}
    </Card>
  )
}

function CustomMail() {
  const toast = useToast()
  const [d, setD] = useState(null)
  const [text, setText] = useState('')
  const [open, setOpen] = useState(false)
  const [pv, setPv] = useState(null)
  useEffect(() => { api.get('/posts/custom-mail').then((r) => { setD(r); setText(r.text) }).catch(() => {}) }, [])
  const save = () => api.put('/posts/custom-mail', { text }).then((r) => toast(r.active ? 'Saved: your Custom_Mail is used for every email' : 'Empty: the built-in email will be used', 'success')).catch((e) => toast(e.message, 'error'))
  const preview = () => api.post('/posts/custom-mail/preview', { text }).then(setPv).catch((e) => toast(e.message, 'error'))
  return (
    <Card title="Custom_Mail (your own email to HR)" className="mb-5">
      <p className="mb-2 text-xs text-slate-500">
        Every HR email uses this text. Edit here or in <code>{d?.path || '~/JobPilot/Custom_Mail.txt'}</code>. First line <code>Subject: …</code>.
        Blanks filled for each job: {(d?.keys || []).map((k) => <code key={k} className="mr-1">{'{' + k + '}'}</code>)}
        Empty = built-in email. Resume PDF is attached automatically.
      </p>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="secondary" onClick={() => setOpen(!open)}>{open ? 'Hide' : 'Edit Custom_Mail'}</Button>
        {open && <><Button size="sm" onClick={save}>Save</Button>
          <Button size="sm" variant="secondary" onClick={preview}>Preview with latest job</Button>
          <Button size="sm" variant="ghost" onClick={() => setText(d?.default || '')}>Reset to default</Button></>}
      </div>
      {open && <textarea className="mt-3 h-72 w-full rounded-lg border border-slate-300 p-2 font-mono text-xs dark:border-slate-700 dark:bg-slate-900" value={text} onChange={(e) => setText(e.target.value)} />}
      {open && pv && (
        <div className="mt-3 rounded-lg bg-slate-50 p-3 text-sm dark:bg-slate-800/50">
          {pv.subject ? <><div className="text-xs text-slate-500">{pv.job} {pv.to && <>· to {pv.to}</>}</div>
            <div className="font-semibold">Subject: {pv.subject}</div>
            <pre className="mt-2 whitespace-pre-wrap font-sans text-sm">{pv.body}</pre></> : <div>{pv.note}</div>}
        </div>
      )}
    </Card>
  )
}
