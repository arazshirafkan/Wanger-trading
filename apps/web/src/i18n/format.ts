import { usePrefs, type Calendar, type Locale } from './index'

export type Numeric = string | number | null | undefined
const EMPTY = '—'

/** Server decimals arrive as strings and are formatted without passing through floating point. */
export function formatNumber(value: Numeric, options: Intl.NumberFormatOptions = {}): string {
  if (value === null || value === undefined || value === '' || Number.isNaN(Number(value))) return EMPTY
  // Latin digits in both languages, as on Iranian and international trading terminals.
  return new Intl.NumberFormat('en-US', { maximumFractionDigits: 8, ...options }).format(value as Intl.StringNumericLiteral)
}

export function formatPrice(value: Numeric): string {
  const size = Math.abs(Number(value))
  const digits = size >= 100 ? 2 : size >= 1 ? 4 : 8
  return formatNumber(value, { minimumFractionDigits: size >= 1 ? 2 : 0, maximumFractionDigits: digits })
}

export function formatMoney(value: Numeric, currency?: string | null, signed = false): string {
  const text = formatNumber(value, { minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: signed ? 'exceptZero' : 'negative' })
  return text === EMPTY || !currency ? text : `${text} ${currency}`
}

export function formatPercent(fraction: Numeric, digits = 2, signed = false): string {
  return formatNumber(fraction, { style: 'percent', minimumFractionDigits: digits, maximumFractionDigits: digits, signDisplay: signed ? 'exceptZero' : 'negative' })
}

export function formatDate(value: string | number | Date | null | undefined, o: { locale: Locale; calendar: Calendar; timezone: string }, withTime = true): string {
  if (value === null || value === undefined) return EMPTY
  const tag = `${o.locale === 'fa' ? 'fa-IR' : 'en-GB'}-u-ca-${o.calendar === 'persian' ? 'persian' : 'gregory'}-nu-latn`
  return new Intl.DateTimeFormat(tag, { year: 'numeric', month: 'short', day: 'numeric', ...(withTime ? { hour: '2-digit', minute: '2-digit' } : {}), timeZone: o.timezone }).format(new Date(value))
}

export function useDate() {
  const { locale, calendar, timezone } = usePrefs()
  return (value: string | number | Date | null | undefined, withTime = true) => formatDate(value, { locale, calendar, timezone }, withTime)
}

const DIGITS = '۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩'
/** Accepts Persian and Arabic digits, the Persian decimal mark and thousands separators. */
export function normaliseNumber(text: string): string {
  return text.replace(/[۰-۹٠-٩]/g, (d) => String(DIGITS.indexOf(d) % 10)).replace('٫', '.').replace(/[,٬\s]/g, '')
}

/** Label below a chart. A daily bar belongs to its UTC day, whatever the reader's timezone is. */
export function formatTick(seconds: number, kind: number, daily: boolean, o: { locale: Locale; calendar: Calendar; timezone: string }): string {
  const tag = `${o.locale === 'fa' ? 'fa-IR' : 'en-GB'}-u-ca-${o.calendar === 'persian' ? 'persian' : 'gregory'}-nu-latn`
  const at = new Date(seconds * 1000)
  const parts: Intl.DateTimeFormatOptions = kind >= 3 ? { hour: '2-digit', minute: '2-digit' }
    // The chart picks its ticks at Gregorian turns, so a Persian label always names the day.
    : o.calendar === 'persian' ? { day: 'numeric', month: 'short' }
    : kind === 0 ? { year: 'numeric' } : kind === 1 ? { month: 'short' } : { day: 'numeric', month: 'short' }
  return new Intl.DateTimeFormat(tag, { ...parts, timeZone: daily ? 'UTC' : o.timezone }).format(at)
}
