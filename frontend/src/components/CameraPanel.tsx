import { useEffect, useState } from 'react'
import { Expand, ScanLine, VideoOff, X } from 'lucide-react'
import type { Camera, ConnectionMode } from '../types'
import { formatScore, formatTime } from '../utils/format'
import { cameraStatusLabel, cameraTone, StatusDot } from './StatusDot'

const EMPTY_TIMELINE = Array.from({ length: 42 }, () => 'gap' as const)

export function CameraPanel({ camera, mode }: { camera: Camera; mode: ConnectionMode }) {
  const liveSource = camera.streamUrl ?? camera.snapshotUrl
  const [mediaFailed, setMediaFailed] = useState(false)
  const [expanded, setExpanded] = useState(false)

  useEffect(() => {
    setMediaFailed(false)
    setExpanded(false)
  }, [camera.status, liveSource, mode])

  const isDemoMedia = mode === 'demo'
  const canShowLiveMedia = mode === 'live'
    && Boolean(liveSource)
    && (camera.status === 'live' || camera.status === 'stale')
    && !mediaFailed
  const canShowMedia = isDemoMedia || canShowLiveMedia
  const source = isDemoMedia ? camera.demoImage : liveSource
  const timeline = camera.timeline?.length === 42 ? camera.timeline : EMPTY_TIMELINE
  const unavailableTitle = mediaFailed
    ? '实时画面加载失败'
    : camera.status === 'connecting'
      ? '正在连接摄像头'
      : camera.status === 'error'
        ? '摄像头错误'
        : camera.status === 'disabled'
          ? '摄像头已停用'
          : '摄像头离线'
  const openFullscreen = () => {
    if (canShowMedia) setExpanded(true)
  }
  const handleMediaError = () => {
    setMediaFailed(true)
    setExpanded(false)
  }

  return (
    <>
      <article className="camera-panel">
        <header className="camera-panel__header">
          <div>
            <h2>{camera.room}</h2>
            <span className={`camera-status camera-status--${mode === 'demo' ? 'warning' : cameraTone(camera.status)}`}>
              <StatusDot tone={mode === 'demo' ? 'warning' : cameraTone(camera.status)} pulse={camera.status === 'live' && mode === 'live'} />
              {mode === 'demo' ? '演示' : cameraStatusLabel(camera.status)}
            </span>
          </div>
          <div className="camera-actions">
            <button className="icon-button" type="button" onClick={openFullscreen} disabled={!canShowMedia} aria-label={canShowMedia ? `全屏查看${camera.room}` : `${camera.room}无实时画面`}><Expand size={18} /></button>
          </div>
        </header>

        <button className={`camera-media${canShowMedia ? '' : ' camera-media--unavailable'}`} type="button" onClick={openFullscreen} disabled={!canShowMedia} aria-label={canShowMedia ? `打开${camera.room}画面` : `${camera.room}${unavailableTitle}`}>
          {canShowMedia ? (
            <>
              <img src={source} alt={`${camera.room}${isDemoMedia ? '演示' : '实时'}画面`} onError={handleMediaError} />
              <span className={`media-mode media-mode--${isDemoMedia ? 'demo' : 'live'}`}>
                <StatusDot tone={isDemoMedia || camera.status === 'stale' ? 'warning' : 'normal'} pulse={!isDemoMedia && camera.status === 'live'} />
                {isDemoMedia ? '演示画面' : camera.status === 'stale' ? '画面冻结' : '实时'}
              </span>
              <span className="camera-metric camera-metric--score">pFall&nbsp; {formatScore(camera.pfall)}</span>
              <span className="camera-metric camera-metric--latency">延迟&nbsp; {camera.latencyMs == null ? '—' : `${camera.latencyMs} ms`}</span>
              <span className="camera-metric camera-metric--time">{formatTime(camera.lastFrameAt)}</span>
              <span
                className="model-roi"
                style={{ left: `${camera.roi.x}%`, top: `${camera.roi.y}%`, width: `${camera.roi.width}%`, height: `${camera.roi.height}%` }}
              >
                <span><ScanLine size={13} />模型实际 ROI · 224×224</span>
              </span>
            </>
          ) : (
            <span className="camera-media__empty" role="img" aria-label={`${camera.room}${unavailableTitle}`}>
              <VideoOff size={28} />
              <strong>{unavailableTitle}</strong>
              <small>{camera.error || '没有可显示的实时画面'}</small>
            </span>
          )}
        </button>

        <div className="camera-timeline" aria-label={`${camera.room}最近六分钟状态`}>
          <div className="camera-timeline__times"><span>−5m</span><span>−4m</span><span>−3m</span><span>−2m</span><span>−1m</span><span>现在</span></div>
          <div className="camera-timeline__track">
            {timeline.map((state, index) => (
              <span key={index} className={state} />
            ))}
            <i />
          </div>
          <div className="camera-timeline__legend">
            <span><b className="legend-line legend-line--normal" />正常</span>
            <span><b className="legend-line legend-line--warning" />可疑</span>
            <span className="camera-timeline__live"><StatusDot tone={isDemoMedia ? 'warning' : canShowLiveMedia ? 'normal' : 'muted'} />{isDemoMedia ? '演示源' : canShowLiveMedia ? '直播' : '离线'}</span>
          </div>
        </div>
      </article>

      {expanded && canShowMedia && (
        <div className="media-dialog" role="dialog" aria-modal="true" aria-label={`${camera.room}画面`}>
          <button className="media-dialog__close" type="button" onClick={() => setExpanded(false)} aria-label="关闭全屏画面"><X /></button>
          <div className="media-dialog__body">
            <img src={source} alt={`${camera.room}放大画面`} onError={handleMediaError} />
            <span className="media-dialog__label">{camera.room} · {isDemoMedia ? '演示画面' : '实时画面'}</span>
            <span
              className="model-roi model-roi--expanded"
              style={{ left: `${camera.roi.x}%`, top: `${camera.roi.y}%`, width: `${camera.roi.width}%`, height: `${camera.roi.height}%` }}
            >
              <span><ScanLine size={13} />模型实际 ROI · 224×224</span>
            </span>
          </div>
        </div>
      )}
    </>
  )
}
