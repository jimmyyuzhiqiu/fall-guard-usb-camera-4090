import type { CameraDeviceKind, CameraDiscoveryStatus, CameraSlotStatus, CameraStatus } from '../types'

export type StatusTone = 'normal' | 'warning' | 'danger' | 'muted'

export function StatusDot({ tone = 'normal', pulse = false }: { tone?: StatusTone; pulse?: boolean }) {
  return <span className={`status-dot status-dot--${tone}${pulse ? ' status-dot--pulse' : ''}`} aria-hidden="true" />
}

export function cameraTone(status: CameraStatus): StatusTone {
  if (status === 'live') return 'normal'
  if (status === 'connecting' || status === 'stale') return 'warning'
  if (status === 'error') return 'danger'
  return 'muted'
}

export function cameraStatusLabel(status: CameraStatus) {
  if (status === 'live') return '正常'
  if (status === 'connecting') return '连接中'
  if (status === 'stale') return '画面冻结'
  if (status === 'error') return '错误'
  if (status === 'disabled') return '已停用'
  return '离线'
}

export function discoveryTone(status: CameraDiscoveryStatus): StatusTone {
  if (status === 'ready') return 'normal'
  if (status === 'scanning' || status === 'degraded' || status === 'stale') return 'warning'
  if (status === 'error') return 'danger'
  return 'muted'
}

export function discoveryStatusLabel(status: CameraDiscoveryStatus) {
  if (status === 'ready') return '自动发现正常'
  if (status === 'scanning') return '正在扫描 USB 摄像头'
  if (status === 'degraded') return '部分摄像头异常'
  if (status === 'stale') return '扫描心跳超时'
  if (status === 'error') return '自动发现错误'
  return '主机发现服务未上报'
}

export function cameraSlotTone(status: CameraSlotStatus): StatusTone {
  if (status === 'streaming') return 'normal'
  if (status === 'starting' || status === 'waiting') return 'warning'
  if (status === 'error') return 'danger'
  return 'muted'
}

export function cameraSlotStatusLabel(status: CameraSlotStatus) {
  if (status === 'streaming') return '直播中'
  if (status === 'starting') return '已分配，桥接中'
  if (status === 'waiting') return '等待重新插入'
  if (status === 'error') return '桥接错误'
  return '已停用'
}

export function cameraDeviceKindLabel(kind: CameraDeviceKind) {
  if (kind === 'physical') return '实体 USB'
  if (kind === 'virtual') return '虚拟摄像头'
  return '类型未知'
}
