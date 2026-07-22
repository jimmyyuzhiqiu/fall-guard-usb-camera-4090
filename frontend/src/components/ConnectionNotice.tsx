import { AlertTriangle, RefreshCw } from 'lucide-react'
import { useSystem } from '../state/SystemContext'

export function ConnectionNotice() {
  const { mode, backendError, refreshing, refresh } = useSystem()
  if (mode === 'live') return null
  return (
    <div className={`connection-notice connection-notice--${mode}`} role="status">
      <AlertTriangle size={17} strokeWidth={1.75} />
      <div>
        <strong>{mode === 'loading' ? '正在连接本地分析服务' : '后端未连接 · 正在显示演示数据'}</strong>
        <span>{mode === 'demo' ? `${backendError ?? '服务暂不可用'}；画面与操作不会发送到真实设备。` : '连接成功后会自动切换为真实摄像机。'}</span>
      </div>
      <button className="text-button" type="button" onClick={() => void refresh()} disabled={refreshing}>
        <RefreshCw size={15} className={refreshing ? 'spin' : ''} />
        重试
      </button>
    </div>
  )
}
