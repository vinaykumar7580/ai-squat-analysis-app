import { BookOpen, Check, CircleAlert, Clock, Dumbbell, Film, MessageSquareText, Repeat, ScanEye, Upload, WifiOff } from 'lucide-react'
import { useEffect, useState } from 'react'
import { ApiError, getResult, getStatus } from '../api'
import { duration } from '../lib/format'
import type { AnalysisResult, JobStatus } from '../types'
import { ResultView } from './ResultView'

const STAGES = [
  ['prepare', 'Preparing the video', Film],
  ['pose', "Finding the lifter's joints", ScanEye],
  ['reps', 'Finding the reps', Repeat],
  ['bar', 'Tracking the barbell', Dumbbell],
  ['assess', 'Measuring and checking the rules', BookOpen],
  ['feedback', 'Writing your feedback', MessageSquareText],
] as const

export function JobScreen({ jobId }: { jobId: string }) {
  const [status, setStatus] = useState<JobStatus | null>(null)
  const [result, setResult] = useState<AnalysisResult | null>(null)
  const [fatal, setFatal] = useState<ApiError | null>(null)
  const [reconnecting, setReconnecting] = useState(false)

  // Poll the status every second; back off on network errors; stop when done.
  useEffect(() => {
    let stop = false
    let timer: number
    let failures = 0
    async function tick() {
      try {
        const st = await getStatus(jobId)
        if (stop) return
        failures = 0
        setReconnecting(false)
        setStatus(st)
        if (st.state === 'done') {
          const r = await getResult(jobId)
          if (!stop) setResult(r)
          return
        }
        if (st.state === 'error') return
        timer = window.setTimeout(tick, 1000)
      } catch (e) {
        if (stop) return
        if (e instanceof ApiError && e.status >= 400 && e.status < 500) {
          setFatal(e)
          return
        }
        failures += 1
        setReconnecting(true)
        timer = window.setTimeout(tick, Math.min(8000, 1000 * 2 ** failures))
      }
    }
    tick()
    return () => {
      stop = true
      window.clearTimeout(timer)
    }
  }, [jobId])

  if (fatal) return <Problem title="We couldn't find this analysis" message={fatal.message} />
  if (status?.state === 'error' && status.error)
    return <Problem title="This video couldn't be analysed" message={status.error.message} />
  if (result) return <ResultView result={result} />
  return <Progress status={status} reconnecting={reconnecting} />
}

function Ring({ pct }: { pct: number }) {
  const r = 70
  const c = 2 * Math.PI * r
  return (
    <div className="relative h-44 w-44 shrink-0">
      <div className="absolute inset-4 rounded-full bg-accent/20 blur-2xl" aria-hidden />
      <svg viewBox="0 0 160 160" className="relative h-full w-full -rotate-90" aria-hidden>
        <defs>
          <linearGradient id="ringGrad" x1="0" x2="1" y1="0" y2="1">
            <stop offset="0%" stopColor="#338ced" />
            <stop offset="100%" stopColor="#00a888" />
          </linearGradient>
        </defs>
        <circle cx="80" cy="80" r={r} fill="none" stroke="rgba(255,255,255,0.07)" strokeWidth="10" />
        <circle
          cx="80"
          cy="80"
          r={r}
          fill="none"
          stroke="url(#ringGrad)"
          strokeWidth="10"
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={c * (1 - pct / 100)}
          style={{ transition: 'stroke-dashoffset .7s cubic-bezier(.2,.8,.2,1)' }}
        />
      </svg>
      <div className="absolute inset-0 grid place-items-center text-center">
        <div>
          <p className="tabular text-4xl font-bold tracking-tight">
            {pct}
            <span className="text-xl text-ink-2">%</span>
          </p>
          <p className="text-[11px] uppercase tracking-[0.14em] text-ink-3">complete</p>
        </div>
      </div>
    </div>
  )
}

