import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router'
import { useApi, useSave, type S } from '@/api/client'
import type { Account, Metrics } from '@/api/types'
import { LineChart } from '@/charts'
import { useT } from '@/i18n'
import { formatMoney, formatNumber, formatPercent, formatPrice, useDate } from '@/i18n/format'
import { Badge, Button, Card, ConfirmButton, Dialog, Empty, ErrorNote, Field, Input, Load, N, Notice, Num, Page, Pager, Pnl, Select, Stat, Stats, Table, Tabs, toast } from '@/ui'
import { asOptions, CURRENCIES, Direction, Freshness, InstrumentSelect, MetricValue, StatusBadge, TextLink, useInstruments } from './shared'

const REFRESH = ['/paper', '/overview', '/journal', '/performance', '/risk', '/decisions', '/notifications']

function AccountForm({ onDone }: { onDone: (a: Account) => void }) {
  const { t } = useT()
  const [f, setF] = useState({ name: t('paper.default_name'), currency: 'USD', initial_balance: '10000', fee: '0.1', slippage_bps: '5', participation: '10', max_leverage: '1' })
  const save = useSave<Account>(REFRESH, onDone)
  const num = (k: keyof typeof f, label: string, hint?: string) => <Field label={label} hint={hint}><Num required value={f[k]} onChange={(v) => setF({ ...f, [k]: v })} /></Field>
  return (
    <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); save.mutate({ path: '/paper/accounts', body: { name: f.name, currency: f.currency, initial_balance: f.initial_balance, fee_rate: String(Number(f.fee) / 100), slippage_bps: f.slippage_bps, participation: String(Number(f.participation) / 100), max_leverage: f.max_leverage } }) }}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t('common.name')}><Input required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <Field label={t('common.currency')}><Select value={f.currency} onChange={(v) => setF({ ...f, currency: v })} options={asOptions(CURRENCIES)} /></Field>
        {num('initial_balance', t('paper.initial'))}
        {num('fee', t('risk.fee'))}
        {num('slippage_bps', t('paper.slippage'), t('paper.slippage_hint'))}
        {num('participation', t('paper.participation'), t('paper.participation_hint'))}
        {num('max_leverage', t('risk.max_leverage'))}
      </div>
      <ErrorNote error={save.error} />
      <Button type="submit" busy={save.isPending}>{t('paper.create')}</Button>
    </form>
  )
}

