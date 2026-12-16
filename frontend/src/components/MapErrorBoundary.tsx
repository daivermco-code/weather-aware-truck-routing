import { Component, type ReactNode } from 'react'

interface State {
  failed: boolean
}

/** Keeps the form usable if the map code fails to load (e.g. a stale chunk after a deploy). */
export default class MapErrorBoundary extends Component<{ children: ReactNode }, State> {
  state: State = { failed: false }

  static getDerivedStateFromError(): State {
    return { failed: true }
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <div className="grid h-full place-items-center bg-slate-200 p-6 text-center text-sm text-slate-700">
        <div>
          <p>The map could not be loaded.</p>
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="mt-2 rounded-md bg-slate-900 px-3 py-1.5 text-white"
          >
            Reload
          </button>
        </div>
      </div>
    )
  }
}
