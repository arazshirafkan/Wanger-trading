import { useMemo } from 'react'
import { Link } from 'react-router'
import { useApi, type S } from '@/api/client'
import type { Assessment, Instrument, Metric } from '@/api/types'
import { useT, type Key } from '@/i18n'
import { formatMoney, formatNumber, formatPercent, formatPrice } from '@/i18n/format'
import { Badge, Field, N, Pnl, Select, Table } from '@/ui'

export const TIMEFRAMES = ['1m', '5m', '15m', '1h', '4h', '1d'] as const
export const CURRENCIES = ['USD', 'EUR', 'GBP', 'JPY', 'CHF', 'CAD', 'AUD'] as const
export const EMOTIONS = ['calm', 'confident', 'anxious', 'fearful', 'greedy', 'frustrated', 'bored', 'fomo'] as const
export const asOptions = (values: readonly string[]) => values.map((v) => [v, v] as const)

/** Nearest price the contract accepts. A quote can carry more digits than the tick size allows. */
export function toTick(price: string, tick: string | undefined): string {
  if (!tick || !(Number(tick) > 0)) return price
  const digits = tick.replace(/0+$/, '').split('.')[1]?.length ?? 0
  return (Math.round(Number(price) / Number(tick)) * Number(tick)).toFixed(digits)
}

export function useInstruments() {
  const q = useApi<Instrument[]>('/instruments', { staleTime: 60_000 })
  const byId = useMemo(() => new Map((q.data ?? []).map((i) => [i.id, i])), [q.data])
  return { list: q.data ?? [], byId, q }
}

export function InstrumentSelect({ value, onChange, label, only, optional }: { value: string; onChange: (id: string) => void; label?: string; only?: (i: Instrument) => boolean; optional?: string }) {
  const { t, code } = useT()
  const { list } = useInstruments()
  const groups = new Map<string, Instrument[]>()
  for (const i of list) if (!only || only(i)) groups.set(i.asset_class, [...(groups.get(i.asset_class) ?? []), i])
  return (
    <Field label={label ?? t('common.instrument')}>
      <select className="control" value={value} onChange={(e) => onChange(e.target.value)} required={!optional}>
        <option value="">{optional ?? t('common.choose')}</option>
        {[...groups].map(([g, items]) => <optgroup key={g} label={code('asset', g)}>{items.map((i) => <option key={i.id} value={i.id}>{i.symbol} — {i.name}</option>)}</optgroup>)}
      </select>
    </Field>
  )
}

