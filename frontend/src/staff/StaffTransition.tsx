import { useLayoutEffect, useRef } from 'react'
import { usePreferences } from '../preferences'
import { copy } from '../copy'

const clamp = (n: number) => Math.max(0, Math.min(1, n))
function smooth(n: number) {
  const x = clamp(n)
  return x * x * (3 - 2 * x)
}

type Point = [number, number]
type Edge = { start: Point; end: Point; distance: number; blend: number; warm: boolean }

// The isometric tile in cubes.svg has half-width 40 and a vertical step of 23.
function network(width: number, height: number) {
  const x = width / 2
  const y = height / 2 - 32
  const a = width < 490 ? 32 : 44
  const b = a * 23 / 40
  const distance = ([u, v]: Point) => Math.hypot(u - x, v - y)
  const edges = new Map<string, Edge>()
  const faces: { path: Path2D; blend: number }[] = []
  const rows = Math.ceil(height / (3 * b))
  const columns = Math.ceil(width / (2 * a)) + 1
  for (let row = -rows; row <= rows; row++) {
    const cy = y + 3 * row * b
    if (cy < -2 * b || cy > height + 2 * b) continue
    for (let column = -columns; column <= columns; column++) {
      const cx = x + (2 * column + row % 2) * a
      if (cx < -a || cx > width + a) continue
      const points: Point[] = [[0,-2],[1,-1],[1,1],[0,2],[-1,1],[-1,-1],[0,0]]
        .map(([dx, dy]) => [cx + dx * a, cy + dy * b])
      const accent = Math.abs((column * 157 + row * 71 + 31) % 13) % 4 === 0
      for (const [i, j] of [[0,1],[1,2],[2,3],[3,4],[4,5],[5,0],[6,1],[6,5],[6,3]]) {
        let start = points[i], end = points[j]
        const mx = (start[0] + end[0]) / 2, my = (start[1] + end[1]) / 2
        const key = Math.round(mx * 10) + '/' + Math.round(my * 10)
        if (edges.has(key)) continue
        if (distance(start) > distance(end)) [start, end] = [end, start]
        const blend = .09 + .91 * smooth((Math.hypot((mx - x) * .81, my - y) - 46) / 155)
        edges.set(key, { start, end, blend, distance: distance(start), warm: accent || (i === 6 && j === 1) })
      }
      if (accent) {
        const path = new Path2D()
        for (const i of [6,1,2,3]) path.lineTo(...points[i])
        path.closePath()
        faces.push({ path, blend: smooth((distance([cx, cy]) - 63) / 120) })
      }
    }
  }
  return (ctx: CanvasRenderingContext2D, p: number) => {
    ctx.clearRect(0, 0, width, height)
    ctx.fillStyle = '#ffb08a'
    for (const face of faces) {
      ctx.globalAlpha = .115 * face.blend * smooth((p - .23 - face.blend * .19) / .3)
      ctx.fill(face.path)
    }
    ctx.lineCap = 'round'
    const radius = (p - .06) * 1.36 * (Math.hypot(x, height - y) + 2 * a)
    for (const { start, end, distance, warm, blend } of edges.values()) {
      const advance = radius - distance
      if (advance <= 0) continue
      const part = clamp(advance / (a * 1.28))
      const shine = clamp(1 - Math.abs(advance - a) / (a * 2.5))
      const lit = warm && shine > .1
      ctx.strokeStyle = lit ? '#ffb593' : '#d6e9ff'
      ctx.globalAlpha = clamp(blend * .19 + shine * (lit ? .84 : .41))
      ctx.lineWidth = .85 + shine * (lit ? 1.05 : .44)
      ctx.beginPath()
      ctx.moveTo(...start)
      const u = start[0] + (end[0] - start[0]) * part
      const v = start[1] + (end[1] - start[1]) * part
      ctx.lineTo(u, v)
      ctx.stroke()
      if (part < 1 && lit) {
        ctx.fillStyle = '#ffcfb2'
        ctx.beginPath()
        ctx.arc(u, v, 2.4, 0, Math.PI * 2)
        ctx.fill()
      }
    }
  }
}

export default function StaffTransition({ back = false, finish }: { back?: boolean; finish: () => void }) {
  const { locale } = usePreferences()
  const layer = useRef<HTMLDivElement>(null)
  const done = useRef(finish)
  useLayoutEffect(() => { done.current = finish }, [finish])
  useLayoutEffect(() => {
    const node = layer.current!
    const canvas = node.querySelector('canvas')!
    const ctx = canvas.getContext('2d')
    const reduced = matchMedia('(prefers-reduced-motion: reduce)')
    const start = performance.now()
    let id = 0
    let draw: ReturnType<typeof network>
    function resize() {
      const { width, height } = canvas.getBoundingClientRect()
      const ratio = Math.min(devicePixelRatio, 2)
      canvas.width = width * ratio
      canvas.height = height * ratio
      ctx?.setTransform(ratio, 0, 0, ratio, 0, 0)
      draw = network(width, height)
    }
    function frame(now: number) {
      const less = reduced.matches
      const elapsed = clamp((now - start) / (less ? 210 : back ? 960 : 2420))
      const p = back ? 1 - smooth((elapsed - .15) / .85) : elapsed
      node.style.opacity = String(smooth(elapsed / (less ? 1 : .16)))
      node.style.setProperty('--mark', String(less ? 1 : back ? 1 - smooth((elapsed - .32) / .27) : smooth((p - .075) / .17)))
      node.style.setProperty('--name', less || back ? 'var(--mark)' : String(smooth((p - .49) / .16)))
      if (ctx && !less) draw(ctx, p)
      if (elapsed < 1) id = requestAnimationFrame(frame)
      else done.current()
    }
    resize()
    window.addEventListener('resize', resize)
    id = requestAnimationFrame(frame)
    return () => {
      cancelAnimationFrame(id)
      window.removeEventListener('resize', resize)
    }
  }, [back])
  return <div className="staff-transition" ref={layer} role="status">
    <canvas aria-hidden="true" />
    <span className="staff-transition-mark" aria-hidden="true"><img src="/brand/rentiva-logo-dark.svg" alt="" /></span>
    <span className="staff-transition-title">{back ? (locale === 'ar' ? 'متجر Rentiva' : 'Rentiva store') : copy[locale].staffPortal}</span>
  </div>
}
