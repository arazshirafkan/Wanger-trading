import clsx from 'clsx'
import { useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react'
import { useT } from '@/i18n'
import { Button, Table } from '@/ui'

function useWidth() {
  const ref = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(640)
  useLayoutEffect(() => {
    if (!ref.current || typeof ResizeObserver === 'undefined') return
    const o = new ResizeObserver(([e]) => e && setWidth(Math.max(e.contentRect.width, 200)))
    o.observe(ref.current)
    return () => o.disconnect()
  }, [])
  return [ref, width] as const
}

function niceTicks(min: number, max: number, count = 4): number[] {
  const raw = (max - min || 1) / count
  const mag = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw)!
  const out = []
  for (let v = Math.ceil(min / step) * step; v <= max + step * 1e-9; v += step) out.push(Math.abs(v) < step * 1e-9 ? 0 : v)
  return out
}

function Frame({ table, children, legend }: { table: ReactNode; children: ReactNode; legend?: ReactNode }) {
  const { t } = useT()
  const [open, setOpen] = useState(false)
  return (
    <figure className="grid grid-cols-[minmax(0,1fr)] gap-1">
      <div className="flex min-h-8 items-center justify-between gap-2 text-xs text-muted">
        <div className="flex flex-wrap gap-x-4 gap-y-1">{legend}</div>
        <Button variant="ghost" className="no-print !min-h-8 !px-2 text-xs" aria-pressed={open} onClick={() => setOpen(!open)}>{open ? t('chart.show_chart') : t('chart.show_table')}</Button>
      </div>
      {open ? <div className="max-h-80 overflow-y-auto">{table}</div> : children}
    </figure>
  )
}

export interface Series { name: string; color: string; points: (number | null)[]; dashed?: boolean }

