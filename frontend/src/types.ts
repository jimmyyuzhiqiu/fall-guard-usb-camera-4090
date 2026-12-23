export type ConnectionMode = 'loading' | 'live' | 'demo'
export type CameraStatus = 'live' | 'connecting' | 'stale' | 'offline' | 'error' | 'disabled'
export type CameraDiscoveryStatus = 'not_reporting' | 'scanning' | 'ready' | 'degraded' | 'stale' | 'error'
export type CameraDeviceKind = 'physical' | 'virtual' | 'unknown'
export type CameraSlotMode = 'auto' | 'explicit'
export type CameraSlotStatus = 'streaming' | 'starting' | 'waiting' | 'error' | 'disabled'
export type EventStatus = 'open' | 'notified' | 'acknowledged' | 'resolved'
export type FeedbackKind = 'fall' | 'accepted_motion' | 'false_alarm'
export type CameraTimelineState = 'normal' | 'warning' | 'gap'

export interface Roi {
  x: number
  y: number
  width: number
  height: number
}

export interface Camera {
  id: string
  room: string
  status: CameraStatus
  pfall: number
  latencyMs: number | null
  lastFrameAt: string | null
  sourceLabel: string
  snapshotUrl?: string
  streamUrl?: string
  demoImage: string
  roi: Roi
  fps?: number
  error?: string
  timeline?: CameraTimelineState[]
}

export interface CameraDiscoverySlot {
  slotId: string
  room: string
  mode: CameraSlotMode
  status: CameraSlotStatus
  deviceName: string | null
  deviceId: string | null
  deviceKind: CameraDeviceKind
  lastSeenAt: string | null
  lastError?: string
}

export interface HostCameraDevice {
  id: string
  name: string
  kind: CameraDeviceKind
  eligible: boolean
  reason?: string
  assignedSlot: string | null
}

export interface CameraDiscovery {
  status: CameraDiscoveryStatus
  autoDiscovery: boolean
  updatedAt: string | null
  scanIntervalSeconds: number
  message: string | null
  slots: CameraDiscoverySlot[]
  devices: HostCameraDevice[]
}

export interface ScorePoint {
  offsetSeconds: number
  score: number
}

export interface EventLogEntry {
  at: string
  level: 'alarm' | 'warning' | 'success' | 'info'
  label: string
  detail: string
}

export interface FallEvent {
  id: string
  cameraId: string
  room: string
  occurredAt: string
  startedAt: string
  peakScore: number
  confirmSeconds: number
  status: EventStatus
  feedback?: FeedbackKind
  clipUrl?: string
  thumbnailUrl?: string
  currentSnapshotUrl?: string
  notifiedRecipients: number
  scoreTimeline: ScorePoint[]
  log: EventLogEntry[]
}

export interface HealthStatus {
  model: string
  modelStatus: 'ready' | 'loading' | 'error'
  threshold: number
  confirmSeconds: number
  gpuName: string
  gpuUtilization: number | null
  gpuTemperature: number | null
  retentionDays: number
  diskFreeGb: number | null
  notificationStatus: 'ready' | 'error' | 'disabled'
  notificationChannels: number
}

export interface SystemSettings {
  threshold: number
  confirmSeconds: number
  mergeGapSeconds: number
  cooldownSeconds: number
  householdDedupSeconds: number
  preRollSeconds: number
  postRollSeconds: number
  retentionDays: number
}

export interface SystemSnapshot {
  cameras: Camera[]
  cameraDiscovery: CameraDiscovery
  events: FallEvent[]
  health: HealthStatus
  settings: SystemSettings
  alertsEnabled: boolean
  serverTime?: string
}

export interface OperationResult {
  ok: boolean
  message: string
}
