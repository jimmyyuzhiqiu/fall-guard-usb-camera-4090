import { Bell, X } from 'lucide-react'
import { useState } from 'react'
import { CameraPanel } from '../components/CameraPanel'
import { ConnectionNotice } from '../components/ConnectionNotice'
import { EventRail } from '../components/EventRail'
import { useSystem } from '../state/SystemContext'

export function OverviewPage() {
  const { snapshot, mode } = useSystem()
  const [eventDrawerOpen, setEventDrawerOpen] = useState(false)
  const openEvents = snapshot.events.filter((event) => event.status === 'open').length

  return (
    <div className="overview-layout">
      <section className="overview-content">
        <ConnectionNotice />
        <button className="event-drawer-trigger" type="button" onClick={() => setEventDrawerOpen(true)}>
          <Bell size={18} />
          <span>最近事件</span>
          {openEvents > 0 && <strong>{openEvents} 条待处理</strong>}
        </button>
        <div className="camera-grid">
          {snapshot.cameras.map((camera) => <CameraPanel key={camera.id} camera={camera} mode={mode} />)}
        </div>
      </section>
      <div className={`event-drawer${eventDrawerOpen ? ' event-drawer--open' : ''}`}>
        <button className="event-drawer-backdrop" type="button" aria-label="关闭最近事件" onClick={() => setEventDrawerOpen(false)} />
        <div className="event-drawer__panel">
          <button className="event-drawer__close" type="button" aria-label="关闭最近事件" onClick={() => setEventDrawerOpen(false)}><X size={20} /></button>
          <EventRail events={snapshot.events} />
        </div>
      </div>
    </div>
  )
}
