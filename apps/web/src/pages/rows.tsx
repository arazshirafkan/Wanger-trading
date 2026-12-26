import { Link } from 'react-router'
import type { Row } from '@/api/types'
import { useFollow, useTick } from '@/api/live'
import { useT } from '@/i18n'
import { formatNumber, formatPercent, formatPrice, useDate } from '@/i18n/format'
import { Badge, N, Table, type Column } from '@/ui'
import { useMemo } from 'react'
import { Bias } from './Analysis'
import { Favourite } from './Market'
import { Freshness } from './shared'

/** Thirty closes as a line. The numbers beside it carry the meaning, so it is hidden from screen readers. */
export function Spark({ points: raw }: { points: unknown[] }) {
  const points = raw.map(Number)
  if (points.length < 2) return null
  const [lo, hi] = [Math.min(...points), Math.max(...points)]
  const d = points.map((p, i) => `${i ? 'L' : 'M'}${((i / (points.length - 1)) * 96 + 2).toFixed(1)},${(22 - ((p - lo) / (hi - lo || 1)) * 18).toFixed(1)}`).join('')
  return <svg aria-hidden width="100" height="24" className="inline-block"><path d={d} fill="none" stroke="var(--c1)" strokeWidth="1.5" strokeLinejoin="round" /></svg>
}

/** A change with an arrow, so the direction does not depend on colour. */
export function Change({ value, digits = 2 }: { value: number | null | undefined; digits?: number }) {
  if (value == null) return <N>—</N>
  return <span className={`num ${value > 0 ? 'text-up' : value < 0 ? 'text-down' : ''}`}>{value > 0 ? '▲' : value < 0 ? '▼' : '■'} {formatPercent(Math.abs(value), digits)}</span>
}

function LivePrice({ row }: { row: Row }) {
  const tick = useTick(row.instrument_id)
  return <span className="whitespace-nowrap">{tick ? <><N>{formatPrice(tick.last)}</N> <Freshness value="live" /></> : <><N>{formatPrice(row.snapshot?.price)}</N> <Freshness value={row.snapshot?.freshness} /></>}</span>
}

export const assetLink = (row: { instrument_id: string }, timeframe = '1d') => `/market?i=${row.instrument_id}&tf=${timeframe}`

export function RowTable({ rows, caption, extra = [], timeframe = '1d' }: { rows: Row[]; caption: string; extra?: Column<Row>[]; timeframe?: string }) {
  const { t, code } = useT()
  const date = useDate()
  const ids = useMemo(() => rows.slice(0, 50).map((r) => r.instrument_id), [rows])
  useFollow(ids)
  return (
    <Table caption={caption} rows={rows} id={(r) => r.instrument_id} columns={[
      { head: t('common.instrument'), cell: (r) => <span className="flex items-center gap-1"><Favourite id={r.instrument_id} symbol={r.symbol} /><span><Link to={assetLink(r, timeframe)} className="num font-medium underline decoration-line-strong underline-offset-4 hover:decoration-brass">{r.symbol}</Link><span className="block max-w-44 truncate text-xs text-muted">{r.name}</span></span></span> },
      { head: t('common.price'), end: true, cell: (r) => <LivePrice row={r} /> },
      { head: t('scan.change'), end: true, cell: (r) => <Change value={r.snapshot?.change} /> },
      { head: t('scan.change_20'), end: true, cell: (r) => <Change value={r.snapshot?.change_20} digits={1} /> },
      { head: t('scan.last_30'), cell: (r) => <Spark points={r.snapshot?.spark ?? []} /> },
      { head: t('scan.bias'), cell: (r) => (r.snapshot ? <Bias value={r.snapshot.bias} /> : <span className="text-xs text-muted">{t('scan.not_measured')}</span>) },
      { head: 'RSI', end: true, cell: (r) => <N>{formatNumber(r.snapshot?.rsi, { maximumFractionDigits: 0 })}</N> },
      { head: t('scan.volume_ratio'), end: true, cell: (r) => <N>{r.snapshot?.volume_ratio == null ? '—' : `${formatNumber(r.snapshot.volume_ratio, { maximumFractionDigits: 1, minimumFractionDigits: 1 })}×`}</N> },
      { head: t('scan.volatility'), end: true, cell: (r) => <N>{formatPercent(r.snapshot?.volatility, 0)}</N> },
      { head: t('scan.signals'), cell: (r) => <span className="flex flex-wrap gap-1">{r.snapshot && r.snapshot.breakout !== 'inside_range' && <Badge tone="info">{code('structure', r.snapshot.breakout)}</Badge>}{r.snapshot?.unusual.map((u) => <Badge key={String(u)} tone="warn">{code('unusual', String(u))}</Badge>)}</span> },
      { head: t('scan.as_of'), cell: (r) => <span className="whitespace-nowrap text-xs text-muted">{date(r.snapshot?.as_of, timeframe !== '1d')}</span> },
      ...extra,
    ]} />
  )
}
