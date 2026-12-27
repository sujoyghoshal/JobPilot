import { useState } from 'react'
import { Lock, Sparkles } from 'lucide-react'
import { Button, Field } from '../components/ui'
import { api, setToken } from '../lib/api'

export default function Login({ onLogin }) {
  const [form, setForm] = useState({ username: 'admin', password: '' })
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    setLoading(true)
    setError('')
    try {
      const { access_token } = await api.post('/auth/login', form)
      setToken(access_token)
      onLogin()
    } catch (err) {
      setError(err.status === 429 ? 'Too many attempts. Wait a minute and try again.' : err.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-brand-50 to-slate-100 p-4 dark:from-slate-950 dark:to-slate-900">
      <form onSubmit={submit} className="card w-full max-w-sm space-y-4 p-7">
        <div className="flex items-center gap-2">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-600 text-white"><Sparkles className="h-5 w-5" /></div>
          <div>
            <h1 className="text-lg font-semibold">JobPilot AI</h1>
            <p className="text-xs text-slate-500">Admin sign in</p>
          </div>
        </div>
        <Field label="Username"><input className="input" autoComplete="username" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} /></Field>
        <Field label="Password"><input className="input" type="password" autoComplete="current-password" autoFocus value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></Field>
        {error && <p className="text-sm text-rose-600">{error}</p>}
        <Button type="submit" icon={Lock} loading={loading} className="w-full">Sign in</Button>
      </form>
    </div>
  )
}
