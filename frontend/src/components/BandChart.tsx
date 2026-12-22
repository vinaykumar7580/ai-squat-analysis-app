import { humanLabel } from '../lib/format'
import type { RuleVerdict } from '../types'


export function BandChart({ v }: { v: RuleVerdict }) {
  const m = v.measurement
  const meets = v.bands?.meets_range
  const fails = v.bands?.fail_ranges ?? []
  if (!m || !meets) return null

  const W = 560
  const H = 64
  const PAD = 12
  const nums = [m.interval[0], m.interval[1], meets.min, meets.max, ...fails.flatMap((f) => [f.min, f.max])].filter(
    (n): n is number => n !== null && n !== undefined,
  )
  let lo = Math.min(...nums)
  let hi = Math.max(...nums)
  const span = hi - lo || 1
  lo -= span * 0.25
  hi += span * 0.25
  const x = (n: number) => PAD + ((n - lo) / (hi - lo)) * (W - 2 * PAD)
  const clampX = (n: number | null, end: 'lo' | 'hi') => (n === null ? (end === 'lo' ? PAD : W - PAD) : x(n))
  const deg = m.unit === '°'
  const fmt = (n: number) => (deg ? `${Math.round(n)}°` : n.toFixed(2).replace(/^-/, '−'))

  const bandY = 26
  const bandH = 16
  const edges = [meets.min, meets.max, ...fails.flatMap((f) => [f.min, f.max])].filter((n): n is number => n !== null)

  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      className="w-full h-auto max-w-[560px]"
      role="img"
      aria-label={`${m.text}. Meets band ${v.bands?.meets}. ${fails.map((f) => `${humanLabel(f.label)}: ${v.bands?.fails[f.label]}`).join('. ')}.`}
    >
      {/* track */}
      <rect x={PAD} y={bandY} width={W - 2 * PAD} height={bandH} rx={8} fill="#1a1d23" stroke="rgba(255,255,255,0.06)" />
      {/* fail bands */}
      {fails.map((f) => {
        const a = clampX(f.min, 'lo')
        const b = clampX(f.max, 'hi')
        return (
          <g key={f.label}>
            <rect x={a} y={bandY} width={Math.max(0, b - a)} height={bandH} fill="#dc3c3d" fillOpacity={0.22} />
            {b - a > 70 && (
              <text x={(a + b) / 2} y={bandY + 11.5} textAnchor="middle" fontSize={10} fill="#f07071">
                {humanLabel(f.label)}
              </text>
            )}
          </g>
        )
      })}
      {/* meets band */}
      {(() => {
        const a = clampX(meets.min, 'lo')
        const b = clampX(meets.max, 'hi')
        return (
          <g>
            <rect x={a} y={bandY} width={Math.max(0, b - a)} height={bandH} fill="#0aac23" fillOpacity={0.26} />
            {b - a > 44 && (
              <text x={(a + b) / 2} y={bandY + 11.5} textAnchor="middle" fontSize={10} fill="#53c556">
                meets
              </text>
            )}
          </g>
        )
      })()}
      {/* band edges */}
      {edges.map((n, i) => (
        <g key={i}>
          <line x1={x(n)} x2={x(n)} y1={bandY + bandH} y2={bandY + bandH + 4} stroke="#3a3f4a" />
          <text x={x(n)} y={H - 4} textAnchor="middle" fontSize={10} fill="#9aa1ad" className="tabular">
            {fmt(n)}
          </text>
        </g>
      ))}
      {/* measurement: whiskers + dot */}
      <g stroke="#f2f4f7" strokeWidth={2} strokeLinecap="round">
        <line x1={x(m.interval[0])} x2={x(m.interval[1])} y1={bandY + bandH / 2} y2={bandY + bandH / 2} />
        <line x1={x(m.interval[0])} x2={x(m.interval[0])} y1={bandY + 3} y2={bandY + bandH - 3} />
        <line x1={x(m.interval[1])} x2={x(m.interval[1])} y1={bandY + 3} y2={bandY + bandH - 3} />
      </g>
      <circle cx={x(m.value)} cy={bandY + bandH / 2} r={7} fill="#111317" />
      <circle cx={x(m.value)} cy={bandY + bandH / 2} r={5} fill="#f2f4f7" />
      <text x={Math.min(W - 24, Math.max(24, x(m.value)))} y={16} textAnchor="middle" fontSize={11} fontWeight={600} fill="#f2f4f7" className="tabular">
        {fmt(m.value)}
      </text>
    </svg>
  )
}
