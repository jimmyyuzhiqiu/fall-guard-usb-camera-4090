import { useMemo, useState } from 'react'
import { AlertCircle, CheckCircle2, ChevronRight, Filter, Search } from 'lucide-react'
import { Link } from 'react-router-dom'
import { ConnectionNotice } from '../components/ConnectionNotice'
import { useSystem } from '../state/SystemContext'
import { feedbackLabel, formatDateTime, formatScore } from '../utils/format'

type EventFilter = 'all' | 'open' | 'fall' | 'accepted_motion' | 'false_alarm'

export function EventsPage() {
  const { snapshot } = useSystem()
  const [filter, setFilter] = useState<EventFilter>('all')
  const [query, setQuery] = useState('')
  const events = useMemo(() => snapshot.events.filter((event) => {
    if (filter === 'open' && event.status !== 'open') return false
    if (!['all', 'open'].includes(filter) && event.feedback !== filter) return false
    return `${event.room} ${feedbackLabel(event.feedback)}`.includes(query.trim())
  }), [filter, query, snapshot.events])

  return (
    <div className="page page--events">
      <ConnectionNotice />
      <header className="page-heading">
        <div><h2>事件记录</h2><p>复核每一次通知并保留人工反馈，模型不会自动拨打急救电话。</p></div>
        <label className="search-field"><Search size={17} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜索房间或反馈" /></label>
      </header>
      <div className="filter-row" role="group" aria-label="事件筛选">
        <Filter size={17} />
        {[
          ['all', '全部'], ['open', '待处理'], ['fall', '确认跌倒'],
          ['accepted_motion', '异常快速动作'], ['false_alarm', '误报警'],
        ].map(([value, label]) => (
          <button key={value} type="button" className={filter === value ? 'filter-button filter-button--active' : 'filter-button'} onClick={() => setFilter(value as EventFilter)}>{label}</button>
        ))}
      </div>
      <section className="event-list" aria-label="事件列表">
        <div className="event-list__head"><span>事件</span><span>发生时间</span><span>峰值</span><span>处理状态</span><span /></div>
        {events.length === 0 ? <div className="list-empty">没有符合条件的事件</div> : events.map((event) => (
          <Link to={`/events/${event.id}`} className={`event-list-row${event.status === 'open' ? ' event-list-row--open' : ''}`} key={event.id}>
            <span className="event-list-row__title">
              {event.status === 'open' ? <AlertCircle /> : <CheckCircle2 />}
              <span><strong>{event.status === 'open' ? '疑似跌倒' : feedbackLabel(event.feedback)}</strong><small>{event.room}</small></span>
            </span>
            <time>{formatDateTime(event.occurredAt)}</time>
            <span className="score-value">{formatScore(event.peakScore)}</span>
            <span className={`state-label state-label--${event.status === 'open' ? 'danger' : 'normal'}`}>{event.status === 'open' ? '待确认' : '已处理'}</span>
            <ChevronRight size={18} />
          </Link>
        ))}
      </section>
    </div>
  )
}