/** Time series on ONE axis with a snapping crosshair. Arrow keys move the crosshair. */
export function LineChart({ x, series, formatX, formatY, label, height = 240, baseline, split }: {
  x: number[]; series: Series[]; formatX: (x: number) => string; formatY: (y: number) => string; label: string; height?: number; baseline?: number; split?: { at: number; label: string }
}) {
  const { t } = useT()
  const [ref, width] = useWidth()
  const [at, setAt] = useState<number | null>(null)
  if (x.length < 2) return <p className="text-sm text-muted">{t('chart.too_few')}</p>
  const all = [...series.flatMap((s) => s.points.filter((p) => p !== null)), ...(baseline === undefined ? [] : [baseline])]
  const pad = (Math.max(...all) - Math.min(...all) || Math.abs(all[0] ?? 1) || 1) * 0.06
  const [lo, hi] = [Math.min(...all) - pad, Math.max(...all) + pad]
  const ticks = niceTicks(lo, hi)
  const left = Math.max(...ticks.map((v) => formatY(v).length)) * 6.8 + 12
  const [x0, x1] = [x[0]!, x.at(-1)!]
  const px = (v: number) => left + ((v - x0) / (x1 - x0 || 1)) * (width - left - 10)
  const py = (v: number) => 8 + (1 - (v - lo) / (hi - lo)) * (height - 34)
  const path = (points: (number | null)[]) => {
    let pen = 'M'
    return points.map((p, i) => {
      if (p === null) { pen = 'M'; return '' }
      const d = `${pen}${px(x[i]!).toFixed(1)},${py(p).toFixed(1)}`
      pen = 'L'
      return d
    }).join('')
  }
  const move = (e: PointerEvent<SVGSVGElement>) => {
    const target = x0 + ((e.clientX - e.currentTarget.getBoundingClientRect().left - left) / (width - left - 10)) * (x1 - x0)
    let [a, b] = [0, x.length - 1]
    while (b - a > 1) { const m = (a + b) >> 1; if (x[m]! < target) a = m; else b = m }
    setAt(target - x[a]! < x[b]! - target ? a : b)
  }
  const keys = (e: KeyboardEvent) => {
    const step = e.key === 'ArrowRight' ? 1 : e.key === 'ArrowLeft' ? -1 : 0
    if (step) { e.preventDefault(); setAt(Math.min(Math.max((at ?? x.length - 1) + step, 0), x.length - 1)) }
  }
  // First, middle and last date by time; the middle one only where it has room.
  const middle = x.reduce((best, v, i) => (Math.abs(v - (x0 + x1) / 2) < Math.abs(x[best]! - (x0 + x1) / 2) ? i : best), 0)
  const xLabels = [{ i: 0, anchor: 'start' as const }, { i: middle, anchor: 'middle' as const }, { i: x.length - 1, anchor: 'end' as const }]
    .filter(({ i, anchor }) => anchor !== 'middle' || Math.min(px(x[i]!) - left, width - 10 - px(x[i]!)) > 130)
  return (
    <Frame
      legend={series.length > 1 && series.map((s) => <span key={s.name} className="inline-flex items-center gap-1.5"><svg width="16" height="4" aria-hidden><line x1="0" x2="16" y1="2" y2="2" stroke={s.color} strokeWidth="2.5" strokeDasharray={s.dashed ? '4 3' : undefined} /></svg>{s.name}</span>)}
      table={<Table caption={label} rows={x.map((v, i) => ({ v, i })).reverse().slice(0, 300)} id={(r) => String(r.i)} columns={[{ head: t('chart.time'), cell: (r) => formatX(r.v) }, ...series.map((s) => ({ head: s.name, end: true, cell: (r: { i: number }) => <span className="num">{s.points[r.i] == null ? '—' : formatY(s.points[r.i]!)}</span> }))]} />}
    >
      <div ref={ref} dir="ltr" className="relative" role="group" aria-label={label}>
        <svg width={width} height={height} role="img" aria-label={label} tabIndex={0} onKeyDown={keys} onPointerMove={move} onPointerLeave={() => setAt(null)} onBlur={() => setAt(null)} className="block touch-pan-y">
          {ticks.map((v) => <g key={v}><line x1={left} x2={width - 10} y1={py(v)} y2={py(v)} stroke="var(--grid)" /><text x={left - 6} y={py(v) + 3.5} textAnchor="end" fontSize="11" fill="var(--muted)" className="num">{formatY(v)}</text></g>)}
          {baseline !== undefined && <line x1={left} x2={width - 10} y1={py(baseline)} y2={py(baseline)} stroke="var(--line-strong)" strokeDasharray="2 3" />}
          {xLabels.map(({ i, anchor }) => <text key={anchor} x={px(x[i]!)} y={height - 6} textAnchor={anchor} fontSize="11" fill="var(--muted)">{`\u2068${formatX(x[i]!)}\u2069`}</text>)}
          {split && split.at > x0 && split.at < x1 && <g><line x1={px(split.at)} x2={px(split.at)} y1={8} y2={height - 26} stroke="var(--brass)" strokeDasharray="4 3" /><text x={px(split.at) - 5} y={18} textAnchor="end" fontSize="11" fill="var(--brass)">{split.label}</text></g>}
          {series.map((s) => <path key={s.name} d={path(s.points)} fill="none" stroke={s.color} strokeWidth="2" strokeLinejoin="round" strokeDasharray={s.dashed ? '5 4' : undefined} />)}
          {at !== null && <g><line x1={px(x[at]!)} x2={px(x[at]!)} y1={8} y2={height - 26} stroke="var(--line-strong)" />{series.map((s) => s.points[at] != null && <circle key={s.name} cx={px(x[at]!)} cy={py(s.points[at]!)} r="4" fill={s.color} stroke="var(--surface)" strokeWidth="2" />)}</g>}
        </svg>
        {at !== null && (
          <div role="status" className="pointer-events-none absolute top-1 rounded-md border border-line-strong bg-surface px-2.5 py-1.5 text-xs shadow-md" style={px(x[at]!) > width / 2 ? { right: width - px(x[at]!) + 10 } : { left: px(x[at]!) + 10 }}>
            <div className="text-muted">{formatX(x[at]!)}</div>
            {series.map((s) => <div key={s.name} className="flex items-center gap-1.5 whitespace-nowrap"><span className="h-0.5 w-3" style={{ background: s.color }} /><b className="num">{s.points[at] == null ? '—' : formatY(s.points[at]!)}</b><span className="text-muted">{s.name}</span></div>)}
          </div>
        )}
      </div>
    </Frame>
  )
}

export interface BarRow { key: string; label: string; value: number; text: string; note?: string }
/** Horizontal bars from a shared zero line. Every value is printed, so no hover is needed to read it. */
export function Bars({ rows, label, signed }: { rows: BarRow[]; label: string; signed?: boolean }) {
  const top = Math.max(...rows.map((r) => Math.abs(r.value)), 1e-12)
  return (
    <ul aria-label={label} className="grid gap-2 text-sm">
      {rows.map((r) => {
        const share = (Math.abs(r.value) / top) * 100
        return (
          <li key={r.key} title={r.note} className="grid gap-1">
            <span className="flex items-baseline justify-between gap-2"><span className="min-w-0 truncate">{r.label}{r.note && <span className="ms-2 text-xs text-muted">{r.note}</span>}</span><span className={clsx('num', signed && (r.value > 0 ? 'text-up' : r.value < 0 ? 'text-down' : ''))}>{r.text}</span></span>
            <span aria-hidden className={clsx('grid h-2', signed && 'grid-cols-2')} dir="ltr">
              {signed && <span className="flex justify-end border-r border-line-strong">{r.value < 0 && <span className="h-2 rounded-l" style={{ width: `${share}%`, background: 'var(--down)' }} />}</span>}
              <span className={clsx(!signed && 'rounded bg-raised')}>{r.value > 0 && <span className="block h-2 rounded-r" style={{ width: `${share}%`, background: signed ? 'var(--up)' : 'var(--c1)' }} />}</span>
            </span>
          </li>
        )
      })}
    </ul>
  )
}

