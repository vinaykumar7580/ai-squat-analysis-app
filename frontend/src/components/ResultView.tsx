import {
  BookOpen,
  Bot,
  CircleAlert,
  Eye,
  FileText,
  Flag,
  Info,
  Lightbulb,
  Play,
  Plus,
  Repeat,
  ScanEye,
  Scale,
  TriangleAlert,
  Upload,
  VideoOff,
} from 'lucide-react'
import { useCallback, useMemo, useRef, useState, type ReactNode } from 'react'
import { REASON, VERDICT, clock, humanLabel, pages, repKey, repName } from '../lib/format'
import type { AnalysisResult, FeedbackFinding, RepResult, RuleVerdict, Verdict } from '../types'
import { BandChart } from './BandChart'
import { Timeline } from './Timeline'
import { RuleIcon, VerdictIcon } from './VerdictIcon'
import { VideoOverlay, type OverlayOptions } from './VideoOverlay'

const ORDER: Verdict[] = ['meets_standard', 'does_not_meet_standard', 'cannot_assess']

export function ResultView({ result }: { result: AnalysisResult }) {
  const { assessment: a, feedback: fb } = result
  const video = useRef<HTMLVideoElement>(null)
  const [opts, setOpts] = useState<OverlayOptions>({ skeleton: true, bar: true })
  const reps = a.reps
  const firstFail = reps.find((r) => r.counts.does_not_meet_standard > 0)
  const [selected, setSelected] = useState<string | null>(reps.length ? repKey(firstFail ?? reps[0]) : null)
  const [focusRule, setFocusRule] = useState<string | null>(null)
  const rep = reps.find((r) => repKey(r) === selected) ?? null

  const words = useMemo(() => {
    const m = new Map<string, FeedbackFinding>()
    for (const f of fb.findings) m.set(`${f.rep}|${f.rule_id}`, f)
    return m
  }, [fb])

  const seek = useCallback((t: number) => {
    const v = video.current
    if (!v) return
    v.pause()
    v.currentTime = Math.max(0, t)
  }, [])

  const repWindow = useCallback(
    (t: number): [number, number] | null => {
      const r = reps.find((x) => t >= x.start_t && t <= x.end_t + 0.2)
      return r ? [r.start_t, r.end_t] : null
    },
    [reps],
  )

  const selectRep = (r: RepResult, rule?: string) => {
    setSelected(repKey(r))
    setFocusRule(rule ?? null)
    seek(r.bottom_t)
    if (rule) requestAnimationFrame(() => document.getElementById(`finding-${rule}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }))
  }

  const ratio = `${result.video.width} / ${result.video.height}`
  const failed = a.rules.filter((r) => r.overall === 'does_not_meet_standard')
  const top = fb.top_priority ? a.rules.find((r) => r.rule_id === fb.top_priority!.rule_id) : null
  const all = reps.flatMap((r) => r.verdicts)
  const count = (k: Verdict) => all.filter((v) => v.verdict === k).length

  return (
    <div className="space-y-10">
      {/* --- headline + KPIs ------------------------------------------------- */}
      <section className="animate-rise">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="min-w-0">
            <p className="eyebrow">Your analysis</p>
            <h1 className="mt-2 text-3xl font-bold tracking-tight sm:text-4xl">{a.summary.headline}</h1>
          </div>
          <a href="#/" className="btn-secondary">
            <Plus className="h-4 w-4" aria-hidden /> Analyse another video
          </a>
        </div>
        <dl className="mt-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Kpi icon={<Repeat className="h-4 w-4 text-[#8cc2ff]" />} label="Reps found" value={reps.filter((r) => r.rep).length} note={`${result.video.duration_s.toFixed(0)} s video`} />
          {ORDER.map((k) => (
            <Kpi
              key={k}
              icon={
                <span className={`grid h-5 w-5 place-items-center rounded-full text-white ${k === 'cannot_assess' ? 'bg-surface-3 text-ink-2' : VERDICT[k].bg}`}>
                  <VerdictIcon verdict={k} />
                </span>
              }
              label={VERDICT[k].short}
              value={count(k)}
              tone={count(k) ? VERDICT[k].text : "text-ink-2"}
              note={
                k === 'does_not_meet_standard'
                  ? `${failed.length} rule${failed.length === 1 ? '' : 's'} to work on`
                  : k === 'meets_standard'
                    ? 'checks across all reps'
                    : 'not enough margin or view'
              }
            />
          ))}
        </dl>
      </section>

      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
        {/* --- video + overlay ----------------------------------------------- */}
        <section className="card animate-rise p-3 sm:p-4 lg:sticky lg:top-20 [animation-delay:80ms]" aria-label="Video with tracked points">
          <div className="relative mx-auto max-h-[62vh] overflow-hidden rounded-2xl bg-black ring-1 ring-white/10" style={{ aspectRatio: ratio }}>
            <video ref={video} src={result.video.url} controls playsInline preload="auto" className="absolute inset-0 h-full w-full" />
            <VideoOverlay result={result} videoRef={video} options={opts} repWindow={repWindow} />
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
            <Toggle on={opts.skeleton} set={(v) => setOpts({ ...opts, skeleton: v })} label="Joints" dot="bg-skeleton" />
            <Toggle on={opts.bar} set={(v) => setOpts({ ...opts, bar: v })} label="Bar path" dot="bg-bar" />
            <span className="ml-auto flex flex-wrap items-center gap-x-4 gap-y-1">
              <span className="flex items-center gap-1.5 text-xs text-ink-2">
                <svg width="34" height="12" aria-hidden>
                  <line x1="2" y1="6" x2="16" y2="6" stroke="#00a888" strokeWidth="3" />
                  <circle cx="24" cy="6" r="4" fill="#00a888" />
                </svg>
                seen
              </span>
              <span className="flex items-center gap-1.5 text-xs text-ink-2">
                <svg width="34" height="12" aria-hidden>
                  <line x1="2" y1="6" x2="16" y2="6" stroke="#00a888" strokeWidth="3" strokeDasharray="4 3" />
                  <circle cx="24" cy="6" r="4" fill="none" stroke="#00a888" strokeWidth="2" />
                </svg>
                estimated (hidden or unclear)
              </span>
            </span>
          </div>
          <div className="mt-4 rounded-2xl border border-white/[0.06] bg-black/20 px-3 pb-3 pt-9">
            <Timeline result={result} videoRef={video} selected={selected} onSelect={(r) => selectRep(r)} onSeek={seek} />
          </div>
        </section>

        {/* --- summary --------------------------------------------------------- */}
        <section className="animate-rise space-y-6 [animation-delay:140ms]">
          <div className="card p-5 sm:p-6">
            <div className="flex items-center justify-between gap-3">
              <h2 className="flex items-center gap-2 font-semibold">
                <FileText className="h-4 w-4 text-ink-2" aria-hidden /> Summary
              </h2>
              <SourceBadge source={fb.source} model={fb.model} />
            </div>
            <p className="mt-3 text-[15px] leading-relaxed text-ink/90">{fb.overall_summary}</p>
            {top && fb.top_priority && (
              <div className="relative mt-5 overflow-hidden rounded-2xl border border-bad/30 bg-gradient-to-br from-bad/15 to-bad/[0.03] p-4 pl-5">
                <span className="absolute inset-y-0 left-0 w-1 bg-bad" aria-hidden />
                <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.14em] text-bad-ink">
                  <Flag className="h-3.5 w-3.5" aria-hidden /> Top priority
                </p>
                <p className="mt-1.5 font-semibold">{top.name}</p>
                <p className="mt-1 text-sm text-ink/85">{fb.top_priority.why}</p>
                {top.failed_reps.length > 0 && <p className="mt-2 text-xs text-ink-2">Seen on: {top.failed_reps.join(', ')}</p>}
              </div>
            )}
            {a.summary.video_issues.length > 0 && (
              <div className="mt-5 rounded-2xl border border-warn/20 bg-warn/[0.06] p-4">
                <p className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.14em] text-warn">
                  <TriangleAlert className="h-3.5 w-3.5" aria-hidden /> About the video
                </p>
                <ul className="mt-2 space-y-1 text-sm text-ink-2">
                  {a.summary.video_issues.map((w) => (
                    <li key={w} className="flex gap-2">
                      <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-ink-3" aria-hidden />
                      {w}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          {reps.length > 0 ? <RuleMatrix result={result} selected={selected} onPick={selectRep} /> : <NoReps />}
        </section>
      </div>

      {/* --- selected rep ----------------------------------------------------- */}
      {rep && (
        <section aria-labelledby="rep-title" className="space-y-5">
          <div className="card-flat flex flex-wrap items-center gap-3 p-3 pl-5">
            <div className="flex min-w-0 flex-wrap items-baseline gap-x-3">
              <h2 id="rep-title" className="text-2xl font-bold tracking-tight">
                {repName(rep)}
              </h2>
              <span className="tabular text-sm text-ink-2">
                {clock(rep.start_t)} – {clock(rep.end_t)} · bottom at {clock(rep.bottom_t)}
              </span>
            </div>
            <button className="btn-secondary !px-3.5 !py-1.5 text-xs" onClick={() => seek(rep.bottom_t)}>
              <Play className="h-3.5 w-3.5" aria-hidden /> Show the bottom
            </button>
            <RepPicker reps={reps} selected={selected} onPick={(r) => selectRep(r)} />
          </div>
          {rep.notes.map((n) => (
            <p key={n} className="flex items-start gap-2.5 rounded-2xl border border-warn/30 bg-warn/[0.07] px-4 py-3 text-sm">
              <CircleAlert className="mt-0.5 h-4 w-4 shrink-0 text-warn" aria-hidden />
              {n}
            </p>
          ))}
          <div key={selected} className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {rep.verdicts.map((v, i) => (
              <FindingCard
                key={v.rule_id}
                v={v}
                index={i}
                words={words.get(`${repKey(rep)}|${v.rule_id}`)}
                highlight={focusRule === v.rule_id}
                onSeek={seek}
              />
            ))}
          </div>
        </section>
      )}

      {/* --- not checked -------------------------------------------------------- */}
      <section aria-labelledby="nc-title">
        <div className="flex items-center gap-3">
          <span className="icon-tile">
            <VideoOff className="h-5 w-5 text-ink-2" aria-hidden />
          </span>
          <div>
            <h2 id="nc-title" className="text-xl font-bold tracking-tight">
              Not checked from this video
            </h2>
            <p className="text-sm text-ink-2">These points from the document can't be judged from a side view. Here's how to check them yourself.</p>
          </div>
        </div>
        <div className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {a.not_assessable.map((n) => {
            const w = fb.not_checked.find((x) => x.rule_id === n.rule_id)
            const self = w?.self_check ?? n.self_check
            return (
              <div key={n.rule_id} className="card-flat flex flex-col p-4 transition-colors hover:border-white/15">
                <p className="text-sm font-semibold">{n.name}</p>
                <p className="mt-1 text-xs text-ink-2">{w?.why ?? n.why}</p>
                {self && (
                  <p className="mt-3 flex gap-2 rounded-xl bg-white/[0.03] p-2.5 text-xs">
                    <Eye className="mt-px h-3.5 w-3.5 shrink-0 text-accent" aria-hidden />
                    <span>
                      <span className="font-semibold">Check it yourself: </span>
                      {self}
                    </span>
                  </p>
                )}
                <p className="mt-auto pt-3 text-[11px] text-ink-3">{pages(n.ref_pages)}</p>
              </div>
            )
          })}
        </div>
      </section>

      <HowToRead rule={a.verdict_rule} />
    </div>
  )
}

/* ------------------------------------------------------------------------- */

const SHORT_NAME: Record<string, string> = {
  depth_below_parallel: 'Depth',
  bar_over_midfoot: 'Bar over midfoot',
  bar_path_vertical: 'Bar path vertical',
  back_angle_bottom: 'Back angle',
  knee_forward_of_toes: 'Knees vs toes',
  hip_drive: 'Hip drive',
  heels_down: 'Heels down',
  no_pause_at_bottom: 'No pause at bottom',
}

function Kpi({ icon, label, value, note, tone = 'text-ink' }: { icon: ReactNode; label: string; value: number; note: string; tone?: string }) {
  return (
    <div className="card p-4 sm:p-5">
      <dt className="flex items-center gap-2 text-xs font-medium text-ink-2">
        <span aria-hidden>{icon}</span>
        {label}
      </dt>
      <dd className={`tabular mt-2 text-3xl font-bold tracking-tight ${tone}`}>{value}</dd>
      <dd className="mt-0.5 text-[11px] text-ink-3">{note}</dd>
    </div>
  )
}

function Toggle({ on, set, label, dot }: { on: boolean; set: (v: boolean) => void; label: string; dot: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      onClick={() => set(!on)}
      className={`inline-flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs font-medium transition-colors ${
        on ? 'border-white/15 bg-white/[0.08] text-ink' : 'border-white/[0.06] bg-transparent text-ink-3'
      }`}
    >
      <span className={`h-2 w-2 rounded-full ${on ? dot : 'bg-ink-3'}`} aria-hidden />
      {label}
      <span className={`relative h-4 w-7 rounded-full transition-colors ${on ? 'bg-accent-strong' : 'bg-white/10'}`} aria-hidden>
        <span className={`absolute top-0.5 h-3 w-3 rounded-full bg-white transition-all ${on ? 'left-3.5' : 'left-0.5'}`} />
      </span>
    </button>
  )
}

function SourceBadge({ source, model }: { source: 'ai' | 'rules'; model: string | null }) {
  return (
    <span
      className="chip"
      title={
        source === 'ai'
          ? 'Worded by an AI model. The verdicts and numbers come from the measurements and were checked to be unchanged.'
          : 'Text taken from the rules document.'
      }
    >
      {source === 'ai' ? <Bot className="h-3.5 w-3.5 text-violet" aria-hidden /> : <BookOpen className="h-3.5 w-3.5" aria-hidden />}
      {source === 'ai' ? `AI-worded · ${model}` : 'From the rules document'}
    </span>
  )
}

export function VerdictChip({ verdict, small }: { verdict: Verdict; small?: boolean }) {
  const s = VERDICT[verdict]
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full font-semibold ${s.text} ${
        small ? 'px-2 py-0.5 text-[11px]' : 'px-2.5 py-1 text-xs'
      } bg-white/[0.04] ring-1 ${s.ring}`}
    >
      <span aria-hidden className={`grid h-4 w-4 place-items-center rounded-full text-white ${s.bg}`}>
        <VerdictIcon verdict={verdict} className="h-2.5 w-2.5" />
      </span>
      {s.short}
    </span>
  )
}

function RuleMatrix({
  result,
  selected,
  onPick,
}: {
  result: AnalysisResult
  selected: string | null
  onPick: (r: RepResult, rule?: string) => void
}) {
  const { reps, rules } = result.assessment
  return (
    <div className="card overflow-x-auto p-4 sm:p-5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="font-semibold">Every rule, every rep</h2>
          <p className="mt-0.5 text-xs text-ink-2">Select a cell to see the measurement.</p>
        </div>
      </div>
      <table className="mt-4 w-full border-separate border-spacing-[4px] text-sm">
        <thead>
          <tr>
            <th scope="col" className="pb-1 text-left text-[11px] font-medium uppercase tracking-wider text-ink-3">
              Rule
            </th>
            {reps.map((r) => (
              <th
                key={repKey(r)}
                scope="col"
                className={`pb-1 text-xs font-semibold ${repKey(r) === selected ? 'text-[#8cc2ff]' : 'text-ink-3'}`}
              >
                {r.rep ?? r.partial_id}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rules.map((rule) => (
            <tr key={rule.rule_id}>
              <th scope="row" className="max-w-[11rem] py-0.5 pr-2 text-left font-normal">
                <span className="flex items-center gap-2 text-[13px]" title={rule.name}>
                  <RuleIcon rule={rule.rule_id} className="h-3.5 w-3.5 shrink-0 text-ink-3" />
                  <span className="truncate">{SHORT_NAME[rule.rule_id] ?? rule.name}</span>
                </span>
              </th>
              {reps.map((r) => {
                const v = r.verdicts.find((x) => x.rule_id === rule.rule_id)!
                const s = VERDICT[v.verdict]
                const unsure = v.verdict === 'cannot_assess'
                return (
                  <td key={repKey(r)} className="p-0">
                    <button
                      onClick={() => onPick(r, rule.rule_id)}
                      className={`grid h-8 w-full min-w-8 place-items-center rounded-lg text-white transition-all hover:-translate-y-px hover:brightness-110 ${
                        unsure ? 'bg-white/[0.05] text-ink-3 ring-1 ring-inset ring-white/[0.06]' : `${s.bg} shadow-[inset_0_1px_0_rgba(255,255,255,0.2)]`
                      } ${repKey(r) === selected ? 'outline outline-1 outline-offset-1 outline-accent/70' : ''}`}
                      aria-label={`${repName(r)}, ${rule.name}: ${s.word}${v.reason ? ` (${REASON[v.reason] ?? v.reason})` : ''}`}
                      title={`${repName(r)}: ${s.word}${v.reason ? ` — ${REASON[v.reason] ?? v.reason}` : ''}${v.measurement ? ` · ${v.measurement.text}` : ''}`}
                    >
                      <VerdictIcon verdict={v.verdict} className="h-3.5 w-3.5" />
                    </button>
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mt-4 flex flex-wrap gap-x-4 gap-y-2 border-t border-white/[0.06] pt-3 text-xs">
        {ORDER.map((k) => (
          <span key={k} className="flex items-center gap-1.5 text-ink-2">
            <span
              aria-hidden
              className={`grid h-4 w-4 place-items-center rounded text-white ${k === 'cannot_assess' ? 'bg-white/[0.08] text-ink-2' : VERDICT[k].bg}`}
            >
              <VerdictIcon verdict={k} className="h-2.5 w-2.5" />
            </span>
            {VERDICT[k].word}
          </span>
        ))}
      </div>
    </div>
  )
}

function RepPicker({ reps, selected, onPick }: { reps: RepResult[]; selected: string | null; onPick: (r: RepResult) => void }) {
  if (reps.length < 2) return null
  return (
    <div className="ml-auto flex flex-wrap gap-1 rounded-full border border-white/[0.06] bg-black/20 p-1" role="group" aria-label="Choose a rep">
      {reps.map((r) => {
        const on = repKey(r) === selected
        const bad = r.counts.does_not_meet_standard > 0
        return (
          <button
            key={repKey(r)}
            onClick={() => onPick(r)}
            aria-pressed={on}
            className={`relative h-8 min-w-9 rounded-full px-3 text-xs font-semibold transition-all ${
              on ? 'bg-accent-strong text-white shadow-[0_4px_16px_-4px_rgba(51,140,237,0.7)]' : 'text-ink-2 hover:bg-white/[0.06] hover:text-ink'
            }`}
          >
            {r.rep ? `Rep ${r.rep}` : `P${r.partial_id}`}
            {bad && <span className="sr-only"> (needs work)</span>}
            {bad && <span aria-hidden className="absolute right-1 top-1 h-1.5 w-1.5 rounded-full bg-bad ring-2 ring-page" />}
          </button>
        )
      })}
    </div>
  )
}

const ACCENT: Record<Verdict, string> = {
  meets_standard: 'from-good/70 to-good/0',
  does_not_meet_standard: 'from-bad/80 to-bad/0',
  cannot_assess: 'from-white/20 to-white/0',
}

function FindingCard({
  v,
  index,
  words,
  highlight,
  onSeek,
}: {
  v: RuleVerdict
  index: number
  words: FeedbackFinding | undefined
  highlight: boolean
  onSeek: (t: number) => void
}) {
  const advice = words?.feedback ?? v.feedback
  return (
    <article
      id={`finding-${v.rule_id}`}
      className={`card relative animate-rise scroll-mt-24 overflow-hidden p-5 ${highlight ? 'ring-2 ring-accent' : ''}`}
      style={{ animationDelay: `${index * 40}ms` }}
      aria-labelledby={`h-${v.rule_id}`}
    >
      <span className={`absolute inset-x-0 top-0 h-px bg-gradient-to-r ${ACCENT[v.verdict]}`} aria-hidden />
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 gap-3">
          <span className="icon-tile h-9 w-9">
            <RuleIcon rule={v.rule_id} className="h-4 w-4 text-ink-2" />
          </span>
          <div className="min-w-0">
            <h3 id={`h-${v.rule_id}`} className="font-semibold leading-snug">
              {v.name}
            </h3>
            <p className="mt-0.5 text-xs text-ink-2">{v.standard}</p>
          </div>
        </div>
        <VerdictChip verdict={v.verdict} />
      </div>

      {v.measurement ? (
        <div className="mt-4 rounded-2xl border border-white/[0.05] bg-black/20 p-3">
          <p className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
            <span className="tabular font-semibold">{v.measurement.text}</span>
            <button className="inline-flex items-center gap-1 text-xs text-[#8cc2ff] hover:underline" onClick={() => onSeek(v.timestamp_s)}>
              <Play className="h-3 w-3" aria-hidden /> at {clock(v.timestamp_s)}
            </button>
          </p>
          <div className="mt-2">
            <BandChart v={v} />
          </div>
        </div>
      ) : (
        <p className="mt-4 flex items-start gap-2 rounded-2xl bg-white/[0.03] px-3 py-2.5 text-sm text-ink-2">
          <ScanEye className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
          <span>
            {REASON[v.reason ?? ''] ?? 'Not measured'}: {v.reason_text}
          </span>
        </p>
      )}

      {v.verdict === 'cannot_assess' && v.reason === 'borderline' && (!words?.explanation || (v.leaning && v.leaning !== 'meets')) && (
        <p className="mt-3 flex items-start gap-2 text-sm text-ink-2">
          <Scale className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
          <span>
            {REASON.borderline}: the measurement ± its uncertainty overlaps a band edge
            {v.leaning && v.leaning !== 'meets' ? `, leaning towards “${humanLabel(v.leaning)}”` : ''}.
          </span>
        </p>
      )}

      {words?.explanation && v.measurement && <p className="mt-3 text-sm text-ink/90">{words.explanation}</p>}
      {advice && (
        <p
          className={`mt-3 flex items-start gap-2 rounded-2xl px-3 py-2.5 text-sm ${
            v.verdict === 'does_not_meet_standard'
              ? 'border border-bad/20 bg-bad/[0.08]'
              : v.verdict === 'meets_standard'
                ? 'border border-good/20 bg-good/[0.07]'
                : 'bg-white/[0.03]'
          }`}
        >
          <Lightbulb className="mt-0.5 h-4 w-4 shrink-0 text-warn" aria-hidden />
          <span>{advice}</span>
        </p>
      )}

      <div className="mt-4 flex items-start justify-between gap-3 border-t border-white/[0.05] pt-3">
        <details className="group min-w-0 flex-1 text-xs text-ink-2">
          <summary className="inline-flex cursor-pointer select-none items-center gap-1.5 hover:text-ink">
            <Info className="h-3.5 w-3.5" aria-hidden /> How sure is this?
          </summary>
          <div className="mt-2 space-y-2">
            {v.measurement && (
              <>
                <p>The ± comes from: {v.measurement.uncertainty_note}.</p>
                {v.measurement.inputs && (
                  <p>
                    Points used:{' '}
                    {Object.entries(v.measurement.inputs)
                      .map(([k, s]) => `${k.replaceAll('_', ' ')} ${typeof s === 'number' ? `${Math.round(s * 100)}% seen` : s}`)
                      .join(' · ')}
                  </p>
                )}
                {v.bands && (
                  <p>
                    Bands: meets {v.bands.meets}
                    {Object.entries(v.bands.fails).map(([k, t]) => ` · ${humanLabel(k)} ${t}`)}. These are our measurement tolerances,
                    not numbers from the document.
                  </p>
                )}
              </>
            )}
            {v.caveats.map((c) => (
              <p key={c}>{c}</p>
            ))}
          </div>
        </details>
        <span className="shrink-0 text-[11px] text-ink-3">{pages(v.ref_pages)}</span>
      </div>
    </article>
  )
}

function NoReps() {
  return (
    <div className="card p-5 sm:p-6">
      <span className="icon-tile bg-warn/10">
        <TriangleAlert className="h-5 w-5 text-warn" aria-hidden />
      </span>
      <h2 className="mt-4 font-semibold">Nothing could be measured</h2>
      <p className="mt-2 text-sm text-ink-2">To check a rep we need to see the whole body from the side at the bottom of the squat. Try again with:</p>
      <ul className="mt-3 list-disc space-y-1 pl-5 text-sm">
        <li>the camera side-on, level with the hips;</li>
        <li>head to feet and the bar in view the whole time;</li>
        <li>a still camera and only the lifter in view.</li>
      </ul>
      <a href="#/" className="btn-primary mt-5">
        <Upload className="h-4 w-4" aria-hidden /> Upload another video
      </a>
    </div>
  )
}

function HowToRead({ rule }: { rule: string }) {
  const items = [
    {
      icon: ScanEye,
      title: 'Measured from video.',
      text: 'Joints are found by a pose model and the bar by tracking the plate. Hidden or unclear points are estimated and shown dashed; they count as less certain.',
    },
    {
      icon: Scale,
      title: 'Verdicts need a clear margin.',
      text: `${rule} Green and red zones in each chart are our tolerances around the document's standard.`,
    },
    {
      icon: BookOpen,
      title: 'Sources.',
      text: 'Every rule and piece of advice comes from the reference document; page numbers refer to its pages 1–35.',
    },
  ]
  return (
    <section className="card p-5 text-sm sm:p-6" aria-labelledby="how-title">
      <h2 id="how-title" className="font-semibold">
        How to read this
      </h2>
      <div className="mt-4 grid gap-5 md:grid-cols-3">
        {items.map(({ icon: Icon, title, text }) => (
          <div key={title} className="flex gap-3">
            <span className="icon-tile h-9 w-9">
              <Icon className="h-4 w-4 text-ink-2" aria-hidden />
            </span>
            <p className="text-ink-2">
              <span className="font-medium text-ink">{title}</span> {text}
            </p>
          </div>
        ))}
      </div>
    </section>
  )
}
