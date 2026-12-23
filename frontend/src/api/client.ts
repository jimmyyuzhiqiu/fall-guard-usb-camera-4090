import { demoImagesByRoom } from '../data/demo'
import type {
  Camera,
  CameraDeviceKind,
  CameraDiscovery,
  CameraDiscoverySlot,
  CameraDiscoveryStatus,
  FallEvent,
  FeedbackKind,
  HealthStatus,
  HostCameraDevice,
  OperationResult,
  ScorePoint,
  SystemSettings,
  SystemSnapshot,
} from '../types'

const API_BASE = '/api/v1'

type JsonRecord = Record<string, unknown>

function record(value: unknown): JsonRecord {
  return value && typeof value === 'object' ? value as JsonRecord : {}
}

function list(value: unknown): unknown[] {
  if (Array.isArray(value)) return value
  const item = record(value)
  for (const key of ['items', 'data', 'results', 'cameras', 'events']) {
    if (Array.isArray(item[key])) return item[key] as unknown[]
  }
  return []
}

function text(value: unknown, fallback = ''): string {
  return typeof value === 'string' ? value : fallback
}

function number(value: unknown, fallback = 0): number {
  const parsed = typeof value === 'number' ? value : Number(value)
  return Number.isFinite(parsed) ? parsed : fallback
}

function bool(value: unknown, fallback = false): boolean {
  return typeof value === 'boolean' ? value : fallback
}

function enumValue<T extends string>(value: unknown, allowed: readonly T[], fallback: T): T {
  const normalized = text(value).toLowerCase() as T
  return allowed.includes(normalized) ? normalized : fallback
}

function absoluteMediaUrl(value: unknown): string | undefined {
  const path = text(value)
  if (!path) return undefined
  if (/^(https?:|blob:|data:)/.test(path)) return path
  return path.startsWith('/') ? path : `/${path}`
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

async function request<T>(path: string, init?: RequestInit, timeoutMs = 3_000, base = API_BASE): Promise<T> {
  const controller = new AbortController()
  const timeout = window.setTimeout(() => controller.abort(), timeoutMs)
  try {
    const response = await fetch(`${base}${path}`, {
      ...init,
      signal: controller.signal,
      credentials: 'same-origin',
      headers: {
        Accept: 'application/json',
        ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
        ...init?.headers,
      },
    })
    if (!response.ok) {
      let detail = response.statusText
      try { detail = text(record(await response.json()).detail, detail) } catch { /* no JSON body */ }
      throw new ApiError(response.status, detail || `HTTP ${response.status}`)
    }
    return await response.json() as T
  } finally {
    window.clearTimeout(timeout)
  }
}

export function isUnauthorized(error: unknown): error is ApiError {
  return error instanceof ApiError && error.status === 401
}

export async function checkAuth(): Promise<boolean> {
  try {
    const result = record(await request<unknown>('/auth/me', undefined, 3_000, '/api'))
    return bool(result.authenticated)
  } catch (error) {
    if (isUnauthorized(error)) return false
    throw error
  }
}

export async function login(password: string): Promise<void> {
  await request('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ password }),
  }, 5_000, '/api')
}

export async function logout(): Promise<void> {
  await request('/auth/logout', { method: 'POST' }, 3_000, '/api')
}

function normalizeCamera(value: unknown, index: number): Camera {
  const item = record(value)
  const room = text(item.room ?? item.name, index === 0 ? '客厅' : '书房')
  const rawStatus = text(item.status, 'offline').toLowerCase()
  const allowedStatus = ['live', 'connecting', 'stale', 'offline', 'error', 'disabled']
  const roiData = record(item.roi)
  return {
    id: text(item.id ?? item.camera_id, `camera-${index + 1}`),
    room,
    status: (allowedStatus.includes(rawStatus)
      ? rawStatus
      : ['online', 'running', 'ready'].includes(rawStatus) ? 'live'
        : ['starting', 'restarting'].includes(rawStatus) ? 'connecting' : 'offline') as Camera['status'],
    pfall: number(item.pfall ?? item.fall_score ?? item.score),
    latencyMs: item.inference_latency_ms == null && item.latency_ms == null
      ? null
      : number(item.inference_latency_ms ?? item.latency_ms),
    lastFrameAt: text(item.last_frame_at ?? item.lastFrameAt) || null,
    sourceLabel: text(item.source_label ?? item.source ?? item.source_kind, 'USB 摄像机'),
    snapshotUrl: absoluteMediaUrl(item.snapshot_url ?? item.snapshotUrl),
    streamUrl: absoluteMediaUrl(item.stream_url ?? item.streamUrl),
    demoImage: demoImagesByRoom[room] ?? demoImagesByRoom.客厅,
    roi: {
      x: number(roiData.x, 37.5),
      y: number(roiData.y, 10),
      width: number(roiData.width ?? roiData.w, 25),
      height: number(roiData.height ?? roiData.h, 80),
    },
    fps: item.observed_fps == null && item.fps == null ? undefined : number(item.observed_fps ?? item.fps),
    error: text(item.last_error ?? item.error) || undefined,
    timeline: list(item.timeline).map((state) => {
      const normalized = text(state).toLowerCase()
      return ['normal', 'warning', 'gap'].includes(normalized) ? normalized : 'gap'
    }) as Camera['timeline'],
  }
}

