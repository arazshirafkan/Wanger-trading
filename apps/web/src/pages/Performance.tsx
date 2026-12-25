import { useState } from 'react'
import { query, useApi } from '@/api/client'
import type { GroupRow, Performance as Data } from '@/api/types'
import { Bars, Histogram, LineChart } from '@/charts'
import { useT } from '@/i18n'
import { formatMoney, formatNumber, formatPercent, useDate } from '@/i18n/format'
import { Card, Empty, Field, LinkButton, Load, N, Notice, Num, Page, Pnl, Select, Stat, Stats, Table } from '@/ui'
import { FilterRow, useFilters } from './Journal'
import { MetricValue } from './shared'

const DIMENSIONS = ['strategy', 'instrument', 'asset_class', 'setup', 'timeframe', 'session', 'regime', 'direction', 'weekday', 'source', 'emotion', 'compliance'] as const
const GROUP_CODES: Record<string, string> = { asset_class: 'asset', timeframe: 'timeframe', session: 'session', regime: 'regime', direction: 'side', weekday: 'weekday', source: 'trade_source', emotion: 'emotion', compliance: 'compliance' }

export function Performance() {
  const { t, code } = useT()
  const date = useDate()
  const f = useFilters()
  const [dimension, setDimension] = useState<string>('strategy')
  const [equity, setEquity] = useState('')
  const q = useApi<Data>(`/performance${query({ ...f.api, starting_equity: Number(equity) > 0 ? equity : null })}`, { placeholderData: (x) => x })
  const label = (r: GroupRow) => (r.key === 'unspecified' ? t('common.not_set') : GROUP_CODES[dimension] ? code(GROUP_CODES[dimension], r.key) : r.key)
  return (
    <Page title={t('nav.performance')} intro={t('performance.intro')}>
      <FilterRow f={f} hideStatus />
      <Load q={q} empty={(d) => d.sample_size === 0 && <Empty title={t('performance.none')} action={<LinkButton to="/journal" variant="secondary">{t('nav.journal')}</LinkButton>}>{t('performance.none_body')}</Empty>}>
        {(d) => {
          const start = Number(d.starting_equity ?? 0)
          let peak = 0
          const points = d.equity_curve.map(([, v]) => +v)
          const drawdown = points.map((v) => { peak = Math.max(peak, v); return peak > 0 ? v / peak - 1 : 0 })
          const curve = start > 0 ? t('performance.account_curve') : t('performance.equity')
          const times = d.equity_curve.map(([ts]) => Date.parse(ts))
          const rows = d.groups[dimension] ?? []
          const missing = Object.entries(d.missing).filter(([, n]) => n > 0)
          return (
            <>
              {d.sample_size < d.minimums.ratio_trades && <Notice tone="warn">{t('performance.small', { n: d.sample_size, min: d.minimums.ratio_trades })}</Notice>}
              <Card title={t('performance.summary', { n: d.sample_size })} note={`${date(d.date_from, false)} – ${date(d.date_to, false)} · ${t('performance.closed_only')}`}>
                <Stats>
                  {(['net_pnl', 'win_rate', 'expectancy', 'profit_factor', 'average_r', 'max_drawdown_pct', 'sharpe', 'sortino', 'average_win', 'average_loss', 'recovery_factor', 'fees', 'average_mae_r', 'average_mfe_r'] as const).map((k) => (
                    <Stat key={k} label={code('metric', k)} note={k === 'win_rate' && d.win_rate_ci ? t('performance.ci', { low: formatPercent(d.win_rate_ci[0], 0), high: formatPercent(d.win_rate_ci[1], 0) }) : undefined}><MetricValue name={k} m={d.metrics[k]} currency={d.currency} /></Stat>
                  ))}
                </Stats>
                <div className="mt-4 w-64"><Field label={t('performance.start_equity', { currency: d.currency })} hint={d.starting_equity ? t('performance.start_used', { value: formatMoney(d.starting_equity) }) : t('performance.start_missing')}><Num value={equity} onChange={setEquity} /></Field></div>
              </Card>
              <div className="grid gap-5 xl:grid-cols-2">
                <Card title={curve}><LineChart label={curve} x={times} series={[{ name: curve, color: 'var(--c1)', points }]} baseline={start} formatX={(v) => date(v, false)} formatY={(v) => formatMoney(v)} /></Card>
                {start > 0 && <Card title={t('performance.drawdown')}><LineChart label={t('performance.drawdown')} x={times} series={[{ name: t('performance.drawdown'), color: 'var(--down)', points: drawdown }]} baseline={0} formatX={(v) => date(v, false)} formatY={(v) => formatPercent(v, 1)} /></Card>}
                {d.r_multiples.length > 0 && <Card title={t('performance.distribution')} note={t('performance.distribution_note', { n: d.r_multiples.length })}><Histogram values={d.r_multiples} unit="R" label={t('performance.distribution')} /></Card>}
              </div>
              <Card title={t('performance.breakdown')} note={t('performance.breakdown_note')} actions={<Select aria-label={t('performance.dimension')} value={dimension} onChange={setDimension} options={DIMENSIONS.map((x) => [x, code('dimension', x)] as const)} />}>
                <div className="grid gap-5 lg:grid-cols-[1fr_2fr]">
                  <Bars signed label={t('performance.breakdown')} rows={rows.slice(0, 12).map((r) => ({ key: r.key, label: label(r), value: +r.net_pnl, text: formatMoney(r.net_pnl, d.currency, true) }))} />
                  <Table caption={t('performance.breakdown')} rows={rows} id={(r) => r.key} columns={[
                    { head: code('dimension', dimension), cell: label },
                    { head: t('performance.trades'), end: true, cell: (r) => <N>{r.n}</N> },
                    { head: t('common.net_pnl'), end: true, cell: (r) => <Pnl value={r.net_pnl} currency={d.currency} /> },
                    { head: code('metric', 'win_rate'), end: true, cell: (r) => <N>{r.win_rate === null ? '—' : `${formatPercent(r.win_rate, 0)}${r.win_rate_ci ? ` (${formatPercent(r.win_rate_ci[0], 0)}–${formatPercent(r.win_rate_ci[1], 0)})` : ''}`}</N> },
                    { head: code('metric', 'expectancy'), end: true, cell: (r) => <Pnl value={r.expectancy} currency={d.currency} /> },
                    { head: code('metric', 'average_r'), end: true, cell: (r) => <N>{r.average_r === null ? '—' : formatNumber(r.average_r, { maximumFractionDigits: 2, signDisplay: 'exceptZero' })}</N> },
                  ]} />
                </div>
              </Card>
              {(missing.length > 0 || d.open.paper_accounts.length > 0) && (
                <Card title={t('performance.not_included')}>
                  <ul className="list-disc ps-5 text-sm">
                    {missing.map(([k, n]) => <li key={k}>{code('missing', k, { n })}</li>)}
                    {d.open.paper_accounts.filter((a) => a.positions > 0).map((a) => <li key={a.id}>{t('performance.open_paper', { name: a.name, n: a.positions })} <Pnl value={a.unrealised_pnl} currency={a.currency} /></li>)}
                    {d.open.open_manual_trades > 0 && <li>{t('performance.open_manual', { n: d.open.open_manual_trades })}</li>}
                  </ul>
                </Card>
              )}
            </>
          )
        }}
      </Load>
    </Page>
  )
}
