import { useEffect, useMemo, useRef, useState, type RefObject } from 'react'
import { FRAME_REASON, clock, repKey, repName } from '../lib/format'
import type { AnalysisResult, RepResult } from '../types'

const VB_W = 1000

/** Video timeline: where the video could be analysed, the reps, and the playhead. */
export function Timeline({
  result,
  videoRef,
  selected,
  onSelect,
  onSeek,
}: {
  result: AnalysisResult
  videoRef: RefObject<HTMLVideoElement | null>
  selected: string | null
  onSelect: (rep: RepResult) => void
  onSeek: (t: number) => void
}) {
  const dur = result.video.duration_s || 1
  const x = (t: number) => (Math.max(0, Math.min(dur, t)) / dur) * VB_W
  const svg = useRef<SVGSVGElement>(null)
  const head = useRef<SVGLineElement>(null)
  const [hover, setHover] = useState<{ t: number; px: number } | null>(null)

  // Stretches of usable / unusable frames.
  const runs = useMemo(() => {
    const out: { a: number; b: number; ok: boolean; why: string | null }[] = []
    const step = 1 / result.overlay.analysed_fps
    for (const f of result.overlay.frames) {
      const last = out[out.length - 1]
      if (last && last.ok === f.ok && last.why === f.why && f.t - last.b <= step * 1.5) last.b = f.t + step
      else out.push({ a: f.t, b: f.t + step, ok: f.ok, why: f.why })
    }
    return out
  }, [result])

  // Playhead follows the video without re-rendering React.
  useEffect(() => {
    let raf = 0
    const loop = () => {
      const v = videoRef.current
      if (v && head.current) {
        const px = String(x(v.currentTime))
        head.current.setAttribute('x1', px)
        head.current.setAttribute('x2', px)
      }
      raf = requestAnimationFrame(loop)
    }
    loop()
    return () => cancelAnimationFrame(raf)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [videoRef, dur])

  const timeAt = (clientX: number) => {
    const r = svg.current!.getBoundingClientRect()
    return ((clientX - r.left) / r.width) * dur
  }
  const hoverRun = hover ? runs.find((r) => hover.t >= r.a && hover.t < r.b) : null
  const reps = result.assessment.reps

  return (
    <div className="relative">
      <svg
        ref={svg}
        viewBox={`0 0 ${VB_W} 64`}
        preserveAspectRatio="none"
        className="block w-full h-16 cursor-pointer select-none"
        role="group"
        aria-label="Video timeline"
        onClick={(e) => onSeek(timeAt(e.clientX))}
        onMouseMove={(e) => {
          const r = svg.current!.getBoundingClientRect()
          setHover({ t: timeAt(e.clientX), px: e.clientX - r.left })
        }}
        onMouseLeave={() => setHover(null)}
      >
        <defs>
          <pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="6" height="6" fill="#15171c" />
            <line x1="0" y1="0" x2="0" y2="6" stroke="#3a3f4a" strokeWidth="2" />
          </pattern>
        </defs>
        {/* frame quality strip */}
        {runs.map((r, i) => (
          <rect key={i} x={x(r.a)} y={4} width={Math.max(1, x(r.b) - x(r.a))} height={10} fill={r.ok ? '#2a2e37' : 'url(#hatch)'} />
        ))}
        {/* reps */}
        {reps.map((r) => {
          const k = repKey(r)
          const on = k === selected
          return (
            <g key={k}>
              <rect
                x={x(r.start_t)}
                y={22}
                width={Math.max(4, x(r.end_t) - x(r.start_t) - 2)}
                height={30}
                rx={4}
                fill={on ? 'rgba(51,140,237,0.30)' : 'rgba(255,255,255,0.08)'}
                stroke={on ? '#338ced' : 'transparent'}
                strokeWidth={2}
                vectorEffect="non-scaling-stroke"
              />
              <line x1={x(r.bottom_t)} x2={x(r.bottom_t)} y1={36} y2={52} stroke="#f2f4f7" strokeWidth={2} vectorEffect="non-scaling-stroke" />
            </g>
          )
        })}
        <line ref={head} x1={0} x2={0} y1={0} y2={64} stroke="#338ced" strokeWidth={2} vectorEffect="non-scaling-stroke" />
      </svg>

      {/* rep labels as real buttons (keyboard + screen readers) */}
      <div className="pointer-events-none absolute inset-x-0 top-[22px] h-[30px]">
        {/* number sits at the start of the block; the white line marks the bottom */}
        {reps.map((r) => (
          <button
            key={repKey(r)}
            onClick={() => onSelect(r)}
            className="pointer-events-auto absolute top-0 h-full flex items-start px-1 pt-0.5 text-left text-[11px] font-semibold text-ink/90 hover:text-ink"
            style={{ left: `${(r.start_t / dur) * 100}%`, width: `${Math.max(2.5, ((r.end_t - r.start_t) / dur) * 100)}%` }}
            aria-label={`${repName(r)}, ${clock(r.start_t)} to ${clock(r.end_t)}`}
            aria-pressed={repKey(r) === selected}
          >
            {r.rep ?? r.partial_id}
          </button>
        ))}
      </div>

      {hover && (
        <div
          className="pointer-events-none absolute -top-8 -translate-x-1/2 whitespace-nowrap rounded-lg border border-white/10 bg-surface-2/95 px-2 py-1 text-xs tabular shadow-lg backdrop-blur"
          style={{ left: hover.px }}
        >
          {clock(hover.t)}
          {hoverRun && !hoverRun.ok && ` · ${FRAME_REASON[hoverRun.why ?? ''] ?? 'Not analysed'}`}
        </div>
      )}

      <div className="mt-2 flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-ink-2">
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-4 rounded-sm bg-line" /> analysed
        </span>
        <span className="flex items-center gap-1.5">
          <svg width="16" height="10" aria-hidden>
            <rect width="16" height="10" fill="url(#hatch)" />
          </svg>
          not analysed (hover for why)
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2.5 w-4 rounded-sm bg-ink/10 border-r-2 border-ink" /> rep · line = bottom
        </span>
        <span className="ml-auto tabular">{clock(dur)}</span>
      </div>
    </div>
  )
}
