import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App'

afterEach(() => vi.unstubAllGlobals())

describe('application authentication boundary', () => {
  it('shows the administrator login on an explicit 401 response', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: false,
      status: 401,
      statusText: 'Unauthorized',
      json: async () => ({ detail: 'invalid session' }),
    }))

    render(<MemoryRouter><App /></MemoryRouter>)

    expect(await screen.findByRole('heading', { name: '家庭管理员登录' })).toBeInTheDocument()
    expect(screen.getByLabelText('管理员密码')).toHaveAttribute('type', 'password')
  })

  it('uses clearly marked demo data only when the backend is unreachable', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))

    render(<MemoryRouter><App /></MemoryRouter>)

    expect(await screen.findByText('后端未连接 · 正在显示演示数据')).toBeInTheDocument()
    const mobileNavigation = screen.getByRole('navigation', { name: '手机导航' })
    expect(within(mobileNavigation).getByRole('link', { name: '摄像机' })).toHaveAttribute('href', '/cameras')
  })

  it('opens the current scene from an event review', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))

    render(<MemoryRouter initialEntries={['/events/demo-event-001']}><App /></MemoryRouter>)

    const openLiveView = await screen.findByRole('button', { name: '打开实时画面' })
    fireEvent.click(openLiveView)

    expect(await screen.findByRole('dialog', { name: '客厅实时画面' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: '关闭实时画面' })).toBeInTheDocument()
  })
})