function Ticket({ account }: { account: Account }) {
  const { t, code } = useT()
  const { byId } = useInstruments()
  const [f, setF] = useState({ instrument_id: '', side: 'buy', type: 'market', quantity: '', price: '', limit: '', stop_loss: '', take_profit: '' })
  const [nonce, setNonce] = useState(0)
  const key = useMemo(() => `${nonce}-${crypto.randomUUID()}`, [nonce])
  const quote = useApi<S['QuoteOut']>(byId.get(f.instrument_id)?.source_id ? `/market/${f.instrument_id}/quote` : null, { refetchInterval: 10_000 })
  const order = useSave<S['OrderOut']>(REFRESH, (o) => { toast(code('order_toast', o.status)); setNonce((n) => n + 1); setF({ ...f, quantity: '', price: '', limit: '', stop_loss: '', take_profit: '' }) })
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v })
  const submit = () => order.mutate({ path: `/paper/accounts/${account.id}/orders`, body: { instrument_id: f.instrument_id, side: f.side, type: f.type, quantity: f.quantity, client_key: key, stop_loss: f.stop_loss || null, take_profit: f.take_profit || null, ...(f.type === 'limit' ? { limit_price: f.price } : f.type === 'stop' ? { stop_price: f.price } : f.type === 'stop_limit' ? { stop_price: f.price, limit_price: f.limit } : {}) } })
  return (
    <Card title={t('paper.ticket')} note={t('paper.ticket_note')}>
      <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); submit() }}>
        <InstrumentSelect value={f.instrument_id} onChange={set('instrument_id')} only={(i) => !!i.source_id} />
        {quote.data && <p className="flex flex-wrap items-center gap-2 text-sm"><span>{t('market.bid')} <N>{formatPrice(quote.data.bid)}</N></span><span>{t('market.ask')} <N>{formatPrice(quote.data.ask)}</N></span><Freshness value={quote.data.freshness} /></p>}
        {quote.data && !quote.data.tradable && <Notice tone="warn">{t('paper.not_tradable')}</Notice>}
        <div className="grid grid-cols-2 gap-3">
          <Field label={t('common.side')}><Select value={f.side} onChange={set('side')} options={[['buy', code('side', 'buy')], ['sell', code('side', 'sell')]]} /></Field>
          <Field label={t('common.type')}><Select value={f.type} onChange={set('type')} options={(['market', 'limit', 'stop', 'stop_limit'] as const).map((x) => [x, code('order_type', x)] as const)} /></Field>
          <Field label={t('common.quantity')}><Num required value={f.quantity} onChange={set('quantity')} /></Field>
          {f.type !== 'market' && <Field label={code('order_type', f.type === 'stop_limit' ? 'stop' : f.type)}><Num required value={f.price} onChange={set('price')} /></Field>}
          {f.type === 'stop_limit' && <Field label={code('order_type', 'limit')} hint={t('paper.stop_limit_hint')}><Num required value={f.limit} onChange={set('limit')} /></Field>}
          <Field label={t('decisions.stop')} hint={t('common.optional')}><Num value={f.stop_loss} onChange={set('stop_loss')} /></Field>
          <Field label={t('journal.target')} hint={t('common.optional')}><Num value={f.take_profit} onChange={set('take_profit')} /></Field>
        </div>
        <ErrorNote error={order.error} />
        <Button type="submit" busy={order.isPending} disabled={!f.instrument_id}>{t('paper.place')}</Button>
      </form>
    </Card>
  )
}

