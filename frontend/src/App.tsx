import { Plus } from 'lucide-react'
import { useEffect, useState } from 'react'
import { ErrorBoundary } from './components/ErrorBoundary'
import { JobScreen } from './components/JobScreen'
import { UploadScreen } from './components/UploadScreen'


function useRoute(): string {
  const [hash, setHash] = useState(() => window.location.hash)
  useEffect(() => {
    const on = () => setHash(window.location.hash)
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  return hash
}

export default function App() {
  const route = useRoute()
  const job = /^#\/job\/([0-9a-f]{32})$/.exec(route)?.[1]

  return (
    <div className="min-h-screen flex flex-col">
      <header className="sticky top-0 z-30 border-b border-white/[0.06] bg-page/70 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6">
          <a href="#/" className="flex items-center gap-2.5">
            <span className="grid h-9 w-9 place-items-center rounded-xl bg-gradient-to-br from-[#2b7de0] to-[#00a888] shadow-[0_6px_20px_-6px_rgba(51,140,237,0.6)]">
              <svg viewBox="0 0 32 32" className="h-6 w-6" aria-hidden>
                <rect x="4" y="9" width="24" height="3" rx="1.5" fill="white" />
                <circle cx="6" cy="10.5" r="4" fill="none" stroke="white" strokeWidth="2.5" />
                <circle cx="26" cy="10.5" r="4" fill="none" stroke="white" strokeWidth="2.5" />
                <path d="M16 14 L12 21 L17 27" stroke="white" strokeWidth="2.5" fill="none" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </span>
            <span className="text-[15px] font-semibold tracking-tight">
              Squat<span className="text-ink-2">Check</span>
            </span>
          </a>
          <div className="flex items-center gap-3">
            <span className="chip hidden md:inline-flex">
              <span className="h-1.5 w-1.5 rounded-full bg-good" />
              Side view · checked against <em className="not-italic text-ink">The Squat</em>
            </span>
            {job && (
              <a href="#/" className="btn-secondary !px-4 !py-2 text-sm">
                <Plus className="h-4 w-4" aria-hidden /> New analysis
              </a>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto w-full min-w-0 max-w-7xl flex-1 px-4 py-8 sm:px-6 sm:py-12">
        <ErrorBoundary key={job ?? 'upload'}>{job ? <JobScreen jobId={job} /> : <UploadScreen />}</ErrorBoundary>
      </main>

      <footer className="border-t border-white/[0.06] text-xs text-ink-3">
        <div className="mx-auto flex max-w-7xl flex-wrap justify-between gap-x-6 gap-y-1 px-4 py-5 sm:px-6">
          <span>Results are measurements from video, not a coach's judgement.</span>
          <span>Videos are deleted from the server after 24 hours.</span>
        </div>
      </footer>
    </div>
  )
}
