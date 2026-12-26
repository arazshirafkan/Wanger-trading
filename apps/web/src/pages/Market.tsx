import { BellPlus, Star } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { useApi, useSave, type S } from '@/api/client'
import type { Instrument, Regime, Watchlist } from '@/api/types'
import { AssetChart, DEFAULT_PANE, type PaneConfig, type Zone } from '@/charts/AssetChart'
import { useTick } from '@/api/live'
import { useT } from '@/i18n'
import { formatNumber, formatPercent, formatPrice, useDate } from '@/i18n/format'
import { Badge, Button, Card, ConfirmButton, Dialog, ErrorNote, Field, IconButton, Input, LinkButton, Load, N, Notice, Num, Page, Scale, Select, Stat, Stats, Tabs, toast } from '@/ui'
import { AnalysisPanel, QualityPanel, useAnalysis, useBenchmark } from './Analysis'
import { asOptions, CURRENCIES, Freshness, InstrumentSelect, useInstruments } from './shared'

function RegimePanel({ instrument, timeframe }: { instrument: Instrument; timeframe: string }) {
  const { t, code } = useT()
  const date = useDate()
  const benchmark = useBenchmark(instrument)
  const q = useApi<Regime>(`/regime/${instrument.id}?timeframe=${timeframe}${benchmark ? `&benchmark_id=${benchmark.id}` : ''}`)
  return (
    <Card title={t('regime.title')} note={t('regime.note')}>
      <Load q={q}>
        {(r) => (
          <div className="grid gap-4">
            <dl className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              {(['trend', 'volatility', 'liquidity', 'correlation'] as const).map((k) => {
                const part = r[k]
                return (
                  <div key={k} className="min-w-0">
                    <dt className="text-xs text-muted">{code('regime_part', k)}{k === 'correlation' && r.benchmark && <> · <N>{r.benchmark}</N></>}</dt>
                    <dd className="font-semibold">{part ? code('regime', part.label) : <span className="font-normal text-muted">{t('regime.not_available')}</span>}</dd>
                    {part && (
                      <dd className="mt-1 text-xs text-muted">
                        <Scale value={part.confidence} label={t('regime.confidence', { value: formatPercent(part.confidence, 0) })} />
                        <span>{t('regime.confidence', { value: formatPercent(part.confidence, 0) })}</span>
                        <ul className="mt-1">{Object.entries(part.evidence).map(([e, v]) => <li key={e} className="flex justify-between gap-2"><span>{code('evidence', e)}</span><N>{formatNumber(v, { maximumFractionDigits: 3 })}</N></li>)}</ul>
                      </dd>
                    )}
                  </div>
                )
              })}
            </dl>
            <p className="text-xs text-muted">{t('regime.method', { bars: r.bars, from: date(r.range_start, false), to: date(r.range_end, false), model: r.model_version })} {r.limitations.map((l) => code('limitation', l)).join(' ')}</p>
          </div>
        )}
      </Load>
    </Card>
  )
}

function CustomInstrument({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t, code } = useT()
  const sources = useApi<S['SourceOut'][]>('/market/sources')
  const [f, setF] = useState({ source_id: '', source_symbol: '', symbol: '', name: '', asset_class: 'stock', quote_currency: 'USD', multiplier: '1', tick_size: '0.01', quantity_step: '1' })
  const save = useSave<Instrument>(['/instruments'], () => { toast(t('market.added')); onClose() })
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v })
  const linked = f.source_id !== ''
  return (
    <Dialog title={t('market.add')} open={open} onClose={onClose}>
      <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); save.mutate({ path: '/instruments', body: linked ? { source_id: f.source_id, source_symbol: f.source_symbol } : { symbol: f.symbol, name: f.name || f.symbol, asset_class: f.asset_class, quote_currency: f.quote_currency, multiplier: f.multiplier, tick_size: f.tick_size, quantity_step: f.quantity_step } }) }}>
        <Field label={t('market.source')} hint={linked ? t('market.linked_hint') : t('market.unlinked_hint')}>
          <Select value={f.source_id} onChange={set('source_id')} options={[['', t('market.no_source')], ...(sources.data ?? []).filter((s) => s.configured && s.id !== 'fred').map((s) => [s.id, s.name] as const)]} />
        </Field>
        {linked ? <Field label={t('market.source_symbol')} hint="SOL-USD, EURGBP, AAPL"><Input required dir="ltr" value={f.source_symbol} onChange={(e) => set('source_symbol')(e.target.value)} /></Field> : (
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label={t('common.symbol')}><Input required dir="ltr" value={f.symbol} onChange={(e) => set('symbol')(e.target.value)} /></Field>
            <Field label={t('common.name')}><Input value={f.name} onChange={(e) => set('name')(e.target.value)} /></Field>
            <Field label={t('common.type')}><Select value={f.asset_class} onChange={set('asset_class')} options={(['crypto', 'forex', 'stock', 'etf', 'index', 'commodity', 'future'] as const).map((a) => [a, code('asset', a)] as const)} /></Field>
            <Field label={t('common.currency')}><Select value={f.quote_currency} onChange={set('quote_currency')} options={asOptions(CURRENCIES)} /></Field>
            <Field label={t('market.multiplier')}><Num required value={f.multiplier} onChange={set('multiplier')} /></Field>
            <Field label={t('market.tick')}><Num required value={f.tick_size} onChange={set('tick_size')} /></Field>
            <Field label={t('market.step')}><Num required value={f.quantity_step} onChange={set('quantity_step')} /></Field>
          </div>
        )}
        <ErrorNote error={save.error} />
        <Button type="submit" busy={save.isPending}>{t('common.save')}</Button>
      </form>
    </Dialog>
  )
}

