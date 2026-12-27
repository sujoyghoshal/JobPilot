import { useEffect, useState } from 'react'
import { Download, Eye, FileText, Pencil, RefreshCw, Trash2, Upload } from 'lucide-react'
import { Badge, Button, Card, Empty, Field, Modal, PageHeader, Spinner, Table, fmtDate, label, useAsync, useToast } from '../components/ui'
import { api, downloadFile } from '../lib/api'

export default function Resumes() {
  const toast = useToast()
  const masters = useAsync(() => api.get('/master-resumes'), [])
  const generated = useAsync(() => api.get('/resumes'), [])
  const [upload, setUpload] = useState({ name: '', track: 'java_backend', file: null })
  const [uploading, setUploading] = useState(false)
  const [editing, setEditing] = useState(null)
  const [preview, setPreview] = useState(null)

  const doUpload = async (e) => {
    e.preventDefault()
    if (!upload.file || !upload.name) return toast('Choose a file and give it a name', 'error')
    const fd = new FormData()
    fd.append('file', upload.file)
    fd.append('name', upload.name)
    fd.append('track', upload.track)
    setUploading(true)
    try {
      const r = await api.upload('/master-resumes', fd)
      toast('Resume uploaded and parsed. Review the structured data.', 'success')
      setUpload({ name: '', track: upload.track, file: null })
      e.target.reset()
      masters.reload()
      setEditing(r)
    } catch (err) { toast(err.message, 'error') } finally { setUploading(false) }
  }

  const openPreview = async (g) => {
    try { setPreview({ name: g.file_name, url: URL.createObjectURL(await api.blob(`/resumes/${g.id}/file?inline=true`)) }) } catch (e) { toast(e.message, 'error') }
  }
  useEffect(() => () => preview && URL.revokeObjectURL(preview.url), [preview])

  return (
    <div>
      <PageHeader title="Resume Manager" subtitle="Master resumes are the only source of content for tailored resumes. Tailoring reorders and selects; it never invents." />
      <div className="grid gap-5 lg:grid-cols-3">
        <Card title="Upload master resume">
          <form onSubmit={doUpload} className="space-y-3">
            <Field label="Name"><input className="input" placeholder="e.g. Java Backend" value={upload.name} onChange={(e) => setUpload({ ...upload, name: e.target.value })} /></Field>
            <Field label="Track">
              <select className="input" value={upload.track} onChange={(e) => setUpload({ ...upload, track: e.target.value })}>
                <option value="java_backend">Java Backend</option>
                <option value="telecom_l2">Telecom Layer-2 (5G)</option>
                <option value="general">General</option>
              </select>
            </Field>
            <Field label="File (PDF, DOCX or TXT, max 5 MB)"><input type="file" accept=".pdf,.docx,.txt,.md" className="input" onChange={(e) => setUpload({ ...upload, file: e.target.files[0] })} /></Field>
            <Button type="submit" icon={Upload} loading={uploading} className="w-full">Upload & parse</Button>
          </form>
        </Card>
        <Card title="Master resumes" className="lg:col-span-2" padded={false}>
          {masters.loading && !masters.data ? <div className="flex justify-center py-10"><Spinner /></div> : (
            <Table rows={masters.data} empty={<Empty icon={FileText} title="No master resume yet">Upload your Java Backend and Telecom Layer-2 resumes to start matching.</Empty>}
              columns={[
                { key: 'name', title: 'Name', render: (r) => <div className="font-medium">{r.name}<div className="text-xs text-slate-500">{r.original_filename}</div></div> },
                { key: 'track', title: 'Track', render: (r) => <Badge tone="blue">{label(r.track)}</Badge> },
                { key: 'counts', title: 'Parsed', render: (r) => <span className="text-xs">{r.skills_count} skills · {r.experience_count} roles</span> },
                { key: 'active', title: 'Active', render: (r) => <Badge tone={r.is_active ? 'green' : 'gray'}>{r.is_active ? 'Active' : 'Inactive'}</Badge> },
                { key: 'actions', title: '', render: (r) => (
                  <div className="flex gap-1">
                    <Button size="sm" variant="ghost" icon={Pencil} onClick={async () => setEditing(await api.get(`/master-resumes/${r.id}`))}>Review</Button>
                    <Button size="sm" variant="ghost" icon={Trash2} onClick={async () => { if (window.confirm('Delete this master resume?')) { await api.del(`/master-resumes/${r.id}`); masters.reload() } }} />
                  </div>) },
              ]} />
          )}
        </Card>
      </div>

      <Card title="Generated resumes" className="mt-5" padded={false}
        actions={<Button size="sm" variant="ghost" icon={RefreshCw} onClick={generated.reload}>Refresh</Button>}>
        {generated.loading && !generated.data ? <div className="flex justify-center py-10"><Spinner /></div> : (
          <Table rows={generated.data} empty={<Empty icon={FileText} title="No tailored resumes yet">They're generated for every shortlisted job, or from a job's detail panel.</Empty>}
            columns={[
              { key: 'file', title: 'File', render: (g) => <div><div className="font-medium">{g.file_name}</div><div className="text-xs text-slate-500">resumes/{g.folder}/</div></div> },
              { key: 'job', title: 'For', render: (g) => <div>{g.job_title}<div className="text-xs text-slate-500">{g.company}</div></div> },
              { key: 'kw', title: 'ATS keywords used', render: (g) => <div className="flex max-w-xs flex-wrap gap-1">{g.keywords_used.slice(0, 8).map((k) => <Badge key={k}>{k}</Badge>)}</div> },
              { key: 'summary', title: 'Summary', render: (g) => <Badge tone={g.summary_source === 'ai' ? 'purple' : 'gray'}>{g.summary_source === 'ai' ? 'AI (validated)' : 'Template'}</Badge> },
              { key: 'created', title: 'Created', render: (g) => <span className="text-xs">{fmtDate(g.created_at, true)}</span> },
              { key: 'actions', title: '', render: (g) => g.exists ? (
                <div className="flex gap-1">
                  <Button size="sm" variant="ghost" icon={Eye} onClick={() => openPreview(g)}>Preview</Button>
                  <Button size="sm" variant="secondary" icon={Download} onClick={() => downloadFile(`/resumes/${g.id}/file`, g.file_name).catch((e) => toast(e.message, 'error'))}>Download Resume</Button>
                </div>) : <Badge tone="red">File missing</Badge> },
            ]} />
        )}
      </Card>

      <Modal open={!!preview} onClose={() => setPreview(null)} title={preview?.name} wide>
        {preview && <iframe title="Resume preview" src={preview.url} className="h-[75vh] w-full rounded border border-slate-200 dark:border-slate-700" />}
      </Modal>
      {editing && <EditMaster resume={editing} onClose={() => setEditing(null)} onSaved={() => { masters.reload(); setEditing(null) }} />}
    </div>
  )
}

