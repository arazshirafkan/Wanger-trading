import { Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router'
import { query, useApi, useSave, type S } from '@/api/client'
import type { Strategy, Trade } from '@/api/types'
import { PriceChart } from '@/charts/PriceChart'
import { useT } from '@/i18n'
import { formatMoney, formatNumber, formatPrice, useDate } from '@/i18n/format'
import { Area, Badge, Button, Card, ConfirmButton, Dialog, Empty, ErrorNote, Field, Input, LinkButton, Load, N, Num, Page, Pager, Pnl, Select, Stat, Stats, Table, toast } from '@/ui'
import { Direction, EMOTIONS, InstrumentSelect, StatusBadge, TextLink, TIMEFRAMES, useInstruments } from './shared'

const FILTERS = ['q', 'status', 'direction', 'result', 'source', 'instrument_id', 'strategy_id', 'tag', 'date_from', 'date_to'] as const
export type Filters = Partial<Record<(typeof FILTERS)[number], string>>

/** One filter row that scopes the list or the statistics below it. Lives in the URL. */
export function useFilters() {
  const [params, setParams] = useSearchParams()
  const filters = Object.fromEntries(FILTERS.flatMap((k) => (params.get(k) ? [[k, params.get(k)!]] : []))) as Filters
  const set = (k: string, v: string) => setParams((p) => { if (v) p.set(k, v); else p.delete(k); if (k !== 'offset') p.delete('offset'); return p }, { replace: true })
  const api = { ...filters, date_from: filters.date_from && `${filters.date_from}T00:00:00Z`, date_to: filters.date_to && `${filters.date_to}T23:59:59Z` }
  return { filters, api, set, offset: Number(params.get('offset') ?? 0), clear: () => setParams({}) }
}

export function FilterRow({ f, hideStatus }: { f: ReturnType<typeof useFilters>; hideStatus?: boolean }) {
  const { t, code } = useT()
  const facets = useApi<Record<string, string[]>>('/journal/facets')
  const strategies = useApi<Strategy[]>('/strategies')
  const pick = (k: (typeof FILTERS)[number], label: string, options: (readonly [string, string])[]) => <Field label={label}><Select value={f.filters[k] ?? ''} onChange={(v) => f.set(k, v)} options={[['', t('common.all')], ...options]} /></Field>
  return (
    <div className="no-print grid grid-cols-2 items-end gap-3 sm:grid-cols-[repeat(auto-fill,minmax(9.5rem,1fr))]">
      <Field label={t('journal.from')}><Input type="date" value={f.filters.date_from ?? ''} onChange={(e) => f.set('date_from', e.target.value)} /></Field>
      <Field label={t('journal.to')}><Input type="date" value={f.filters.date_to ?? ''} onChange={(e) => f.set('date_to', e.target.value)} /></Field>
      <InstrumentSelect value={f.filters.instrument_id ?? ''} onChange={(v) => f.set('instrument_id', v)} optional={t('common.all')} />
      {!hideStatus && pick('status', t('common.status'), [['open', code('trade_status', 'open')], ['closed', code('trade_status', 'closed')]])}
      {pick('direction', t('common.direction'), [['long', code('side', 'long')], ['short', code('side', 'short')]])}
      {pick('result', t('journal.result'), [['win', t('journal.win')], ['loss', t('journal.loss')], ['breakeven', t('journal.breakeven')]])}
      {pick('source', t('common.source'), (['manual', 'import', 'paper'] as const).map((s) => [s, code('trade_source', s)] as const))}
      {pick('strategy_id', t('common.strategy'), (strategies.data ?? []).map((s) => [s.id, s.name] as const))}
      {pick('tag', t('journal.tag'), (facets.data?.tags ?? []).map((x) => [x, x] as const))}
      {Object.keys(f.filters).length > 0 && <Button variant="ghost" onClick={f.clear}>{t('common.clear')}</Button>}
    </div>
  )
}

const local = (iso: string | null | undefined) => {
  if (!iso) return ''
  const d = new Date(iso)
  return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 16)
}
const iso = (v: string) => (v ? new Date(v).toISOString() : null)

