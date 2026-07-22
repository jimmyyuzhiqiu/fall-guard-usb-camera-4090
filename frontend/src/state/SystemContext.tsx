import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import * as api from '../api/client'
import { demoSnapshot } from '../data/demo'
import type {
  ConnectionMode,
  FeedbackKind,
  OperationResult,
  SystemSettings,
  SystemSnapshot,
} from '../types'

interface SystemContextValue {
  snapshot: SystemSnapshot
  mode: ConnectionMode
  backendError: string | null
  lastRefreshAt: Date | null
  refreshing: boolean
  authState: 'checking' | 'required' | 'authenticated' | 'demo'
  login: (password: string) => Promise<OperationResult>
  logout: () => Promise<void>
  refresh: () => Promise<void>
  submitFeedback: (eventId: string, feedback: FeedbackKind) => Promise<OperationResult>
  closeEvent: (eventId: string) => Promise<OperationResult>
  restartCamera: (cameraId: string) => Promise<OperationResult>
  testNotification: () => Promise<OperationResult>
  updateSettings: (settings: SystemSettings) => Promise<OperationResult>
}

const SystemContext = createContext<SystemContextValue | null>(null)

function readableError(error: unknown): string {
  if (error instanceof DOMException && error.name === 'AbortError') return '后端连接超时'
  if (error instanceof Error) return error.message
  return '无法连接本地后端'
}

export function SystemProvider({ children }: { children: React.ReactNode }) {
  const [snapshot, setSnapshot] = useState<SystemSnapshot>(demoSnapshot)
  const [mode, setMode] = useState<ConnectionMode>('loading')
  const [backendError, setBackendError] = useState<string | null>(null)
  const [lastRefreshAt, setLastRefreshAt] = useState<Date | null>(null)
  const [refreshing, setRefreshing] = useState(false)
  const [authState, setAuthState] = useState<SystemContextValue['authState']>('checking')
  const firstLoad = useRef(true)

  const refresh = useCallback(async () => {
    setRefreshing(true)
    try {
      const next = await api.fetchSystemSnapshot()
      setSnapshot(next)
      setMode('live')
      setAuthState('authenticated')
      setBackendError(null)
      setLastRefreshAt(new Date())
    } catch (error) {
      if (api.isUnauthorized(error)) {
        setAuthState('required')
        setMode('loading')
        setBackendError('需要管理员登录')
        return
      }
      setBackendError(readableError(error))
      if (firstLoad.current) {
        setSnapshot(demoSnapshot)
        setMode('demo')
        setAuthState('demo')
      } else {
        setMode((current) => current === 'demo' ? 'demo' : 'loading')
      }
    } finally {
      firstLoad.current = false
      setRefreshing(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    const bootstrap = async () => {
      try {
        const authenticated = await api.checkAuth()
        if (!active) return
        if (!authenticated) {
          firstLoad.current = false
          setAuthState('required')
          setMode('loading')
          return
        }
        firstLoad.current = false
        setAuthState('authenticated')
        await refresh()
      } catch (error) {
        if (!active) return
        firstLoad.current = false
        setSnapshot(demoSnapshot)
        setMode('demo')
        setAuthState('demo')
        setBackendError(readableError(error))
      }
    }
    void bootstrap()
    return () => { active = false }
  }, [refresh])

  useEffect(() => {
    if (!['authenticated', 'demo'].includes(authState)) return
    const timer = window.setInterval(() => void refresh(), 10_000)
    return () => window.clearInterval(timer)
  }, [authState, refresh])

  useEffect(() => {
    if (mode !== 'live') return
    let close: (() => void) | undefined
    let debounce = 0
    try {
      close = api.openSystemSocket(() => {
        window.clearTimeout(debounce)
        debounce = window.setTimeout(() => void refresh(), 250)
      })
    } catch {
      // Polling remains the fallback when WebSocket setup is unavailable.
    }
    return () => {
      window.clearTimeout(debounce)
      close?.()
    }
  }, [mode, refresh])

  const demoResult = useCallback((message: string): OperationResult => ({
    ok: true,
    message: `${message}（演示模式，未发送到设备）`,
  }), [])

  const login = useCallback(async (password: string): Promise<OperationResult> => {
    await api.login(password)
    firstLoad.current = false
    setAuthState('authenticated')
    await refresh()
    return { ok: true, message: '登录成功' }
  }, [refresh])

  const logout = useCallback(async () => {
    try {
      if (authState === 'authenticated') await api.logout()
    } finally {
      setAuthState('required')
      setMode('loading')
      setBackendError(null)
    }
  }, [authState])

  const submitFeedback = useCallback(async (eventId: string, feedback: FeedbackKind) => {
    if (mode === 'live') return api.sendFeedback(eventId, feedback)
    setSnapshot((current) => ({
      ...current,
      events: current.events.map((event) => event.id === eventId ? { ...event, feedback } : event),
    }))
    return demoResult('反馈已记录')
  }, [demoResult, mode])

  const closeEvent = useCallback(async (eventId: string) => {
    if (mode === 'live') return api.closeEvent(eventId)
    setSnapshot((current) => ({
      ...current,
      events: current.events.map((event) => event.id === eventId ? { ...event, status: 'resolved' } : event),
    }))
    return demoResult('事件已关闭')
  }, [demoResult, mode])

  const restartCamera = useCallback(async (cameraId: string) => {
    if (mode === 'live') return api.restartCamera(cameraId)
    return demoResult('已模拟摄像机重连')
  }, [demoResult, mode])

  const testNotification = useCallback(async () => {
    if (mode === 'live') return api.testNotification()
    return demoResult('已模拟测试通知')
  }, [demoResult, mode])

  const updateSettings = useCallback(async (settings: SystemSettings) => {
    if (mode === 'live') {
      const result = await api.saveSettings(settings)
      await refresh()
      return result
    }
    setSnapshot((current) => ({
      ...current,
      settings,
      health: {
        ...current.health,
        threshold: settings.threshold,
        confirmSeconds: settings.confirmSeconds,
        retentionDays: settings.retentionDays,
      },
    }))
    return demoResult('设置已暂存')
  }, [demoResult, mode, refresh])

  const value = useMemo<SystemContextValue>(() => ({
    snapshot,
    mode,
    backendError,
    lastRefreshAt,
    refreshing,
    authState,
    login,
    logout,
    refresh,
    submitFeedback,
    closeEvent,
    restartCamera,
    testNotification,
    updateSettings,
  }), [
    snapshot, mode, backendError, lastRefreshAt, refreshing, authState, login, logout,
    refresh, submitFeedback, closeEvent, restartCamera, testNotification, updateSettings,
  ])

  return <SystemContext.Provider value={value}>{children}</SystemContext.Provider>
}

export function useSystem() {
  const context = useContext(SystemContext)
  if (!context) throw new Error('useSystem must be used inside SystemProvider')
  return context
}