function Activity({ account }: { account: Account }) {
  const { t, code } = useT()
  const date = useDate()
  const [tab, setTab] = useState<'orders' | 'executions' | 'ledger' | 'check'>('orders')
  const [offset, setOffset] = useState(0)
  const base = `/paper/accounts/${account.id}`
  const orders = useApi<S['Page_OrderOut_']>(tab === 'orders' ? `${base}/orders?limit=25&offset=${offset}` : null, { refetchInterval: 10_000 })
  const executions = useApi<S['backend__modules__paper_trading__router__ExecutionOut'][]>(tab === 'executions' ? `${base}/executions` : null)
  const ledger = useApi<S['LedgerOut'][]>(tab === 'ledger' ? `${base}/ledger` : null)
  const check = useApi<{ ok: boolean; checked_executions: number; issues: { code: string }[]; checked_at: string }>(tab === 'check' ? `${base}/reconciliation` : null, { staleTime: 0 })
  const cancel = useSave(REFRESH)
  const none = <p className="py-3 text-sm text-muted">{t('paper.no_activity')}</p>
  return (
    <Card>
      <Tabs label={t('paper.activity')} value={tab} onChange={setTab} tabs={[['orders', t('paper.orders')], ['executions', t('paper.executions')], ['ledger', t('paper.ledger')], ['check', t('paper.reconcile')]]} />
      <div className="pt-3">
        {tab === 'orders' && <Load q={orders} empty={(d) => d.total === 0 && none}>{(d) => <><Table caption={t('paper.orders')} rows={d.items} id={(o) => o.id} columns={[
          { head: t('common.created'), cell: (o) => <span className="whitespace-nowrap">{date(o.created_at)}</span> },
          { head: t('common.instrument'), cell: (o) => <N>{o.symbol}</N> },
          { head: t('common.side'), cell: (o) => <Direction value={o.side} /> },
          { head: t('common.type'), cell: (o) => <>{code('order_type', o.type)}{o.parent_id && <span className="text-xs text-muted"> · {t('paper.protective')}</span>}</> },
          { head: t('common.quantity'), end: true, cell: (o) => <N>{formatNumber(o.filled_quantity)} / {formatNumber(o.quantity)}</N> },
          { head: t('common.price'), end: true, cell: (o) => <N>{o.type === 'stop_limit' ? `${formatPrice(o.stop_price)} → ${formatPrice(o.limit_price)}` : formatPrice(o.limit_price ?? o.stop_price)}</N> },
          { head: t('common.status'), cell: (o) => <><StatusBadge group="order_status" value={o.status} />{o.status_reason && <div className="text-xs text-muted">{code('order_reason', o.status_reason)}</div>}</> },
          { head: t('common.actions'), end: true, cell: (o) => ['pending', 'open', 'partially_filled'].includes(o.status) && <Button variant="secondary" busy={cancel.isPending} onClick={() => cancel.mutate({ path: `${base}/orders/${o.id}/cancel` })}>{t('common.cancel')}</Button> },
        ]} /><Pager total={d.total} limit={25} offset={offset} onChange={setOffset} /></>}</Load>}
        {tab === 'executions' && <Load q={executions} empty={none}>{(rows) => <Table caption={t('paper.executions')} rows={rows} id={(x) => x.id} columns={[
          { head: t('chart.time'), cell: (x) => date(x.executed_at) }, { head: t('common.instrument'), cell: (x) => <N>{x.symbol}</N> }, { head: t('common.side'), cell: (x) => <Direction value={x.side} /> },
          { head: t('common.quantity'), end: true, cell: (x) => <N>{formatNumber(x.quantity)}</N> }, { head: t('common.price'), end: true, cell: (x) => <N>{formatPrice(x.price)}</N> },
          { head: t('common.fees'), end: true, cell: (x) => <N>{formatMoney(x.fee)}</N> }, { head: t('risk.slippage_cost'), end: true, cell: (x) => <N>{formatMoney(x.slippage_cost)}</N> }, { head: t('paper.realised'), end: true, cell: (x) => <Pnl value={x.realised_pnl} /> },
        ]} />}</Load>}
        {tab === 'ledger' && <Load q={ledger} empty={none}>{(rows) => <Table caption={t('paper.ledger')} rows={rows} id={(x) => x.id} columns={[
          { head: t('chart.time'), cell: (x) => date(x.created_at) }, { head: t('common.type'), cell: (x) => code('ledger', x.kind) }, { head: t('risk.amount'), end: true, cell: (x) => <Pnl value={x.amount} currency={account.currency} /> }, { head: t('paper.balance'), end: true, cell: (x) => <N>{formatMoney(x.balance)}</N> },
        ]} />}</Load>}
        {tab === 'check' && <Load q={check}>{(d) => <Notice tone={d.ok ? 'good' : 'bad'}>{d.ok ? t('paper.reconciled', { n: d.checked_executions }) : t('paper.mismatch', { list: d.issues.map((i) => i.code).join(', ') })}</Notice>}</Load>}
        <ErrorNote error={cancel.error} />
      </div>
    </Card>
  )
}

