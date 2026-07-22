import { Navigate, Route, Routes } from 'react-router-dom'
import { AppShell } from './components/AppShell'
import { LoginScreen } from './components/LoginScreen'
import { CamerasPage } from './pages/CamerasPage'
import { EventReviewPage } from './pages/EventReviewPage'
import { EventsPage } from './pages/EventsPage'
import { NotificationsPage } from './pages/NotificationsPage'
import { OverviewPage } from './pages/OverviewPage'
import { SettingsPage } from './pages/SettingsPage'
import { SystemProvider, useSystem } from './state/SystemContext'

function ConsoleRoutes() {
  const { authState } = useSystem()
  if (authState === 'checking') return <div className="boot-screen"><span className="boot-spinner" /><strong>正在连接居家守护</strong><small>检查本地服务与登录状态…</small></div>
  if (authState === 'required') return <LoginScreen />
  return (
    <AppShell>
      <Routes>
        <Route path="/" element={<OverviewPage />} />
        <Route path="/events" element={<EventsPage />} />
        <Route path="/events/:eventId" element={<EventReviewPage />} />
        <Route path="/cameras" element={<CamerasPage />} />
        <Route path="/notifications" element={<NotificationsPage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AppShell>
  )
}

export default function App() {
  return (
    <SystemProvider>
      <ConsoleRoutes />
    </SystemProvider>
  )
}
