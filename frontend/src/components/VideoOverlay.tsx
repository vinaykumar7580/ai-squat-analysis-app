import { useEffect, useRef, type RefObject } from 'react'
import { FRAME_REASON } from '../lib/format'
import { frameAt } from '../lib/overlay'
import type { AnalysisResult, OverlayFrame } from '../types'

const SIDE_BONES = [
  ['ear', 'shoulder'],
  ['shoulder', 'elbow'],
  ['elbow', 'wrist'],
  ['shoulder', 'hip'],
  ['hip', 'knee'],
  ['knee', 'ankle'],
  ['ankle', 'heel'],
  ['heel', 'big_toe'],
  ['ankle', 'big_toe'],
] as const

const COLORS = { skeleton: '#00a888', bar: '#e76624', ring: '#0b0b0b', ink: '#efefef' }

export interface OverlayOptions {
  skeleton: boolean
  bar: boolean
}

export function VideoOverlay({
  result,
  videoRef,
  options,
  repWindow,
}: {
  result: AnalysisResult
  videoRef: RefObject<HTMLVideoElement | null>
  options: OverlayOptions
  repWindow: (t: number) => [number, number] | null
}) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const { frames, analysed_fps: fps } = result.overlay
  const { width: W, height: H } = result.video

  useEffect(() => {
    const video = videoRef.current
    const c = canvas.current
    if (!video || !c) return
    let raf = 0

    const draw = () => {
      const ctx = c.getContext('2d')
      if (!ctx) return
      const dpr = window.devicePixelRatio || 1
      const cw = c.clientWidth
      const ch = c.clientHeight
      if (c.width !== Math.round(cw * dpr) || c.height !== Math.round(ch * dpr)) {
        c.width = Math.round(cw * dpr)
        c.height = Math.round(ch * dpr)
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.clearRect(0, 0, cw, ch)
      const k = cw / W
      const t = video.currentTime
      const idx = frameAt(frames, t, fps)
      const f = idx >= 0 ? frames[idx] : null

      if (options.bar) drawBar(ctx, k, t)
      if (f && options.skeleton && f.lm) drawSkeleton(ctx, f, k)
      if (f && !f.ok && f.why) {
        const text = `Not analysed here: ${FRAME_REASON[f.why] ?? f.why}`
        ctx.font = '600 12px system-ui, sans-serif'
        const w = ctx.measureText(text).width + 16
        ctx.fillStyle = 'rgba(11,11,11,0.75)'
        ctx.beginPath()
        ctx.roundRect(8, 8, w, 24, 6)
        ctx.fill()
        ctx.fillStyle = COLORS.ink
        ctx.fillText(text, 16, 24)
      }
    }

    function drawBar(ctx: CanvasRenderingContext2D, k: number, t: number) {
      const win = repWindow(t) ?? [t - 2, t]
      // path traced so far in this rep
      ctx.lineWidth = 2
      ctx.lineJoin = ctx.lineCap = 'round'
      ctx.strokeStyle = COLORS.bar
      ctx.beginPath()
      let pen = false
      for (const fr of frames) {
        if (fr.t < win[0]) continue
        if (fr.t > Math.min(t, win[1])) break
        if (!fr.bar) {
          pen = false
          continue
        }
        const [x, y] = fr.bar
        if (pen) ctx.lineTo(x * k, y * k)
        else ctx.moveTo(x * k, y * k)
        pen = true
      }
      ctx.stroke()
      // plate now
      const i = frameAt(frames, t, fps)
      const b = i >= 0 ? frames[i].bar : null
      if (b) {
        const [x, y, r, observed] = b
        ctx.setLineDash(observed ? [] : [6, 4])
        ctx.lineWidth = 2
        ctx.beginPath()
        ctx.arc(x * k, y * k, r * k, 0, Math.PI * 2)
        ctx.stroke()
        ctx.setLineDash([])
        dot(ctx, x * k, y * k, 4, COLORS.bar, true)
      }
    }

    function drawSkeleton(ctx: CanvasRenderingContext2D, f: OverlayFrame, k: number) {
      const lm = f.lm!
      const near = f.side ?? 'right'
      const sides = near === 'left' ? ['right', 'left'] : ['left', 'right'] // far side first
      for (const s of sides) {
        const alpha = s === near ? 1 : 0.35
        ctx.globalAlpha = alpha
        for (const [a, b] of SIDE_BONES) {
          const p = lm[`${s}_${a}`]
          const q = lm[`${s}_${b}`]
          if (!p || !q) continue
          const seen = p[2] === 1 && q[2] === 1
          ctx.setLineDash(seen ? [] : [5, 5])
          ctx.lineWidth = s === near ? 3 : 2
          ctx.strokeStyle = COLORS.skeleton
          ctx.beginPath()
          ctx.moveTo(p[0] * k, p[1] * k)
          ctx.lineTo(q[0] * k, q[1] * k)
          ctx.stroke()
        }
        ctx.setLineDash([])
        for (const name of Object.keys(lm)) {
          if (!name.startsWith(s + '_') || name.endsWith('_ear')) continue
          const [x, y, seen] = lm[name]
          dot(ctx, x * k, y * k, s === near ? 4.5 : 3.5, COLORS.skeleton, seen === 1)
        }
      }
      ctx.globalAlpha = 1
    }

    function dot(ctx: CanvasRenderingContext2D, x: number, y: number, r: number, color: string, filled: boolean) {
      ctx.beginPath()
      ctx.arc(x, y, r + 2, 0, Math.PI * 2) // surface ring
      ctx.fillStyle = COLORS.ring
      ctx.fill()
      ctx.beginPath()
      ctx.arc(x, y, r, 0, Math.PI * 2)
      if (filled) {
        ctx.fillStyle = color
        ctx.fill()
      } else {
        ctx.lineWidth = 2
        ctx.strokeStyle = color
        ctx.stroke()
      }
    }

    const loop = () => {
      draw()
      raf = requestAnimationFrame(loop)
    }
    loop()
    return () => cancelAnimationFrame(raf)
  }, [frames, fps, W, H, options, repWindow, videoRef])

  return (
    <canvas
      ref={canvas}
      aria-hidden
      className="pointer-events-none absolute inset-0 h-full w-full"
    />
  )
}