interface PaperPerformance { currency: string; curve: { ts: string; equity: string; index: string }[]; time_weighted_return: string | null; max_drawdown: string | null; current_drawdown: string | null; fees: string; slippage: string; realised_pnl: string; executions: number; trade_currency: string; trades: { sample_size: number; wins: number; losses: number; win_rate_ci: [number, number] | null; metrics: Metrics }; minimum_trades: number }
function Results({ account }: { account: Account }) {
  const { t, code } = useT()
  const date = useDate()
  const q = useApi<PaperPerformance>(`/paper/accounts/${account.id}/performance`, { refetchInterval: 60_000 })
  const [growth, setGrowth] = useState(false)
  return (
    <Card title={t('paper.results')} note={t('paper.results_note')} actions={<Button variant="ghost" aria-pressed={growth} onClick={() => setGrowth(!growth)}>{t(growth ? 'paper.show_equity' : 'paper.show_growth')}</Button>}>
      <Load q={q}>
        {(p) => (
          <div className="grid gap-4">
            <Stats>
              <Stat label={t('paper.twr')} note={t('paper.twr_note')}><Pnl value={p.time_weighted_return} text={formatPercent(p.time_weighted_return, 2, true)} /></Stat>
              <Stat label={code('bt_metric', 'max_drawdown')} note={t('paper.now_below', { value: formatPercent(p.current_drawdown, 1) })}><N>{formatPercent(p.max_drawdown, 1)}</N></Stat>
              <Stat label={t('paper.realised')}><Pnl value={p.realised_pnl} currency={p.currency} /></Stat>
              <Stat label={t('common.fees')}><N>{formatMoney(p.fees, p.currency)}</N></Stat>
              <Stat label={t('risk.slippage_cost')}><N>{formatMoney(p.slippage, p.currency)}</N></Stat>
              {(['win_rate', 'profit_factor', 'expectancy'] as const).map((k) => <Stat key={k} label={code('metric', k)}><MetricValue name={k} m={p.trades.metrics[k]} currency={p.trade_currency} /></Stat>)}
            </Stats>
            {p.curve.length < 3 ? <p className="text-sm text-muted">{t('paper.curve_soon')}</p> : <LineChart label={t(growth ? 'paper.growth' : 'paper.equity')} height={220} x={p.curve.map((c) => Date.parse(c.ts))} baseline={growth ? 1 : undefined} series={[{ name: t(growth ? 'paper.growth' : 'paper.equity'), color: 'var(--c1)', points: p.curve.map((c) => Number(growth ? c.index : c.equity)) }]} formatX={(v) => date(v)} formatY={(v) => (growth ? formatPercent(v - 1, 1, true) : formatMoney(v))} />}
          </div>
        )}
      </Load>
    </Card>
  )
}

