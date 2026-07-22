import { useId } from 'react'
import type { ScorePoint } from '../types'

export function ScoreTimeline({ points, peakScore }: { points: ScorePoint[]; peakScore: number }) {
  const titleId = useId()
  const usable = points.length > 1 ? points : [
    { offsetSeconds: -15, score: 0 },
    { offsetSeconds: 0, score: peakScore },
    { offsetSeconds: 30, score: 0 },
  ]
  const minX = -15
  const maxX = 30
  const scaleX = (value: number) => ((value - minX) / (maxX - minX)) * 100
  const scaleY = (value: number) => 94 - Math.max(0, Math.min(1, value)) * 78
  const line = usable.map((point) => `${scaleX(point.offsetSeconds)},${scaleY(point.score)}`).join(' ')
  const area = `0,94 ${line} 100,94`
  return (
    <div className="score-timeline">
      <div className="score-timeline__labels"><span>pFall 分值</span><span className="score-timeline__peak">峰值 {peakScore.toFixed(2)}</span></div>
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" role="img" aria-labelledby={titleId}>
        <title id={titleId}>报警前十五秒至报警后三十秒的跌倒分数</title>
        <line x1="0" x2="100" y1={scaleY(0.9)} y2={scaleY(0.9)} className="score-threshold" />
        <polygon points={area} className="score-area" />
        <polyline points={line} className="score-line" />
        <line x1={scaleX(0)} x2={scaleX(0)} y1="8" y2="94" className="score-event-marker" />
      </svg>
      <div className="score-timeline__axis">
        {[-15, -10, -5, 0, 5, 10, 15, 20, 25, 30].map((value) => <span key={value}>{value > 0 ? '+' : ''}{value}s</span>)}
      </div>
    </div>
  )
}