export function TimeframeSelect({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const { t, code } = useT()
  return <Field label={t('common.timeframe')}><Select value={value} onChange={onChange} options={TIMEFRAMES.map((x) => [x, code('timeframe', x)] as const)} /></Field>
}

export function Direction({ value }: { value: string }) {
  const { code } = useT()
  return <Badge tone={value === 'long' || value === 'buy' ? 'good' : 'bad'}>{value === 'long' || value === 'buy' ? '▲' : '▼'} {code('side', value)}</Badge>
}

const FRESH: Record<string, 'good' | 'warn' | 'bad' | 'neutral' | 'info'> = { live: 'good', delayed: 'info', closed: 'neutral', reference: 'info', stale: 'warn', unavailable: 'bad', manual: 'neutral' }
export function Freshness({ value }: { value: string | null | undefined }) {
  const { code } = useT()
  return value ? <Badge tone={FRESH[value] ?? 'neutral'} title={code('freshness_help', value)}>{code('freshness', value)}</Badge> : null
}

const PERCENT = new Set(['win_rate', 'loss_rate', 'max_drawdown_pct'])
const MONEY = new Set(['net_pnl', 'fees', 'average_win', 'average_loss', 'expectancy', 'max_drawdown'])
export function MetricValue({ name, m, currency }: { name: string; m: Metric | undefined; currency: string }) {
  const { code } = useT()
  if (!m || m.value === null) return <span className="text-sm font-normal text-muted">{code('reason', m?.reason ?? 'undefined', { n: m?.n ?? 0 })}</span>
  if (PERCENT.has(name)) return <N>{formatPercent(m.value, 1)}</N>
  if (name === 'net_pnl' || name === 'expectancy') return <Pnl value={m.value} currency={currency} />
  if (MONEY.has(name)) return <N>{formatMoney(m.value, currency)}</N>
  return <N>{formatNumber(m.value, { maximumFractionDigits: 2, minimumFractionDigits: 2 })}{name.endsWith('_r') ? ' R' : ''}</N>
}

/** Parameters of a server check rendered for people. */
export function useCheckText() {
  const { t, code } = useT()
  return (c: Assessment['checks'][number]) => {
    const p = c.params
    const pct = (v: unknown) => formatPercent(v as string)
    const values: Record<string, unknown> = {
      ...p,
      problems: ((p.problems as string[]) ?? []).map((x) => code('check', x)).join('، '),
      risk: pct(p.risk), lost: pct(p.lost), with_trade: pct(p.with_trade), gap: pct(p.gap), share: pct(p.share),
      limit: ['risk_within_limit', 'daily_loss_limit', 'weekly_loss_limit', 'entry_near_market', 'costs_vs_target'].includes(c.code) ? pct(p.limit) : formatNumber(p.limit as string, { maximumFractionDigits: 2 }),
      ratio: formatNumber(p.ratio as string, { maximumFractionDigits: 2 }), leverage: formatNumber(p.leverage as string, { maximumFractionDigits: 2 }), market_price: formatPrice(p.market_price as string),
      violated: ((p.violated as { name: string }[]) ?? []).map((r) => r.name).join('، '),
    }
    if (c.status === 'skipped') return t('decisions.skipped')
    return code(c.status === 'fail' ? 'check_fail' : 'check_pass', c.code, values)
  }
}

export function ScenarioTable({ scenarios, currency }: { scenarios: Assessment['scenarios']; currency: string }) {
  const { t, code } = useT()
  const name = (c: string) => (c.startsWith('target_') ? t('decisions.target_n', { n: c.slice(7) }) : code('scenario', c))
  return (
    <Table caption={t('decisions.scenarios')} rows={scenarios} id={(s) => s.code} columns={[
      { head: t('decisions.scenario'), cell: (s) => name(s.code) },
      { head: t('decisions.exit_price'), end: true, cell: (s) => <N>{formatPrice(s.exit_price)}</N> },
      { head: t('common.net_pnl'), end: true, cell: (s) => <Pnl value={s.net_pnl} currency={currency} /> },
      { head: t('decisions.of_equity'), end: true, cell: (s) => <N>{formatPercent(s.return_on_equity, 2, true)}</N> },
      { head: 'R', end: true, cell: (s) => <N>{s.r_multiple === null ? '—' : formatNumber(s.r_multiple, { maximumFractionDigits: 2, signDisplay: 'exceptZero' })}</N> },
    ]} />
  )
}

export function StatusBadge({ group, value }: { group: string; value: string }) {
  const { code } = useT()
  const good = ['committed', 'filled', 'succeeded', 'closed', 'completed']
  const bad = ['failed', 'rejected', 'expired']
  const live = ['open', 'partially_filled', 'executed', 'running', 'queued', 'pending']
  return <Badge tone={bad.includes(value) ? 'bad' : live.includes(value) ? 'info' : good.includes(value) ? 'good' : 'neutral'}>{code(group, value)}</Badge>
}

export const TextLink = ({ to, children }: { to: string; children: React.ReactNode }) => <Link to={to} className="font-medium underline decoration-line-strong underline-offset-4 hover:decoration-brass">{children}</Link>

export function useProfiles() {
  return useApi<S['ProfileOut'][]>('/risk/profiles')
}
export const optionKeys = (t: (k: Key) => string, prefix: string, values: readonly string[]) => values.map((v) => [v, t(`${prefix}.${v}` as Key)] as const)
