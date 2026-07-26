import { afterEach, describe, expect, it, vi } from 'vitest'
import { fetchSystemSnapshot, testNotification } from './client'

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: status === 200 ? 'OK' : 'Error',
    json: async () => body,
  } as Response
}

function installFetch(hostCameras: unknown | Error) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input)
    if (url.endsWith('/api/v1/host-cameras')) {
      if (hostCameras instanceof Error) throw hostCameras
      return jsonResponse(hostCameras)
    }
    if (url.endsWith('/api/v1/status')) return jsonResponse({ alert_enabled: true, model: { name: 'VideoMAE', ready: true } })
    if (url.endsWith('/api/v1/cameras')) {
      return jsonResponse({ items: [{ id: 'living-room', name: '客厅', status: 'online', source_kind: 'rtsp' }] })
    }
    if (url.includes('/api/v1/events')) return jsonResponse({ items: [] })
    if (url.endsWith('/api/v1/settings')) return jsonResponse({ threshold: 0.9, confirm_span_seconds: 1 })
    throw new Error(`Unexpected request: ${url}`)
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

afterEach(() => vi.unstubAllGlobals())

describe('host camera discovery normalization', () => {
  it('normalizes discovery heartbeat, slots, physical devices, virtual devices, and stale status', async () => {
    installFetch({
      status: 'stale',
      auto_discovery: true,
      updated_at: '2026-07-22T09:00:00Z',
      scan_interval_seconds: 3,
      message: '宿主机摄像头桥状态已过期',
      slots: [
        {
          slot_id: 'cam1',
          room: '客厅',
          mode: 'auto',
          status: 'streaming',
          device_name: 'Logitech BRIO',
          device_id: 'usb-logitech-brio',
          device_kind: 'physical_usb',
          last_seen_at: '2026-07-22T09:00:00Z',
        },
      ],
      devices: [
        { id: 'usb-logitech-brio', name: 'Logitech BRIO', kind: 'physical', eligible: true, assigned_slot: 'cam1' },
        { id: 'obs-camera', name: 'OBS Virtual Camera', kind: 'virtual_camera', eligible: false, reason: '虚拟摄像头默认忽略' },
      ],
    })

    const snapshot = await fetchSystemSnapshot()

    expect(snapshot.cameraDiscovery).toMatchObject({
      status: 'stale',
      autoDiscovery: true,
      updatedAt: '2026-07-22T09:00:00Z',
      scanIntervalSeconds: 3,
      message: '宿主机摄像头桥状态已过期',
    })
    expect(snapshot.cameraDiscovery.slots[0]).toMatchObject({
      slotId: 'cam1',
      room: '客厅',
      status: 'streaming',
      deviceName: 'Logitech BRIO',
      deviceKind: 'physical',
    })
    expect(snapshot.cameraDiscovery.devices[1]).toMatchObject({
      name: 'OBS Virtual Camera',
      kind: 'virtual',
      eligible: false,
      assignedSlot: null,
    })
  })

  it('keeps live cameras when the host discovery endpoint is unavailable', async () => {
    installFetch(new TypeError('Host camera agent is offline'))

    const snapshot = await fetchSystemSnapshot()

    expect(snapshot.cameras).toHaveLength(1)
    expect(snapshot.cameras[0]).toMatchObject({ room: '客厅', status: 'live' })
    expect(snapshot.cameraDiscovery).toEqual({
      status: 'not_reporting',
      autoDiscovery: false,
      updatedAt: null,
      scanIntervalSeconds: 0,
      message: null,
      slots: [],
      devices: [],
    })
  })
})

describe('notification test delivery', () => {
  it('reports the channels confirmed by the backend response', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({
      ok: true,
      channel: 'all',
      results: [
        { channel: 'ntfy', ok: true, status_code: 200, error: '', attempts: 1 },
      ],
    }))
    vi.stubGlobal('fetch', fetchMock)

    await expect(testNotification()).resolves.toEqual({
      ok: true,
      message: '测试通知已通过 ntfy 发送',
    })
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/notifications/test')
  })

  it('rejects an HTTP 200 API response when delivery failed', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({
      ok: false,
      channel: 'all',
      results: [
        { channel: 'ntfy', ok: false, status_code: 401, error: 'HTTP 401', attempts: 1 },
      ],
    })))

    await expect(testNotification()).rejects.toThrow('ntfy：HTTP 401')
  })
})
