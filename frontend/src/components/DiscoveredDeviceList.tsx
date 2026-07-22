import { CircleHelp, MonitorPlay, Usb } from 'lucide-react'
import type { CameraDeviceKind, CameraDiscoveryStatus, ConnectionMode, HostCameraDevice } from '../types'
import { cameraDeviceKindLabel, StatusDot } from './StatusDot'

function DeviceIcon({ kind }: { kind: CameraDeviceKind }) {
  if (kind === 'virtual') return <MonitorPlay size={19} />
  if (kind === 'unknown') return <CircleHelp size={19} />
  return <Usb size={19} />
}

function emptyMessage(mode: ConnectionMode, status: CameraDiscoveryStatus) {
  if (mode === 'demo') return '演示模式不会扫描本机 USB 摄像头。'
  if (status === 'not_reporting') return '等待 Windows 主机摄像头发现服务上报。'
  if (status === 'scanning') return '正在扫描 Windows 摄像头设备。'
  return '没有待自动分配或被忽略的设备。'
}

export function DiscoveredDeviceList({
  devices,
  mode,
  status,
}: {
  devices: HostCameraDevice[]
  mode: ConnectionMode
  status: CameraDiscoveryStatus
}) {
  const unassigned = devices.filter((device) => !device.assignedSlot)

  if (unassigned.length === 0) {
    return <div className="device-discovery-empty"><Usb size={18} /><span>{emptyMessage(mode, status)}</span></div>
  }

  return (
    <div className="device-discovery-list">
      {unassigned.map((device) => (
        <div className="device-discovery-row" key={device.id}>
          <span className="device-discovery-row__icon"><DeviceIcon kind={device.kind} /></span>
          <div className="device-discovery-row__identity">
            <strong>{device.name}</strong>
            <small>{cameraDeviceKindLabel(device.kind)}</small>
          </div>
          <span className="device-discovery-row__status">
            <StatusDot tone={device.eligible ? 'warning' : 'muted'} />
            {device.eligible ? '已发现，等待自动分配' : '已忽略'}
          </span>
          <small className="device-discovery-row__reason">
            {device.reason ?? (device.eligible ? '空闲房间出现后将自动接入' : '不参与自动接入')}
          </small>
        </div>
      ))}
    </div>
  )
}
