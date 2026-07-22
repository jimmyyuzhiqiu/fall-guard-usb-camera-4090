import { render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { demoSnapshot } from '../data/demo'
import { useSystem } from '../state/SystemContext'
import type { CameraDiscovery, SystemSnapshot } from '../types'
import { CamerasPage } from './CamerasPage'

vi.mock('../state/SystemContext', () => ({ useSystem: vi.fn() }))

const mockUseSystem = vi.mocked(useSystem)

function renderPage(cameraDiscovery: CameraDiscovery) {
  const snapshot: SystemSnapshot = {
    ...demoSnapshot,
    cameraDiscovery,
    cameras: demoSnapshot.cameras.map((camera) => ({
      ...camera,
      status: 'live',
      snapshotUrl: `/api/v1/cameras/${camera.id}/snapshot`,
    })),
  }
  mockUseSystem.mockReturnValue({
    snapshot,
    mode: 'live',
    backendError: null,
    lastRefreshAt: new Date(),
    refreshing: false,
    authState: 'authenticated',
    login: vi.fn(),
    logout: vi.fn(),
    refresh: vi.fn(),
    submitFeedback: vi.fn(),
    closeEvent: vi.fn(),
    restartCamera: vi.fn(),
    testNotification: vi.fn(),
    updateSettings: vi.fn(),
  })
  render(<CamerasPage />)
}

beforeEach(() => vi.clearAllMocks())

describe('CamerasPage automatic USB discovery', () => {
  it('shows the scan heartbeat, cam mapping, device kind, unassigned devices, and ignored virtual devices', () => {
    renderPage({
      status: 'ready',
      autoDiscovery: true,
      updatedAt: new Date().toISOString(),
      scanIntervalSeconds: 3,
      message: '两路摄像头桥已就绪',
      slots: [
        {
          slotId: 'cam1', room: '客厅', mode: 'auto', status: 'streaming',
          deviceName: 'Logitech BRIO', deviceId: 'brio', deviceKind: 'physical',
          lastSeenAt: new Date().toISOString(),
        },
        {
          slotId: 'cam2', room: '书房', mode: 'auto', status: 'starting',
          deviceName: 'USB Camera 2', deviceId: 'usb-2', deviceKind: 'physical',
          lastSeenAt: new Date().toISOString(),
        },
      ],
      devices: [
        { id: 'brio', name: 'Logitech BRIO', kind: 'physical', eligible: true, assignedSlot: 'cam1' },
        { id: 'spare', name: 'Spare USB Camera', kind: 'physical', eligible: true, assignedSlot: null },
        { id: 'obs', name: 'OBS Virtual Camera', kind: 'virtual', eligible: false, reason: '虚拟摄像头默认忽略', assignedSlot: null },
      ],
    })

    expect(screen.getByText('自动发现正常')).toBeInTheDocument()
    expect(screen.getByText(/每 3 秒/)).toBeInTheDocument()
    expect(screen.getByText('实体 USB · Logitech BRIO')).toBeInTheDocument()
    expect(screen.getByText('cam1')).toBeInTheDocument()
    expect(screen.getByText(/客厅 · 自动映射/)).toBeInTheDocument()
    expect(screen.getByText('直播中')).toBeInTheDocument()
    expect(screen.getByText('已分配，桥接中')).toBeInTheDocument()
    expect(screen.getByText('Spare USB Camera')).toBeInTheDocument()
    expect(screen.getByText('已发现，等待自动分配')).toBeInTheDocument()
    expect(screen.getByText('OBS Virtual Camera')).toBeInTheDocument()
    expect(screen.getByText('虚拟摄像头')).toBeInTheDocument()
    expect(screen.getByText('已忽略')).toBeInTheDocument()
  })

  it('distinguishes a disconnected slot from a bridge error', () => {
    renderPage({
      status: 'degraded',
      autoDiscovery: true,
      updatedAt: new Date().toISOString(),
      scanIntervalSeconds: 3,
      message: '一路摄像头已断开',
      slots: [
        {
          slotId: 'cam1', room: '客厅', mode: 'auto', status: 'waiting',
          deviceName: 'Logitech C920', deviceId: 'c920', deviceKind: 'physical',
          lastSeenAt: new Date(Date.now() - 5_000).toISOString(),
        },
        {
          slotId: 'cam2', room: '书房', mode: 'explicit', status: 'error',
          deviceName: 'USB Camera 2', deviceId: 'usb-2', deviceKind: 'physical',
          lastSeenAt: new Date().toISOString(), lastError: 'FFmpeg bridge exited with code 1',
        },
      ],
      devices: [],
    })

    expect(screen.getByText('部分摄像头异常')).toBeInTheDocument()
    expect(screen.getAllByText('等待重新插入')).toHaveLength(2)
    expect(screen.getByText('桥接错误')).toBeInTheDocument()
    expect(screen.getByText('FFmpeg bridge exited with code 1')).toBeInTheDocument()
    expect(screen.getByText(/书房 · 固定映射/)).toBeInTheDocument()
  })

  it('shows the sanitized host diagnostic when the scan heartbeat is stale', () => {
    renderPage({
      status: 'stale',
      autoDiscovery: true,
      updatedAt: new Date(Date.now() - 30_000).toISOString(),
      scanIntervalSeconds: 3,
      message: '宿主机摄像头桥状态已过期',
      slots: [],
      devices: [],
    })

    expect(screen.getByText('扫描心跳超时')).toBeInTheDocument()
    expect(screen.getByText(/宿主机摄像头桥状态已过期/)).toBeInTheDocument()
  })
})
