import { useEffect, useState } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import { ToastProvider } from './components/ui'
import { getToken, setToken } from './lib/api'
import Login from './pages/Login'
import Dashboard from './pages/Dashboard'
import JobsPage from './pages/JobsPage'
import Contacts from './pages/Contacts'
import ImportPost from './pages/ImportPost'
import Resumes from './pages/Resumes'
import Emails from './pages/Emails'
import Applications from './pages/Applications'
import Interviews from './pages/Interviews'
import Logs from './pages/Logs'
import Health from './pages/Health'
import SettingsPage from './pages/Settings'

export default function App() {
  const [authed, setAuthed] = useState(!!getToken())
  useEffect(() => {
    const out = () => setAuthed(false)
    window.addEventListener('jobpilot:logout', out)
    return () => window.removeEventListener('jobpilot:logout', out)
  }, [])
  const logout = () => { setToken(null); setAuthed(false) }

  return (
    <ToastProvider>
      {!authed ? (
        <Login onLogin={() => setAuthed(true)} />
      ) : (
        <Routes>
          <Route element={<Layout onLogout={logout} />}>
            <Route index element={<Dashboard />} />
            <Route path="jobs" element={<JobsPage />} />
            <Route path="matched" element={<Navigate to="/jobs" replace />} />
            <Route path="import-post" element={<ImportPost />} />
            <Route path="contacts" element={<Contacts />} />
            <Route path="resumes" element={<Resumes />} />
            <Route path="emails" element={<Emails />} />
            <Route path="drafts" element={<Navigate to="/emails" replace />} />
            <Route path="sent" element={<Navigate to="/emails" replace />} />
            <Route path="applications" element={<Applications />} />
            <Route path="interviews" element={<Interviews />} />
            <Route path="logs" element={<Logs />} />
            <Route path="health" element={<Health />} />
            <Route path="settings" element={<SettingsPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      )}
    </ToastProvider>
  )
}