function EditMaster({ resume, onClose, onSaved }) {
  const toast = useToast()
  const [text, setText] = useState(JSON.stringify(resume.structured, null, 2))
  const [active, setActive] = useState(resume.is_active)
  const [saving, setSaving] = useState(false)
  const save = async () => {
    let structured
    try { structured = JSON.parse(text) } catch (e) { return toast(`Invalid JSON: ${e.message}`, 'error') }
    setSaving(true)
    try { await api.put(`/master-resumes/${resume.id}`, { structured, is_active: active }); toast('Saved. Unshortlisted jobs will be re-scored on the next run.', 'success'); onSaved() } catch (e) { toast(e.message, 'error') } finally { setSaving(false) }
  }
  const reparse = async () => {
    try { const r = await api.post(`/master-resumes/${resume.id}/reparse`); setText(JSON.stringify(r.structured, null, 2)) } catch (e) { toast(e.message, 'error') }
  }
  return (
    <Modal open onClose={onClose} wide title={`Review parsed resume · ${resume.name}`}
      footer={<>
        <label className="mr-auto flex items-center gap-2 text-sm"><input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} /> Use for matching</label>
        <Button variant="secondary" icon={RefreshCw} onClick={reparse}>Re-parse original</Button>
        <Button loading={saving} onClick={save}>Save</Button>
      </>}>
      <p className="mb-3 text-sm text-slate-500">
        Parsing is automatic and may need fixes. Check the employment dates, titles and bullets: generated resumes copy them <b>exactly</b>.
        Keys: <code>summary</code>, <code>skills</code> {'{category: [..]}'}, <code>experience</code> [{'{title, company, start, end, location, bullets}'}], <code>projects</code>, <code>education</code>, <code>certifications</code>.
      </p>
      <div className="grid gap-3 lg:grid-cols-2">
        <textarea className="input h-[60vh] font-mono text-xs" spellCheck={false} value={text} onChange={(e) => setText(e.target.value)} />
        <pre className="h-[60vh] overflow-auto whitespace-pre-wrap rounded-lg bg-slate-50 p-3 text-xs text-slate-600 dark:bg-slate-950 dark:text-slate-400">{resume.raw_text}</pre>
      </div>
    </Modal>
  )
}
