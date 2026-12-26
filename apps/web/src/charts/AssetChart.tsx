import { keepPreviousData } from '@tanstack/react-query'
import clsx from 'clsx'
import { Camera, Layers, Maximize2, Minus, MoveUpRight, PencilRuler, Ruler, Rows3, Sigma, Square, StickyNote, Trash2, X } from 'lucide-react'
import { AreaSeries, BarSeries, CandlestickSeries, ColorType, createChart, createTextWatermark, CrosshairMode, HistogramSeries, LineSeries, LineStyle, PriceScaleMode, type IChartApi, type ISeriesApi, type SeriesType, type UTCTimestamp } from 'lightweight-charts'
import { useCallback, useEffect, useMemo, useRef, useState, type PointerEvent } from 'react'
import { useShallow } from 'zustand/react/shallow'
import { useApi, useSave, type S } from '@/api/client'
import { useFollow, useTick } from '@/api/live'
import type { Instrument } from '@/api/types'
import { usePrefs, useT, type Key } from '@/i18n'
import { formatDate, formatNumber, formatPrice, formatTick, useDate } from '@/i18n/format'
import { TIMEFRAMES, toTick } from '@/pages/shared'
import { Badge, Button, Dialog, ErrorNote, Field, IconButton, Input, Load, Num, Select, Table } from '@/ui'
import { fromLogical, POINTS, withTick, type Candle, type Color, type Drawing, type Kind, type Point } from './geometry'
import { Layer, type Profile } from './layer'

export interface PaneConfig { timeframe: string; chart: 'candles' | 'bars' | 'line' | 'area'; scale: 'linear' | 'log' | 'percent'; volume: boolean; indicators: string[] }
export const DEFAULT_PANE: PaneConfig = { timeframe: '1d', chart: 'candles', scale: 'linear', volume: true, indicators: ['sma:50', 'sma:200'] }
export interface Zone { price: number; kind: 'support' | 'resistance' }

interface CatalogueEntry { name: string; pane: 'price' | 'own'; outputs: string[]; needs: string[]; params: { name: string; default: number; min: number; max: number; integer: boolean }[] }
interface IndicatorRow { name: string; params: Record<string, number>; pane: 'price' | 'own'; reason: string | null; outputs: Record<string, (number | null)[]> }
interface IndicatorData { ts: string[]; indicators: IndicatorRow[]; provisional_from: string | null }
type AnySeries = ISeriesApi<SeriesType>
interface Built { chart: IChartApi; main: AnySeries; volume: AnySeries | null; lines: Map<string, AnySeries>; layer: Layer }

const css = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim()
const seconds = (ts: string) => (Date.parse(ts) / 1000) as UTCTimestamp
const TOOLS: [Kind, typeof Minus][] = [['trendline', MoveUpRight], ['horizontal', Minus], ['fib_retracement', Ruler], ['fib_extension', PencilRuler], ['rectangle', Square], ['note', StickyNote]]
const COLORS = ['accent', 'up', 'down', 'muted', 'warn'] as const
const GUIDES: Record<string, number[]> = { rsi: [30, 70], stochastic: [20, 80], cci: [-100, 100], adx: [20], macd: [0], roc: [0] }
const BARS = 500

const specOf = (i: IndicatorRow) => [i.name, ...Object.values(i.params)].join(':')
/** Overlays share one palette in fixed order; past six the same hues return dashed. Panes start again. */
function lineStyles(rows: IndicatorRow[]) {
  const out: { key: string; row: IndicatorRow; output: string; color: string; dashed: boolean }[] = []
  let shared = 0
  for (const row of rows) {
    let own = 0
    for (const output of Object.keys(row.outputs)) {
      if (output === 'direction') continue
      const n = row.pane === 'price' ? shared++ : own++
      out.push({ key: `${specOf(row)}/${output}`, row, output, color: output === 'histogram' ? '--line-strong' : `--c${(n % 6) + 1}`, dashed: n >= 6 })
    }
  }
  return out
}

export function useIndicatorName() {
  const { code } = useT()
  return (spec: string) => {
    const [name, ...params] = spec.split(':')
    return `${code('ind', name)}${params.length ? ` ${params.join(', ')}` : ''}`
  }
}
export const useCatalogue = () => useApi<CatalogueEntry[]>('/analysis/indicators', { staleTime: Infinity })

