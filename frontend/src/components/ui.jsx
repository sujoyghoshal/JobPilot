import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { AlertTriangle, CheckCircle2, Info, Loader2, X } from 'lucide-react'

const cx = (...c) => c.filter(Boolean).join(' ')

export function Button({ variant = 'primary', size = 'md', icon: Icon, loading, className, children, ...props }) {
  const variants = {
    primary: 'bg-brand-600 text-white hover:bg-brand-700 disabled:bg-brand-600/50',
    secondary: 'border border-slate-300 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800',
    danger: 'bg-rose-600 text-white hover:bg-rose-700 disabled:bg-rose-600/50',
    success: 'bg-emerald-600 text-white hover:bg-emerald-700 disabled:bg-emerald-600/50',
    ghost: 'text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800',
  }
  const sizes = { sm: 'px-2.5 py-1.5 text-xs', md: 'px-3.5 py-2 text-sm' }
  return (
    <button className={cx('inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition disabled:cursor-not-allowed', variants[variant], sizes[size], className)}
      disabled={loading || props.disabled} {...props}>
      {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : Icon && <Icon className="h-4 w-4" />}
      {children}
    </button>
  )
}

export function Card({ title, actions, className, children, padded = true }) {
  return (
    <div className={cx('card', className)}>
      {(title || actions) && (
        <div className="flex items-center justify-between gap-2 border-b border-slate-200 px-4 py-3 dark:border-slate-800">
          <h3 className="text-sm font-semibold">{title}</h3>
          <div className="flex flex-wrap gap-2">{actions}</div>
        </div>
      )}
      <div className={padded ? 'p-4' : ''}>{children}</div>
    </div>
  )
}

const TONES = {
  gray: 'bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300',
  green: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-500/15 dark:text-emerald-300',
  blue: 'bg-blue-100 text-blue-800 dark:bg-blue-500/15 dark:text-blue-300',
  yellow: 'bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300',
  red: 'bg-rose-100 text-rose-800 dark:bg-rose-500/15 dark:text-rose-300',
  purple: 'bg-violet-100 text-violet-800 dark:bg-violet-500/15 dark:text-violet-300',
  orange: 'bg-orange-100 text-orange-800 dark:bg-orange-500/15 dark:text-orange-300',
}
export function Badge({ tone = 'gray', children, className }) {
  return <span className={cx('inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium', TONES[tone], className)}>{children}</span>
}

const STATUS_TONE = {
  offer: 'green', interview: 'blue', assessment: 'purple', applied: 'green', emailed: 'green', no_response: 'gray', bounced: 'red', acknowledged: 'yellow',
  recruiter_response: 'orange', follow_up_required: 'orange', rejected: 'red', not_applied: 'gray', withdrawn: 'gray',
  sent: 'green', draft_created: 'yellow', pending_review: 'orange', failed: 'red', cancelled: 'gray', sending: 'blue',
  verified: 'green', domain_match: 'blue', unverified: 'yellow', not_found: 'gray', invalid_domain: 'red',
  success: 'green', partial: 'yellow', running: 'blue', skipped: 'gray',
  INFO: 'blue', WARNING: 'yellow', ERROR: 'red', scheduled: 'blue', invited: 'purple', completed: 'green',
}
export const label = (s) => (s || '').replace(/_/g, ' ').replace(/\b\w/g, (m) => m.toUpperCase())
export function StatusBadge({ status }) {
  return <Badge tone={STATUS_TONE[status] || 'gray'}>{status === 'not_found' ? 'HR Email Not Found' : label(status)}</Badge>
}
export function ScoreBadge({ score }) {
  if (score === null || score === undefined) return <Badge>—</Badge>
  const tone = score >= 90 ? 'green' : score >= 80 ? 'blue' : score >= 65 ? 'yellow' : 'red'
  return <Badge tone={tone} className="tabular-nums">{Math.round(score)}%</Badge>
}
export function DemoBadge() {
  return <Badge tone="purple">DEMO DATA</Badge>
}

export function Field({ label: l, children, hint }) {
  return (
    <label className="block">
      {l && <span className="label">{l}</span>}
      {children}
      {hint && <span className="mt-1 block text-xs text-slate-400">{hint}</span>}
    </label>
  )
}

export function Spinner({ className }) {
  return <Loader2 className={cx('h-5 w-5 animate-spin text-slate-400', className)} />
}

export function Empty({ icon: Icon = Info, title, children }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 py-12 text-center text-slate-500">
      <Icon className="h-8 w-8 text-slate-300 dark:text-slate-600" />
      <p className="font-medium text-slate-600 dark:text-slate-300">{title}</p>
      {children && <div className="max-w-md text-sm">{children}</div>}
    </div>
  )
}

