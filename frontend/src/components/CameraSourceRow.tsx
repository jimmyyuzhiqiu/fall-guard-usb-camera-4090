import { ArrowRight, CircleHelp, MonitorPlay, RefreshCw, ScanLine, Usb, VideoOff } from 'lucide-react'
import { useEffect, useState } from 'react'
import type { Camera, CameraDeviceKind, CameraDiscoverySlot, ConnectionMode } from '../types'
import { timeAgo } from '../utils/format'
import {
  cameraDeviceKindLabel,
  cameraSlotStatusLabel,
  cameraSlotTone,
  cameraStatusLabel,
  cameraTone,
  StatusDot,
} from './StatusDot'

interface CameraSourceRowProps {
  camera?: Camera
  slot?: CameraDiscoverySlot
  mode: ConnectionMode
  busy: boolean
  onRestart: (cameraId: string) => void
}

function DeviceKindIcon({ kind }: { kind: CameraDeviceKind }) {
  if (kind === 'virtual') return <MonitorPlay size={14} />
  if (kind === 'unknown') return <CircleHelp size={14} />
  return <Usb size={14} />
}

function unavailableLabel(camera: Camera | undefined, slot: CameraDiscoverySlot | undefined, failed: boolean) {
  if (!camera) return '未配置视频源'
  if (failed) return '实时画面加载失败'
  if (slot?.status === 'starting') return '正在启动摄像头桥'
  if (slot?.status === 'waiting') return '等待重新插入'
  if (slot?.status === 'error') return '摄像头桥接错误'
  if (slot?.status === 'disabled') return '摄像头已停用'
  if (camera.status === 'connecting') return '正在连接摄像头'
  if (camera.status === 'error') return '摄像头错误'
  if (camera.status === 'disabled') return '摄像头已停用'
  return '摄像头离线'
}

export function CameraSourceRow({ camera, slot, mode, busy, onRestart }: CameraSourceRowProps) {
  const [previewFailed, setPreviewFailed] = useState(false)
  const canShowLivePreview = mode === 'live'
    && Boolean(camera?.snapshotUrl)
    && (camera?.status === 'live' || camera?.status === 'stale')
    && (!slot || slot.status === 'streaming')
    && !previewFailed
  const showDemoPreview = mode === 'demo' && Boolean(camera)
  const room = slot?.room ?? camera?.room ?? '未分配房间'
  const kind = slot?.deviceKind ?? 'unknown'
  const statusTone = mode === 'demo'
    ? 'warning'
    : slot ? cameraSlotTone(slot.status) : camera ? cameraTone(camera.status) : 'muted'
  const statusLabel = mode === 'demo'
    ? '演示数据'
    : slot ? cameraSlotStatusLabel(slot.status) : camera ? cameraStatusLabel(camera.status) : '未配置'

  useEffect(() => {
    setPreviewFailed(false)
  }, [camera?.lastFrameAt, camera?.snapshotUrl, camera?.status, mode])

  const sourceDetail = slot?.deviceName
    ? `${cameraDeviceKindLabel(kind)} · ${slot.deviceName}`
    : camera?.sourceLabel ?? '未检测到 USB 摄像头'
  const statusDetail = slot?.lastError
    ? slot.lastError
    : slot?.status === 'waiting'
      ? slot.deviceName ? `上次发现 ${timeAgo(slot.lastSeenAt)}` : '等待实体 USB 摄像头'
      : slot?.status === 'starting'
        ? '正在启动 Windows FFmpeg 桥'
        : `最后画面 ${timeAgo(camera?.lastFrameAt ?? slot?.lastSeenAt)}`

  return (
    <div className="camera-operation-row">
      <div className="camera-operation-row__image camera-operation-row__preview">
        {showDemoPreview ? (
          <><img src={camera?.demoImage} alt={`${room}演示预览`} /><span>演示画面</span></>
        ) : canShowLivePreview ? (
          <>
            <img src={camera?.snapshotUrl} alt={`${room}${camera?.status === 'stale' ? '最后' : '当前'}画面`} onError={() => setPreviewFailed(true)} />
            <span>{camera?.status === 'stale' ? '最后画面' : '当前帧'}</span>
          </>
        ) : (
          <div className="camera-operation-row__empty" role="img" aria-label={`${room}${unavailableLabel(camera, slot, previewFailed)}`}>
            <VideoOff size={22} />
            <span>{unavailableLabel(camera, slot, previewFailed)}</span>
          </div>
        )}
      </div>

      <div className="camera-operation-row__source">
        <strong>{room}</strong>
        <small><DeviceKindIcon kind={kind} />{sourceDetail}</small>
        {slot ? <small className="camera-mapping"><span>{slot.slotId}</span><ArrowRight size={13} />{slot.room} · {slot.mode === 'auto' ? '自动映射' : '固定映射'}</small> : null}
      </div>

      <div className="camera-operation-row__state">
        <span><StatusDot tone={statusTone} pulse={mode === 'live' && statusLabel === '直播中'} />{statusLabel}</span>
        <small className={slot?.lastError ? 'camera-operation-row__error' : undefined}>{statusDetail}</small>
      </div>

      <div className="camera-operation-row__roi">
        <span><ScanLine size={15} />模型 ROI</span>
        <small>{camera ? `${camera.roi.width}% × ${camera.roi.height}% · 居中` : '等待视频源'}</small>
      </div>

      <button
        className="camera-operation-row__action"
        type="button"
        onClick={() => camera && onRestart(camera.id)}
        disabled={busy || !camera || slot?.status === 'disabled'}
        aria-label={`重连${room}摄像机`}
      >
        <RefreshCw size={16} className={busy ? 'spin' : ''} />重连
      </button>
    </div>
  )
}
