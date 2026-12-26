import { Pencil, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { useApi, useSave, type S } from '@/api/client'
import type { Exposure, Portfolio } from '@/api/types'
import { Correlation, LineChart } from '@/charts'
import { useT } from '@/i18n'
import { formatMoney, formatNumber, formatPercent, formatPrice, useDate } from '@/i18n/format'
import { Badge, Button, Card, ConfirmButton, Dialog, Empty, ErrorNote, Field, Input, Load, N, Notice, Num, Page, Pnl, Select, Stat, Stats, Table } from '@/ui'
import { ExposureView } from './Risk'
import { RiskAnalyticsCard } from './RiskTools'
import { asOptions, CURRENCIES, Freshness, InstrumentSelect } from './shared'

const REFRESH = ['/portfolios', '/overview', '/risk']
type Holding = S['HoldingOut']
interface Analysis {
  currency: string; complete: boolean; exposure: Exposure
  correlation: { keys: string[]; matrix: (number | null)[][]; samples: number[][]; unavailable: string[]; window_days: number }
  valuations: { ts: string; value: string }[]; hypothetical: { available: boolean; reason: string | null; points: { ts: string; value: string }[] }
}

function HoldingForm({ portfolio, holding, onDone }: { portfolio: Portfolio; holding?: Holding; onDone: () => void }) {
  const { t } = useT()
  const [f, setF] = useState({ instrument_id: holding?.instrument_id ?? '', quantity: holding?.quantity ?? '', average_price: holding?.average_price ?? '', manual_price: holding?.manual_price ?? '' })
  const save = useSave(REFRESH, onDone)
  return (
    <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); save.mutate({ method: 'PUT', path: `/portfolios/${portfolio.id}/positions`, body: { ...f, manual_price: f.manual_price || null } }) }}>
      {holding ? <p className="font-medium">{holding.symbol}</p> : <InstrumentSelect value={f.instrument_id} onChange={(v) => setF({ ...f, instrument_id: v })} />}
      <Field label={t('common.quantity')} hint={t('portfolio.short_hint')}><Num required value={f.quantity} onChange={(v) => setF({ ...f, quantity: v })} /></Field>
      <Field label={t('portfolio.average')}><Num required value={f.average_price} onChange={(v) => setF({ ...f, average_price: v })} /></Field>
      <Field label={t('portfolio.manual')} hint={t('portfolio.manual_hint')}><Num value={f.manual_price} onChange={(v) => setF({ ...f, manual_price: v })} /></Field>
      <ErrorNote error={save.error} />
      <Button type="submit" busy={save.isPending}>{t('common.save')}</Button>
    </form>
  )
}

