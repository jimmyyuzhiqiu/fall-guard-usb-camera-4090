import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { demoSnapshot } from '../data/demo'
import { CameraPanel } from './CameraPanel'

describe('CameraPanel', () => {
  it('labels fallback media as demo and exposes the actual model ROI', () => {
    render(<CameraPanel camera={demoSnapshot.cameras[0]} mode="demo" />)
    expect(screen.getByText('演示画面')).toBeInTheDocument()
    expect(screen.getByText(/模型实际 ROI/)).toBeInTheDocument()
    expect(screen.getByAltText('客厅演示画面')).toBeInTheDocument()
  })

  it('opens and closes the expanded media view', async () => {
    const user = userEvent.setup()
    render(<CameraPanel camera={demoSnapshot.cameras[0]} mode="demo" />)
    await user.click(screen.getByRole('button', { name: '打开客厅画面' }))
    expect(screen.getByRole('dialog', { name: '客厅画面' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: '关闭全屏画面' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('shows an explicit offline state instead of a demo room image in live mode', () => {
    const camera = {
      ...demoSnapshot.cameras[0],
      status: 'offline' as const,
      snapshotUrl: '/api/v1/cameras/living-room/snapshot',
      streamUrl: '/api/v1/cameras/living-room/stream.mjpg',
    }

    render(<CameraPanel camera={camera} mode="live" />)

    expect(screen.getByRole('img', { name: '客厅摄像头离线' })).toBeInTheDocument()
    expect(screen.queryByAltText('客厅演示画面')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: '客厅摄像头离线' })).toBeDisabled()
  })

  it('replaces a failed live stream with an explicit load failure state', () => {
    const camera = {
      ...demoSnapshot.cameras[0],
      status: 'live' as const,
      streamUrl: '/api/v1/cameras/living-room/stream.mjpg',
    }

    render(<CameraPanel camera={camera} mode="live" />)
    fireEvent.error(screen.getByAltText('客厅实时画面'))

    expect(screen.getByRole('img', { name: '客厅实时画面加载失败' })).toBeInTheDocument()
    expect(screen.queryByAltText('客厅演示画面')).not.toBeInTheDocument()
  })

  it('renders the real camera timeline instead of fixed warning markers', () => {
    const camera = {
      ...demoSnapshot.cameras[0],
      timeline: Array.from({ length: 42 }, (_, index) => index === 41 ? 'warning' as const : 'gap' as const),
    }

    const { container } = render(<CameraPanel camera={camera} mode="live" />)

    expect(container.querySelectorAll('.camera-timeline__track .warning')).toHaveLength(1)
    expect(container.querySelectorAll('.camera-timeline__track .gap')).toHaveLength(41)
  })
})
