import { AlertCircle, Bell, Check, ChevronRight, Filter, ShieldCheck } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import type { FallEvent } from '../types'
import { feedbackLabel, formatScore, formatTime } from '../utils/format'

function eventTone(event: FallEvent) {
  if (event.status === 'open') return 'danger'
  if (event.feedback === 'accepted_motion') return 'warning'
  return 'normal'
}

export function EventRail({ events }: { events: FallEvent[] }) {
  const navigate = useNavigate()
  const openEvent = events.find((event) => event.status === 'open')
  const handled = events.filter((event) => event.status !== 'open').slice(0, 5)

  return (
    <aside className="event-rail" aria-label="最近事件">
      <header className="event-rail__header">
        <h2>最近事件</h2>
        <div><button className="select-button" type="button">全部 <ChevronRight size={14} /></button><button className="icon-button" type="button" aria-label="筛选事件"><Filter size={17} /></button></div>
      </header>
      {!openEvent ? (
        <div className="event-empty">
          <span><Bell size={30} /></span>
          <strong>暂无待处理警报</strong>
          <small>所有警报已处理</small>
        </div>
      ) : (
        <div className="active-event">
          <div className="active-event__title">
            <AlertCircle size={22} />
            <div><strong>疑似跌倒</strong><span>{openEvent.room}</span></div>
            <div><time>{formatTime(openEvent.occurredAt)}</time><span>置信度 {formatScore(openEvent.peakScore)}</span></div>
          </div>
          <div className="active-event__actions">
            <button type="button" onClick={() => navigate(`/events/${openEvent.id}`)}>查看现场</button>
            <button className="danger-button" type="button" onClick={() => navigate(`/events/${openEvent.id}`)}>确认安全</button>
          </div>
        </div>
      )}
      <section className="handled-events">
        <h3>已处理事件</h3>
        {handled.map((event) => (
          <Link className="event-row" to={`/events/${event.id}`} key={event.id}>
            <span className={`event-row__icon event-row__icon--${eventTone(event)}`}>
              {event.feedback === 'false_alarm' ? <ShieldCheck size={16} /> : <Check size={16} />}
            </span>
            <span><strong>{feedbackLabel(event.feedback)}</strong><small>{event.room}</small></span>
            <span><time>{formatTime(event.occurredAt)}</time><small>置信度 {formatScore(event.peakScore)}</small></span>
            <ChevronRight size={16} />
          </Link>
        ))}
      </section>
      <Link className="event-rail__all" to="/events">查看全部事件 <ChevronRight size={15} /></Link>
    </aside>
  )
}
