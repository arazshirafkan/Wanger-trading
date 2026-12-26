export interface Point { ts: string; price: string }
export type Kind = 'trendline' | 'horizontal' | 'fib_retracement' | 'fib_extension' | 'rectangle' | 'note'
export type Color = 'accent' | 'up' | 'down' | 'muted' | 'warn'
export interface Drawing { id: string; kind: Kind; points: Point[]; text: string; color: Color }

export const POINTS: Record<Kind, number> = { trendline: 2, horizontal: 1, fib_retracement: 2, fib_extension: 3, rectangle: 2, note: 1 }
export const RETRACEMENTS = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1] as const
export const EXTENSIONS = [0, 0.618, 1, 1.272, 1.618, 2] as const

/** 0 is the end of the move and 1 its start, as on trading terminals. */
export const retracement = (start: number, end: number) => RETRACEMENTS.map((ratio) => ({ ratio, price: end - (end - start) * ratio }))
/** The move from start to end, projected from the end of the pullback. */
export const extension = (start: number, end: number, pullback: number) => EXTENSIONS.map((ratio) => ({ ratio, price: pullback + (end - start) * ratio }))

/** Position of a moment among the bars. Between bars it is a fraction, outside them it continues at the usual spacing. */
export function toLogical(times: readonly number[], t: number): number | null {
  const n = times.length
  if (n < 2) return n === 1 ? 0 : null
  const step = (times[n - 1]! - times[0]!) / (n - 1)
  if (t <= times[0]!) return (t - times[0]!) / step
  if (t >= times[n - 1]!) return n - 1 + (t - times[n - 1]!) / step
  let [a, b] = [0, n - 1]
  while (b - a > 1) {
    const m = (a + b) >> 1
    if (times[m]! <= t) a = m
    else b = m
  }
  return a + (t - times[a]!) / (times[b]! - times[a]!)
}
export function fromLogical(times: readonly number[], logical: number): number | null {
  const n = times.length
  if (n === 0) return null
  const i = Math.round(logical)
  if (i >= 0 && i < n) return times[i]!
  if (n < 2) return times[0]!
  const step = (times[n - 1]! - times[0]!) / (n - 1)
  return Math.round(i < 0 ? times[0]! + i * step : times[n - 1]! + (i - n + 1) * step)
}

/** Distance from a point to a segment, for picking lines with a pointer. */
export function distance(x: number, y: number, x1: number, y1: number, x2: number, y2: number): number {
  const [dx, dy] = [x2 - x1, y2 - y1]
  const length = dx * dx + dy * dy
  const t = length === 0 ? 0 : Math.min(1, Math.max(0, ((x - x1) * dx + (y - y1) * dy) / length))
  return Math.hypot(x - x1 - t * dx, y - y1 - t * dy)
}

const SECONDS: Record<string, number> = { '1m': 60, '5m': 300, '15m': 900, '1h': 3600, '4h': 14400, '1d': 86400 }
export interface Candle { ts: string; open: string; high: string; low: string; close: string; volume?: string | null; is_closed: boolean }
/** Put a trade into the forming bar, or open the next one. Closed bars never change here. */
export function withTick(last: Candle, timeframe: string, tick: { last: string; ts: string }): Candle | null {
  const size = SECONDS[timeframe]
  if (!size) return null
  const [start, now, price] = [Date.parse(last.ts) / 1000, Date.parse(tick.ts) / 1000, Number(tick.last)]
  if (now < start) return null
  if (now < start + size) {
    if (last.is_closed) return null
    return { ...last, close: tick.last, high: price > Number(last.high) ? tick.last : last.high, low: price < Number(last.low) ? tick.last : last.low }
  }
  // Only the very next bar: with a gap in between, the missing part must come from the source.
  if (now >= start + 2 * size) return null
  return { ts: new Date((start + size) * 1000).toISOString(), open: tick.last, high: tick.last, low: tick.last, close: tick.last, volume: null, is_closed: false }
}
