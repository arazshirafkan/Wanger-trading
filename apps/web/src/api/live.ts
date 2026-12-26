import { useEffect, useMemo } from 'react'
import { create } from 'zustand'

export interface Tick { id: string; last: string; bid: string | null; ask: string | null; ts: string; source: string }
interface Live { ticks: Record<string, Tick>; states: Record<string, string>; connected: boolean }

const useStore = create<Live>(() => ({ ticks: {}, states: {}, connected: false }))
const wanted = new Map<string, number>()
let source: EventSource | null = null
let open = ''
let timer: ReturnType<typeof setTimeout> | undefined

/** One connection for the whole page: browsers allow only a few per server, and every panel shares it. */
function connect() {
  const ids = [...wanted.keys()].sort().slice(0, 50).join(',')
  if (ids === open && source && source.readyState !== EventSource.CLOSED) return
  source?.close()
  source = null
  open = ids
  useStore.setState({ connected: false })
  if (!ids) return
  const next = new EventSource(`/api/v1/market/stream?ids=${ids}`)
  source = next
  next.onopen = () => useStore.setState({ connected: true })
  next.onerror = () => {
    useStore.setState({ connected: false })
    // The browser reconnects by itself unless the server refused; then ask again later.
    if (next.readyState === EventSource.CLOSED && source === next) {
      clearTimeout(timer)
      timer = setTimeout(connect, 30_000)
    }
  }
  next.addEventListener('ticks', (e) => {
    const ticks = JSON.parse((e as MessageEvent<string>).data) as Tick[]
    useStore.setState((s) => ({ ticks: { ...s.ticks, ...Object.fromEntries(ticks.map((x) => [x.id, x])) } }))
  })
  next.addEventListener('state', (e) => {
    const { source: feed, state } = JSON.parse((e as MessageEvent<string>).data) as { source: string; state: string }
    useStore.setState((s) => ({ states: { ...s.states, [feed]: state } }))
  })
}
const later = () => {
  clearTimeout(timer)
  timer = setTimeout(connect, 250)
}

/** Follow instruments while the component is on screen. */
export function useFollow(ids: readonly string[]) {
  const key = useMemo(() => [...new Set(ids)].sort().join(','), [ids])
  useEffect(() => {
    if (!key || typeof EventSource === 'undefined') return
    const list = key.split(',')
    for (const id of list) wanted.set(id, (wanted.get(id) ?? 0) + 1)
    later()
    return () => {
      for (const id of list) {
        const n = (wanted.get(id) ?? 1) - 1
        if (n > 0) wanted.set(id, n)
        else wanted.delete(id)
      }
      later()
    }
  }, [key])
}

/** The latest trade, or nothing while the line of its venue is down: an old price must not look live. */
export const useTick = (id: string | null | undefined): Tick | null =>
  useStore((s) => {
    const tick = id ? s.ticks[id] : undefined
    return tick && s.connected && s.states[tick.source] === 'live' ? tick : null
  })
export const useIsLive = () => useStore((s) => s.connected && Object.values(s.states).includes('live'))