function IndicatorDialog({ open, onClose, value, onChange }: { open: boolean; onClose: () => void; value: string[]; onChange: (v: string[]) => void }) {
  const { t, code } = useT()
  const label = useIndicatorName()
  const catalogue = useCatalogue()
  const [name, setName] = useState('sma')
  const [params, setParams] = useState<Record<string, string>>({})
  const entry = catalogue.data?.find((x) => x.name === name)
  const values = entry?.params.map((p) => params[p.name] ?? String(p.default)) ?? []
  const spec = [name, ...values].join(':')
  const valid = !!entry && entry.params.every((p, i) => { const v = Number(values[i]); return values[i] !== '' && v >= p.min && v <= p.max && (!p.integer || Number.isInteger(v)) })
  return (
    <Dialog title={t('workspace.indicators')} open={open} onClose={onClose}>
      <Load q={catalogue}>
        {(list) => (
          <div className="grid gap-4">
            {value.length > 0 && <ul className="divide-y divide-line">{value.map((s) => <li key={s} className="flex items-center justify-between gap-2 text-sm"><span>{label(s)}</span><IconButton label={t('workspace.remove_named', { name: label(s) })} onClick={() => onChange(value.filter((x) => x !== s))}><X size={16} /></IconButton></li>)}</ul>}
            <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); if (valid && !value.includes(spec)) onChange([...value, spec]) }}>
              <Field label={t('workspace.indicator')} hint={code('ind_help', name)}><Select value={name} onChange={(v) => { setName(v); setParams({}) }} options={[...list].sort((a, b) => a.pane.localeCompare(b.pane) * -1).map((x) => [x.name, code('ind', x.name)] as const)} /></Field>
              {!!entry?.params.length && <div className="grid grid-cols-3 gap-2">{entry.params.map((p, i) => <Field key={p.name} label={code('ind_param', p.name)} hint={<span className="num">{p.min}–{p.max}</span>}><Num required value={values[i]!} onChange={(v) => setParams({ ...params, [p.name]: v })} /></Field>)}</div>}
              <Button type="submit" disabled={!valid || value.includes(spec) || value.length >= 12}>{t('common.add')}</Button>
            </form>
          </div>
        )}
      </Load>
    </Dialog>
  )
}

const EMPTY_POINT = { ts: '', price: '' }
/** Every drawing as numbers: the way to place and move one without a mouse. */
function DrawingDialog({ open, onClose, instrument, drawings, last }: { open: boolean; onClose: () => void; instrument: Instrument; drawings: Drawing[]; last: Candle | undefined }) {
  const { t, code } = useT()
  const date = useDate()
  const base = `/charts/drawings/${instrument.id}`
  const start = { ts: last?.ts.slice(0, 16) ?? '', price: last?.close ?? '' }
  const blank = { id: '', kind: 'horizontal' as Kind, color: 'accent' as Color, text: '', points: [start, EMPTY_POINT, EMPTY_POINT] }
  const [f, setF] = useState(blank)
  const save = useSave<S['DrawingOut']>([base], () => setF(blank))
  const remove = useSave([base])
  const count = POINTS[f.kind]
  return (
    <Dialog title={t('workspace.drawings')} open={open} onClose={onClose} wide>
      <div className="grid gap-5">
        {drawings.length === 0 ? <p className="text-sm text-muted">{t('workspace.no_drawings')}</p> : (
          <Table caption={t('workspace.drawings')} rows={drawings} id={(d) => d.id} columns={[
            { head: t('common.type'), cell: (d) => <>{code('drawing', d.kind)}{d.text && <span className="block max-w-60 truncate text-xs text-muted">{d.text}</span>}</> },
            { head: t('workspace.points'), cell: (d) => <ul className="text-xs">{d.points.map((p, i) => <li key={i}>{date(p.ts)} · <span className="num">{formatPrice(p.price)}</span></li>)}</ul> },
            { head: t('common.actions'), end: true, cell: (d) => <span className="inline-flex"><Button variant="ghost" onClick={() => setF({ ...d, points: [...d.points.map((p) => ({ ts: new Date(p.ts).toISOString().slice(0, 16), price: p.price })), EMPTY_POINT, EMPTY_POINT].slice(0, 3) })}>{t('common.edit')}</Button><IconButton label={t('common.delete')} onClick={() => remove.mutate({ method: 'DELETE', path: `/charts/drawings/item/${d.id}` })}><Trash2 size={16} /></IconButton></span> },
          ]} />
        )}
        <form className="grid gap-3 border-t border-line pt-4" onSubmit={(e) => { e.preventDefault(); save.mutate({ method: f.id ? 'PUT' : 'POST', path: f.id ? `/charts/drawings/item/${f.id}` : base, body: { kind: f.kind, color: f.color, text: f.text, points: f.points.slice(0, count).map((p) => ({ ts: `${p.ts}:00Z`, price: p.price })) } }) }}>
          <h3 className="font-medium">{f.id ? t('workspace.edit_drawing') : t('workspace.add_drawing')}</h3>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label={t('common.type')}><Select value={f.kind} disabled={!!f.id} onChange={(v) => setF({ ...f, kind: v as Kind })} options={TOOLS.map(([k]) => [k, code('drawing', k)] as const)} /></Field>
            <Field label={t('workspace.color')}><Select value={f.color} onChange={(v) => setF({ ...f, color: v as Color })} options={COLORS.map((c) => [c, code('color', c)] as const)} /></Field>
            <Field label={t('workspace.text')}><Input maxLength={200} required={f.kind === 'note'} value={f.text} onChange={(e) => setF({ ...f, text: e.target.value })} /></Field>
          </div>
          {f.points.slice(0, count).map((p, i) => {
            const put = (patch: Partial<Point>) => setF({ ...f, points: f.points.map((x, j) => (j === i ? { ...x, ...patch } : x)) })
            return (
              <fieldset key={i} className="grid gap-3 sm:grid-cols-2">
                <legend className="sr-only">{t('workspace.point_n', { n: i + 1 })}</legend>
                <Field label={t('workspace.point_time', { n: i + 1 })} hint="UTC"><Input type="datetime-local" required value={p.ts} onChange={(e) => put({ ts: e.target.value })} /></Field>
                <Field label={t('workspace.point_price', { n: i + 1 })}><Num required value={p.price} onChange={(price) => put({ price })} /></Field>
              </fieldset>
            )
          })}
          <ErrorNote error={save.error ?? remove.error} />
          <div className="flex gap-2"><Button type="submit" busy={save.isPending}>{t('common.save')}</Button>{f.id && <Button variant="ghost" onClick={() => setF(blank)}>{t('common.cancel')}</Button>}</div>
        </form>
      </div>
    </Dialog>
  )
}

