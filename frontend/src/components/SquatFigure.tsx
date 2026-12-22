import { useEffect, useState } from 'react'

// Animated side-view squat for the upload hero, in the results overlay's colours.
// Shin and thigh angles drive the legs; the torso angle is solved so the bar stays
// over midfoot, as the reference describes.

const SHIN = 92
const THIGH = 96
const TORSO = 118
const ANKLE = { x: 150, y: 330 }
const HEEL = { x: ANKLE.x - 16, y: ANKLE.y + 12 }
const TOE = { x: ANKLE.x + 46, y: ANKLE.y + 14 }
const MID = (HEEL.x + TOE.x) / 2

type P = { x: number; y: number }

const rad = (deg: number) => (deg * Math.PI) / 180

function pose(d: number) {
  // d: 0 standing -> 1 bottom (hip crease just below the knee)
  const shin = rad(3 + 21 * d)
  const thigh = rad(4 + 100 * d)
  const knee: P = { x: ANKLE.x + SHIN * Math.sin(shin), y: ANKLE.y - SHIN * Math.cos(shin) }
  const hip: P = { x: knee.x - THIGH * Math.sin(thigh), y: knee.y - THIGH * Math.cos(thigh) }
  const lean = Math.asin(Math.max(-1, Math.min(1, (MID + 3 - hip.x) / TORSO)))
  const shoulder: P = { x: hip.x + TORSO * Math.sin(lean), y: hip.y - TORSO * Math.cos(lean) }
  const bar: P = { x: MID, y: shoulder.y + 4 }
  const head: P = { x: shoulder.x + 30 * Math.sin(lean) + 8, y: shoulder.y - 30 * Math.cos(lean) - 6 }
  const elbow: P = { x: shoulder.x - 26, y: shoulder.y + 22 }
  return { knee, hip, shoulder, head, bar, elbow }
}

const TOP = pose(0).bar.y
const BOTTOM = pose(1).bar.y

function depthAt(t: number) {
  // 3.2 s cycle: down, up, short stand
  const c = (t % 3.2) / 3.2
  if (c < 0.42) return 0.5 - 0.5 * Math.cos((c / 0.42) * Math.PI)
  if (c < 0.84) return 0.5 + 0.5 * Math.cos(((c - 0.42) / 0.42) * Math.PI)
  return 0
}

export function SquatFigure() {
  const reduced = typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
  const [d, setD] = useState(reduced ? 1 : 0)

  useEffect(() => {
    if (reduced) return
    let raf = 0
    const t0 = performance.now()
    const loop = (now: number) => {
      setD(depthAt((now - t0) / 1000))
      raf = requestAnimationFrame(loop)
    }
    raf = requestAnimationFrame(loop)
    return () => cancelAnimationFrame(raf)
  }, [reduced])

  const p = pose(d)
  const atBottom = d > 0.93
  const bones: [P, P][] = [
    [p.shoulder, p.head],
    [p.shoulder, p.hip],
    [p.hip, p.knee],
    [p.knee, ANKLE],
    [ANKLE, HEEL],
    [HEEL, TOE],
    [ANKLE, TOE],
    [p.shoulder, p.elbow],
    [p.elbow, p.bar],
  ]

  return (
    <svg viewBox="0 0 320 380" className="h-full w-full" role="img" aria-label="Illustration: a squat with its joints and bar path traced">
      <defs>
        <radialGradient id="floorGlow" cx="50%" cy="50%" r="50%">
          <stop offset="0%" stopColor="#338ced" stopOpacity="0.35" />
          <stop offset="100%" stopColor="#338ced" stopOpacity="0" />
        </radialGradient>
      </defs>

      {/* floor */}
      <ellipse cx="165" cy="348" rx="120" ry="14" fill="url(#floorGlow)" />
      <line x1="40" x2="290" y1="346" y2="346" stroke="rgba(255,255,255,0.12)" />

      {/* midfoot reference */}
      <line x1={MID} x2={MID} y1="30" y2="346" stroke="rgba(255,255,255,0.16)" strokeDasharray="4 6" />
      <text x={MID} y="368" fontSize="10" fill="#9aa1ad" textAnchor="middle">
        midfoot
      </text>

      {/* knee level: lights up once the hip passes below it */}
      <line
        x1="50"
        x2="260"
        y1={p.knee.y}
        y2={p.knee.y}
        stroke={atBottom ? '#53c556' : 'rgba(255,255,255,0.08)'}
        strokeDasharray="3 5"
        style={{ transition: 'stroke .2s' }}
      />

      {/* bar path so far this rep */}
      <line x1={MID} x2={MID} y1={TOP} y2={Math.max(TOP, p.bar.y)} stroke="#e76624" strokeWidth="2" strokeLinecap="round" />
      <line x1={MID - 5} x2={MID + 5} y1={BOTTOM} y2={BOTTOM} stroke="#e76624" strokeOpacity="0.5" strokeWidth="2" strokeLinecap="round" />

      {/* plate behind the lifter */}
      <circle cx={p.bar.x} cy={p.bar.y} r="36" fill="#e76624" fillOpacity="0.1" stroke="#e76624" strokeWidth="2.5" />

      {/* skeleton */}
      <g stroke="#00a888" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round">
        {bones.map(([a, b], i) => (
          <line key={i} x1={a.x} y1={a.y} x2={b.x} y2={b.y} />
        ))}
      </g>
      <circle cx={p.head.x} cy={p.head.y} r="12" fill="#07080a" stroke="#00a888" strokeWidth="3" />
      {[p.shoulder, p.hip, p.knee, ANKLE, HEEL, TOE, p.elbow].map((q, i) => (
        <g key={i}>
          <circle cx={q.x} cy={q.y} r="6.5" fill="#07080a" />
          <circle cx={q.x} cy={q.y} r="4.5" fill="#00a888" />
        </g>
      ))}
      <circle cx={p.bar.x} cy={p.bar.y} r="5" fill="#e76624" stroke="#07080a" strokeWidth="2" />

      {/* labels */}
      <g fontSize="11" fontWeight="600">
        <g transform={`translate(${p.hip.x - 86}, ${p.hip.y - 11})`} opacity={atBottom ? 1 : 0} style={{ transition: 'opacity .25s' }}>
          <rect width="72" height="22" rx="11" fill="rgba(10,172,35,0.18)" stroke="rgba(83,197,86,0.5)" />
          <text x="11" y="15" fill="#53c556">
            ✓ Depth
          </text>
        </g>
        <g transform={`translate(${p.bar.x + 44}, ${p.bar.y - 11})`}>
          <rect width="64" height="22" rx="11" fill="rgba(231,102,36,0.16)" stroke="rgba(231,102,36,0.5)" />
          <text x="10" y="15" fill="#f38a52">
            Bar path
          </text>
        </g>
      </g>
    </svg>
  )
}
