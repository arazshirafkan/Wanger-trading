import { useState } from 'react'
import { useApi, useSave } from '@/api/client'
import type { RiskAnalytics } from '@/api/types'
import { useT } from '@/i18n'
import { formatMoney, formatNumber, formatPercent, formatPrice, useDate } from '@/i18n/format'
import { Button, Card, ErrorNote, Field, Load, N, Notice, Num, Scale, Select, Stat, Stats, Table } from '@/ui'
import { asOptions, CURRENCIES, Freshness, InstrumentSelect, TimeframeSelect, useProfiles } from './shared'

/** Value and expected loss in the tail, volatility and what causes it, for the holdings of today. */
export function RiskAnalyticsCard({ scope }: { scope: string }) {
  const { t, code } = useT()
  const date = useDate()
  const [days, setDays] = useState('365')
  const [benchmark, setBenchmark] = useState('')
  const q = useApi<RiskAnalytics>(`/risk/analytics/${scope}?days=${days}${benchmark ? `&benchmark_id=${benchmark}` : ''}`)
  return (
    <Card title={t('var.title')} note={t('var.note')} actions={<><Select aria-label={t('var.window')} className="!w-auto" value={days} onChange={setDays} options={(['90', '180', '365', '730'] as const).map((d) => [d, t('var.days', { n: d })] as const)} /></>}>
      <Load q={q}>
        {(a) => a.status !== 'ok' ? <Notice tone={a.status === 'no_positions' ? 'info' : 'warn'}>{code('var_status', a.status, { list: a.missing?.join(', ') })}</Notice> : (
          <div className="grid gap-5">
            <Stats>
              <Stat label={t('var.annual_volatility')} note={t('var.daily', { value: formatPercent(a.daily_volatility) })}><N>{formatPercent(a.annual_volatility, 1)}</N></Stat>
              <Stat label={t('var.max_drawdown')}><N>{formatPercent(a.max_drawdown, 1)}</N></Stat>
              <Stat label={t('var.worst_day')}><N>{formatPercent(a.worst_day, 1, true)}</N></Stat>
              <Stat label={t('var.best_day')}><N>{formatPercent(a.best_day, 1, true)}</N></Stat>
              <Stat label={t('var.average_correlation')} note={a.diversification_ratio !== null && t('var.diversification', { value: formatNumber(a.diversification_ratio, { maximumFractionDigits: 2 }) })}><N>{formatNumber(a.average_correlation, { maximumFractionDigits: 2 })}</N></Stat>
              {a.benchmark && <Stat label={`Beta · ${a.benchmark.symbol}`} note={t('var.correlation', { value: formatNumber(a.benchmark.correlation, { maximumFractionDigits: 2 }) })}><N>{formatNumber(a.benchmark.beta, { maximumFractionDigits: 2 })}</N></Stat>}
            </Stats>
            <div>
              <h3 className="mb-1 text-sm font-medium">{t('var.tail')}</h3>
              <p className="prose-w mb-2 text-xs text-muted">{t('var.tail_note')}</p>
              <Table caption={t('var.tail')} rows={a.tail} id={(x) => `${x.confidence}/${x.horizon_days}`} columns={[
                { head: t('var.confidence'), cell: (x) => <N>{formatPercent(x.confidence, 0)}</N> },
                { head: t('var.horizon'), cell: (x) => (x.horizon_days === 1 ? t('var.day') : t('var.days', { n: x.horizon_days })) },
                ...(['historical_var', 'historical_cvar', 'parametric_var', 'parametric_cvar'] as const).map((k) => ({ head: code('var', k), end: true, cell: (x: RiskAnalytics['tail'][number]) => (x[k] === null ? <span className="text-xs text-muted">{t('var.too_few')}</span> : <span className="whitespace-nowrap"><N>{formatPercent(x[k])}</N><span className="num block text-xs text-muted">{formatMoney(x[`${k}_amount`], a.currency)}</span></span>) })),
              ]} />
            </div>
            <div>
              <h3 className="mb-1 text-sm font-medium">{t('var.contribution')}</h3>
              <p className="prose-w mb-2 text-xs text-muted">{t('var.contribution_note')}</p>
              <Table caption={t('var.contribution')} rows={a.holdings} id={(h) => h.symbol} columns={[
                { head: t('common.instrument'), cell: (h) => <N>{h.symbol}</N> },
                { head: t('var.weight'), end: true, cell: (h) => <N>{formatPercent(h.weight, 1)}</N> },
                { head: t('var.risk_share'), end: true, cell: (h) => <N>{formatPercent(h.risk_share, 1)}</N> },
                { head: '', cell: (h) => <span className="block w-32"><Scale value={Math.max(h.risk_share, 0)} label={`${h.symbol}: ${formatPercent(h.risk_share, 1)}`} /></span> },
                { head: t('var.own_volatility'), end: true, cell: (h) => <N>{formatPercent(h.annual_volatility, 0)}</N> },
              ]} />
            </div>
            <details className="text-sm">
              <summary className="cursor-pointer font-medium">{t('var.method')}</summary>
              <div className="mt-3 grid gap-3">
                <div className="sm:w-72"><InstrumentSelect label={t('var.benchmark')} optional={t('var.benchmark_auto')} value={benchmark} onChange={setBenchmark} only={(i) => !!i.source_id} /></div>
                <p className="text-muted">{t('var.window_note', { n: a.observations, from: date(a.window?.from, false), to: date(a.window?.to, false) })}</p>
                <ul className="prose-w list-disc ps-5 text-muted">{a.limitations.map((l) => <li key={l}>{code('var_limit', l, { list: a.foreign_currencies.join(', ') })}</li>)}</ul>
              </div>
            </details>
          </div>
        )}
      </Load>
    </Card>
  )
}