function TradeForm({ trade, onDone }: { trade?: Trade; onDone: (t: Trade) => void }) {
  const { t, code } = useT()
  const strategies = useApi<Strategy[]>('/strategies')
  const paper = trade?.source === 'paper'
  const [f, setF] = useState({
    instrument_id: trade?.instrument_id ?? '', direction: trade?.direction ?? 'long', quantity: trade?.quantity ?? '', entry_price: trade?.entry_price ?? '', exit_price: trade?.exit_price ?? '', stop_loss: trade?.stop_loss ?? '', take_profit: trade?.take_profit ?? '', fees: trade?.fees ?? '0',
    opened_at: local(trade?.opened_at), closed_at: local(trade?.closed_at), timeframe: trade?.timeframe ?? '', setup: trade?.setup ?? '', strategy_id: trade?.strategy_id ?? '', emotion: trade?.emotion ?? '', tags: trade?.tags.join(', ') ?? '',
    entry_rationale: trade?.entry_rationale ?? '', exit_rationale: trade?.exit_rationale ?? '', notes: trade?.notes ?? '', rule_compliant: trade?.rule_compliant === true ? 'yes' : trade?.rule_compliant === false ? 'no' : '',
  })
  const save = useSave<Trade>(['/journal', '/performance', '/overview', '/learning', '/risk'], (x) => { toast(t('common.saved')); onDone(x) })
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v })
  const nul = (v: string) => v || null
  const submit = () => {
    const context = { timeframe: nul(f.timeframe), setup: nul(f.setup), strategy_id: nul(f.strategy_id), emotion: nul(f.emotion), tags: f.tags.split(/[,،]/).map((x) => x.trim()).filter(Boolean), entry_rationale: f.entry_rationale, exit_rationale: f.exit_rationale, notes: f.notes, rule_compliant: f.rule_compliant === '' ? null : f.rule_compliant === 'yes' }
    const prices = { direction: f.direction, quantity: f.quantity, entry_price: f.entry_price, exit_price: nul(f.exit_price), stop_loss: nul(f.stop_loss), take_profit: nul(f.take_profit), fees: f.fees || '0', opened_at: iso(f.opened_at), closed_at: iso(f.closed_at) }
    save.mutate(trade ? { method: 'PATCH', path: `/journal/trades/${trade.id}`, body: paper || trade.executions.length ? context : { ...prices, ...context } } : { path: '/journal/trades', body: { instrument_id: f.instrument_id, ...prices, ...context } })
  }
  const num = (k: keyof typeof f, label: string, required = false) => <Field label={label}><Num required={required} value={f[k]} onChange={set(k)} /></Field>
  return (
    <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); submit() }}>
      {paper || trade?.executions.length ? <p className="text-sm text-muted">{t('journal.prices_locked')}</p> : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {!trade && <InstrumentSelect value={f.instrument_id} onChange={set('instrument_id')} />}
          <Field label={t('common.direction')}><Select value={f.direction} onChange={set('direction')} options={[['long', code('side', 'long')], ['short', code('side', 'short')]]} /></Field>
          {num('quantity', t('common.quantity'), true)}
          {num('entry_price', t('journal.entry'), true)}
          <Field label={t('journal.opened')}><Input required type="datetime-local" value={f.opened_at} onChange={(e) => set('opened_at')(e.target.value)} /></Field>
          {num('exit_price', t('journal.exit'))}
          <Field label={t('journal.closed')}><Input type="datetime-local" value={f.closed_at} onChange={(e) => set('closed_at')(e.target.value)} /></Field>
          {num('stop_loss', t('decisions.stop'))}
          {num('take_profit', t('journal.target'))}
          {num('fees', t('common.fees'))}
        </div>
      )}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <Field label={t('common.timeframe')}><Select value={f.timeframe} onChange={set('timeframe')} options={[['', t('common.not_set')], ...TIMEFRAMES.map((x) => [x, code('timeframe', x)] as const)]} /></Field>
        <Field label={t('journal.setup')}><Input maxLength={80} value={f.setup} onChange={(e) => set('setup')(e.target.value)} /></Field>
        <Field label={t('common.strategy')}><Select value={f.strategy_id} onChange={set('strategy_id')} options={[['', t('common.not_set')], ...(strategies.data ?? []).map((s) => [s.id, s.name] as const)]} /></Field>
        <Field label={t('decisions.emotion')}><Select value={f.emotion} onChange={set('emotion')} options={[['', t('common.not_set')], ...EMOTIONS.map((e) => [e, code('emotion', e)] as const)]} /></Field>
        <Field label={t('journal.compliant')}><Select value={f.rule_compliant} onChange={set('rule_compliant')} options={[['', t('common.not_set')], ['yes', t('common.yes')], ['no', t('common.no')]]} /></Field>
        <Field label={t('journal.tags')} hint={t('journal.tags_hint')}><Input value={f.tags} onChange={(e) => set('tags')(e.target.value)} /></Field>
      </div>
      <Field label={t('journal.why_entry')}><Area rows={2} value={f.entry_rationale} onChange={(e) => set('entry_rationale')(e.target.value)} /></Field>
      <Field label={t('journal.why_exit')}><Area rows={2} value={f.exit_rationale} onChange={(e) => set('exit_rationale')(e.target.value)} /></Field>
      <Field label={t('journal.notes')}><Area value={f.notes} onChange={(e) => set('notes')(e.target.value)} /></Field>
      <ErrorNote error={save.error} />
      <Button type="submit" busy={save.isPending}>{t('common.save')}</Button>
    </form>
  )
}

