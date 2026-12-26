import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { formatMoney, formatNumber, formatPercent, normaliseNumber } from './format'
import { messages, translate } from './index'
import { LESSONS } from './lessons'

const en = messages.en!
const fa = messages.fa!
const params = (s: string) => [...s.matchAll(/\{\w+\}/g)].map((m) => m[0]).sort()

describe('translations', () => {
  it('have the same keys and parameters in both languages', () => {
    expect(Object.keys(fa).sort()).toEqual(Object.keys(en).sort())
    for (const k of Object.keys(en)) expect(params(fa[k]!), k).toEqual(params(en[k]!))
  })

  it('are actually translated', () => {
    const persian = /[\u0600-\u06ff]/
    const names = /^(indicator\.(rsi|atr)|fact_source\.(coinbase|kraken|fred|twelvedata|twelve_data)|fact\.macro_plain)$/
    expect(Object.entries(fa).filter(([k, v]) => !persian.test(v) && !names.test(k))).toEqual([])
    expect(Object.entries(en).filter(([, v]) => persian.test(v))).toEqual([])
  })

  it('use Persian letters rather than their Arabic lookalikes', () => {
    expect(Object.entries(fa).filter(([, v]) => /[\u064a\u0643]/.test(v))).toEqual([])
  })

  it('fill parameters and mark missing ones', () => {
    expect(translate('en', 'decisions.target_n', { n: 2 })).toBe('Target 2')
    expect(translate('en', 'decisions.target_n')).toBe('Target —')
    expect(translate('en', 'no.such')).toBeUndefined()
  })

  it('cover every error code the backend can raise', () => {
    const root = join(process.cwd(), '../../backend')
    const files = readdirSync(root, { recursive: true, encoding: 'utf8' }).filter((f) => f.endsWith('.py'))
    const codes = new Set<string>()
    for (const f of files) for (const m of readFileSync(join(root, f), 'utf8').matchAll(/(?:Validation|Conflict|Unauthorized|Forbidden|RateLimit\w*|App|Upstream|Provider|Unavailable)Error\(\s*(?:\d+,\s*)?"([a-z_]+)"/g)) codes.add(m[1]!)
    expect(codes.size).toBeGreaterThan(50)
    expect([...codes].filter((c) => !en[`error.${c}`])).toEqual([])
  })
})

describe('lessons', () => {
  it('exist in both languages with matching structure', () => {
    expect(Object.keys(LESSONS.fa)).toEqual(Object.keys(LESSONS.en))
    for (const [id, l] of Object.entries(LESSONS.en)) {
      const f = LESSONS.fa[id]!
      expect(f.quiz.answer).toBe(l.quiz.answer)
      expect(f.quiz.options).toHaveLength(l.quiz.options.length)
      expect(f.body).toHaveLength(l.body.length)
    }
  })
})

describe('numbers', () => {
  it('accept Persian and Arabic digits and separators', () => {
    expect(normaliseNumber('۱۲٬۳۴۵٫۶۷')).toBe('12345.67')
    expect(normaliseNumber('٠٫٥')).toBe('0.5')
  })
  it('show unknown values as a dash, never as zero', () => {
    for (const f of [formatNumber, formatPercent, formatMoney]) expect(f(null)).toBe('—')
  })
  it('print the sign when asked', () => {
    expect(formatPercent('0.0123', 1, true)).toBe('+1.2%')
    expect(formatMoney('-5', 'USD')).toContain('5')
  })
})