/** Distribution of results; bins to the left of zero are losses. The outermost bins hold everything beyond them. */
export function Histogram({ values, label, unit, step = 0.5 }: { values: number[]; label: string; unit: string; step?: number }) {
  const { t } = useT()
  const [ref, width] = useWidth()
  const [at, setAt] = useState<number | null>(null)
  const clamp = (v: number) => Math.min(Math.max(v, -8 * step), 11.98 * step)
  const bins = new Map<number, number>()
  for (const v of values) { const k = Math.floor(clamp(v) / step); bins.set(k, (bins.get(k) ?? 0) + 1) }
  const keys = [...bins.keys()]
  const [first, last] = [Math.min(...keys, -2), Math.max(...keys, 1)]
  const rows = Array.from({ length: last - first + 1 }, (_, i) => ({ from: (first + i) * step, n: bins.get(first + i) ?? 0 }))
  const height = 200
  const w = (width - 10) / rows.length
  const top = Math.max(...rows.map((r) => r.n), 1)
  const tidy = (v: number) => +v.toFixed(4)
  const name = (r: { from: number }) => `${tidy(r.from)} … ${tidy(r.from + step)} ${unit}`
  return (
    <Frame table={<Table caption={label} rows={rows.filter((r) => r.n)} id={(r) => String(r.from)} columns={[{ head: unit, cell: (r) => <span className="num">{name(r)}</span> }, { head: t('chart.count'), end: true, cell: (r) => <span className="num">{r.n}</span> }]} />}>
      <div ref={ref} dir="ltr" className="relative">
        <svg width={width} height={height} role="img" aria-label={label} onPointerLeave={() => setAt(null)}>
          {rows.map((r, i) => {
            const h = (r.n / top) * (height - 44)
            return (
              <g key={r.from} onPointerEnter={() => setAt(i)}>
                <rect x={5 + i * w} y={0} width={w} height={height - 20} fill="transparent" />
                {r.n > 0 && <path d={`M${6 + i * w},${height - 22}v${-(h - 3)}q0,-3 3,-3h${Math.max(w - 8, 0)}q3,0 3,3v${h - 3}z`} fill={r.from < 0 ? 'var(--down)' : 'var(--up)'} opacity={at === null || at === i ? 1 : 0.55} />}
                {r.n > 0 && w > 16 && <text x={5 + i * w + w / 2} y={height - 26 - h} textAnchor="middle" fontSize="11" fill="var(--muted)" className="num">{r.n}</text>}
                {(first + i) % 2 === 0 && <text x={5 + i * w} y={height - 6} textAnchor="middle" fontSize="11" fill="var(--muted)" className="num">{tidy(r.from)}</text>}
              </g>
            )
          })}
          <line x1="5" x2={width - 5} y1={height - 22} y2={height - 22} stroke="var(--line-strong)" />
        </svg>
        {at !== null && rows[at] && <div className="num pointer-events-none absolute top-0 left-2 rounded border border-line-strong bg-surface px-2 py-1 text-xs">{name(rows[at])}: <b>{rows[at].n}</b></div>}
      </div>
    </Frame>
  )
}

/** Correlation matrix: numbers are printed; colour only supports them (diverging around zero). */
export function Correlation({ keys, matrix, samples, label }: { keys: string[]; matrix: (number | null)[][]; samples: number[][]; label: string }) {
  const { t } = useT()
  return (
    <div className="overflow-x-auto" dir="ltr" role="region" aria-label={label} tabIndex={0}>
      <table className="border-separate border-spacing-0.5 text-xs">
        <thead><tr><td />{keys.map((k) => <th key={k} scope="col" className="px-2 py-1 font-medium">{k}</th>)}</tr></thead>
        <tbody>
          {matrix.map((row, i) => (
            <tr key={keys[i]}>
              <th scope="row" className="px-2 text-end font-medium">{keys[i]}</th>
              {row.map((v, j) => (
                <td key={j} title={t('chart.samples', { n: samples[i]?.[j] ?? 0 })} className="num h-10 min-w-16 rounded text-center" style={{ background: v === null ? 'var(--raised)' : `color-mix(in oklab, ${v > 0 ? 'var(--c1)' : 'var(--c2)'} ${Math.round(Math.abs(v) * 45)}%, var(--raised))` }}>
                  {v === null ? '—' : v.toFixed(2)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
