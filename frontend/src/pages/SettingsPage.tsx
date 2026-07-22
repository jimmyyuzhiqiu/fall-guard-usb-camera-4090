import { Bell, Database, Gauge, Lock, LogOut, Save, ShieldCheck, SlidersHorizontal, Video } from 'lucide-react'
import { useEffect, useState } from 'react'
import { ConnectionNotice } from '../components/ConnectionNotice'
import { StatusDot } from '../components/StatusDot'
import { Toast } from '../components/Toast'
import { useSystem } from '../state/SystemContext'
import type { SystemSettings } from '../types'

export function SettingsPage() {
  const { snapshot, mode, authState, updateSettings, logout } = useSystem()
  const [settings, setSettings] = useState<SystemSettings>(snapshot.settings)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  useEffect(() => setSettings(snapshot.settings), [snapshot.settings])
  const patch = <K extends keyof SystemSettings>(key: K, value: SystemSettings[K]) => setSettings((current) => ({ ...current, [key]: value }))
  const save = async () => {
    setSaving(true)
    try { setMessage((await updateSettings(settings)).message) } catch (error) { setMessage(error instanceof Error ? error.message : '保存失败') } finally { setSaving(false) }
  }
  return (
    <div className="page page--settings">
      <ConnectionNotice />
      <header className="page-heading"><div><h2>设置与系统健康</h2><p>检测参数修改后会影响通知频率；当前推荐策略为 0.90 与 1.0 秒确认跨度。</p></div><div className="page-heading__actions">{authState === 'authenticated' && <button className="select-button" type="button" onClick={() => void logout()}><LogOut size={16} />退出登录</button>}<button className="primary-button" type="button" onClick={() => void save()} disabled={saving}><Save size={16} />{saving ? '保存中…' : '保存设置'}</button></div></header>
      <div className="settings-layout">
        <section className="settings-section">
          <header><SlidersHorizontal /><div><h3>检测策略</h3><p>客厅与书房独立触发，互不抑制。</p></div></header>
          <label className="form-row"><span><strong>pFall 阈值</strong><small>达到阈值后进入连续窗确认</small></span><input type="number" min="0.5" max="0.99" step="0.01" value={settings.threshold} onChange={(event) => patch('threshold', Number(event.target.value))} /></label>
          <label className="form-row"><span><strong>确认跨度</strong><small>当前三窗对应约 1.0 秒</small></span><div className="input-suffix"><input type="number" min="0.5" max="5" step="0.5" value={settings.confirmSeconds} onChange={(event) => patch('confirmSeconds', Number(event.target.value))} /><span>秒</span></div></label>
          <label className="form-row"><span><strong>候选合并间隔</strong><small>短暂跌出阈值仍合并为同一候选</small></span><div className="input-suffix"><input type="number" min="0.5" max="30" step="0.5" value={settings.mergeGapSeconds} onChange={(event) => patch('mergeGapSeconds', Number(event.target.value))} /><span>秒</span></div></label>
          <label className="form-row"><span><strong>同摄像机冷却</strong><small>避免同一事件重复推送</small></span><div className="input-suffix"><input type="number" min="10" max="300" step="10" value={settings.cooldownSeconds} onChange={(event) => patch('cooldownSeconds', Number(event.target.value))} /><span>秒</span></div></label>
          <label className="form-row"><span><strong>全屋通知去重</strong><small>多摄像机同时看到同一动作时只推送一次</small></span><div className="input-suffix"><input type="number" min="10" max="3600" step="10" value={settings.householdDedupSeconds} onChange={(event) => patch('householdDedupSeconds', Number(event.target.value))} /><span>秒</span></div></label>
        </section>
        <section className="settings-section">
          <header><Lock /><div><h3>录像与隐私</h3><p>只保存事件片段，不做全天录像。</p></div></header>
          <label className="form-row"><span><strong>事件保留</strong><small>到期后自动清理截图和片段</small></span><div className="input-suffix"><input type="number" min="1" max="3650" value={settings.retentionDays} onChange={(event) => patch('retentionDays', Number(event.target.value))} /><span>天</span></div></label>
          <label className="form-row"><span><strong>报警前录像</strong><small>从内存缓冲区写入事件片段</small></span><div className="input-suffix"><input type="number" min="0" max="300" step="1" value={settings.preRollSeconds} onChange={(event) => patch('preRollSeconds', Number(event.target.value))} /><span>秒</span></div></label>
          <label className="form-row"><span><strong>报警后录像</strong><small>继续采集现场以便家人复核</small></span><div className="input-suffix"><input type="number" min="0" max="300" step="1" value={settings.postRollSeconds} onChange={(event) => patch('postRollSeconds', Number(event.target.value))} /><span>秒</span></div></label>
          <ul className="plain-check-list settings-privacy-list">
            <li><Video />不保存全天监控录像</li>
            <li><ShieldCheck />实时画面和证据均要求管理员登录</li>
          </ul>
        </section>
      </div>
      <section className="system-health-section">
        <header><Gauge /><div><h3>系统健康</h3><p>{mode === 'live' ? '来自本机实时遥测' : '当前为演示指标，不代表真实设备状态'}</p></div></header>
        <dl>
          <div><dt><ShieldCheck />模型</dt><dd><StatusDot tone={mode === 'live' && snapshot.health.modelStatus === 'ready' ? 'normal' : 'warning'} />{snapshot.health.model} · {snapshot.health.modelStatus === 'ready' ? '就绪' : '检查中'}</dd></div>
          <div><dt><Gauge />GPU</dt><dd><StatusDot tone={mode === 'live' && snapshot.health.gpuUtilization != null ? 'normal' : 'warning'} />{snapshot.health.gpuName} · {snapshot.health.gpuUtilization == null ? '遥测待检测' : `${snapshot.health.gpuUtilization}%`}</dd></div>
          <div><dt><Database />存储</dt><dd><StatusDot tone={snapshot.health.diskFreeGb == null ? 'warning' : 'normal'} />{snapshot.health.diskFreeGb == null ? '磁盘待检测' : `剩余 ${snapshot.health.diskFreeGb} GB`}</dd></div>
          <div><dt><Bell />通知</dt><dd><StatusDot tone={mode === 'live' && snapshot.health.notificationStatus === 'ready' ? 'normal' : 'warning'} />{mode !== 'live' ? '演示状态' : snapshot.health.notificationStatus === 'ready' ? '推送正常' : '状态待检测'}</dd></div>
        </dl>
      </section>
      {message && <Toast message={message} onClose={() => setMessage('')} />}
    </div>
  )
}