export function Journal() {
  const { t } = useT()
  const date = useDate()
  const go = useNavigate()
  const f = useFilters()
  const [adding, setAdding] = useState(false)
  const q = useApi<S['Page_TradeOut_']>(`/journal/trades${query({ ...f.api, limit: 50, offset: f.offset })}`, { placeholderData: (x) => x })
  return (
    <Page title={t('nav.journal')} intro={t('journal.intro')} actions={<>
      <a className="inline-flex min-h-10 items-center rounded-md border border-line-strong bg-surface px-3.5 text-sm font-medium hover:bg-raised" href={`/api/v1/journal/trades/export${query(f.api)}`}>{t('journal.export')}</a>
      <LinkButton to="/journal/import" variant="secondary">{t('journal.import')}</LinkButton>
      <Button onClick={() => setAdding(true)}>{t('journal.add')}</Button>
    </>}>
      <FilterRow f={f} />
      <Card>
        <Load q={q} empty={(d) => d.total === 0 && <Empty title={t('journal.none')}>{t('journal.none_body')}</Empty>}>
          {(d) => (
            <>
              <Table caption={t('nav.journal')} rows={d.items} id={(x) => x.id} columns={[
                { head: t('journal.opened'), cell: (x) => <span className="whitespace-nowrap">{date(x.opened_at)}</span> },
                { head: t('common.instrument'), cell: (x) => <TextLink to={`/journal/${x.id}`}>{x.symbol}</TextLink> },
                { head: t('common.direction'), cell: (x) => <Direction value={x.direction} /> },
                { head: t('common.quantity'), end: true, cell: (x) => <N>{formatNumber(x.quantity)}</N> },
                { head: t('journal.entry'), end: true, cell: (x) => <N>{formatPrice(x.entry_price)}</N> },
                { head: t('journal.exit'), end: true, cell: (x) => <N>{formatPrice(x.exit_price)}</N> },
                { head: t('common.net_pnl'), end: true, cell: (x) => (x.net_pnl === null ? <StatusBadge group="trade_status" value={x.status} /> : <Pnl value={x.net_pnl} currency={x.quote_currency} />) },
                { head: 'R', end: true, cell: (x) => <N>{x.r_multiple === null ? '—' : formatNumber(x.r_multiple, { maximumFractionDigits: 2, signDisplay: 'exceptZero' })}</N> },
                { head: t('journal.tags'), cell: (x) => <span className="flex flex-wrap gap-1">{x.source === 'paper' && <Badge tone="info">{t('trade_source.paper')}</Badge>}{x.tags.map((g) => <Badge key={g}>{g}</Badge>)}</span> },
              ]} />
              <Pager total={d.total} limit={50} offset={f.offset} onChange={(o) => f.set('offset', String(o))} />
            </>
          )}
        </Load>
      </Card>
      <Dialog wide title={t('journal.add')} open={adding} onClose={() => setAdding(false)}><TradeForm onDone={(x) => { setAdding(false); go(`/journal/${x.id}`) }} /></Dialog>
    </Page>
  )
}

