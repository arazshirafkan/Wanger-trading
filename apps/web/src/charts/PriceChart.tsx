import { CandlestickSeries, ColorType, createChart, createSeriesMarkers, HistogramSeries, LineSeries, LineStyle, type IChartApi, type SeriesMarker, type UTCTimestamp } from 'lightweight-charts'
import { useEffect, useRef, useState } from 'react'
import { useT } from '@/i18n'
import { formatPrice, useDate } from '@/i18n/format'
import { Button, Table } from '@/ui'

export interface PriceBar { ts: string; open: string; high: string; low: string; close: string; volume?: string | null }
export interface Level { price: string; label: string; tone: 'entry' | 'stop' | 'target' }
export interface Marker { ts: string; label: string; up: boolean }

const css = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim()
const toTime = (ts: string) => (Date.parse(ts) / 1000) as UTCTimestamp

/** Candles, or a line when the source only publishes one reference price per day. */
export function PriceChart({ bars, levels = [], markers = [], line, height = 380, label }: { bars: PriceBar[]; levels?: Level[]; markers?: Marker[]; line?: boolean; height?: number; label: string }) {
  const { t } = useT()
  const date = useDate()
  const box = useRef<HTMLDivElement>(null)
  const [table, setTable] = useState(false)
  const [theme, setTheme] = useState(0)
  const [hover, setHover] = useState<PriceBar | null>(null)
  const shown = hover ?? bars.at(-1)

  useEffect(() => {
    const observer = new MutationObserver(() => setTheme((n) => n + 1))
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    if (!box.current || table || bars.length === 0) return
    const chart: IChartApi = createChart(box.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: css('--surface') }, textColor: css('--muted'), fontFamily: 'IBM Plex Mono, monospace', fontSize: 11 },
      grid: { vertLines: { color: css('--grid') }, horzLines: { color: css('--grid') } },
      rightPriceScale: { borderColor: css('--line') },
      timeScale: { borderColor: css('--line'), timeVisible: true },
      localization: { priceFormatter: (p: number) => formatPrice(p) },
    })
    const up = css('--up')
    const down = css('--down')
    const series = line
      ? chart.addSeries(LineSeries, { color: css('--c1'), lineWidth: 2 })
      : chart.addSeries(CandlestickSeries, { upColor: css('--surface'), downColor: down, borderUpColor: up, borderDownColor: down, wickUpColor: up, wickDownColor: down })
    series.setData(bars.map((b) => (line ? { time: toTime(b.ts), value: +b.close } : { time: toTime(b.ts), open: +b.open, high: +b.high, low: +b.low, close: +b.close })))
    if (bars.some((b) => Number(b.volume) > 0)) {
      const volume = chart.addSeries(HistogramSeries, { priceScaleId: 'volume', color: css('--line-strong'), priceFormat: { type: 'volume' }, lastValueVisible: false, priceLineVisible: false })
      volume.setData(bars.map((b) => ({ time: toTime(b.ts), value: Number(b.volume ?? 0) })))
      chart.priceScale('volume').applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } })
    }
    const tones = { entry: css('--ink'), stop: down, target: up }
    for (const l of levels) series.createPriceLine({ price: +l.price, color: tones[l.tone], lineWidth: 1, lineStyle: l.tone === 'entry' ? LineStyle.Solid : LineStyle.Dashed, title: l.label, axisLabelVisible: true })
    if (markers.length)
      createSeriesMarkers(series, markers.map((m): SeriesMarker<UTCTimestamp> => ({ time: toTime(m.ts), position: m.up ? 'belowBar' : 'aboveBar', shape: m.up ? 'arrowUp' : 'arrowDown', color: m.up ? up : down, text: m.label })))
    const byTime = new Map(bars.map((b) => [toTime(b.ts), b]))
    chart.subscribeCrosshairMove((p) => setHover(p.time ? (byTime.get(p.time as UTCTimestamp) ?? null) : null))
    chart.timeScale().fitContent()
    return () => chart.remove()
  }, [bars, levels, markers, line, table, theme])

  if (!bars.length) return null
  return (
    <figure className="grid gap-2">
      <figcaption className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
        {shown && (
          <span>
            {date(shown.ts)} · <span className="num">{line ? formatPrice(shown.close) : `O ${formatPrice(shown.open)}  H ${formatPrice(shown.high)}  L ${formatPrice(shown.low)}  C ${formatPrice(shown.close)}`}</span>
          </span>
        )}
        <Button variant="ghost" className="no-print !min-h-8 !px-2 text-xs" aria-pressed={table} onClick={() => setTable(!table)}>{table ? t('chart.show_chart') : t('chart.show_table')}</Button>
      </figcaption>
      {table ? (
        <div className="max-h-96 overflow-y-auto">
          <Table caption={label} rows={[...bars].reverse().slice(0, 200)} id={(b) => b.ts} columns={[
            { head: t('chart.time'), cell: (b) => date(b.ts) },
            ...(line ? [] : (['open', 'high', 'low'] as const).map((k) => ({ head: t(`chart.${k}`), end: true, cell: (b: PriceBar) => <span className="num">{formatPrice(b[k])}</span> }))),
            { head: t('chart.close'), end: true, cell: (b) => <span className="num">{formatPrice(b.close)}</span> },
          ]} />
        </div>
      ) : (
        <div ref={box} role="group" aria-label={label} dir="ltr" className="overflow-hidden" style={{ height }} />
      )}
    </figure>
  )
}