const DISCOVERY_STATUSES = ['not_reporting', 'scanning', 'ready', 'degraded', 'stale', 'error'] as const
const SLOT_STATUSES = ['streaming', 'starting', 'waiting', 'error', 'disabled'] as const
const SLOT_MODES = ['auto', 'explicit'] as const

function normalizeDeviceKind(value: unknown, isVirtual: unknown = false): CameraDeviceKind {
  const raw = text(value).toLowerCase()
  if (bool(isVirtual) || ['virtual', 'virtual_camera', 'software'].includes(raw)) return 'virtual'
  if (['physical', 'physical_usb', 'usb', 'uvc', 'directshow'].includes(raw)) return 'physical'
  return 'unknown'
}

function normalizeDiscoverySlot(value: unknown, index: number): CameraDiscoverySlot {
  const item = record(value)
  return {
    slotId: text(item.slot_id ?? item.slotId ?? item.id, `cam${index + 1}`),
    room: text(item.room ?? item.name, index === 0 ? '客厅' : '书房'),
    mode: enumValue(item.mode, SLOT_MODES, 'auto'),
    status: enumValue(item.status, SLOT_STATUSES, 'waiting'),
    deviceName: text(item.device_name ?? item.deviceName) || null,
    deviceId: text(item.device_id ?? item.deviceId) || null,
    deviceKind: normalizeDeviceKind(item.device_kind ?? item.deviceKind, item.is_virtual ?? item.isVirtual),
    lastSeenAt: text(item.last_seen_at ?? item.lastSeenAt) || null,
    lastError: text(item.last_error ?? item.lastError) || undefined,
  }
}

function normalizeHostCameraDevice(value: unknown, index: number): HostCameraDevice {
  const item = record(value)
  return {
    id: text(item.id ?? item.device_id ?? item.deviceId, `host-camera-${index + 1}`),
    name: text(item.name ?? item.device_name ?? item.deviceName, `摄像头 ${index + 1}`),
    kind: normalizeDeviceKind(item.kind ?? item.device_kind ?? item.deviceKind, item.is_virtual ?? item.isVirtual),
    eligible: bool(item.eligible),
    reason: text(item.reason) || undefined,
    assignedSlot: text(item.assigned_slot ?? item.assignedSlot) || null,
  }
}

function emptyCameraDiscovery(status: CameraDiscoveryStatus = 'not_reporting'): CameraDiscovery {
  return {
    status,
    autoDiscovery: false,
    updatedAt: null,
    scanIntervalSeconds: 0,
    message: null,
    slots: [],
    devices: [],
  }
}

function normalizeCameraDiscovery(value: unknown): CameraDiscovery {
  const envelope = record(value)
  const item = record(envelope.camera_discovery ?? envelope.cameraDiscovery ?? value)
  return {
    status: enumValue(item.status, DISCOVERY_STATUSES, 'not_reporting'),
    autoDiscovery: bool(item.auto_discovery ?? item.autoDiscovery),
    updatedAt: text(item.updated_at ?? item.updatedAt) || null,
    scanIntervalSeconds: number(item.scan_interval_seconds ?? item.scanIntervalSeconds),
    message: text(item.message) || null,
    slots: list(item.slots).map(normalizeDiscoverySlot),
    devices: list(item.devices).map(normalizeHostCameraDevice),
  }
}

function normalizeTimeline(value: unknown, occurredAt: string): ScorePoint[] {
  const eventMs = new Date(occurredAt).getTime()
  return list(value).map((raw, index) => {
    const item = record(raw)
    const timestampMs = new Date(text(item.timestamp)).getTime()
    return {
      offsetSeconds: Number.isFinite(timestampMs) && Number.isFinite(eventMs)
        ? (timestampMs - eventMs) / 1_000
        : number(item.offset_seconds ?? item.offset ?? item.t, index - 15),
      score: number(item.score ?? item.pfall),
    }
  })
}

