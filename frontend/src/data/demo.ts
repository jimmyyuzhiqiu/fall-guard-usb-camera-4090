import livingRoomImage from '../assets/demo-living-room.webp'
import studyImage from '../assets/demo-study.webp'
import type { FallEvent, ScorePoint, SystemSnapshot } from '../types'

const now = Date.now()
const atMinutesAgo = (minutes: number) => new Date(now - minutes * 60_000).toISOString()

const fallCurve: ScorePoint[] = [
  [-15, 0.03], [-13, 0.05], [-11, 0.12], [-9, 0.24], [-7, 0.31], [-5, 0.38],
  [-3, 0.64], [-2, 0.79], [-1, 0.91], [0, 0.96], [1, 0.83], [3, 0.58],
  [5, 0.29], [7, 0.08], [10, 0.03], [15, 0.02], [20, 0.02], [25, 0.02], [30, 0.02],
].map(([offsetSeconds, score]) => ({ offsetSeconds, score }))

const buildEvent = (
  id: string,
  room: string,
  minutesAgo: number,
  peakScore: number,
  status: FallEvent['status'],
  feedback?: FallEvent['feedback'],
): FallEvent => {
  const cameraId = room === '客厅' ? 'living-room' : 'study'
  const occurredAt = atMinutesAgo(minutesAgo)
  return {
    id,
    cameraId,
    room,
    occurredAt,
    startedAt: new Date(new Date(occurredAt).getTime() - 15_000).toISOString(),
    peakScore,
    confirmSeconds: 1,
    status,
    feedback,
    notifiedRecipients: status === 'open' ? 2 : 1,
    thumbnailUrl: room === '客厅' ? livingRoomImage : studyImage,
    currentSnapshotUrl: room === '客厅' ? livingRoomImage : studyImage,
    scoreTimeline: fallCurve.map((point) => ({
      ...point,
      score: Math.min(0.99, point.score * (peakScore / 0.96)),
    })),
    log: [
      {
        at: new Date(new Date(occurredAt).getTime() - 15_000).toISOString(),
        level: 'alarm',
        label: '候选事件开始',
        detail: 'pFall 连续超过阈值',
      },
      {
        at: occurredAt,
        level: 'alarm',
        label: '疑似跌倒警报确认',
        detail: `峰值 pFall ${peakScore.toFixed(2)} · episode ≥ 1.0s`,
      },
      {
        at: new Date(new Date(occurredAt).getTime() + 1_000).toISOString(),
        level: 'warning',
        label: '通知已发送',
        detail: '已发送给 2 位家人',
      },
    ],
  }
}

export const demoSnapshot: SystemSnapshot = {
  alertsEnabled: true,
  serverTime: new Date(now).toISOString(),
  cameraDiscovery: {
    status: 'not_reporting',
    autoDiscovery: false,
    updatedAt: null,
    scanIntervalSeconds: 0,
    message: null,
    slots: [],
    devices: [],
  },
  cameras: [
    {
      id: 'living-room',
      room: '客厅',
      status: 'live',
      pfall: 0.03,
      latencyMs: 132,
      lastFrameAt: new Date(now - 1_000).toISOString(),
      sourceLabel: 'USB 摄像机 · 演示源',
      demoImage: livingRoomImage,
      roi: { x: 37.5, y: 10, width: 25, height: 80 },
      fps: 8,
    },
    {
      id: 'study',
      room: '书房',
      status: 'live',
      pfall: 0.02,
      latencyMs: 118,
      lastFrameAt: new Date(now - 1_300).toISOString(),
      sourceLabel: 'USB 摄像机 · 演示源',
      demoImage: studyImage,
      roi: { x: 37.5, y: 10, width: 25, height: 80 },
      fps: 8,
    },
  ],
  events: [
    buildEvent('demo-event-001', '客厅', 4, 0.96, 'open'),
    buildEvent('demo-event-002', '书房', 19, 0.72, 'resolved', 'accepted_motion'),
    buildEvent('demo-event-003', '客厅', 45, 0.61, 'resolved', 'false_alarm'),
    buildEvent('demo-event-004', '书房', 71, 0.93, 'resolved', 'fall'),
    buildEvent('demo-event-005', '客厅', 138, 0.68, 'acknowledged', 'accepted_motion'),
  ],
  health: {
    model: 'VideoMAE',
    modelStatus: 'ready',
    threshold: 0.9,
    confirmSeconds: 1,
    gpuName: 'RTX 4090',
    gpuUtilization: 28,
    gpuTemperature: 54,
    retentionDays: 30,
    diskFreeGb: 412,
    notificationStatus: 'ready',
    notificationChannels: 1,
  },
  settings: {
    threshold: 0.9,
    confirmSeconds: 1,
    mergeGapSeconds: 1,
    cooldownSeconds: 30,
    householdDedupSeconds: 30,
    preRollSeconds: 15,
    postRollSeconds: 30,
    retentionDays: 30,
  },
}

export const demoImagesByRoom: Record<string, string> = {
  客厅: livingRoomImage,
  书房: studyImage,
}
