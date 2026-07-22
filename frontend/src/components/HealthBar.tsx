import { BellRing, Cpu, Database, Gauge, SlidersHorizontal } from 'lucide-react'
import { useSystem } from '../state/SystemContext'
import { StatusDot } from './StatusDot'

export function HealthBar() {
  const { snapshot, mode } = useSystem()
  const { health } = snapshot
  return (
    <footer className="health-bar" aria-label="系统健康摘要">
      <div className="health-item">
        <Cpu />
        <span><small>模型</small><strong>{health.model}</strong></span>
      </div>
      <div className="health-item">
        <SlidersHorizontal />
        <span><small>策略</small><strong>{health.threshold.toFixed(2)} · episode ≥ {health.confirmSeconds.toFixed(1)}s</strong></span>
      </div>
      <div className="health-item">
        <Gauge />
        <span><small>GPU（{health.gpuName}）</small><strong><StatusDot tone={mode === 'live' ? 'normal' : 'warning'} /> {health.gpuUtilization == null ? '等待遥测' : `利用率 ${health.gpuUtilization}% · ${health.gpuTemperature ?? '—'}°C`}</strong></span>
      </div>
      <div className="health-item">
        <Database />
        <span><small>录像保留</small><strong><StatusDot tone={health.diskFreeGb == null ? 'warning' : 'normal'} /> {health.retentionDays} 天 · {health.diskFreeGb == null ? '磁盘待检测' : `剩余 ${health.diskFreeGb} GB`}</strong></span>
      </div>
      <div className="health-item">
        <BellRing />
        <span><small>通知服务</small><strong><StatusDot tone={health.notificationStatus === 'ready' ? 'normal' : health.notificationStatus === 'error' ? 'danger' : 'warning'} /> {health.notificationStatus === 'ready' ? `推送正常 · ${health.notificationChannels} 个渠道` : health.notificationStatus === 'error' ? '需要检查' : '状态待检测'}</strong></span>
      </div>
    </footer>
  )
}
