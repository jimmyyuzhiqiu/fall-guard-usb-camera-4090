import { BellRing, Check, Mail, Send, ShieldCheck, Smartphone } from 'lucide-react'
import { useState } from 'react'
import { ConnectionNotice } from '../components/ConnectionNotice'
import { StatusDot } from '../components/StatusDot'
import { Toast } from '../components/Toast'
import { useSystem } from '../state/SystemContext'

export function NotificationsPage() {
  const { snapshot, mode, testNotification } = useSystem()
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const handleTest = async () => {
    setBusy(true)
    try { setMessage((await testNotification()).message) } catch (error) { setMessage(error instanceof Error ? error.message : '发送失败') } finally { setBusy(false) }
  }
  return (
    <div className="page page--operations">
      <ConnectionNotice />
      <header className="page-heading"><div><h2>通知</h2><p>跌倒警报与设备故障分开发送，完整录像只留在私有远程页面。</p></div><button className="primary-button" type="button" onClick={() => void handleTest()} disabled={busy}><Send size={16} />{busy ? '发送中…' : '发送测试通知'}</button></header>
      <section className="operation-section notification-section">
        <header><BellRing size={19} /><div><h3>报警通道</h3><p>通知只附缩略图和私有复核链接。</p></div></header>
        <div className="notification-row"><span className="notification-icon"><Smartphone /></span><div><strong>ntfy 家庭推送</strong><small>{mode === 'live' ? '已连接手机通知服务' : '演示配置 · 尚未连接真实服务'}</small></div><span><StatusDot tone={snapshot.health.notificationStatus === 'ready' && mode === 'live' ? 'normal' : 'warning'} />{mode === 'live' ? '运行正常' : '演示'}</span><button type="button">管理</button></div>
        <div className="notification-row notification-row--muted"><span className="notification-icon"><Mail /></span><div><strong>电子邮件备用</strong><small>主通道失败时发送</small></div><span><StatusDot tone="muted" />未启用</span><button type="button">配置</button></div>
      </section>
      <section className="operation-section">
        <header><ShieldCheck size={19} /><div><h3>通知内容与隐私</h3><p>默认不向第三方发送完整家庭录像。</p></div></header>
        <ul className="plain-check-list"><li><Check />房间、发生时间和峰值分数</li><li><Check />一张低分辨率事件缩略图</li><li><Check />需登录的远程复核链接</li><li><Check />摄像机离线、模型停止和磁盘不足单独通知</li></ul>
      </section>
      {message && <Toast message={message} onClose={() => setMessage('')} />}
    </div>
  )
}