/** Star for the favourites list, which exists as soon as something is in it. */
export function Favourite({ id, symbol }: { id: string; symbol: string }) {
  const { t } = useT()
  const lists = useApi<Watchlist[]>('/watchlists')
  const on = !!lists.data?.find((w) => w.is_favourites)?.items.some((i) => i.instrument_id === id)
  const save = useSave(['/watchlists'])
  return <IconButton label={t(on ? 'watch.unfavourite' : 'watch.favourite', { symbol })} aria-pressed={on} disabled={!lists.data || save.isPending} onClick={() => save.mutate({ method: on ? 'DELETE' : 'PUT', path: `/watchlists/favourites/${id}` })}><Star size={18} className={on ? 'fill-[var(--brass)] text-brass' : ''} /></IconButton>
}

function QuoteHeader({ instrument }: { instrument: Instrument }) {
  const { t, code } = useT()
  const date = useDate()
  const quote = useApi<S['QuoteOut']>(`/market/${instrument.id}/quote`, { refetchInterval: 15_000 })
  const tick = useTick(instrument.id)
  return (
    <Load q={quote}>
      {(x) => {
        // The stream only replaces a quote of the same venue, and only with a newer trade.
        const live = tick && tick.source === x.source && tick.ts > new Date(x.provider_ts).toISOString() ? tick : null
        return (
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <p className="flex items-center gap-1 text-sm text-muted">{instrument.name} <Favourite id={instrument.id} symbol={instrument.symbol} /></p>
              <p className="flex flex-wrap items-baseline gap-2"><span className="num text-4xl font-semibold tracking-tight">{formatPrice(live?.last ?? x.last)}</span><span className="text-sm text-muted">{instrument.quote_currency}</span> <Freshness value={live ? 'live' : x.freshness} />{x.market_open === false && <Badge>{t('market.closed')}</Badge>}</p>
              <p className="text-xs text-muted">{code('fact_source', x.source)} · {date(live?.ts ?? x.provider_ts)}{x.error && ` · ${t('market.provider_error')}`}</p>
            </div>
            <div className="min-w-80 max-sm:min-w-0"><Stats>
              <Stat label={t('market.bid')}><N>{formatPrice(live?.bid ?? x.bid)}</N></Stat>
              <Stat label={t('market.ask')}><N>{formatPrice(live?.ask ?? x.ask)}</N></Stat>
              <Stat label={t('market.volume')}><N>{formatNumber(x.volume_24h, { maximumFractionDigits: 0 })}</N></Stat>
            </Stats></div>
            {x.fallback && <Notice tone="warn">{t('workspace.fallback', { source: x.source })}</Notice>}
          </div>
        )
      }}
    </Load>
  )
}

const TABS = ['analysis', 'regime', 'quality', 'contract'] as const
type Tab = (typeof TABS)[number]

