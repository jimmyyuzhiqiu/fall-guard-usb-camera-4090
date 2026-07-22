import { FormEvent, useState } from 'react'
import { Eye, EyeOff, House, LockKeyhole, ShieldCheck } from 'lucide-react'
import { useSystem } from '../state/SystemContext'

export function LoginScreen() {
  const { login } = useSystem()
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!password) return
    setSubmitting(true)
    setError('')
    try {
      await login(password)
      setPassword('')
    } catch (loginError) {
      setError(loginError instanceof Error && loginError.message === 'invalid password' ? '密码不正确，请重试。' : '登录失败，请检查本地服务。')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="login-screen">
      <section className="login-panel" aria-labelledby="login-title">
        <div className="login-brand"><span className="brand-mark"><ShieldCheck size={21} /></span><strong>居家守护</strong></div>
        <div className="login-heading">
          <span><House size={22} /></span>
          <div><h1 id="login-title">家庭管理员登录</h1><p>输入本机设置的密码以查看家庭摄像机和事件录像。</p></div>
        </div>
        <form onSubmit={(event) => void submit(event)}>
          <label htmlFor="admin-password">管理员密码</label>
          <div className="password-field">
            <LockKeyhole size={18} />
            <input
              id="admin-password"
              type={showPassword ? 'text' : 'password'}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete="current-password"
              autoFocus
              placeholder="请输入密码"
            />
            <button type="button" onClick={() => setShowPassword((value) => !value)} aria-label={showPassword ? '隐藏密码' : '显示密码'}>{showPassword ? <EyeOff /> : <Eye />}</button>
          </div>
          {error && <p className="login-error" role="alert">{error}</p>}
          <button className="login-button" type="submit" disabled={!password || submitting}>{submitting ? '正在验证…' : '进入监控台'}</button>
        </form>
        <p className="login-privacy"><ShieldCheck size={15} />密码只用于本机验证，不会写入此页面的存储。</p>
      </section>
    </main>
  )
}