const DIRECTIONS = (code: (g: string, v: string) => string) => (['long', 'short'] as const).map((d) => [d, code('side', d)] as const)

export function MarginCard() {
  const { t, code } = useT()
  const profile = useProfiles().data?.find((p) => p.is_default)
  const [f, setF] = useState({ direction: 'long', entry_price: '', notional: '', leverage: '5', maintenance: '0.5', stop_loss: '', currency: '' })
  const currency = f.currency || (profile?.currency ?? 'USD')
  const calc = useSave<{ currency: string; margin: { initial_margin: string; maintenance_margin: string; liquidation_price: string | null; distance: string | null; stop_before_liquidation: boolean | null }; assumptions: string[] }>([])
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v })
  const m = calc.data?.margin
  return (
    <Card title={t('margin.title')} note={t('margin.note')}>
      <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); calc.mutate({ path: '/risk/margin', body: { direction: f.direction, entry_price: f.entry_price, notional: f.notional, leverage: f.leverage, maintenance_rate: String(Number(f.maintenance) / 100), stop_loss: f.stop_loss || null, currency } }) }}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={t('common.direction')}><Select value={f.direction} onChange={set('direction')} options={DIRECTIONS(code)} /></Field>
          <Field label={t('decisions.entry')}><Num required value={f.entry_price} onChange={set('entry_price')} /></Field>
          <Field label={t('decisions.notional')}><Num required value={f.notional} onChange={set('notional')} /></Field>
          <Field label={t('common.currency')}><Select value={currency} onChange={set('currency')} options={asOptions(CURRENCIES)} /></Field>
          <Field label={t('decisions.leverage')}><Num required value={f.leverage} onChange={set('leverage')} /></Field>
          <Field label={t('margin.maintenance')}><Num required value={f.maintenance} onChange={set('maintenance')} /></Field>
          <Field label={t('decisions.stop')} hint={t('common.optional')}><Num value={f.stop_loss} onChange={set('stop_loss')} /></Field>
        </div>
        <ErrorNote error={calc.error} />
        <div><Button type="submit" busy={calc.isPending}>{t('decisions.calculate')}</Button></div>
      </form>
      {m && calc.data && (
        <div role="status" className="mt-4 grid gap-3 border-t border-line pt-4">
          <Stats>
            <Stat label={t('margin.initial')}><N>{formatMoney(m.initial_margin, calc.data.currency)}</N></Stat>
            <Stat label={t('margin.liquidation')} note={m.distance && t('margin.distance', { value: formatPercent(m.distance, 1) })}><N>{m.liquidation_price === null ? '—' : formatPrice(m.liquidation_price)}</N></Stat>
          </Stats>
          {m.stop_before_liquidation !== null && <Notice tone={m.stop_before_liquidation ? 'good' : 'bad'}>{t(m.stop_before_liquidation ? 'margin.stop_first' : 'margin.stop_late')}</Notice>}
          <ul className="list-disc ps-5 text-xs text-muted">{calc.data.assumptions.map((a) => <li key={a}>{code('assumption', a)}</li>)}</ul>
        </div>
      )}
    </Card>
  )
}

