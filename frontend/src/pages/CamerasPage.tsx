import { Camera, Usb } from 'lucide-react'
import { useState } from 'react'
import { CameraPanel } from '../components/CameraPanel'
import { CameraSourceRow } from '../components/CameraSourceRow'
import { ConnectionNotice } from '../components/ConnectionNotice'
import { DiscoveredDeviceList } from '../components/DiscoveredDeviceList'
import { discoveryStatusLabel, discoveryTone, StatusDot } from '../components/StatusDot'
import { Toast } from '../components/Toast'
import { useSystem } from '../state/SystemContext'
import { timeAgo } from '../utils/format'

export function CamerasPage() {
  const { snapshot, mode, restartCamera } = useSystem()
  const [busy, setBusy] = useState<string | null>(null)
  const [message, setMessage] = useState('')
  const discovery = snapshot.cameraDiscovery
  const cameraById = new Map(snapshot.cameras.map((camera) => [camera.id, camera]))
  const cameraByRoom = new Map(snapshot.cameras.map((camera) => [camera.room, camera]))
  const sourceRows = discovery.slots.length > 0
    ? discovery.slots.map((slot, index) => ({
        slot,
        camera: cameraById.get(slot.slotId) ?? cameraByRoom.get(slot.room) ?? snapshot.cameras[index],
      }))
    : snapshot.cameras.map((camera) => ({ camera, slot: undefined }))
  const discoveryLabel = mode === 'demo' ? '演示模式' : discoveryStatusLabel(discovery.status)
  const scanHeartbeat = `${discovery.autoDiscovery ? '自动扫描' : '自动扫描未启用'}${discovery.scanIntervalSeconds > 0 ? ` · 每 ${discovery.scanIntervalSeconds} 秒` : ''} · 更新 ${timeAgo(discovery.updatedAt)}`
  const showDiscoveryDiagnostic = ['error', 'stale', 'not_reporting'].includes(discovery.status) && discovery.message
  const heartbeatDetail = mode === 'demo'
    ? '不会扫描本机 USB 摄像头'
    : showDiscoveryDiagnostic ? `${discovery.message} · ${scanHeartbeat}` : scanHeartbeat
  const handleRestart = async (id: string) => {
    setBusy(id)
    try { setMessage((await restartCamera(id)).message) } catch (error) { setMessage(error instanceof Error ? error.message : '重连失败') } finally { setBusy(null) }
  }
  return (
    <div className="page page--operations">
      <ConnectionNotice />
      <header className="page-heading"><div><h2>摄像机</h2><p>按房间管理固定 USB 来源；预览不会启动额外模型实例。</p></div></header>
      <section className="operation-section">
        <header>
          <Camera size={19} />
          <div><h3>视频来源</h3><p>主机会按设备身份自动恢复 cam1 / cam2 房间映射，避免 USB 索引漂移。</p></div>
          <div className="camera-discovery-heartbeat">
            <span><StatusDot tone={mode === 'demo' ? 'warning' : discoveryTone(discovery.status)} pulse={mode === 'live' && discovery.status === 'ready'} />{discoveryLabel}</span>
            <small>{heartbeatDetail}</small>
          </div>
        </header>
        {sourceRows.map(({ camera, slot }, index) => (
          <CameraSourceRow
            key={slot?.slotId ?? camera?.id ?? index}
            camera={camera}
            slot={slot}
            mode={mode}
            busy={Boolean(camera && busy === camera.id)}
            onRestart={(cameraId) => void handleRestart(cameraId)}
          />
        ))}
      </section>
      <section className="operation-section device-discovery-section">
        <header>
          <Usb size={19} />
          <div><h3>未分配与忽略设备</h3><p>实体 USB 会自动接入空闲房间；虚拟摄像头默认不参与自动分配。</p></div>
        </header>
        <DiscoveredDeviceList devices={discovery.devices} mode={mode} status={discovery.status} />
      </section>
      <section className="camera-preview-section"><h3>布局预览</h3><div className="camera-grid camera-grid--compact">{snapshot.cameras.map((camera) => <CameraPanel key={camera.id} camera={camera} mode={mode} />)}</div></section>
      {message && <Toast message={message} onClose={() => setMessage('')} />}
    </div>
  )
}