const Toggle = ({ on, label, onClick, children }: { on: boolean; label: string; onClick: () => void; children: React.ReactNode }) => (
  <IconButton label={label} aria-pressed={on} onClick={onClick} className={clsx('!size-9', on && 'bg-primary !text-inverse hover:!bg-primary-hover')}>{children}</IconButton>
)

export function AssetChart({ instrument, config, onConfig, height = 460, zones, tools = true }: {
  instrument: Instrument; config: PaneConfig; onConfig: (c: PaneConfig) => void; height?: number; zones?: Zone[]; tools?: boolean
}) {
  const { t, code } = useT()
  const prefs = usePrefs(useShallow((p) => ({ locale: p.locale, calendar: p.calendar, timezone: p.timezone })))
  const barDate = (ts: string) => (timeframe === '1d' ? formatDate(ts, { ...prefs, timezone: 'UTC' }, false) : formatDate(ts, prefs))
  const label = useIndicatorName()
  const id = instrument.id
  const { timeframe, chart: kind, scale } = config
  const set = (p: Partial<PaneConfig>) => onConfig({ ...config, ...p })
  const names = config.indicators.join(',')
  const follow = useMemo(() => [id], [id])
  useFollow(follow)
  const refetchInterval = timeframe === '1m' ? 15_000 : 60_000
  const candles = useApi<S['CandlesOut']>(`/market/${id}/candles?timeframe=${timeframe}&limit=${BARS}`, { refetchInterval })
  const series = useApi<IndicatorData>(names ? `/analysis/${id}/series?names=${names}&timeframe=${timeframe}&limit=${BARS}` : null, { refetchInterval, placeholderData: keepPreviousData })
  const saved = useApi<S['DrawingOut'][]>(tools ? `/charts/drawings/${id}` : null)
  const [showProfile, setShowProfile] = useState(false)
  const profile = useApi<{ profile: Profile | null; reason: string | null }>(showProfile ? `/analysis/${id}/volume-profile?timeframe=${timeframe}&limit=250` : null)
  const [showZones, setShowZones] = useState(true)
  const [dialog, setDialog] = useState<'indicators' | 'drawings' | null>(null)
  const [table, setTable] = useState(false)
  const [theme, setTheme] = useState(0)
  const [hover, setHover] = useState<number | null>(null)
  const [tool, setTool] = useState<Kind | null>(null)
  const [points, setPoints] = useState<Point[]>([])
  const [selected, setSelected] = useState<string | null>(null)
  const [moving, setMoving] = useState<Drawing | null>(null)
  const [note, setNote] = useState('')
  const box = useRef<HTMLDivElement>(null)
  const figure = useRef<HTMLElement>(null)
  const built = useRef<Built | null>(null)
  const range = useRef<{ key: string; from: number; to: number } | null>(null)
  const drag = useRef<number | null>(null)

  const bars = useMemo<Candle[]>(() => candles.data?.candles ?? [], [candles.data])
  const times = useMemo(() => bars.map((b) => seconds(b.ts) as number), [bars])
  const reference = candles.data?.price_kind === 'reference'
  const shape = reference && (kind === 'candles' || kind === 'bars') ? 'line' : kind
  const rows = useMemo(() => (names ? (series.data?.indicators ?? []) : []), [series.data, names])
  const styles = useMemo(() => lineStyles(rows), [rows])
  const structure = styles.map((s) => s.key).join('|')
  const tick = useTick(id)
  const live = tick && !reference && tick.source === candles.data?.source ? tick : null
  const last = bars.at(-1)
  const forming = useMemo(() => (last && live ? withTick(last, timeframe, live) : null), [last, live, timeframe])

  const drawDone = useSave<S['DrawingOut']>([`/charts/drawings/${id}`], (d) => { setSelected(d.id); setMoving(null) })
  const drop = useSave([`/charts/drawings/${id}`], () => setSelected(null))
  const drawings = useMemo<Drawing[]>(() => {
    const list = ((saved.data ?? []) as unknown as Drawing[]).map((d) => (d.id === moving?.id ? moving : d))
    if (tool && points.length) {
      // While points are missing, the last one is repeated so that the shape can already be seen.
      const full = [...points, ...Array<Point>(POINTS[tool]).fill(points.at(-1)!)].slice(0, POINTS[tool])
      list.push({ id: 'draft', kind: tool, points: full, text: '', color: 'accent' })
    }
    return list
  }, [saved.data, moving, tool, points])
  const chosen = drawings.find((d) => d.id === selected && d.id !== 'draft')

  const place = useCallback((next: Point[]) => {
    if (!tool) return
    setPoints(next)
    if (next.length < POINTS[tool] || tool === 'note') return
    drawDone.mutate({ path: `/charts/drawings/${id}`, body: { kind: tool, points: next, color: 'accent', text: '' } })
    setTool(null)
    setPoints([])
  }, [tool, drawDone, id])
  const pointAt = useCallback((x: number, y: number): Point | null => {
    const b = built.current
    const logical = b?.chart.timeScale().coordinateToLogical(x)
    const price = b?.main.coordinateToPrice(y)
    const at = logical == null ? null : fromLogical(times, logical)
    return at === null || price == null || price <= 0 ? null : { ts: new Date(at * 1000).toISOString(), price: toTick(String(price), instrument.tick_size) }
  }, [times, instrument.tick_size])

  useEffect(() => {
    const observer = new MutationObserver(() => setTheme((n) => n + 1))
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
    return () => observer.disconnect()
  }, [])

  // The frame: rebuilt only when what is shown changes, never for new prices.
  const ready = bars.length > 0
  const withVolume = config.volume && bars.some((b) => Number(b.volume) > 0)
  useEffect(() => {
    if (!box.current || table || !ready) return
    const colors = { accent: css('--c1'), up: css('--up'), down: css('--down'), muted: css('--muted'), warn: css('--brass'), surface: css('--surface'), ink: css('--ink') }
    const chart = createChart(box.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: colors.surface }, textColor: css('--muted'), fontFamily: 'IBM Plex Mono, monospace', fontSize: 11, panes: { separatorColor: css('--line'), separatorHoverColor: css('--raised') } },
      grid: { vertLines: { color: css('--grid') }, horzLines: { color: css('--grid') } },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderColor: css('--line'), mode: scale === 'log' ? PriceScaleMode.Logarithmic : scale === 'percent' ? PriceScaleMode.Percentage : PriceScaleMode.Normal },
      timeScale: { borderColor: css('--line'), timeVisible: true, rightOffset: 6, tickMarkFormatter: (at: UTCTimestamp, kind: number) => formatTick(at, kind, timeframe === '1d', prefs) },
      localization: { priceFormatter: (p: number) => formatPrice(p), timeFormatter: (at: UTCTimestamp) => barDate(new Date(at * 1000).toISOString()) },
    })
    const main: AnySeries =
      shape === 'line' ? chart.addSeries(LineSeries, { color: colors.accent, lineWidth: 2 })
      : shape === 'area' ? chart.addSeries(AreaSeries, { lineColor: colors.accent, lineWidth: 2, topColor: `${colors.accent}40`, bottomColor: `${colors.accent}05` })
      : shape === 'bars' ? chart.addSeries(BarSeries, { upColor: colors.up, downColor: colors.down })
      : chart.addSeries(CandlestickSeries, { upColor: colors.surface, downColor: colors.down, borderUpColor: colors.up, borderDownColor: colors.down, wickUpColor: colors.up, wickDownColor: colors.down })
    let volume: AnySeries | null = null
    if (withVolume) {
      volume = chart.addSeries(HistogramSeries, { priceScaleId: 'volume', color: css('--line-strong'), priceFormat: { type: 'volume' }, lastValueVisible: false, priceLineVisible: false })
      chart.priceScale('volume').applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } })
    }
    const layer = new Layer({ drawings: [], selected: null, times: [], profile: null, cloud: null, colors })
    main.attachPrimitive(layer)
    const lines = new Map<string, AnySeries>()
    const panes = new Map<string, number>()
    for (const key of structure ? structure.split('|') : []) {
      const style = styles.find((s) => s.key === key)!
      const spec = specOf(style.row)
      const own = style.row.pane === 'own'
      if (own && !panes.has(spec)) panes.set(spec, panes.size + 1)
      const pane = own ? panes.get(spec)! : 0
      const line = style.output === 'histogram'
        ? chart.addSeries(HistogramSeries, { color: css(style.color), lastValueVisible: false, priceLineVisible: false }, pane)
        : chart.addSeries(LineSeries, { color: css(style.color), lineWidth: 2, lineStyle: style.dashed ? LineStyle.Dashed : LineStyle.Solid, lastValueVisible: false, priceLineVisible: false, crosshairMarkerVisible: false }, pane)
      if (own && ![...lines.keys()].some((k) => k.startsWith(`${spec}/`))) {
        for (const at of GUIDES[style.row.name] ?? []) line.createPriceLine({ price: at, color: css('--line-strong'), lineWidth: 1, lineStyle: LineStyle.Dotted, axisLabelVisible: false, title: '' })
        createTextWatermark(chart.panes()[pane]!, { horzAlign: 'left', vertAlign: 'top', lines: [{ text: spec.replace(':', ' ').replaceAll(':', ',').toUpperCase(), color: css('--muted'), fontSize: 11 }] })
      }
      lines.set(key, line)
    }
    chart.panes().forEach((p, i) => p.setStretchFactor(i === 0 ? 3 : 1))
    built.current = { chart, main, volume, lines, layer }
    const keep = () => { const r = chart.timeScale().getVisibleLogicalRange(); if (r && range.current) range.current = { ...range.current, from: r.from, to: r.to } }
    chart.timeScale().subscribeVisibleLogicalRangeChange(keep)
    return () => { chart.timeScale().unsubscribeVisibleLogicalRangeChange(keep); built.current = null; chart.remove() }
    // `styles` is described fully by `structure`.
  }, [ready, table, shape, scale, withVolume, structure, theme, timeframe, prefs]) // eslint-disable-line react-hooks/exhaustive-deps

  // New prices and indicator values.
  useEffect(() => {
    const b = built.current
    if (!b || !ready) return
    const single = shape === 'line' || shape === 'area'
    const muted = css('--muted')
    b.main.setData(bars.map((x) => (single ? { time: seconds(x.ts), value: +x.close } : { time: seconds(x.ts), open: +x.open, high: +x.high, low: +x.low, close: +x.close, ...(x.is_closed ? {} : { color: shape === 'bars' ? muted : css('--raised'), borderColor: muted, wickColor: muted }) })))
    b.volume?.setData(bars.map((x) => ({ time: seconds(x.ts), value: Number(x.volume ?? 0) })))
    const ts = (series.data?.ts ?? []).map(seconds)
    for (const s of styles) {
      const direction = s.row.outputs.direction
      b.lines.get(s.key)?.setData(s.row.outputs[s.output]!.map((value, i) => (value === null ? { time: ts[i]! } : {
        time: ts[i]!, value,
        ...(direction && s.output === 'line' ? { color: css((direction[i] ?? 0) > 0 ? '--up' : '--down') } : {}),
        ...(s.output === 'histogram' ? { color: css(value >= 0 ? '--up' : '--down') } : {}),
      })))
    }
    const cloud = rows.find((r) => r.name === 'ichimoku' && r.outputs.span_a)
    b.layer.update({ times, cloud: cloud ? { ts, a: cloud.outputs.span_a!, b: cloud.outputs.span_b! } : null })
    const key = `${id}/${timeframe}`
    if (range.current?.key === key) b.chart.timeScale().setVisibleLogicalRange(range.current)
    else {
      const view = { from: Math.max(bars.length - 160, 0), to: bars.length + 5 }
      range.current = { key, ...view }
      b.chart.timeScale().setVisibleLogicalRange(view)
    }
  }, [bars, times, styles, rows, series.data, shape, ready, table, scale, withVolume, structure, theme, id, timeframe])

  useEffect(() => {
    const b = built.current
    if (!b || !forming) return
    const time = seconds(forming.ts)
    const muted = css('--muted')
    b.main.update(shape === 'line' || shape === 'area' ? { time, value: +forming.close } : { time, open: +forming.open, high: +forming.high, low: +forming.low, close: +forming.close, color: shape === 'bars' ? muted : css('--raised'), borderColor: muted, wickColor: muted })
  }, [forming, shape, bars, table, scale, withVolume, structure, theme, timeframe, prefs])

  const volumes = showProfile ? (profile.data?.profile ?? null) : null
  useEffect(() => {
    built.current?.layer.update({ drawings, selected, profile: volumes })
  }, [drawings, selected, volumes, table, shape, scale, withVolume, structure, theme, ready])

  useEffect(() => {
    const b = built.current
    if (!b || !zones || !showZones) return
    const lines = zones.map((z) => b.main.createPriceLine({ price: z.price, color: css(z.kind === 'support' ? '--up' : '--down'), lineWidth: 1, lineStyle: LineStyle.Dashed, title: z.kind === 'support' ? 'S' : 'R', axisLabelVisible: false }))
    return () => { if (built.current === b) for (const l of lines) b.main.removePriceLine(l) }
  }, [zones, showZones, table, shape, scale, withVolume, structure, theme, ready])

  useEffect(() => {
    const b = built.current
    if (!b) return
    const move = (p: Parameters<Parameters<IChartApi['subscribeCrosshairMove']>[0]>[0]) => setHover(p.time ? (p.logical ?? null) : null)
    const click = (p: Parameters<Parameters<IChartApi['subscribeClick']>[0]>[0]) => {
      if (!p.point || (p.paneIndex ?? 0) !== 0) return
      if (!tool) return setSelected(b.layer.pick(p.point.x, p.point.y)?.id ?? null)
      const at = pointAt(p.point.x, p.point.y)
      if (at) place([...points, at])
    }
    b.chart.subscribeCrosshairMove(move)
    b.chart.subscribeClick(click)
    return () => { if (built.current === b) { b.chart.unsubscribeCrosshairMove(move); b.chart.unsubscribeClick(click) } }
  }, [tool, points, place, pointAt, table, shape, scale, withVolume, structure, theme, ready])

  const local = (e: PointerEvent) => { const r = e.currentTarget.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top] as const }
  const grab = (e: PointerEvent<HTMLDivElement>) => {
    const hit = !tool && chosen ? built.current?.layer.pick(...local(e)) : null
    if (hit?.id !== chosen?.id || hit?.handle == null) return
    e.preventDefault(); e.stopPropagation()
    e.currentTarget.setPointerCapture(e.pointerId)
    built.current!.chart.applyOptions({ handleScroll: false, handleScale: false })
    drag.current = hit.handle
    setMoving(chosen!)
  }
  const pull = (e: PointerEvent<HTMLDivElement>) => {
    const at = drag.current !== null ? pointAt(...local(e)) : null
    if (at) setMoving((d) => d && { ...d, points: d.points.map((p, i) => (i === drag.current ? at : p)) })
  }
  const release = () => {
    if (drag.current === null) return
    drag.current = null
    built.current?.chart.applyOptions({ handleScroll: true, handleScale: true })
    if (moving) change(moving)
  }
  const change = (d: Drawing) => drawDone.mutate({ method: 'PUT', path: `/charts/drawings/item/${d.id}`, body: { kind: d.kind, points: d.points, color: d.color, text: d.text } })

  const index = hover !== null && hover >= 0 && hover < bars.length ? hover : bars.length - 1
  const shown = index === bars.length - 1 && forming ? forming : bars[index]
  // The indicator answer can lag one bar behind the candles, so match by time and not by position.
  // Compared as moments: the two answers may write the same time differently.
  const position = new Map(series.data?.ts.map((x, i) => [Date.parse(x), i]))
  const at = (shown && position.get(Date.parse(shown.ts))) ?? -1
  const title = t('market.chart', { symbol: instrument.symbol, timeframe })
  const snapshot = () => {
    const canvas = built.current?.chart.takeScreenshot(true)
    if (!canvas) return
    const a = document.createElement('a')
    a.href = canvas.toDataURL('image/png')
    a.download = `${instrument.symbol}-${timeframe}.png`
    a.click()
  }
  return (
    // Escape cancels a drawing from whichever button inside has the focus.
    // eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions
    <figure ref={figure} className="grid gap-2 bg-surface" onKeyDown={(e) => { if (e.key === 'Escape' && tool) { setTool(null); setPoints([]) } }}>
      <div className="no-print flex flex-wrap items-center gap-x-3 gap-y-2">
        <div role="group" aria-label={t('common.timeframe')} className="flex rounded-md border border-line-strong p-0.5">
          {TIMEFRAMES.map((x) => <button key={x} type="button" aria-pressed={x === timeframe} onClick={() => set({ timeframe: x })} className={clsx('num min-h-8 rounded px-2 text-xs', x === timeframe ? 'bg-primary text-inverse' : 'hover:bg-raised')}>{x}</button>)}
        </div>
        <Select aria-label={t('workspace.chart_type')} className="!min-h-9 !w-auto !py-1 text-sm" value={kind} onChange={(v) => set({ chart: v as PaneConfig['chart'] })} options={(['candles', 'bars', 'line', 'area'] as const).map((x) => [x, code('chart_type', x)] as const)} />
        <Select aria-label={t('workspace.scale')} className="!min-h-9 !w-auto !py-1 text-sm" value={scale} onChange={(v) => set({ scale: v as PaneConfig['scale'] })} options={(['linear', 'log', 'percent'] as const).map((x) => [x, code('chart_scale', x)] as const)} />
        <Button variant="secondary" className="!min-h-9" onClick={() => setDialog('indicators')}><Sigma size={15} aria-hidden /> {t('workspace.indicators')} {config.indicators.length > 0 && <span className="num text-muted">{config.indicators.length}</span>}</Button>
        <div className="flex">
          <Toggle on={showProfile} label={t('workspace.profile')} onClick={() => setShowProfile(!showProfile)}><Rows3 size={17} /></Toggle>
          {zones && <Toggle on={showZones} label={t('workspace.zones')} onClick={() => setShowZones(!showZones)}><Layers size={17} /></Toggle>}
        </div>
        {tools && !table && (
          <div role="group" aria-label={t('workspace.draw')} className="flex">
            {TOOLS.map(([k, Icon]) => <Toggle key={k} on={tool === k} label={code('drawing', k)} onClick={() => { setTool(tool === k ? null : k); setPoints([]); setSelected(null) }}><Icon size={17} /></Toggle>)}
          </div>
        )}
        {tools && <Button variant="ghost" className="!min-h-9 !px-2" onClick={() => setDialog('drawings')}>{t('workspace.drawings')} {!!saved.data?.length && <span className="num text-muted">{saved.data.length}</span>}</Button>}
        <span className="ms-auto flex">
          <IconButton className="!size-9" label={t('workspace.save_image')} disabled={table} onClick={snapshot}><Camera size={17} /></IconButton>
          <IconButton className="!size-9" label={t('workspace.fullscreen')} onClick={() => void (document.fullscreenElement ? document.exitFullscreen() : figure.current?.requestFullscreen?.())}><Maximize2 size={17} /></IconButton>
          <Button variant="ghost" className="!min-h-9 !px-2 text-xs" aria-pressed={table} onClick={() => setTable(!table)}>{table ? t('chart.show_chart') : t('chart.show_table')}</Button>
        </span>
      </div>
      {tool && <p role="status" className="text-sm text-brass">{t('workspace.place_point', { n: points.length + 1, of: POINTS[tool] })}</p>}
      {chosen && !tool && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="font-medium">{code('drawing', chosen.kind)}</span>
          <Select aria-label={t('workspace.color')} className="!min-h-9 !w-auto !py-1" value={chosen.color} onChange={(c) => change({ ...chosen, color: c as Color })} options={COLORS.map((c) => [c, code('color', c)] as const)} />
          <span className="text-xs text-muted">{t('workspace.drag_hint')}</span>
          <IconButton label={t('workspace.delete_drawing')} onClick={() => drop.mutate({ method: 'DELETE', path: `/charts/drawings/item/${chosen.id}` })}><Trash2 size={16} /></IconButton>
        </div>
      )}
      <ErrorNote error={drawDone.error ?? drop.error ?? (series.data ? null : series.error)} />
      <Load q={candles} empty={(d) => d.candles.length === 0 && <p className="text-sm text-muted">{t('workspace.no_bars')}</p>}>
        {(c) => (
          <>
            <figcaption className="grid gap-1 text-xs text-muted">
              {shown && (
                <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <span>{barDate(shown.ts)}</span>
                  <span className="num whitespace-normal">{reference ? formatPrice(shown.close) : `O ${formatPrice(shown.open)}  H ${formatPrice(shown.high)}  L ${formatPrice(shown.low)}  C ${formatPrice(shown.close)}`}</span>
                  {shown.volume && <span>{t('chart.volume')} <span className="num">{formatNumber(shown.volume, { notation: 'compact', maximumFractionDigits: 2 })}</span></span>}
                  {!shown.is_closed && <Badge tone="warn" title={t('workspace.forming_help')}>{t('workspace.forming')}</Badge>}
                  {live && <Badge tone="good">{t('workspace.streaming')}</Badge>}
                </span>
              )}
              {rows.length > 0 && (
                <ul className="flex flex-wrap gap-x-4 gap-y-1" aria-label={t('workspace.indicators')}>
                  {rows.map((r) => (
                    <li key={specOf(r)} className="flex flex-wrap items-center gap-x-1.5">
                      <span>{label(specOf(r))}</span>
                      {r.reason ? <span>({code('reason', r.reason)})</span> : styles.filter((s) => s.row === r).map((s) => (
                        <span key={s.key} className="inline-flex items-center gap-1">
                          <span aria-hidden className="inline-block h-0 w-3 border-t-2" style={{ borderColor: `var(${s.color})`, borderStyle: s.dashed ? 'dashed' : 'solid' }} />
                          {Object.keys(r.outputs).length > 1 && s.output !== 'line' && <span>{code('ind_output', s.output)}</span>}
                          <span className="num text-ink">{at < 0 || r.outputs[s.output]![at] == null ? '—' : r.pane === 'price' ? formatPrice(r.outputs[s.output]![at]) : formatNumber(r.outputs[s.output]![at], { maximumFractionDigits: 2, notation: Math.abs(r.outputs[s.output]![at]!) >= 1e6 ? 'compact' : 'standard' })}</span>
                        </span>
                      ))}
                    </li>
                  ))}
                </ul>
              )}
              {showProfile && profile.data && <span>{profile.data.profile ? t('workspace.profile_note', { poc: formatPrice(profile.data.profile.point_of_control), low: formatPrice(profile.data.profile.value_low), high: formatPrice(profile.data.profile.value_high) }) : code('reason', profile.data.reason)}</span>}
            </figcaption>
            {table ? (
              <div className="overflow-y-auto" style={{ maxHeight: height }}>
                <Table caption={title} rows={bars.map((b, i) => ({ ...b, i })).reverse().slice(0, 200)} id={(b) => b.ts} columns={[
                  { head: t('chart.time'), cell: (b) => <span className="whitespace-nowrap">{barDate(b.ts)}{!b.is_closed && ` · ${t('workspace.forming')}`}</span> },
                  ...(reference ? [] : (['open', 'high', 'low'] as const).map((k) => ({ head: t(`chart.${k}` as Key), end: true, cell: (b: Candle) => <span className="num">{formatPrice(b[k])}</span> }))),
                  { head: t('chart.close'), end: true, cell: (b) => <span className="num">{formatPrice(b.close)}</span> },
                  ...styles.map((s) => ({ head: `${label(specOf(s.row))}${Object.keys(s.row.outputs).length > 1 ? ` ${code('ind_output', s.output)}` : ''}`, end: true, cell: (b: Candle) => { const v = s.row.outputs[s.output]![position.get(Date.parse(b.ts)) ?? -1]; return <span className="num">{s.row.pane === 'price' ? formatPrice(v) : formatNumber(v, { maximumFractionDigits: 2 })}</span> } })),
                ]} />
              </div>
            ) : (
              <div ref={box} role="group" aria-label={title} dir="ltr" onPointerDownCapture={grab} onPointerMoveCapture={pull} onPointerUp={release} onPointerCancel={release} className={clsx('overflow-hidden', tool && 'cursor-crosshair')} style={{ height: height + new Set(rows.filter((r) => r.pane === 'own' && !r.reason).map(specOf)).size * 110 }} />
            )}
            {c.fallback && <p className="text-xs text-brass">{t('workspace.fallback', { source: code('fact_source', c.source) })}</p>}
          </>
        )}
      </Load>
      <IndicatorDialog open={dialog === 'indicators'} onClose={() => setDialog(null)} value={config.indicators} onChange={(indicators) => set({ indicators })} />
      {tools && <DrawingDialog key={`${id}-${dialog}`} open={dialog === 'drawings'} onClose={() => setDialog(null)} instrument={instrument} drawings={(saved.data ?? []) as unknown as Drawing[]} last={last} />}
      <Dialog title={code('drawing', 'note')} open={tool === 'note' && points.length === 1} onClose={() => { if (tool === 'note') { setTool(null); setPoints([]) } }}>
        <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); drawDone.mutate({ path: `/charts/drawings/${id}`, body: { kind: 'note', points, text: note, color: 'accent' } }); setNote(''); setTool(null); setPoints([]) }}>
          <Field label={t('workspace.text')}><Input required maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
          <Button type="submit">{t('common.save')}</Button>
        </form>
      </Dialog>
    </figure>
  )
}