function Attachments({ trade }: { trade: Trade }) {
  const { t } = useT()
  const save = useSave([`/journal/trades/${trade.id}`])
  const upload = (file: File | undefined) => {
    if (!file) return
    const form = new FormData()
    form.set('file', file)
    save.mutate({ path: `/journal/trades/${trade.id}/attachments`, body: form })
  }
  return (
    <Card title={t('journal.images')} note={t('journal.images_note')}>
      <ul className="mb-3 flex flex-wrap gap-3">
        {trade.attachments.map((a) => (
          <li key={a.id} className="relative">
            <a href={`/api/v1/journal/attachments/${a.id}`} target="_blank" rel="noreferrer"><img src={`/api/v1/journal/attachments/${a.id}`} alt={a.filename} className="h-28 w-40 rounded border border-line object-cover" /></a>
            <span className="absolute end-1 top-1 rounded bg-surface"><ConfirmButton label={t('common.delete')} title={t('journal.delete_image')} body={a.filename} onConfirm={() => save.mutate({ method: 'DELETE', path: `/journal/attachments/${a.id}` })}><Trash2 size={16} /></ConfirmButton></span>
          </li>
        ))}
      </ul>
      <Field label={t('journal.add_image')}><input type="file" accept="image/png,image/jpeg,image/webp" disabled={save.isPending} onChange={(e) => { upload(e.target.files?.[0]); e.target.value = '' }} className="text-sm" /></Field>
      <ErrorNote error={save.error} />
    </Card>
  )
}

