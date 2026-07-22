import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ScoreTimeline } from './ScoreTimeline'

describe('ScoreTimeline', () => {
  it('renders the event peak and an accessible chart description', () => {
    render(<ScoreTimeline points={[{ offsetSeconds: -1, score: 0.2 }, { offsetSeconds: 0, score: 0.94 }]} peakScore={0.94} />)
    expect(screen.getByText('峰值 0.94')).toBeInTheDocument()
    expect(screen.getByRole('img', { name: /报警前十五秒/ })).toBeInTheDocument()
  })
})