interface Plan {
  currency: string; value: string; turnover: string; turnover_fraction: string; estimated_fees: string; cash_before: string; cash_after: string; missing: string[]
  rows: { instrument_id: string; symbol: string; current_weight: string; target_weight: string; weight_after: string; quantity_change: string; value_change: string; price: string }[]
  before: Record<'annual_volatility' | 'var_95' | 'max_drawdown', number | null> | null; after: Plan['before']
}
/** What it would take to reach other weights. Nothing is ordered. */
function Rebalance({ portfolio }: { portfolio: Portfolio }) {
  const { t, code } = useT()
  const [method, setMethod] = useState('equal')
  const [cash, setCash] = useState('0')
  const [weights, setWeights] = useState<Record<string, string>>({})
  const calc = useSave<Plan>([])
  const total = Number(portfolio.value)
  const weight = (h: Holding) => weights[h.instrument_id] ?? (total > 0 && h.market_value ? ((Number(h.market_value) / total) * 100).toFixed(1) : '0')
  const sum = portfolio.holdings.reduce((a, h) => a + Number(weight(h)), Number(cash))
  const r = calc.data
  return (
    <Card title={t('rebalance.title')} note={t('rebalance.note')}>
      <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); calc.mutate({ path: `/portfolios/${portfolio.id}/rebalance`, body: { method, cash_weight: String(Number(cash) / 100), ...(method === 'custom' ? { targets: Object.fromEntries(portfolio.holdings.map((h) => [h.instrument_id, String(Number(weight(h)) / 100)])) } : {}) } }) }}>
        <div className="flex flex-wrap items-end gap-3">
          <Field label={t('rebalance.method')} className="w-full sm:w-72"><Select value={method} onChange={(v) => { setMethod(v); calc.reset() }} options={(['equal', 'inverse_volatility', 'custom'] as const).map((m) => [m, code('rebalance', m)] as const)} /></Field>
          <Field label={t('rebalance.cash')} className="w-32"><Num required value={cash} onChange={setCash} /></Field>
          <Button type="submit" busy={calc.isPending}>{t('decisions.calculate')}</Button>
        </div>
        {method === 'custom' && <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">{portfolio.holdings.map((h) => <Field key={h.id} label={`${h.symbol} (%)`}><Num required value={weight(h)} onChange={(v) => setWeights({ ...weights, [h.instrument_id]: v })} /></Field>)}<p className={`self-end pb-2 text-sm ${Math.abs(sum - 100) > 0.01 ? 'text-down' : 'text-muted'}`}>{t('rebalance.sum', { value: formatNumber(sum, { maximumFractionDigits: 1 }) })}</p></div>}
        <ErrorNote error={calc.error} />
      </form>
      {r && (
        <div role="status" className="mt-4 grid gap-4 border-t border-line pt-4">
          <Table caption={t('rebalance.title')} rows={r.rows} id={(x) => x.instrument_id} columns={[
            { head: t('common.instrument'), cell: (x) => <N>{x.symbol}</N> },
            { head: t('rebalance.now'), end: true, cell: (x) => <N>{formatPercent(x.current_weight, 1)}</N> },
            { head: t('rebalance.target'), end: true, cell: (x) => <N>{formatPercent(x.target_weight, 1)}</N> },
            { head: t('rebalance.after'), end: true, cell: (x) => <N>{formatPercent(x.weight_after, 1)}</N> },
            { head: t('rebalance.quantity'), end: true, cell: (x) => <N>{formatNumber(x.quantity_change, { signDisplay: 'exceptZero' })}</N> },
            { head: t('rebalance.value'), end: true, cell: (x) => <N>{formatMoney(x.value_change, r.currency, true)}</N> },
          ]} />
          <Stats>
            <Stat label={t('rebalance.turnover')} note={formatPercent(r.turnover_fraction, 1)}><N>{formatMoney(r.turnover, r.currency)}</N></Stat>
            <Stat label={t('rebalance.fees')}><N>{formatMoney(r.estimated_fees, r.currency)}</N></Stat>
            <Stat label={t('rebalance.cash_after')}><N>{formatMoney(r.cash_after, r.currency)}</N></Stat>
            {r.before && r.after && <Stat label={t('var.annual_volatility')} note={t('rebalance.was', { value: formatPercent(r.before.annual_volatility, 1) })}><N>{formatPercent(r.after.annual_volatility, 1)}</N></Stat>}
            {r.before && r.after && <Stat label={t('rebalance.var')} note={t('rebalance.was', { value: formatPercent(r.before.var_95, 2) })}><N>{formatPercent(r.after.var_95, 2)}</N></Stat>}
          </Stats>
        </div>
      )}
    </Card>
  )
}