function Progress({ status, reconnecting }: { status: JobStatus | null; reconnecting: boolean }) {
  const pct = Math.round((status?.progress ?? 0) * 100)
  const current = STAGES.findIndex(([k]) => k === status?.stage)
  const done = status?.state === 'done'
  const label =
    status?.state === 'queued'
      ? status.queue_position && status.queue_position > 1
        ? `Waiting: ${status.queue_position - 1} video(s) ahead of yours`
        : 'Starting…'
      : done
        ? 'Loading your results…'
        : (status?.stage_label ?? 'Connecting…')

  return (
    <section className="card mx-auto max-w-3xl animate-rise overflow-hidden" aria-labelledby="progress-title">
      <div className="h-1 bg-gradient-to-r from-accent via-skeleton to-violet opacity-70" aria-hidden />
      <div className="p-6 sm:p-10">
        <p className="eyebrow">Analysing</p>
        <h1 id="progress-title" className="mt-1 truncate text-2xl font-bold tracking-tight sm:text-3xl" title={status?.original_filename}>
          {status?.original_filename ?? 'Your video'}
        </h1>

        <div className="mt-8 grid grid-cols-1 items-center gap-8 sm:grid-cols-[auto_minmax(0,1fr)]">
          <div className="mx-auto">
            <Ring pct={pct} />
          </div>

          <div className="min-w-0">
            <div aria-live="polite">
              <p className="text-lg font-semibold">{label}</p>
              <p className="mt-1 flex items-center gap-1.5 text-sm text-ink-2 tabular">
                <Clock className="h-4 w-4" aria-hidden />
                {status?.eta_s ? `About ${duration(status.eta_s)} left` : 'Estimating time…'}
              </p>
              <div
                role="progressbar"
                aria-label="Analysis progress"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={pct}
                className="mt-4 h-1.5 overflow-hidden rounded-full bg-white/[0.06]"
              >
                <div
                  className="h-full rounded-full bg-gradient-to-r from-accent to-skeleton transition-[width] duration-700"
                  style={{ width: `${pct}%` }}
                />
              </div>
            </div>

            <ol className="relative mt-6 space-y-1">
              {STAGES.map(([key, text, Icon], i) => {
                const state = done || i < current ? 'done' : i === current ? 'now' : 'later'
                return (
                  <li key={key} className="relative flex items-center gap-3 py-1.5 text-sm">
                    {i < STAGES.length - 1 && (
                      <span
                        aria-hidden
                        className={`absolute left-[15px] top-[34px] h-[calc(100%-22px)] w-px ${state === 'done' ? 'bg-good/50' : 'bg-white/10'}`}
                      />
                    )}
                    <span
                      aria-hidden
                      className={`relative grid h-8 w-8 shrink-0 place-items-center rounded-full ring-1 transition-colors ${
                        state === 'done'
                          ? 'bg-good/15 text-good-ink ring-good/40'
                          : state === 'now'
                            ? 'bg-accent/15 text-[#8cc2ff] ring-accent/60 shadow-[0_0_20px_-4px_rgba(51,140,237,0.8)]'
                            : 'bg-white/[0.03] text-ink-3 ring-white/10'
                      }`}
                    >
                      {state === 'done' ? <Check className="h-4 w-4" /> : <Icon className={`h-4 w-4 ${state === 'now' ? 'animate-pulse' : ''}`} />}
                    </span>
                    <span className={state === 'later' ? 'text-ink-3' : state === 'now' ? 'font-medium' : 'text-ink-2'}>
                      {text}
                      <span className="sr-only">{state === 'done' ? ' (done)' : state === 'now' ? ' (in progress)' : ''}</span>
                    </span>
                  </li>
                )
              })}
            </ol>
          </div>
        </div>

        {reconnecting && (
          <p role="status" className="mt-6 flex items-center gap-2 rounded-2xl border border-warn/30 bg-warn/10 p-3 text-sm text-warn">
            <WifiOff className="h-4 w-4 shrink-0" aria-hidden />
            Lost the connection to the server. Retrying… your analysis keeps running.
          </p>
        )}
        <p className="mt-8 border-t border-white/[0.06] pt-5 text-xs text-ink-3">
          You can leave this page open, or bookmark it and come back: the result is kept for 24 hours.
        </p>
      </div>
    </section>
  )
}

function Problem({ title, message }: { title: string; message: string }) {
  return (
    <section role="alert" className="card mx-auto max-w-xl animate-rise p-6 text-center sm:p-10">
      <span className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-bad/15 ring-1 ring-bad/40">
        <CircleAlert className="h-7 w-7 text-bad-ink" aria-hidden />
      </span>
      <h1 className="mt-5 text-2xl font-bold tracking-tight">{title}</h1>
      <p className="mt-3 text-ink-2">{message}</p>
      <a href="#/" className="btn-primary mt-7">
        <Upload className="h-4 w-4" aria-hidden /> Upload a video
      </a>
    </section>
  )
}
