import { Component, type ReactNode } from 'react'

/** Last line of defence: a rendering bug shows a message, not a blank page. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null }

  static getDerivedStateFromError(error: Error) {
    return { error }
  }

  componentDidCatch(error: Error) {
    console.error(error)
  }

  render() {
    if (!this.state.error) return this.props.children
    return (
      <div role="alert" className="mx-auto max-w-lg rounded-2xl border border-line bg-surface p-8 text-center">
        <p className="text-lg font-semibold">Something went wrong showing this page.</p>
        <p className="mt-2 text-sm text-ink-2">Your analysis is safe on the server. Reloading usually fixes this.</p>
        <div className="mt-6 flex justify-center gap-3">
          <button onClick={() => window.location.reload()} className="btn-primary">
            Reload
          </button>
          <a href="#/" className="btn-secondary">
            Upload another video
          </a>
        </div>
      </div>
    )
  }
}