function View({ id, onDeleted }: { id: string; onDeleted: () => void }) {
  const { t } = useT()
  const date = useDate()
  const q = useApi<Portfolio>(`/portfolios/${id}`, { refetchInterval: 60_000 })
  const analysis = useApi<Analysis>(q.data?.holdings.length ? `/portfolios/${id}/analysis` : null)
  const [edit, setEdit] = useState<Holding | 'new' | null>(null)
  const [cash, setCash] = useState<string | null>(null)
  const act = useSave(REFRESH, () => setCash(null))
  const remove = useSave(REFRESH, onDeleted)
  return (
    <Load q={q}>
      {(p) => {
        const cost = Number(p.cost)
        return (
          <>
            <Card title={p.name} actions={<><Button variant="secondary" onClick={() => setEdit('new')}>{t('portfolio.add_holding')}</Button><ConfirmButton label={t('common.delete')} title={t('portfolio.delete_title')} body={t('portfolio.delete_body')} onConfirm={() => remove.mutate({ method: 'DELETE', path: `/portfolios/${id}` })} /></>}>
              {!p.complete && <div className="mb-3"><Notice tone="warn">{t('portfolio.incomplete')}</Notice></div>}
              <Stats>
                <Stat label={t('common.value')}><N>{formatMoney(p.value, p.currency)}</N></Stat>
                <Stat label={t('common.unrealised')} note={cost > 0 && p.unrealised_pnl !== null ? formatPercent(Number(p.unrealised_pnl) / cost, 1, true) : undefined}><Pnl value={p.unrealised_pnl} currency={p.currency} /></Stat>
                <Stat label={t('portfolio.cost')}><N>{formatMoney(p.cost, p.currency)}</N></Stat>
                <Stat label={t('portfolio.cash')} note={<button type="button" className="underline" onClick={() => setCash(p.cash)}>{t('common.edit')}</button>}><N>{formatMoney(p.cash, p.currency)}</N></Stat>
              </Stats>
              {cash !== null && <form className="mt-3 flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); act.mutate({ method: 'PATCH', path: `/portfolios/${id}`, body: { cash } }) }}><Field label={t('portfolio.cash')}><Num required value={cash} onChange={setCash} /></Field><Button type="submit" busy={act.isPending}>{t('common.save')}</Button></form>}
              <div className="mt-4">
                {p.holdings.length === 0 ? <Empty title={t('portfolio.no_holdings')} action={<Button onClick={() => setEdit('new')}>{t('portfolio.add_holding')}</Button>} /> : (
                  <Table caption={t('portfolio.holdings')} rows={p.holdings} id={(h) => h.id} columns={[
                    { head: t('common.instrument'), cell: (h) => <><N>{h.symbol}</N><div className="text-xs text-muted">{h.name}</div></> },
                    { head: t('common.quantity'), end: true, cell: (h) => <N>{formatNumber(h.quantity)}</N> },
                    { head: t('portfolio.average'), end: true, cell: (h) => <N>{formatPrice(h.average_price)}</N> },
                    { head: t('common.price'), end: true, cell: (h) => <span title={date(h.price_at)}>{h.price ? <N>{formatPrice(h.price)}</N> : <Badge tone="warn">{t('common.price_missing')}</Badge>} <Freshness value={h.price ? h.freshness : null} /></span> },
                    { head: t('common.value'), end: true, cell: (h) => <N>{formatMoney(h.market_value, p.currency)}</N> },
                    { head: t('common.unrealised'), end: true, cell: (h) => <Pnl value={h.unrealised_pnl} currency={p.currency} /> },
                    { head: t('common.actions'), end: true, cell: (h) => <span className="flex justify-end"><button type="button" aria-label={`${t('common.edit')} ${h.symbol}`} className="grid size-10 place-items-center text-muted hover:text-ink" onClick={() => setEdit(h)}><Pencil size={16} /></button><ConfirmButton label={t('common.delete')} title={t('portfolio.remove_title')} body={h.symbol} onConfirm={() => act.mutate({ method: 'DELETE', path: `/portfolios/${id}/positions/${h.id}` })}><Trash2 size={16} /></ConfirmButton></span> },
                  ]} />
                )}
              </div>
              <ErrorNote error={act.error ?? remove.error} />
            </Card>
            {p.holdings.length > 0 && (
              <Load q={analysis}>
                {(a) => (
                  <>
                    <Card title={t('risk.exposure')}><ExposureView e={a.exposure} currency={a.currency} /></Card>
                    {a.correlation.keys.length > 1 && <Card title={t('portfolio.correlation')} note={t('portfolio.correlation_note', { n: a.correlation.window_days })}><Correlation label={t('portfolio.correlation')} {...a.correlation} />{a.correlation.unavailable.length > 0 && <p className="mt-2 text-xs text-muted">{t('portfolio.no_history', { list: a.correlation.unavailable.join(', ') })}</p>}</Card>}
                    <RiskAnalyticsCard scope={`portfolio/${id}`} />
                    <Rebalance portfolio={p} />
                    <div className="grid gap-5 xl:grid-cols-2">
                      <Card title={t('portfolio.history')} note={t('portfolio.history_note')}>{a.valuations.length < 2 ? <p className="text-sm text-muted">{t('portfolio.history_soon')}</p> : <LineChart label={t('portfolio.history')} x={a.valuations.map((v) => Date.parse(v.ts))} series={[{ name: t('common.value'), color: 'var(--c1)', points: a.valuations.map((v) => +v.value) }]} formatX={(v) => date(v, false)} formatY={(v) => formatMoney(v)} />}</Card>
                      <Card title={t('portfolio.hypothetical')} note={t('portfolio.hypothetical_note')}>{!a.hypothetical.available ? <p className="text-sm text-muted">{t('portfolio.hypothetical_missing', { what: a.hypothetical.reason ?? '' })}</p> : <LineChart label={t('portfolio.hypothetical')} x={a.hypothetical.points.map((v) => Date.parse(v.ts))} series={[{ name: t('portfolio.hypothetical_series'), color: 'var(--c2)', dashed: true, points: a.hypothetical.points.map((v) => +v.value) }]} formatX={(v) => date(v, false)} formatY={(v) => formatMoney(v)} />}</Card>
                    </div>
                  </>
                )}
              </Load>
            )}
            <Dialog title={edit === 'new' ? t('portfolio.add_holding') : t('common.edit')} open={edit !== null} onClose={() => setEdit(null)}>{edit && <HoldingForm portfolio={p} holding={edit === 'new' ? undefined : edit} onDone={() => setEdit(null)} />}</Dialog>
          </>
        )
      }}
    </Load>
  )
}

export function PortfolioPage() {
  const { t } = useT()
  const [params, setParams] = useSearchParams()
  const q = useApi<Portfolio[]>('/portfolios')
  const [adding, setAdding] = useState(false)
  const [f, setF] = useState({ name: '', currency: 'USD', cash: '0' })
  const save = useSave<Portfolio>(REFRESH, (p) => { setAdding(false); setParams({ id: p.id }) })
  const id = params.get('id') ?? q.data?.[0]?.id
  return (
    <Page title={t('nav.portfolio')} intro={t('portfolio.intro')} actions={<Button onClick={() => setAdding(true)}>{t('portfolio.create')}</Button>}>
      <Load q={q} empty={<Empty title={t('portfolio.none')} action={<Button onClick={() => setAdding(true)}>{t('portfolio.create')}</Button>}>{t('portfolio.none_body')}</Empty>}>
        {(list) => (
          <>
            {list.length > 1 && <div className="flex flex-wrap gap-2" role="group" aria-label={t('nav.portfolio')}>{list.map((p) => <Button key={p.id} variant={p.id === id ? 'primary' : 'secondary'} aria-pressed={p.id === id} onClick={() => setParams({ id: p.id })}>{p.name}</Button>)}</div>}
            {id && <View key={id} id={id} onDeleted={() => setParams({})} />}
          </>
        )}
      </Load>
      <Dialog title={t('portfolio.create')} open={adding} onClose={() => setAdding(false)}>
        <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); save.mutate({ path: '/portfolios', body: f }) }}>
          <Field label={t('common.name')}><Input required maxLength={80} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          <Field label={t('common.currency')}><Select value={f.currency} onChange={(v) => setF({ ...f, currency: v })} options={asOptions(CURRENCIES)} /></Field>
          <Field label={t('portfolio.cash')}><Num required value={f.cash} onChange={(v) => setF({ ...f, cash: v })} /></Field>
          <ErrorNote error={save.error} />
          <Button type="submit" busy={save.isPending}>{t('portfolio.create')}</Button>
        </form>
      </Dialog>
    </Page>
  )
}