export function Market() {
  const { t, code } = useT()
  const date = useDate()
  const [params, setParams] = useSearchParams()
  const { list, byId, q } = useInstruments()
  const [adding, setAdding] = useState(false)
  const instrument = byId.get(params.get('i') ?? '') ?? list.find((i) => i.symbol === 'BTC-USD') ?? list[0]
  const [pane, setPane] = useState<PaneConfig>(DEFAULT_PANE)
  const config = useMemo(() => ({ ...pane, timeframe: params.get('tf') ?? pane.timeframe }), [pane, params])
  const tab: Tab = TABS.find((x) => x === params.get('tab')) ?? 'analysis'
  const set = (k: string, v: string) => setParams((p) => { p.set(k, v); return p }, { replace: true })
  const sources = useApi<S['SourceOut'][]>('/market/sources')
  const source = sources.data?.find((s) => s.id === instrument?.source_id)
  const remove = useSave(['/instruments'], () => setParams({}))
  const analysis = useAnalysis(instrument, config.timeframe)
  const zones = useMemo<Zone[] | undefined>(() => (analysis.data?.status === 'ok' ? [...analysis.data.supports.slice(0, 3).map((l) => ({ price: l.price, kind: 'support' as const })), ...analysis.data.resistances.slice(0, 3).map((l) => ({ price: l.price, kind: 'resistance' as const }))] : undefined), [analysis.data])
  return (
    <Page title={t('nav.market')} intro={t('market.intro')} actions={<><Button variant="secondary" onClick={() => setAdding(true)}>{t('market.add')}</Button>{instrument && <LinkButton to={`/decisions/new?i=${instrument.id}`}>{t('decisions.new')}</LinkButton>}</>}>
      <Load q={q}>
        {() => instrument && (
          <>
            <div className="flex flex-wrap items-end gap-3">
              <div className="w-full sm:w-80"><InstrumentSelect value={instrument.id} onChange={(v) => set('i', v)} /></div>
              {instrument.source_id && <Link to={`/alerts?i=${instrument.id}`} className="inline-flex min-h-10 items-center gap-2 rounded-md px-3 text-sm hover:bg-raised"><BellPlus size={16} aria-hidden /> {t('alerts.new')}</Link>}
              {instrument.source_id && <Link to={`/research?w=market_research&i=${instrument.id}`} className="inline-flex min-h-10 items-center rounded-md px-3 text-sm hover:bg-raised">{t('research.about')}</Link>}
              {instrument.is_custom && <ConfirmButton label={t('common.delete')} title={t('market.delete_title')} body={t('market.delete_body', { symbol: instrument.symbol })} onConfirm={() => remove.mutate({ method: 'DELETE', path: `/instruments/${instrument.id}` })} />}
            </div>
            <ErrorNote error={remove.error} />
            <Card>
              {!instrument.source_id ? <p className="text-sm">{t('market.no_data', { symbol: instrument.symbol })}</p> : (
                <div className="grid gap-5">
                  <QuoteHeader key={instrument.id} instrument={instrument} />
                  <AssetChart key={`c${instrument.id}`} instrument={instrument} config={config} zones={zones} onConfig={(c) => { setPane(c); if (c.timeframe !== config.timeframe) set('tf', c.timeframe) }} />
                  {source && <p className="text-xs text-muted"><a className="underline" href={source.terms_url} target="_blank" rel="noreferrer">{t('market.data_by', { name: source.attribution })}</a></p>}
                </div>
              )}
            </Card>
            {instrument.source_id && <Tabs label={instrument.symbol} value={tab} onChange={(x) => set('tab', x)} tabs={TABS.map((x) => [x, code('asset_tab', x)] as const)} />}
            {instrument.source_id && tab === 'analysis' && <AnalysisPanel q={analysis} />}
            {instrument.source_id && tab === 'regime' && <RegimePanel instrument={instrument} timeframe={config.timeframe} />}
            {instrument.source_id && tab === 'quality' && <QualityPanel instrument={instrument} timeframe={config.timeframe} />}
            {(tab === 'contract' || !instrument.source_id) && <Card title={t('market.contract')}>
              <Stats>
                <Stat label={t('common.type')}>{code('asset', instrument.asset_class)}</Stat>
                <Stat label={t('market.exchange')}>{instrument.exchange_name}</Stat>
                <Stat label={t('market.multiplier')}><N>{formatNumber(instrument.multiplier)}</N></Stat>
                <Stat label={t('market.tick')}><N>{formatNumber(instrument.tick_size, { maximumFractionDigits: 12 })}</N></Stat>
                <Stat label={t('market.step')}><N>{formatNumber(instrument.quantity_step, { maximumFractionDigits: 12 })}</N></Stat>
                <Stat label={t('market.min_notional')}><N>{formatNumber(instrument.min_notional)}</N></Stat>
              </Stats>
              <p className="mt-3 text-xs text-muted">{instrument.spec_verified_at ? t('market.spec_verified', { at: date(instrument.spec_verified_at, false) }) : t('market.spec_static')}</p>
            </Card>}
          </>
        )}
      </Load>
      <CustomInstrument open={adding} onClose={() => setAdding(false)} />
    </Page>
  )
}
