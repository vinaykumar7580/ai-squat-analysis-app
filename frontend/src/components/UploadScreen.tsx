import {
  ArrowRight,
  BookOpen,
  Camera,
  CloudUpload,
  Film,
  History,
  Move,
  Scissors,
  ScanEye,
  Sparkles,
  Sun,
  TriangleAlert,
  Video,
  X,
} from 'lucide-react'
import { useEffect, useRef, useState, type DragEvent } from 'react'
import { ApiError, getHealth, uploadVideo } from '../api'
import { duration } from '../lib/format'
import { go } from '../lib/nav'
import type { Health } from '../types'
import { SquatFigure } from './SquatFigure'

const EXTENSIONS = ['.mp4', '.mov', '.m4v', '.webm', '.avi', '.mkv']
const LAST_JOB = 'squat-check:last-job'

type Picked = { file: File; url: string; seconds: number | null }

const STEPS = [
  { icon: CloudUpload, title: 'Upload', text: 'A side-view video of your set.' },
  { icon: ScanEye, title: 'Track', text: 'Joints, the bar and every rep are found frame by frame.' },
  { icon: BookOpen, title: 'Check', text: 'Each rep is measured against the reference, with page numbers.' },
]

const TIPS = [
  { icon: Camera, title: 'Film from the side', text: 'Camera level with the hips, pointing straight at the lifter.' },
  { icon: Film, title: 'Whole body in view', text: 'Head to feet and the bar plates, for every rep.' },
  { icon: Move, title: 'Keep the camera still', text: 'A tripod or steady surface. No zooming or panning.' },
  { icon: Sun, title: 'One lifter, good light', text: 'Other people and strong backlight hide the joints.' },
  { icon: Scissors, title: 'Just the set', text: 'Trim long walk-outs. Every rep all the way down and up.' },
]

// Null if the browser can't decode it (e.g. HEVC on some systems): the server still checks.
function readDuration(url: string): Promise<number | null> {
  return new Promise((resolve) => {
    const v = document.createElement('video')
    const done = (d: number | null) => {
      v.removeAttribute('src')
      v.load()
      resolve(d)
    }
    v.preload = 'metadata'
    v.onloadedmetadata = () => done(Number.isFinite(v.duration) ? v.duration : null)
    v.onerror = () => done(null)
    setTimeout(() => done(null), 5000)
    v.src = url
  })
}

