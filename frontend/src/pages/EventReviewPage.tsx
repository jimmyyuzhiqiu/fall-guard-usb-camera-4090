import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertCircle,
  ArrowLeft,
  Bell,
  Camera,
  Check,
  Clock3,
  Expand,
  Info,
  Pause,
  Play,
  ShieldCheck,
  Siren,
  Video,
  Volume2,
  X,
  Zap,
} from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { fetchEvent } from '../api/client'
import { ConnectionNotice } from '../components/ConnectionNotice'
import { ScoreTimeline } from '../components/ScoreTimeline'
import { StatusDot } from '../components/StatusDot'
import { Toast } from '../components/Toast'
import { useSystem } from '../state/SystemContext'
import type { FallEvent, FeedbackKind } from '../types'
import { formatDateTime, formatScore, formatTime } from '../utils/format'

const feedbackOptions: Array<{
  value: FeedbackKind
  title: string
  description: string
  icon: typeof Siren
  tone: string
}> = [
  { value: 'fall', title: '确认跌倒', description: '需要家人处理', icon: Siren, tone: 'danger' },
  { value: 'accepted_motion', title: '可接受的异常快速动作', description: '非跌倒，但通知有价值', icon: Zap, tone: 'warning' },
  { value: 'false_alarm', title: '误报警', description: '无跌倒或风险动作发生', icon: ShieldCheck, tone: 'normal' },
]

function DemoPlayer({ event }: { event: FallEvent }) {
  const [playing, setPlaying] = useState(false)
  const [seconds, setSeconds] = useState(18)
  const timer = useRef<number | undefined>(undefined)
  useEffect(() => {
    window.clearInterval(timer.current)
    if (playing) {
      timer.current = window.setInterval(() => setSeconds((current) => current >= 45 ? 0 : current + 1), 1_000)
    }
    return () => window.clearInterval(timer.current)
  }, [playing])
  return (
    <div className="event-player event-player--demo">
      <img src={event.thumbnailUrl} alt={`${event.room}事件演示回放画面`} />
      <span className="event-player__badge"><StatusDot tone="warning" />演示回放</span>
      <span className="event-player__room"><Video size={15} />{event.room}</span>
      <div className="event-player__controls">
        <button type="button" onClick={() => setPlaying((value) => !value)} aria-label={playing ? '暂停' : '播放'}>{playing ? <Pause /> : <Play />}</button>
        <Volume2 />
        <span>00:{String(seconds).padStart(2, '0')} / 00:45</span>
        <span className="player-spacer" />
        <span>1x</span>
        <button type="button" aria-label="全屏"><Expand /></button>
      </div>
    </div>
  )
}

function EventPlayer({ event }: { event: FallEvent }) {
  if (!event.clipUrl) return <DemoPlayer event={event} />
  return (
    <div className="event-player">
      <video src={event.clipUrl} poster={event.thumbnailUrl} controls preload="metadata">当前浏览器无法播放事件视频。</video>
      <span className="event-player__badge"><StatusDot />回放</span>
      <span className="event-player__room"><Video size={15} />{event.room}</span>
    </div>
  )
}