export function Modal({ open, onClose, title, children, footer, wide }) {
  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && onClose?.()
    if (open) window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-900/50 p-4 backdrop-blur-sm" onMouseDown={onClose}>
      <div className={cx('card my-8 w-full', wide ? 'max-w-4xl' : 'max-w-lg')} onMouseDown={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3 dark:border-slate-800">
          <h3 className="font-semibold">{title}</h3>
          <button onClick={onClose} className="rounded p-1 hover:bg-slate-100 dark:hover:bg-slate-800"><X className="h-4 w-4" /></button>
        </div>
        <div className="p-5">{children}</div>
        {footer && <div className="flex justify-end gap-2 border-t border-slate-200 px-5 py-3 dark:border-slate-800">{footer}</div>}
      </div>
    </div>
  )
}

export function Drawer({ open, onClose, title, children }) {
  if (!open) return null
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-slate-900/40" onMouseDown={onClose}>
      <div className="h-full w-full max-w-2xl overflow-y-auto bg-white shadow-xl dark:bg-slate-900" onMouseDown={(e) => e.stopPropagation()}>
        <div className="sticky top-0 z-10 flex items-center justify-between border-b border-slate-200 bg-white/95 px-5 py-3 backdrop-blur dark:border-slate-800 dark:bg-slate-900/95">
          <h3 className="truncate pr-4 font-semibold">{title}</h3>
          <button onClick={onClose} className="rounded p-1 hover:bg-slate-100 dark:hover:bg-slate-800"><X className="h-4 w-4" /></button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  )
}

export function Table({ columns, rows, rowKey = 'id', onRowClick, empty }) {
  if (!rows?.length) return empty || <Empty title="Nothing here yet" />
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full divide-y divide-slate-200 dark:divide-slate-800">
        <thead className="bg-slate-50 dark:bg-slate-900/60">
          <tr>{columns.map((c) => <th key={c.key} className={cx('th', c.className)}>{c.title}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
          {rows.map((r) => (
            <tr key={r[rowKey]} onClick={onRowClick ? () => onRowClick(r) : undefined}
              className={cx(onRowClick && 'cursor-pointer', 'hover:bg-slate-50 dark:hover:bg-slate-800/40')}>
              {columns.map((c) => <td key={c.key} className={cx('td', c.className)}>{c.render ? c.render(r) : r[c.key] ?? '—'}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function PageHeader({ title, subtitle, actions }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {subtitle && <p className="mt-0.5 text-sm text-slate-500">{subtitle}</p>}
      </div>
      <div className="flex flex-wrap gap-2">{actions}</div>
    </div>
  )
}

// ---------- Toasts ----------
const ToastCtx = createContext(() => {})
export function ToastProvider({ children }) {
  const [items, setItems] = useState([])
  const push = useCallback((message, tone = 'info') => {
    const id = Math.random().toString(36).slice(2)
    setItems((x) => [...x, { id, message, tone }])
    setTimeout(() => setItems((x) => x.filter((i) => i.id !== id)), 5000)
  }, [])
  const icons = { success: CheckCircle2, error: AlertTriangle, info: Info }
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="fixed bottom-4 right-4 z-[60] flex w-80 flex-col gap-2">
        {items.map((t) => {
          const I = icons[t.tone] || Info
          return (
            <div key={t.id} className={cx('card flex items-start gap-2 p-3 text-sm',
              t.tone === 'error' && 'border-rose-300 dark:border-rose-800', t.tone === 'success' && 'border-emerald-300 dark:border-emerald-800')}>
              <I className={cx('mt-0.5 h-4 w-4 shrink-0', t.tone === 'error' ? 'text-rose-500' : t.tone === 'success' ? 'text-emerald-500' : 'text-brand-500')} />
              <span className="break-words">{t.message}</span>
            </div>
          )
        })}
      </div>
    </ToastCtx.Provider>
  )
}
export const useToast = () => useContext(ToastCtx)

// ---------- Data hook ----------
export function useAsync(fn, deps = []) {
  const [state, setState] = useState({ data: null, loading: true, error: null })
  const run = useCallback(async () => {
    setState((s) => ({ ...s, loading: true }))
    try { setState({ data: await fn(), loading: false, error: null }) } catch (e) { setState({ data: null, loading: false, error: e }) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  useEffect(() => { run() }, [run])
  return { ...state, reload: run }
}

export function fmtDate(v, withTime = false) {
  if (!v) return '—'
  const d = new Date(v.length === 10 ? `${v}T00:00:00` : v.endsWith('Z') || v.includes('+') ? v : `${v}Z`)
  return withTime
    ? d.toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
    : d.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' })
}

export function Tabs({ tabs, value, onChange }) {
  return (
    <div className="mb-4 flex gap-1 border-b border-slate-200 dark:border-slate-800">
      {tabs.map(([k, l]) => (
        <button key={k} onClick={() => onChange(k)}
          className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium ${value === k ? 'border-brand-600 text-brand-700 dark:text-brand-400' : 'border-transparent text-slate-500 hover:text-slate-700 dark:hover:text-slate-300'}`}>{l}</button>
      ))}
    </div>
  )
}
