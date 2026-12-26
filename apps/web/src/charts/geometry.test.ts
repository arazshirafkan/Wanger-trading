import { describe, expect, it } from 'vitest'
import { formatTick } from '@/i18n/format'
import { distance, extension, fromLogical, retracement, toLogical, withTick, type Candle } from './geometry'

describe('fibonacci levels', () => {
  it('measure a retracement back from the end of the move', () => {
    const at = Object.fromEntries(retracement(100, 200).map((l) => [l.ratio, l.price]))
    expect(at[0]).toBe(200)
    expect(at[0.618]).toBeCloseTo(138.2)
    expect(at[1]).toBe(100)
    // A fall retraces upwards.
    expect(retracement(200, 100).find((l) => l.ratio === 0.382)!.price).toBeCloseTo(138.2)
  })
  it('project the move from the pullback', () => {
    const at = Object.fromEntries(extension(100, 200, 150).map((l) => [l.ratio, l.price]))
    expect([at[0], at[1]]).toEqual([150, 250])
    expect(at[1.618]).toBeCloseTo(311.8)
  })
})

describe('positions on the time axis', () => {
  const times = [0, 60, 120, 300] // two bars are missing
  it('are fractions between bars and continue outside them', () => {
    expect(toLogical(times, 60)).toBe(1)
    expect(toLogical(times, 210)).toBe(2.5)
    expect(toLogical(times, 400)).toBe(4)
    expect(toLogical(times, -100)).toBe(-1)
    expect(toLogical([], 5)).toBeNull()
  })
  it('return to the same moment', () => {
    for (const t of times) expect(fromLogical(times, toLogical(times, t)!)).toBe(t)
    expect(fromLogical(times, 5)).toBe(500)
  })
  it('give the distance to a segment, not to its endless line', () => {
    expect(distance(5, 3, 0, 0, 10, 0)).toBe(3)
    expect(distance(14, 3, 0, 0, 10, 0)).toBe(5)
    expect(distance(3, 4, 0, 0, 0, 0)).toBe(5)
  })
})

describe('a live trade', () => {
  const bar = (closed: boolean): Candle => ({ ts: '2026-01-05T10:00:00Z', open: '10', high: '12', low: '9', close: '11', volume: '5', is_closed: closed })
  const at = (time: string, last: string) => ({ last, ts: `2026-01-05T${time}Z` })
  it('moves the close and the extremes of the forming bar', () => {
    expect(withTick(bar(false), '1h', at('10:30:00', '13'))).toMatchObject({ open: '10', high: '13', low: '9', close: '13', is_closed: false })
    expect(withTick(bar(false), '1h', at('10:30:00', '8'))).toMatchObject({ high: '12', low: '8', close: '8' })
  })
  it('never changes a closed bar and opens only the next one', () => {
    expect(withTick(bar(true), '1h', at('10:59:59', '20'))).toBeNull()
    expect(withTick(bar(true), '1h', at('11:00:01', '20'))).toMatchObject({ ts: '2026-01-05T11:00:00.000Z', open: '20', low: '20', is_closed: false })
    expect(withTick(bar(true), '1h', at('12:00:01', '20'))).toBeNull()
    expect(withTick(bar(false), '1h', at('09:59:59', '20'))).toBeNull()
  })
})

describe('labels of the time axis', () => {
  const midnight = Date.UTC(2026, 0, 1) / 1000
  it('keep a daily bar on its UTC day in every timezone', () => {
    const o = { locale: 'en', calendar: 'gregorian', timezone: 'America/New_York' } as const
    expect(formatTick(midnight, 2, true, o)).toBe('1 Jan')
    expect(formatTick(midnight, 0, true, o)).toBe('2026')
    expect(formatTick(midnight, 3, false, o)).toBe('19:00')
  })
  it('name the day in the Persian calendar', () => {
    expect(formatTick(midnight, 0, true, { locale: 'fa', calendar: 'persian', timezone: 'Asia/Tehran' })).toBe('11 دی')
  })
})
