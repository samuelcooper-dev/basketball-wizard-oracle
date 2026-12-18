import { useEffect, useState } from 'react'

export type Async<T> = { status: 'loading' } | { status: 'error'; error: string } | { status: 'ok'; data: T }

export function useAsync<T>(load: (() => Promise<T>) | null, deps: unknown[]): Async<T> {
  const [state, setState] = useState<Async<T>>({ status: 'loading' })
  useEffect(() => {
    if (!load) return
    let live = true
    setState({ status: 'loading' })
    load().then(
      (data) => live && setState({ status: 'ok', data }),
      (e: unknown) => live && setState({ status: 'error', error: e instanceof Error ? e.message : 'failed' }),
    )
    return () => { live = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  return state
}
