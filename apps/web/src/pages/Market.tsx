import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router'
import { useApi, useSave, type S } from '@/api/client'
import type { Instrument, Regime } from '@/api/types'
import { PriceChart } from '@/charts/PriceChart'
import { useT } from '@/i18n'
import { formatNumber, formatPercent, formatPrice, useDate } from '@/i18n/format'
import { Badge, Button, Card, ConfirmButton, Dialog, ErrorNote, Field, Input, LinkButton, Load, N, Num, Page, Scale, Select, Stat, Stats, toast } from '@/ui'
import { asOptions, CURRENCIES, Freshness, InstrumentSelect, TIMEFRAMES, useInstruments } from './shared'

function RegimePanel({ instrument, timeframe }: { instrument: Instrument; timeframe: string }) {
  const { t, code } = useT()
  const date = useDate()
  const { list } = useInstruments()
  const benchmark = list.find((i) => i.asset_class === instrument.asset_class && i.id !== instrument.id && i.source_id === instrument.source_id && ['BTC-USD', 'ETH-USD', 'EURUSD', 'SP500', 'SPY'].includes(i.symbol))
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

export function Market() {
  const { t, code } = useT()
  const date = useDate()
  const [params, setParams] = useSearchParams()
  const { list, byId, q } = useInstruments()
  const [adding, setAdding] = useState(false)
  const instrument = byId.get(params.get('i') ?? '') ?? list.find((i) => i.symbol === 'BTC-USD')
  const timeframe = params.get('tf') ?? '1d'
  const set = (k: string, v: string) => setParams((p) => { p.set(k, v); return p }, { replace: true })
  const id = instrument?.source_id ? instrument.id : null
  const quote = useApi<S['QuoteOut']>(id && `/market/${id}/quote`, { refetchInterval: 15_000 })
  const candles = useApi<S['CandlesOut']>(id && `/market/${id}/candles?timeframe=${timeframe}&limit=400`, { refetchInterval: 60_000 })
  const sources = useApi<S['SourceOut'][]>('/market/sources')
  const source = sources.data?.find((s) => s.id === instrument?.source_id)
  const remove = useSave(['/instruments'], () => setParams({}))
  const bars = useMemo(() => candles.data?.candles ?? [], [candles.data])
  return (
    <Page title={t('nav.market')} intro={t('market.intro')} actions={<><Button variant="secondary" onClick={() => setAdding(true)}>{t('market.add')}</Button>{instrument && <LinkButton to={`/decisions/new?i=${instrument.id}`}>{t('decisions.new')}</LinkButton>}</>}>
      <Load q={q}>
        {() => instrument && (
          <>
            <div className="flex flex-wrap items-end gap-3">
              <div className="w-full sm:w-80"><InstrumentSelect value={instrument.id} onChange={(v) => set('i', v)} /></div>
              <div role="group" aria-label={t('common.timeframe')} className="flex rounded-md border border-line-strong bg-surface p-0.5">
                {TIMEFRAMES.map((x) => <button key={x} type="button" aria-pressed={x === timeframe} onClick={() => set('tf', x)} className={`num min-h-9 rounded px-2.5 text-xs ${x === timeframe ? 'bg-primary text-inverse' : 'hover:bg-raised'}`}>{x}</button>)}
              </div>
              {instrument.is_custom && <ConfirmButton label={t('common.delete')} title={t('market.delete_title')} body={t('market.delete_body', { symbol: instrument.symbol })} onConfirm={() => remove.mutate({ method: 'DELETE', path: `/instruments/${instrument.id}` })} />}
            </div>
            <ErrorNote error={remove.error} />
            <Card>
              {!instrument.source_id ? <p className="text-sm">{t('market.no_data', { symbol: instrument.symbol })}</p> : (
                <div className="grid gap-4">
                  <Load q={quote}>
                    {(x) => (
                      <div className="flex flex-wrap items-end justify-between gap-4">
                        <div>
                          <p className="text-sm text-muted">{instrument.name}</p>
                          <p className="flex flex-wrap items-baseline gap-2"><span className="num text-3xl font-semibold">{formatPrice(x.last)}</span><span className="text-sm text-muted">{instrument.quote_currency}</span> <Freshness value={x.freshness} />{x.market_open === false && <Badge>{t('market.closed')}</Badge>}</p>
                          <p className="text-xs text-muted">{x.source} · {date(x.provider_ts)}{x.error && ` · ${t('market.provider_error')}`}</p>
                        </div>
                        <div className="min-w-80 max-sm:min-w-0"><Stats>
                          <Stat label={t('market.bid')}><N>{formatPrice(x.bid)}</N></Stat>
                          <Stat label={t('market.ask')}><N>{formatPrice(x.ask)}</N></Stat>
                          <Stat label={t('market.volume')}><N>{formatNumber(x.volume_24h, { maximumFractionDigits: 0 })}</N></Stat>
                        </Stats></div>
                      </div>
                    )}
                  </Load>
                  <Load q={candles}>
                    {(c) => (
                      <>
                        <PriceChart bars={bars} line={c.price_kind === 'reference'} label={t('market.chart', { symbol: instrument.symbol, timeframe })} />
                        <p className="flex flex-wrap items-center gap-2 text-xs text-muted">
                          <Freshness value={c.freshness} />
                          {c.price_kind === 'reference' && <span>{t('market.reference_note')}</span>}
                          {c.missing_bars > 0 && <span>{t('market.gaps', { missing: c.missing_bars, expected: c.expected_bars })}</span>}
                          {source && <a className="underline" href={source.terms_url} target="_blank" rel="noreferrer">{t('market.data_by', { name: source.attribution })}</a>}
                        </p>
                      </>
                    )}
                  </Load>
                </div>
              )}
            </Card>
            {instrument.source_id && <RegimePanel instrument={instrument} timeframe={timeframe} />}
            <Card title={t('market.contract')}>
              <Stats>
                <Stat label={t('common.type')}>{code('asset', instrument.asset_class)}</Stat>
                <Stat label={t('market.exchange')}>{instrument.exchange_name}</Stat>
                <Stat label={t('market.multiplier')}><N>{formatNumber(instrument.multiplier)}</N></Stat>
                <Stat label={t('market.tick')}><N>{formatNumber(instrument.tick_size, { maximumFractionDigits: 12 })}</N></Stat>
                <Stat label={t('market.step')}><N>{formatNumber(instrument.quantity_step, { maximumFractionDigits: 12 })}</N></Stat>
                <Stat label={t('market.min_notional')}><N>{formatNumber(instrument.min_notional)}</N></Stat>
              </Stats>
              <p className="mt-3 text-xs text-muted">{instrument.spec_verified_at ? t('market.spec_verified', { at: date(instrument.spec_verified_at, false) }) : t('market.spec_static')}</p>
            </Card>
          </>
        )}
      </Load>
      <CustomInstrument open={adding} onClose={() => setAdding(false)} />
    </Page>
  )
}