function normalizeEvent(value: unknown, index: number): FallEvent {
  const item = record(value)
  const room = text(item.room ?? item.camera_name, '客厅')
  const occurredAt = text(item.occurred_at ?? item.alerted_at ?? item.confirmed_at ?? item.timestamp, new Date().toISOString())
  const rawStatus = text(item.status, 'open')
  const rawFeedback = text(item.feedback)
  const notifications = list(item.notifications)
  const feedbackMap: Record<string, FallEvent['feedback']> = {
    fall: 'fall',
    confirmed_fall: 'fall',
    accepted_motion: 'accepted_motion',
    acceptable_rapid_motion: 'accepted_motion',
    false_alarm: 'false_alarm',
  }
  return {
    id: text(item.id ?? item.event_id, `event-${index}`),
    cameraId: text(item.camera_id, room === '客厅' ? 'living-room' : 'study'),
    room,
    occurredAt,
    startedAt: text(item.started_at, occurredAt),
    peakScore: number(item.peak_score ?? item.max_score ?? item.pfall ?? item.score),
    confirmSeconds: number(item.confirm_seconds ?? item.episode_seconds, 1),
    status: (['open', 'notified', 'acknowledged', 'resolved'].includes(rawStatus)
      ? rawStatus
      : rawStatus === 'alerted' ? 'open' : 'open') as FallEvent['status'],
    feedback: feedbackMap[rawFeedback],
    clipUrl: absoluteMediaUrl(item.clip_url),
    thumbnailUrl: absoluteMediaUrl(item.thumbnail_url ?? item.roi_snapshot_url ?? item.snapshot_url),
    currentSnapshotUrl: absoluteMediaUrl(item.current_snapshot_url ?? item.snapshot_url),
    notifiedRecipients: item.notified_recipients != null || item.recipient_count != null
      ? number(item.notified_recipients ?? item.recipient_count)
      : notifications.length,
    scoreTimeline: normalizeTimeline(item.score_timeline ?? item.timeline ?? item.scores, occurredAt),
    log: list(item.log).map((rawLog) => {
      const logItem = record(rawLog)
      return {
        at: text(logItem.at ?? logItem.timestamp, occurredAt),
        level: (['alarm', 'warning', 'success', 'info'].includes(text(logItem.level))
          ? text(logItem.level)
          : 'info') as FallEvent['log'][number]['level'],
        label: text(logItem.label ?? logItem.event, '状态更新'),
        detail: text(logItem.detail),
      }
    }),
  }
}

function normalizeHealth(value: unknown): HealthStatus {
  const item = record(value)
  const model = record(item.model)
  const gpu = record(item.gpu)
  const notifications = record(item.notifications ?? item.notification)
  const modelName = text(model.name ?? item.model_name, 'VideoMAE')
  const modelRuntime = text(model.runtime)
  return {
    model: modelRuntime && modelRuntime.toLowerCase() !== modelName.toLowerCase() ? `${modelName} · ${modelRuntime}` : modelName,
    modelStatus: (model.ready == null
      ? text(item.model_status, 'loading')
      : bool(model.ready) ? 'ready' : 'error') as HealthStatus['modelStatus'],
    threshold: number(model.threshold ?? item.threshold, 0.9),
    confirmSeconds: number(model.confirm_span_seconds ?? item.confirm_seconds, 1),
    gpuName: text(gpu.name ?? item.gpu_name, 'RTX 4090'),
    gpuUtilization: gpu.utilization == null && item.gpu_utilization == null ? null : number(gpu.utilization ?? item.gpu_utilization),
    gpuTemperature: gpu.temperature == null && item.gpu_temperature == null ? null : number(gpu.temperature ?? item.gpu_temperature),
    retentionDays: number(item.retention_days, 30),
    diskFreeGb: item.disk_free_gb == null ? null : number(item.disk_free_gb),
    notificationStatus: text(notifications.status ?? item.notification_status, 'disabled') as HealthStatus['notificationStatus'],
    notificationChannels: number(notifications.channels ?? item.notification_channels),
  }
}