export function UploadScreen() {
  const [health, setHealth] = useState<Health | null>(null)
  const [serverDown, setServerDown] = useState(false)
  const [picked, setPicked] = useState<Picked | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const [dragging, setDragging] = useState(false)
  const [upload, setUpload] = useState<{ fraction: number; abort: () => void } | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const lastJob = localStorage.getItem(LAST_JOB)

  useEffect(() => {
    getHealth()
      .then(setHealth)
      .catch(() => setServerDown(true))
  }, [])

  useEffect(
    () => () => {
      if (picked) URL.revokeObjectURL(picked.url)
    },
    [picked],
  )

  const maxMb = health?.limits.max_upload_mb ?? 200
  const maxS = health?.limits.max_duration_s ?? 180

  async function choose(file: File | undefined) {
    setProblem(null)
    if (!file) return
    const ext = file.name.slice(file.name.lastIndexOf('.')).toLowerCase()
    if (!file.type.startsWith('video/') && !EXTENSIONS.includes(ext)) {
      setProblem(`"${file.name}" isn't a video. Please choose an MP4, MOV or WebM file.`)
      return
    }
    if (file.size > maxMb * 1024 * 1024) {
      setProblem(`This file is ${(file.size / 1048576).toFixed(0)} MB; the limit is ${maxMb} MB. Trim the video to the set you want checked.`)
      return
    }
    const url = URL.createObjectURL(file)
    const seconds = await readDuration(url)
    if (seconds !== null && seconds > maxS) {
      URL.revokeObjectURL(url)
      setProblem(`This video is ${duration(seconds)} long; the limit is ${duration(maxS)}. Trim it to the set you want checked.`)
      return
    }
    if (seconds !== null && seconds < 1) {
      URL.revokeObjectURL(url)
      setProblem('This video is shorter than a second. Please upload at least one full rep.')
      return
    }
    setPicked({ file, url, seconds })
  }

  async function start() {
    if (!picked) return
    setProblem(null)
    const { promise, abort } = uploadVideo(picked.file, (fraction) => setUpload((u) => (u ? { ...u, fraction } : u)))
    setUpload({ fraction: 0, abort })
    try {
      const job = await promise
      localStorage.setItem(LAST_JOB, job.job_id)
      go(`/job/${job.job_id}`)
    } catch (e) {
      setUpload(null)
      if (!(e instanceof ApiError && e.code === 'aborted'))
        setProblem(e instanceof ApiError ? e.message : 'Upload failed. Please try again.')
    }
  }

  function onDrop(e: DragEvent) {
    e.preventDefault()
    setDragging(false)
    if (!upload) choose(e.dataTransfer.files?.[0])
  }

  const aiText = health ? (health.ai_feedback ? `AI-written feedback (${health.model}), checked against the rules` : 'Feedback from the rules document') : 'Checking the server…'

  return (
    <div className="space-y-16">
      {/* hero */}
      <div className="grid grid-cols-1 items-center gap-10 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
        <section aria-labelledby="upload-title" className="animate-rise">
          <span className="chip">
            <Sparkles className="h-3.5 w-3.5 text-accent" aria-hidden /> Barbell back squat · side view
          </span>
          <h1 id="upload-title" className="mt-5 text-4xl font-bold leading-[1.05] tracking-tight sm:text-5xl lg:text-6xl">
            Check every rep <span className="text-gradient">of your squat</span>
          </h1>
          <p className="mt-5 max-w-xl text-base leading-relaxed text-ink-2 sm:text-lg">
            Upload a side-view video. Each rep is measured and checked against the reference document, with the number, how
            sure we are, and what to work on. When something can't be measured reliably, we say so instead of guessing.
          </p>

          {serverDown && (
            <div role="alert" className="mt-6 flex items-start gap-3 rounded-2xl border border-bad/40 bg-bad/10 p-4 text-sm">
              <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0 text-bad-ink" aria-hidden />
              Can't reach the analysis server right now. Please try again in a minute.
            </div>
          )}

          {/* dropzone */}
          <div
            onDragOver={(e) => {
              e.preventDefault()
              setDragging(true)
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
            className={`card relative mt-8 overflow-hidden p-2 transition-all ${dragging ? 'ring-2 ring-accent shadow-[0_0_60px_-12px_rgba(51,140,237,0.6)]' : ''}`}
          >
            {!picked ? (
              <div
                className={`flex flex-col items-center rounded-[20px] border-2 border-dashed px-6 py-10 text-center transition-colors ${
                  dragging ? 'border-accent/70 bg-accent/[0.06]' : 'border-white/10'
                }`}
              >
                <span className="relative grid h-16 w-16 place-items-center rounded-2xl bg-gradient-to-br from-accent/30 to-skeleton/20 ring-1 ring-white/10">
                  <span className="absolute inset-0 rounded-2xl bg-accent/20 blur-xl" aria-hidden />
                  <CloudUpload className="relative h-7 w-7 text-white" aria-hidden />
                </span>
                <p className="mt-5 text-lg font-semibold">Drag a video here</p>
                <p className="mt-1 text-sm text-ink-2">
                  MP4, MOV or WebM · up to {maxMb} MB · up to {duration(maxS)}
                </p>
                <button className="btn-primary mt-6" onClick={() => input.current?.click()}>
                  <Video className="h-4 w-4" aria-hidden /> Choose a video
                </button>
              </div>
            ) : (
              <div className="grid grid-cols-1 items-center gap-5 p-4 sm:grid-cols-[220px_minmax(0,1fr)]">
                <video src={picked.url} muted playsInline controls className="max-h-72 w-full rounded-2xl bg-black object-contain ring-1 ring-white/10" />
                <div className="min-w-0">
                  <p className="eyebrow">Ready to analyse</p>
                  <p className="mt-1 truncate text-lg font-semibold" title={picked.file.name}>
                    {picked.file.name}
                  </p>
                  <p className="tabular text-sm text-ink-2">
                    {(picked.file.size / 1048576).toFixed(1)} MB{picked.seconds !== null && ` · ${duration(picked.seconds)}`}
                  </p>
                  {upload ? (
                    <div className="mt-5" aria-live="polite">
                      <div className="flex justify-between text-sm">
                        <span>{upload.fraction < 1 ? 'Uploading…' : 'Checking the video…'}</span>
                        <span className="tabular text-ink-2">{Math.round(upload.fraction * 100)}%</span>
                      </div>
                      <div
                        role="progressbar"
                        aria-label="Upload progress"
                        aria-valuemin={0}
                        aria-valuemax={100}
                        aria-valuenow={Math.round(upload.fraction * 100)}
                        className="mt-2 h-2 overflow-hidden rounded-full bg-white/[0.06]"
                      >
                        <div
                          className="h-full rounded-full bg-gradient-to-r from-accent to-skeleton transition-[width]"
                          style={{ width: `${upload.fraction * 100}%` }}
                        />
                      </div>
                      <button className="btn-secondary mt-4" onClick={upload.abort}>
                        <X className="h-4 w-4" aria-hidden /> Cancel upload
                      </button>
                    </div>
                  ) : (
                    <div className="mt-5 flex flex-wrap gap-3">
                      <button className="btn-primary" onClick={start} disabled={serverDown}>
                        Analyse this video <ArrowRight className="h-4 w-4" aria-hidden />
                      </button>
                      <button className="btn-secondary" onClick={() => setPicked(null)}>
                        Choose another
                      </button>
                    </div>
                  )}
                </div>
              </div>
            )}
            <input
              ref={input}
              type="file"
              accept="video/*,.mp4,.mov,.m4v,.webm,.avi,.mkv"
              className="sr-only"
              onChange={(e) => {
                choose(e.target.files?.[0])
                e.target.value = ''
              }}
            />
          </div>

          {problem && (
            <p role="alert" className="mt-4 flex items-start gap-3 rounded-2xl border border-bad/40 bg-bad/10 p-4 text-sm">
              <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0 text-bad-ink" aria-hidden />
              {problem}
            </p>
          )}

          <div className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-ink-2">
            <span className="inline-flex items-center gap-2">
              <span className={`h-1.5 w-1.5 rounded-full ${health ? 'bg-good' : serverDown ? 'bg-bad' : 'bg-ink-3'}`} aria-hidden />
              {aiText}
            </span>
            {lastJob && !picked && (
              <a className="inline-flex items-center gap-1.5 hover:text-ink" href={`#/job/${lastJob}`}>
                <History className="h-4 w-4" aria-hidden />
                <span className="underline underline-offset-4">Open your last analysis</span>
                <span className="text-ink-3">(kept 24 h)</span>
              </a>
            )}
          </div>
        </section>

        {/* illustration */}
        <div className="relative hidden animate-rise sm:block [animation-delay:120ms]" aria-hidden={false}>
          <div className="absolute -inset-6 rounded-[40px] bg-gradient-to-br from-accent/20 via-transparent to-skeleton/15 blur-3xl" aria-hidden />
          <div className="card relative overflow-hidden p-4">
            <div className="flex items-center justify-between px-2 pb-2">
              <span className="chip">
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-bad" aria-hidden /> Live tracking preview
              </span>
              <span className="text-[11px] text-ink-3">illustration</span>
            </div>
            <div className="aspect-[320/380] max-h-[460px] w-full rounded-2xl bg-[radial-gradient(circle_at_50%_30%,rgba(255,255,255,0.04),transparent_70%)]">
              <SquatFigure />
            </div>
            <div className="mt-2 grid grid-cols-3 gap-2 text-center text-[11px] text-ink-2">
              <span className="card-flat inline-flex items-center justify-center gap-1.5 py-2">
                <span className="h-2 w-2 rounded-full bg-skeleton" /> Joints
              </span>
              <span className="card-flat inline-flex items-center justify-center gap-1.5 py-2">
                <span className="h-2 w-2 rounded-full bg-bar" /> Bar path
              </span>
              <span className="card-flat inline-flex items-center justify-center gap-1.5 py-2">
                <span className="h-0 w-3 border-t border-dashed border-white/50" /> Midfoot
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* how it works */}
      <section aria-labelledby="how-title" className="animate-rise [animation-delay:200ms]">
        <h2 id="how-title" className="eyebrow">How it works</h2>
        <ol className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-3">
          {STEPS.map(({ icon: Icon, title, text }, i) => (
            <li key={title} className="card-flat relative flex gap-4 p-5">
              <span className="icon-tile bg-gradient-to-br from-accent/25 to-transparent">
                <Icon className="h-5 w-5 text-[#8cc2ff]" aria-hidden />
              </span>
              <div>
                <p className="font-semibold">
                  <span className="tabular mr-2 text-ink-3">0{i + 1}</span>
                  {title}
                </p>
                <p className="mt-1 text-sm text-ink-2">{text}</p>
              </div>
            </li>
          ))}
        </ol>
      </section>

      {/* tips */}
      <section aria-labelledby="tips-title" className="animate-rise [animation-delay:260ms]">
        <div className="flex flex-wrap items-end justify-between gap-2">
          <div>
            <h2 id="tips-title" className="text-xl font-semibold tracking-tight">
              For a reliable result
            </h2>
            <p className="mt-1 text-sm text-ink-2">Analysis runs on the server and takes about 3× the video length.</p>
          </div>
        </div>
        <ul className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {TIPS.map(({ icon: Icon, title, text }) => (
            <li key={title} className="card-flat p-4 transition-colors hover:border-white/15 hover:bg-white/[0.04]">
              <span className="icon-tile h-9 w-9">
                <Icon className="h-4 w-4 text-good-ink" aria-hidden />
              </span>
              <p className="mt-3 text-sm font-semibold">{title}</p>
              <p className="mt-1 text-sm text-ink-2">{text}</p>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