function View({ id }: { id: string }) {
  const { t } = useT()
  const date = useDate()
  const q = useApi<Account>(`/paper/accounts/${id}`, { refetchInterval: 15_000 })
  const act = useSave(REFRESH)
  const [money, setMoney] = useState('')
  const base = `/paper/accounts/${id}`
  return (
    <Load q={q}>
      {(a) => (
        <>
          <Card title={a.name} note={t('paper.model_note', { fee: formatNumber(Number(a.fee_rate) * 100), bps: formatNumber(a.slippage_bps), share: formatNumber(Number(a.participation) * 100) })} actions={<ConfirmButton label={a.archived ? t('paper.restore') : t('paper.archive')} title={a.archived ? t('paper.restore') : t('paper.archive')} body={t('paper.archive_body')} onConfirm={() => act.mutate({ method: 'PATCH', path: base, body: { archived: !a.archived } })} />}>
            {!a.complete && <div className="mb-3"><Notice tone="warn">{t('paper.incomplete')}</Notice></div>}
            <Stats>
              <Stat label={t('paper.equity')}><N>{formatMoney(a.equity, a.currency)}</N></Stat>
              <Stat label={t('paper.balance')} note={t('paper.balance_note')}><N>{formatMoney(a.balance, a.currency)}</N></Stat>
              <Stat label={t('common.unrealised')}><Pnl value={a.unrealised_pnl} currency={a.currency} /></Stat>
              <Stat label={t('paper.power')}><N>{formatMoney(a.buying_power, a.currency)}</N></Stat>
              <Stat label={t('risk.gross')}><N>{formatMoney(a.gross_exposure, a.currency)}</N></Stat>
            </Stats>
            <form className="mt-4 flex flex-wrap items-end gap-2" onSubmit={(e) => e.preventDefault()}>
              <Field label={t('paper.transfer')} className="w-40"><Num value={money} onChange={setMoney} /></Field>
              <Button variant="secondary" disabled={!(Number(money) > 0)} busy={act.isPending} onClick={() => act.mutate({ path: `${base}/transfers`, body: { kind: 'deposit', amount: money } })}>{t('paper.deposit')}</Button>
              <Button variant="secondary" disabled={!(Number(money) > 0)} busy={act.isPending} onClick={() => act.mutate({ path: `${base}/transfers`, body: { kind: 'withdrawal', amount: money } })}>{t('paper.withdraw')}</Button>
            </form>
            <div className="mt-2"><ErrorNote error={act.error} /></div>
          </Card>
          <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,2fr)_minmax(20rem,1fr)]">
            <div className="grid gap-5">
              <Card title={t('paper.positions')}>
                {a.positions.length === 0 ? <p className="text-sm text-muted">{t('paper.no_positions')}</p> : (
                  <Table caption={t('paper.positions')} rows={a.positions} id={(p) => p.id} columns={[
                    { head: t('common.instrument'), cell: (p) => (p.trade_id ? <TextLink to={`/journal/${p.trade_id}`}>{p.symbol}</TextLink> : <N>{p.symbol}</N>) },
                    { head: t('common.direction'), cell: (p) => <Direction value={Number(p.quantity) > 0 ? 'long' : 'short'} /> },
                    { head: t('common.quantity'), end: true, cell: (p) => <N>{formatNumber(p.quantity.replace('-', ''))}</N> },
                    { head: t('paper.average'), end: true, cell: (p) => <N>{formatPrice(p.average_price)}</N> },
                    { head: t('paper.mark'), end: true, cell: (p) => <span title={date(p.mark_ts)}><N>{formatPrice(p.mark)}</N> <Freshness value={p.freshness} /></span> },
                    { head: t('common.unrealised'), end: true, cell: (p) => <Pnl value={p.unrealised_pnl} currency={a.currency} /> },
                    { head: t('common.actions'), end: true, cell: (p) => <Button variant="secondary" busy={act.isPending} onClick={() => act.mutate({ path: `${base}/positions/${p.id}/close` })}>{t('paper.close')}</Button> },
                  ]} />
                )}
              </Card>
              <Results account={a} />
              <Activity account={a} />
            </div>
            {!a.archived && <Ticket account={a} />}
          </div>
        </>
      )}
    </Load>
  )
}

export function Paper() {
  const { t } = useT()
  const [params, setParams] = useSearchParams()
  const [adding, setAdding] = useState(false)
  const q = useApi<Account[]>('/paper/accounts')
  const id = params.get('account') ?? q.data?.find((a) => !a.archived)?.id ?? q.data?.[0]?.id
  return (
    <Page title={t('nav.paper')} intro={t('paper.intro')} actions={<Button onClick={() => setAdding(true)}>{t('paper.create')}</Button>}>
      <Load q={q} empty={<Empty title={t('paper.none')} action={<Button onClick={() => setAdding(true)}>{t('paper.create')}</Button>}>{t('paper.none_body')}</Empty>}>
        {(list) => (
          <>
            <div className="flex flex-wrap gap-2" role="group" aria-label={t('paper.account')}>{list.map((a) => <Button key={a.id} variant={a.id === id ? 'primary' : 'secondary'} aria-pressed={a.id === id} onClick={() => setParams({ account: a.id })}>{a.name} {a.archived && <Badge>{t('paper.archived')}</Badge>}</Button>)}</div>
            {id && <View key={id} id={id} />}
          </>
        )}
      </Load>
      <Dialog title={t('paper.create')} open={adding} onClose={() => setAdding(false)}><AccountForm onDone={(a) => { setAdding(false); setParams({ account: a.id }) }} /></Dialog>
    </Page>
  )
}