export function EventReviewPage() {
  const { eventId = '' } = useParams()
  const navigate = useNavigate()
  const { snapshot, mode, submitFeedback, closeEvent } = useSystem()
  const snapshotEvent = snapshot.events.find((event) => event.id === eventId)
  const [event, setEvent] = useState<FallEvent | undefined>(snapshotEvent)
  const [selected, setSelected] = useState<FeedbackKind | undefined>(snapshotEvent?.feedback)
  const [submitting, setSubmitting] = useState(false)
  const [message, setMessage] = useState('')
  const [liveExpanded, setLiveExpanded] = useState(false)

  useEffect(() => {
    setEvent(snapshotEvent)
    setSelected(snapshotEvent?.feedback)
  }, [snapshotEvent])

  useEffect(() => {
    if (mode !== 'live' || !eventId) return
    let active = true
    void fetchEvent(eventId).then((detail) => {
      if (active) {
        setEvent(detail)
        setSelected(detail.feedback)
      }
    }).catch(() => undefined)
    return () => { active = false }
  }, [eventId, mode])

  const camera = useMemo(() => snapshot.cameras.find((item) => item.id === event?.cameraId || item.room === event?.room), [event, snapshot.cameras])

  if (!event) {
    return <div className="page"><ConnectionNotice /><div className="list-empty">事件不存在或已被清理。<Link to="/events">返回事件列表</Link></div></div>
  }

  const currentSceneSource = camera?.snapshotUrl ?? event.currentSnapshotUrl ?? camera?.demoImage
  const liveSceneSource = camera?.streamUrl ?? currentSceneSource
  const hasLiveStream = mode === 'live' && Boolean(camera?.streamUrl)

  const handleClose = async () => {
    if (!selected) return
    setSubmitting(true)
    try {
      const feedbackResult = await submitFeedback(event.id, selected)
      const closeResult = await closeEvent(event.id)
      setMessage(`${feedbackResult.message}；${closeResult.message}`)
      window.setTimeout(() => navigate('/events'), 1_200)
    } catch (error) {
      setMessage(error instanceof Error ? `操作失败：${error.message}` : '操作失败，请稍后重试')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="review-page">
      <ConnectionNotice />
      <header className="review-heading">
        <Link to="/events" className="back-link"><ArrowLeft size={18} />返回事件</Link>
        <div><AlertCircle size={24} /><h2>疑似跌倒 · {event.room}</h2></div>
        <time>{formatDateTime(event.occurredAt)}</time>
        <span className="pending-label"><StatusDot tone="warning" />{event.status === 'open' ? '待确认' : '已处理'}</span>
        <strong className="mobile-peak"><small>峰值 pFall</small>{formatScore(event.peakScore)}</strong>
      </header>

      <div className="review-layout">
        <section className="review-main">
          <EventPlayer event={event} />
          <div className="event-timebar">
            <div><span>报警前 15 秒</span><strong>报警时刻 {formatTime(event.occurredAt)}</strong><span>报警后 30 秒</span></div>
            <div className="event-timebar__track"><i /><b /></div>
            <div className="event-timebar__ticks"><span>−15s</span><span>−10s</span><span>−5s</span><span>0s</span><span>+5s</span><span>+10s</span><span>+15s</span><span>+20s</span><span>+25s</span><span>+30s</span></div>
          </div>
          <ScoreTimeline points={event.scoreTimeline} peakScore={event.peakScore} />

          <div className="review-lower">
            <section className="event-log">
              <h3>事件日志</h3>
              {event.log.length === 0 ? <p>暂无详细日志</p> : event.log.map((entry, index) => (
                <div className="event-log__row" key={`${entry.at}-${index}`}>
                  <StatusDot tone={entry.level === 'alarm' ? 'danger' : entry.level === 'warning' ? 'warning' : entry.level === 'success' ? 'normal' : 'muted'} />
                  <time>{formatTime(entry.at)}</time><strong>{entry.label}</strong><span>{entry.detail}</span>
                </div>
              ))}
            </section>
            <section className="current-scene">
              <h3><StatusDot tone={camera?.status === 'live' ? 'normal' : 'warning'} />当前现场</h3>
              <div><img src={currentSceneSource} alt={`${event.room}当前现场`} /><span>{mode === 'live' && camera?.snapshotUrl ? '当前帧' : '演示'}</span></div>
              <button type="button" disabled={!liveSceneSource} onClick={() => setLiveExpanded(true)}><Video size={17} />打开实时画面</button>
            </section>
          </div>
        </section>

        <aside className="review-rail">
          <dl className="event-facts">
            <div><dt><Siren />峰值 pFall</dt><dd>{formatScore(event.peakScore)}</dd></div>
            <div><dt><Clock3 />确认持续时间</dt><dd>{event.confirmSeconds.toFixed(1)} 秒</dd></div>
            <div><dt><Camera />摄像机</dt><dd>{event.room}</dd></div>
            <div><dt><ShieldCheck />模型</dt><dd>VideoMAE v0.90</dd></div>
            <div><dt><Bell />通知发送</dt><dd>已发送给 {event.notifiedRecipients} 位家人</dd></div>
          </dl>
          <fieldset className="feedback-fieldset">
            <legend>请选择反馈 <span>（单选）</span></legend>
            {feedbackOptions.map(({ value, title, description, icon: Icon, tone }) => (
              <label key={value} className={`feedback-option feedback-option--${tone}${selected === value ? ' feedback-option--selected' : ''}`}>
                <input type="radio" name="feedback" value={value} checked={selected === value} onChange={() => setSelected(value)} />
                <span className="feedback-radio" />
                <Icon />
                <span><strong>{title}</strong><small>{description}</small></span>
                {value !== 'fall' && <Info size={17} className="feedback-info" />}
              </label>
            ))}
          </fieldset>
          <button className="safe-close-button" type="button" disabled={!selected || submitting} onClick={() => void handleClose()}>
            <Check size={19} />{submitting ? '正在保存…' : '确认安全并关闭'}
          </button>
          <p className="review-safety-note"><Info size={15} />本系统只通知家人复核，不会自动联系急救服务。</p>
        </aside>
      </div>
      {message && <Toast message={message} onClose={() => setMessage('')} />}
      {liveExpanded && liveSceneSource && (
        <div className="media-dialog" role="dialog" aria-modal="true" aria-label={`${event.room}实时画面`}>
          <button className="media-dialog__close" type="button" onClick={() => setLiveExpanded(false)} aria-label="关闭实时画面"><X /></button>
          <div className="media-dialog__body">
            <img src={liveSceneSource} alt={`${event.room}${hasLiveStream ? '实时' : '演示'}画面`} />
            <span className="media-dialog__label">{event.room} · {hasLiveStream ? '实时画面' : '演示画面'}</span>
          </div>
        </div>
      )}
    </div>
  )
}