export function TradePage() {
  const { id } = useParams()
  const { t, code } = useT()
  const date = useDate()
  const go = useNavigate()
  const { byId } = useInstruments()
  const [editing, setEditing] = useState(false)
  const q = useApi<Trade>(`/journal/trades/${id}`)
  const revisions = useApi<S['RevisionOut'][]>(`/journal/trades/${id}/revisions`)
  const remove = useSave(['/journal', '/performance', '/overview', '/learning'], () => go('/journal'))
  const trade = q.data
  const hasData = trade && byId.get(trade.instrument_id)?.source_id
  const timeframe = trade?.timeframe ?? '1d'
  const candles = useApi<S['CandlesOut']>(hasData ? `/market/${trade.instrument_id}/candles?timeframe=${timeframe}&limit=200${trade.closed_at ? `&end=${encodeURIComponent(new Date(Date.parse(trade.closed_at) + 20 * { '1m': 6e4, '5m': 3e5, '15m': 9e5, '1h': 36e5, '4h': 144e5, '1d': 864e5 }[timeframe]!).toISOString())}` : ''}` : null)
  const near = (ts: string) => candles.data?.candles.findLast((c) => c.ts <= ts)?.ts ?? candles.data?.candles[0]?.ts ?? ts
  return (
    <Load q={q}>
      {(x) => (
        <Page title={t('journal.trade_title', { symbol: x.symbol })} actions={<>
          <Direction value={x.direction} />
          {x.thesis_id && <LinkButton to={`/replay/${x.thesis_id}`} variant="secondary">{t('decisions.replay')}</LinkButton>}
          <Button variant="secondary" onClick={() => setEditing(true)}>{t('common.edit')}</Button>
          {x.source !== 'paper' && <ConfirmButton label={t('common.delete')} title={t('journal.delete_title')} body={t('journal.delete_body')} busy={remove.isPending} onConfirm={() => remove.mutate({ method: 'DELETE', path: `/journal/trades/${x.id}` })} />}
        </>}>
          <ErrorNote error={remove.error} />
          <Card>
            <Stats>
              <Stat label={t('common.net_pnl')}>{x.net_pnl === null ? <StatusBadge group="trade_status" value={x.status} /> : <Pnl value={x.net_pnl} currency={x.quote_currency} />}</Stat>
              <Stat label={t('journal.r')}><N>{x.r_multiple === null ? '—' : `${formatNumber(x.r_multiple, { maximumFractionDigits: 2, signDisplay: 'exceptZero' })} R`}</N></Stat>
              <Stat label={t('common.quantity')}><N>{formatNumber(x.quantity)}</N></Stat>
              <Stat label={t('journal.entry')} note={date(x.opened_at)}><N>{formatPrice(x.entry_price)}</N></Stat>
              <Stat label={t('journal.exit')} note={x.closed_at && date(x.closed_at)}><N>{formatPrice(x.exit_price)}</N></Stat>
              <Stat label={t('decisions.stop')}><N>{formatPrice(x.stop_loss)}</N></Stat>
              <Stat label={t('common.fees')}><N>{formatMoney(x.fees, x.quote_currency)}</N></Stat>
              <Stat label={t('journal.mae')} note={t('journal.mae_note')}><N>{x.mae_r === null ? '—' : `${formatNumber(x.mae_r, { maximumFractionDigits: 2 })} / ${formatNumber(x.mfe_r, { maximumFractionDigits: 2 })} R`}</N></Stat>
            </Stats>
            {candles.data && candles.data.candles.length > 0 && <div className="mt-4"><PriceChart line={candles.data.price_kind === 'reference'} label={t('market.chart', { symbol: x.symbol, timeframe })} bars={candles.data.candles} levels={[{ price: x.entry_price, label: t('journal.entry'), tone: 'entry' }, ...(x.stop_loss ? [{ price: x.stop_loss, label: t('decisions.stop'), tone: 'stop' as const }] : []), ...(x.take_profit ? [{ price: x.take_profit, label: t('journal.target'), tone: 'target' as const }] : [])]} markers={[{ ts: near(x.opened_at), label: t('journal.entry'), up: x.direction === 'long' }, ...(x.closed_at ? [{ ts: near(x.closed_at), label: t('journal.exit'), up: x.direction !== 'long' }] : [])].sort((a, b) => a.ts.localeCompare(b.ts))} /></div>}
          </Card>
          <div className="grid items-start gap-5 lg:grid-cols-2">
            <Card title={t('journal.context')}>
              <dl className="prose-w grid gap-3 text-sm">
                {([[t('common.source'), code('trade_source', x.source)], [t('common.strategy'), x.strategy_name], [t('journal.setup'), x.setup], [t('common.timeframe'), x.timeframe], [t('journal.regime'), x.regime && code('regime', x.regime)], [t('decisions.emotion'), x.emotion && code('emotion', x.emotion)], [t('journal.compliant'), x.rule_compliant === null ? null : x.rule_compliant ? t('common.yes') : t('common.no')], [t('journal.tags'), x.tags.join('، ')], [t('journal.why_entry'), x.entry_rationale], [t('journal.why_exit'), x.exit_rationale], [t('journal.notes'), x.notes]] as const).filter(([, v]) => v).map(([k, v]) => <div key={k}><dt className="text-muted">{k}</dt><dd className="whitespace-pre-wrap">{v}</dd></div>)}
              </dl>
            </Card>
            <div className="grid gap-5">
              <Attachments trade={x} />
              {x.executions.length > 0 && <Card title={t('journal.executions')}><Table caption={t('journal.executions')} rows={x.executions} id={(_, i) => String(i)} columns={[{ head: t('chart.time'), cell: (e) => date(e.executed_at) }, { head: t('common.side'), cell: (e) => <Direction value={e.side} /> }, { head: t('common.quantity'), end: true, cell: (e) => <N>{formatNumber(e.quantity)}</N> }, { head: t('common.price'), end: true, cell: (e) => <N>{formatPrice(e.price)}</N> }, { head: t('common.fees'), end: true, cell: (e) => <N>{formatMoney(e.fee)}</N> }]} /></Card>}
              {!!revisions.data?.length && <Card title={t('journal.history')}><ul className="grid gap-2 text-sm">{revisions.data.map((r) => <li key={r.id}><span className="text-muted">{date(r.created_at)}</span> — {Object.keys(r.changes).map((k) => code('field', k)).join('، ')}</li>)}</ul></Card>}
            </div>
          </div>
          <Dialog wide title={t('common.edit')} open={editing} onClose={() => setEditing(false)}><TradeForm trade={x} onDone={() => setEditing(false)} /></Dialog>
        </Page>
      )}
    </Load>
  )
}