function normalizeSettings(value: unknown): SystemSettings {
  const item = record(value)
  return {
    threshold: number(item.threshold, 0.9),
    confirmSeconds: number(item.confirm_seconds ?? item.confirm_span_seconds, 1),
    mergeGapSeconds: number(item.merge_gap_seconds, 1),
    cooldownSeconds: number(item.cooldown_seconds, 60),
    householdDedupSeconds: number(item.household_dedup_seconds, 120),
    preRollSeconds: number(item.pre_roll_seconds, 15),
    postRollSeconds: number(item.post_roll_seconds, 30),
    retentionDays: number(item.retention_days, 30),
  }
}

export async function fetchSystemSnapshot(): Promise<SystemSnapshot> {
  const cameraDiscoveryPromise = request<unknown>('/host-cameras')
    .then(normalizeCameraDiscovery)
    .catch(() => emptyCameraDiscovery())
  const [statusRaw, camerasRaw, eventsRaw, settingsRaw, cameraDiscovery] = await Promise.all([
    request<unknown>('/status'),
    request<unknown>('/cameras'),
    request<unknown>('/events?limit=50'),
    request<unknown>('/settings'),
    cameraDiscoveryPromise,
  ])
  const status = record(statusRaw)
  const health = normalizeHealth(status.health ?? status)
  const settings = normalizeSettings(settingsRaw)
  return {
    cameras: list(camerasRaw).map(normalizeCamera),
    cameraDiscovery,
    events: list(eventsRaw).map(normalizeEvent),
    settings,
    health: { ...health, threshold: settings.threshold, confirmSeconds: settings.confirmSeconds },
    alertsEnabled: bool(status.alert_enabled ?? status.alerts_enabled, true),
    serverTime: text(status.server_time) || undefined,
  }
}

export async function fetchEvent(eventId: string): Promise<FallEvent> {
  return normalizeEvent(await request<unknown>(`/events/${encodeURIComponent(eventId)}`), 0)
}

export async function sendFeedback(eventId: string, feedback: FeedbackKind): Promise<OperationResult> {
  const labelByFeedback: Record<FeedbackKind, string> = {
    fall: 'confirmed_fall',
    accepted_motion: 'acceptable_rapid_motion',
    false_alarm: 'false_alarm',
  }
  await request(`/events/${encodeURIComponent(eventId)}/feedback`, {
    method: 'POST',
    body: JSON.stringify({ label: labelByFeedback[feedback] }),
  })
  return { ok: true, message: '反馈已保存' }
}

export async function closeEvent(eventId: string): Promise<OperationResult> {
  await request(`/events/${encodeURIComponent(eventId)}/close`, { method: 'POST' })
  return { ok: true, message: '事件已确认安全并关闭' }
}

export async function restartCamera(cameraId: string): Promise<OperationResult> {
  await request(`/cameras/${encodeURIComponent(cameraId)}/restart`, { method: 'POST' })
  return { ok: true, message: '已请求摄像机重连' }
}

export async function testNotification(): Promise<OperationResult> {
  // A failed delivery can include the adapter's 8-second timeout plus the
  // bounded 5/30-second retry delays, so this operation needs a longer timeout
  // than ordinary dashboard reads.
  const payload = record(await request<unknown>('/notifications/test', { method: 'POST' }, 70_000))
  const results = list(payload.results).map(record)
  const failed = results.find((result) => !bool(result.ok))

  if (!bool(payload.ok) || failed) {
    const channel = text(failed?.channel)
    const detail = text(failed?.error) || text(payload.error) || '测试通知发送失败'
    throw new Error(channel ? `${channel}：${detail}` : detail)
  }

  const channels = [...new Set(results.map((result) => text(result.channel)).filter(Boolean))]
  return {
    ok: true,
    message: channels.length ? `测试通知已通过 ${channels.join('、')} 发送` : '测试通知已发送',
  }
}

export async function saveSettings(settings: SystemSettings): Promise<OperationResult> {
  await request('/settings', {
    method: 'PUT',
    body: JSON.stringify({
      threshold: settings.threshold,
      confirm_span_seconds: settings.confirmSeconds,
      merge_gap_seconds: settings.mergeGapSeconds,
      cooldown_seconds: settings.cooldownSeconds,
      household_dedup_seconds: settings.householdDedupSeconds,
      pre_roll_seconds: settings.preRollSeconds,
      post_roll_seconds: settings.postRollSeconds,
      retention_days: settings.retentionDays,
    }),
  })
  return { ok: true, message: '设置已保存' }
}

export function openSystemSocket(onMessage: () => void): () => void {
  const scheme = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  const socket = new WebSocket(`${scheme}//${window.location.host}/api/ws`)
  socket.addEventListener('message', onMessage)
  return () => socket.close()
}
