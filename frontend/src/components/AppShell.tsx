import { useEffect, useMemo, useState } from 'react'
import {
  Bell,
  Camera,
  ChevronDown,
  Clock3,
  LayoutDashboard,
  ListChecks,
  Settings,
  ShieldCheck,
  UserRound,
} from 'lucide-react'
import { NavLink, useLocation } from 'react-router-dom'
import { useSystem } from '../state/SystemContext'
import { formatDateTime } from '../utils/format'
import { HealthBar } from './HealthBar'
import { StatusDot } from './StatusDot'

const navItems = [
  { to: '/', label: '总览', icon: LayoutDashboard },
  { to: '/events', label: '事件', icon: ListChecks },
  { to: '/cameras', label: '摄像机', icon: Camera },
  { to: '/notifications', label: '通知', icon: Bell },
  { to: '/settings', label: '设置', icon: Settings },
]

const mobileNavItems = [navItems[0], navItems[1], navItems[2], navItems[4]]

function pageTitle(pathname: string) {
  if (pathname.startsWith('/events/')) return '事件复核'
  return navItems.find((item) => item.to !== '/' && pathname.startsWith(item.to))?.label ?? '实时监控'
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const location = useLocation()
  const { mode, snapshot } = useSystem()
  const [now, setNow] = useState(new Date())
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 1_000)
    return () => window.clearInterval(timer)
  }, [])
  const title = useMemo(() => pageTitle(location.pathname), [location.pathname])

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <NavLink className="brand" to="/" aria-label="居家守护总览">
          <span className="brand-mark"><ShieldCheck size={19} /></span>
          <span>居家守护</span>
        </NavLink>
        <nav className="sidebar-nav" aria-label="主导航">
          {navItems.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to} end={to === '/'} className={({ isActive }) => isActive ? 'nav-item nav-item--active' : 'nav-item'}>
              <Icon size={21} strokeWidth={1.75} />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>
        <button className="family-mode" type="button">
          <UserRound size={20} />
          <span>家庭模式</span>
          <ChevronDown size={15} />
        </button>
      </aside>

      <header className="topbar">
        <h1>{title}</h1>
        <div className="topbar-status">
          <span className={mode === 'live' ? 'system-state system-state--live' : 'system-state system-state--demo'}>
            <StatusDot tone={mode === 'live' ? 'normal' : 'warning'} pulse={mode === 'live'} />
            {mode === 'live' ? '系统正常' : mode === 'loading' ? '正在连接' : '演示数据'}
          </span>
          <span className="topbar-time"><Clock3 size={18} />{formatDateTime(now.toISOString())}</span>
          <button className="alert-toggle" type="button" aria-pressed={snapshot.alertsEnabled}>
            <Bell size={18} />
            {snapshot.alertsEnabled ? '警报已启用' : '警报已暂停'}
            <ChevronDown size={15} />
          </button>
        </div>
      </header>

      <main className="app-main">{children}</main>
      <HealthBar />

      <nav className="mobile-nav" aria-label="手机导航">
        {mobileNavItems.map(({ to, label, icon: Icon }) => (
          <NavLink key={to} to={to} end={to === '/'} className={({ isActive }) => isActive ? 'mobile-nav-item mobile-nav-item--active' : 'mobile-nav-item'}>
            <Icon size={22} strokeWidth={1.75} />
            <span>{to === '/' ? '监控' : label}</span>
          </NavLink>
        ))}
      </nav>
    </div>
  )
}