interface VolatilityResult { atr: string; atr_fraction: string; stop_loss: string; quote_currency: string; timeframe: string; last_bar: string; source: string; freshness: string; single_daily_price: boolean; target: { annual_volatility: number; notional: string; quantity: string; leverage: string; currency: string; below_minimum: boolean } | null }
export function VolatilityCard() {
  const { t, code } = useT()
  const date = useDate()
  const profile = useProfiles().data?.find((p) => p.is_default)
  const [f, setF] = useState({ instrument_id: '', timeframe: '1d', direction: 'long', entry_price: '', multiple: '2', target: '15', equity: '' })
  const equity = f.equity || (profile?.account_equity ?? '')
  const currency = profile?.currency ?? 'USD'
  const calc = useSave<VolatilityResult>([])
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v })
  const r = calc.data
  return (
    <Card title={t('vol.title')} note={t('vol.note')}>
      <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); calc.mutate({ path: '/risk/volatility', body: { instrument_id: f.instrument_id, timeframe: f.timeframe, direction: f.direction, entry_price: f.entry_price, multiple: f.multiple, ...(equity && f.target ? { equity, currency, target_volatility: String(Number(f.target) / 100) } : {}) } }) }}>
        <div className="grid gap-3 sm:grid-cols-2">
          <InstrumentSelect value={f.instrument_id} onChange={set('instrument_id')} only={(i) => !!i.source_id} />
          <TimeframeSelect value={f.timeframe} onChange={set('timeframe')} />
          <Field label={t('common.direction')}><Select value={f.direction} onChange={set('direction')} options={DIRECTIONS(code)} /></Field>
          <Field label={t('decisions.entry')}><Num required value={f.entry_price} onChange={set('entry_price')} /></Field>
          <Field label={t('vol.multiple')}><Num required value={f.multiple} onChange={set('multiple')} /></Field>
          <Field label={t('vol.target')} hint={t('common.optional')}><Num value={f.target} onChange={set('target')} /></Field>
          <Field label={`${t('risk.equity')} (${currency})`} hint={t('common.optional')}><Num value={equity} onChange={set('equity')} /></Field>
        </div>
        <ErrorNote error={calc.error} />
        <div><Button type="submit" busy={calc.isPending}>{t('decisions.calculate')}</Button></div>
      </form>
      {r && (
        <div role="status" className="mt-4 grid gap-3 border-t border-line pt-4">
          <Stats>
            <Stat label="ATR" note={formatPercent(r.atr_fraction, 1)}><N>{formatPrice(r.atr)} {r.quote_currency}</N></Stat>
            <Stat label={t('vol.stop')}><N>{formatPrice(r.stop_loss)}</N></Stat>
            {r.target && <Stat label={t('vol.position')} note={`${formatNumber(r.target.quantity)} · ${formatNumber(r.target.leverage, { maximumFractionDigits: 2 })}×`}><N>{formatMoney(r.target.notional, r.target.currency)}</N></Stat>}
            {r.target && <Stat label={t('vol.measured')}><N>{formatPercent(r.target.annual_volatility, 0)}</N></Stat>}
          </Stats>
          {r.target?.below_minimum && <Notice tone="warn">{t('vol.below_minimum')}</Notice>}
          <p className="text-xs text-muted">{code('fact_source', r.source)} · {date(r.last_bar)} · {code('timeframe', r.timeframe)} <Freshness value={r.freshness} />{r.single_daily_price && ` ${t('vol.single_price')}`}</p>
        </div>
      )}
    </Card>
  )
}
