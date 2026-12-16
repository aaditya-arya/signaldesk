import { useEffect, useId, useRef, useState } from 'react'
import { signed } from './format'

function draw(canvas, series, current, negative) {
  const styles = getComputedStyle(document.documentElement)
  const color = styles.getPropertyValue(negative ? '--chart-negative' : '--chart-positive').trim() || '#5976eb'
  const labelColor = styles.getPropertyValue('--muted').trim()
  const { width, height } = canvas.getBoundingClientRect()
  if (!width || !height) return
  const dpr = window.devicePixelRatio || 1
  canvas.width = Math.round(width * dpr)
  canvas.height = Math.round(height * dpr)

  const context = canvas.getContext('2d')
  context.scale(dpr, dpr)
  const left = 40
  const right = width - 16
  const top = 13
  const bottom = height - 25
  const values = series.flatMap(({ median }) => median == null ? [] : [median])
  const dataLow = Math.min(0, ...values)
  const dataHigh = Math.max(0, ...values)
  const rawStep = Math.max(1, (dataHigh - dataLow) / 3)
  const magnitude = 10 ** Math.floor(Math.log10(rawStep))
  const step = [1, 2, 2.5, 5, 10].find((value) => value >= rawStep / magnitude) * magnitude
  const low = Math.floor(dataLow / step) * step
  const high = Math.max(low + step * 3, Math.ceil(dataHigh / step) * step)
  const xAt = (index) => left + 5 + (right - left - 10) * index / (series.length - 1)
  const yAt = (value) => bottom - (bottom - top) * (value - low) / (high - low)

  context.font = '10px "IBM Plex Mono", monospace'
  context.textBaseline = 'middle'
  context.textAlign = 'right'
  for (let tick = high; tick >= low; tick -= step) {
    const y = Math.round(yAt(tick)) + 0.5
    context.strokeStyle = styles.getPropertyValue(tick === 0 ? '--line' : '--soft-line').trim()
    context.beginPath()
    context.moveTo(left, y)
    context.lineTo(right, y)
    context.stroke()
    context.fillStyle = labelColor
    context.fillText(`${tick > 0 ? '+' : ''}${tick}%`, left - 9, y)
  }

  const groups = []
  let group = []
  series.forEach((point, index) => {
    context.textAlign = 'center'
    context.fillStyle = index === current ? color : labelColor
    context.fillText(point.horizon, xAt(index), bottom + 15)
    if (point.median != null) {
      group.push([xAt(index), yAt(point.median)])
    } else if (group.length) {
      groups.push(group)
      group = []
    }
  })
  if (group.length) groups.push(group)

  for (const points of groups) {
    const trace = () => points.forEach(([x, y], index) => index ? context.lineTo(x, y) : context.moveTo(x, y))
    if (points.length > 1) {
      const gradient = context.createLinearGradient(0, top, 0, bottom)
      gradient.addColorStop(0, `${color}34`)
      gradient.addColorStop(1, `${color}03`)
      context.beginPath()
      trace()
      context.lineTo(points.at(-1)[0], yAt(0))
      context.lineTo(points[0][0], yAt(0))
      context.closePath()
      context.fillStyle = gradient
      context.fill()
    }
    context.beginPath()
    trace()
    context.strokeStyle = color
    context.lineWidth = 2
    context.lineJoin = 'round'
    context.stroke()
    for (const [x, y] of points) {
      context.beginPath()
      context.arc(x, y, 2.2, 0, Math.PI * 2)
      context.fillStyle = color
      context.fill()
    }
  }

  const point = series[current]
  if (point?.median != null) {
    const x = xAt(current)
    const y = yAt(point.median)
    context.strokeStyle = `${color}65`
    context.lineWidth = 1
    context.setLineDash([3, 4])
    context.beginPath()
    context.moveTo(x, top)
    context.lineTo(x, bottom)
    context.stroke()
    context.setLineDash([])
    context.beginPath()
    context.arc(x, y, 5, 0, Math.PI * 2)
    context.fillStyle = styles.getPropertyValue('--chart-surface').trim()
    context.fill()
    context.lineWidth = 2
    context.strokeStyle = color
    context.stroke()
  }
}

export function ReactionChart({ series, negative }) {
  const canvas = useRef(null)
  const description = useId()
  const [selected, select] = useState(3)
  const point = series[selected]
  const hasData = series.some(({ median }) => median != null)

  useEffect(() => {
    if (!canvas.current) return
    let cancelled = false
    const element = canvas.current
    const render = () => { if (!cancelled) draw(element, series, selected, negative) }
    const observer = new ResizeObserver(render)
    observer.observe(element)
    const themeObserver = new MutationObserver(render)
    themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
    document.fonts.ready.then(render)
    render()
    return () => {
      cancelled = true
      observer.disconnect()
      themeObserver.disconnect()
    }
  }, [series, selected, negative, hasData])

  function selectPosition(event) {
    const rect = event.currentTarget.getBoundingClientRect()
    const ratio = (event.clientX - rect.left - 45) / (rect.width - 66)
    select(Math.max(0, Math.min(series.length - 1, Math.round(ratio * (series.length - 1)))))
  }

  return (
    <div className="reaction-chart">
      <div className="chart-heading">
        <div>
          <h3>Historical reaction</h3>
          <p>Median excess return by horizon</p>
        </div>
        {hasData && <div className="chart-value"><span>{point.horizon}</span><strong className={point.median < 0 ? 'negative' : 'accent'}>{signed(point.median)}</strong></div>}
      </div>
      {hasData ? <>
        <canvas
          ref={canvas}
          tabIndex={0}
          aria-label="Comparable-event median excess returns. Use arrow keys to change horizon."
          aria-describedby={description}
          onPointerMove={selectPosition}
          onPointerDown={selectPosition}
          onKeyDown={(event) => {
            if (!['ArrowLeft', 'ArrowRight'].includes(event.key)) return
            event.preventDefault()
            const direction = event.key === 'ArrowLeft' ? -1 : 1
            select(Math.min(series.length - 1, Math.max(0, selected + direction)))
          }}
        />
        <span className="sr-only" id={description}>{series.map((item) => `${item.horizon} ${signed(item.median)}`).join(', ')}</span>
      </> : <p className="chart-empty">No comparable returns were available at publication.</p>}
    </div>
  )
}
