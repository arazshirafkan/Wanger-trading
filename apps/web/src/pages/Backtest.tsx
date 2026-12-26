import { useMemo } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router'
import { useApi, useSave, type S } from '@/api/client'
import type { RunDetail } from '@/api/types'
import { Histogram, LineChart } from '@/charts'
import { useT } from '@/i18n'
import { formatMoney, formatNumber, formatPercent, formatPrice, useDate } from '@/i18n/format'
import { Badge, Card, ConfirmButton, ErrorNote, LinkButton, Load, N, Notice, Page, Pnl, Scale, Stat, Stats, Table } from '@/ui'
import { Direction, StatusBadge, TextLink } from './shared'

interface Diagnostics {
  monthly_returns?: [number, number, number][]; limitations?: string[]
  optimisation?: { rows: { params: Record<string, number>; in_sample: { sharpe: number | null; total_return: number }; out_of_sample: { sharpe: number | null; total_return: number }; is_default: boolean }[]; rank_correlation: number | null } | null
  flags: { code: string; severity: string; value: number; threshold: number }[]; trials: number; split_at: number; deflated_sharpe_probability: number | null
  walk_forward: { folds: { fold: number; params: Record<string, number>; test_from: number; test_to: number; train_sharpe: number | null; test_sharpe: number | null; test_return: number; test_trades: number }[]; combined_test_return: number } | null
  sensitivity: { parameter: string; value: number; sharpe: number | null; total_return: number }[]; monte_carlo: { runs: number; final_return: Record<string, number>; max_drawdown: Record<string, number>; probability_of_loss: number } | null
}
const ROWS = ['total_return', 'net_profit', 'buy_and_hold_return', 'cagr', 'annual_volatility', 'sharpe', 'buy_and_hold_sharpe', 'sortino', 'calmar', 'max_drawdown', 'buy_and_hold_max_drawdown', 'longest_drawdown_bars', 'recovery_factor', 'win_rate', 'profit_factor', 'expectancy', 'average_trade_return', 'average_win', 'average_loss', 'average_bars_held', 'exposure', 'total_fees', 'total_slippage', 'trades', 'bars'] as const
const MONEY = new Set(['net_profit', 'average_win', 'average_loss', 'expectancy', 'total_fees', 'total_slippage'])
const COUNT = new Set(['trades', 'bars', 'longest_drawdown_bars'])
const RATIO = new Set(['sharpe', 'buy_and_hold_sharpe', 'sortino', 'calmar', 'recovery_factor', 'profit_factor', 'average_bars_held'])
export const show = (k: string, v: number | null | undefined) => (v == null ? '—' : COUNT.has(k) ? formatNumber(v) : MONEY.has(k) ? formatMoney(v) : RATIO.has(k) ? formatNumber(v, { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : formatPercent(v, 1, k.endsWith('return')))

/** Bin width that gives a readable number of bars for returns of any size. */
function niceStep(values: number[]) {
  const spread = Math.max(...values.map(Math.abs), 0.1)
  return [0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 25].find((s) => (2 * spread) / s <= 20) ?? 50
}

/** Returns by month. Every cell prints its number; colour only supports it. */
function Monthly({ rows, label }: { rows: [number, number, number][]; label: string }) {
  const { t, locale } = useT()
  const years = [...Map.groupBy(rows, ([y]) => y)]
  const month = (m: number) => new Intl.DateTimeFormat(locale === 'fa' ? 'fa-IR-u-ca-gregory' : 'en-GB', { month: 'short', timeZone: 'UTC' }).format(Date.UTC(2026, m - 1, 1))
  const cell = (v: number | undefined) => (v === undefined ? undefined : `color-mix(in oklab, ${v >= 0 ? 'var(--up)' : 'var(--down)'} ${Math.round(Math.min(Math.abs(v) / 0.15, 1) * 40)}%, var(--raised))`)
  return (
    <div className="overflow-x-auto" role="region" aria-label={label} tabIndex={0}>
      <table className="w-full border-separate border-spacing-0.5 text-xs">
        <caption className="sr-only">{label}</caption>
        <thead><tr><th scope="col" className="px-2 text-start font-medium">{t('backtest.year')}</th>{Array.from({ length: 12 }, (_, i) => <th key={i} scope="col" className="px-1 py-1 font-medium text-muted">{month(i + 1)}</th>)}<th scope="col" className="px-2 font-medium">{t('backtest.whole_year')}</th></tr></thead>
        <tbody>{years.map(([y, list]) => (
          <tr key={y}><th scope="row" className="num px-2 text-start font-medium">{y}</th>{Array.from({ length: 12 }, (_, i) => { const v = list.find(([, m]) => m === i + 1)?.[2]; return <td key={i} className="num h-9 min-w-14 rounded text-center" style={{ background: cell(v) }}>{v === undefined ? '' : formatPercent(v, 1, true)}</td> })}
            <td className="num px-2 text-center font-semibold">{formatPercent(list.reduce((a, [, , v]) => a * (1 + v), 1) - 1, 1, true)}</td></tr>
        ))}</tbody>
      </table>
    </div>
  )
}

function Result({ r }: { r: RunDetail }) {
  const { t, code } = useT()
  const date = useDate()
  const d = r.diagnostics as unknown as Diagnostics
  const info = r.data_info as { bars: number; source: string; first: string; last: string; missing_bars: number; price_kind: string }
  const chart = useMemo(() => {
    const e = r.equity as [number, number, number, number?][]
    return { x: e.map((p) => p[0] * 1000), strategy: e.map((p) => p[1]), hold: e.map((p) => p[2]), under: e.map((p) => p[3] ?? null) }
  }, [r.equity])
  const flagValue = (f: Diagnostics['flags'][number]) => ({ value: f.code === 'few_trades' ? formatNumber(f.value) : f.code === 'deflated_sharpe_low' || f.code === 'walk_forward_unprofitable' ? formatPercent(f.value, 0) : formatNumber(f.value, { maximumFractionDigits: 2 }), threshold: f.code === 'deflated_sharpe_low' ? formatPercent(f.threshold, 0) : formatNumber(f.threshold, { maximumFractionDigits: 2 }) })
  const sensitivity = Map.groupBy(d.sensitivity, (s) => s.parameter)
  return (
    <>
      <Card title={t('backtest.verdict')} note={t('backtest.verdict_note')}>
        {d.flags.length === 0 ? <Notice tone="good">{t('backtest.no_flags')}</Notice> : <ul className="grid gap-2">{d.flags.map((f) => <li key={f.code}><Notice tone={f.severity === 'high' ? 'bad' : 'warn'}><span className="font-medium">{code('flag', f.code)}</span> <span>{code('flag_body', f.code, flagValue(f))}</span></Notice></li>)}</ul>}
        {d.deflated_sharpe_probability !== null && <div className="mt-4 max-w-xl"><div className="mb-1 flex justify-between text-sm"><span>{t('backtest.dsr', { n: d.trials })}</span><N>{formatPercent(d.deflated_sharpe_probability, 0)}</N></div><Scale value={d.deflated_sharpe_probability} limit={undefined} label={t('backtest.dsr', { n: d.trials })} /></div>}
      </Card>
      <Card title={t('backtest.equity')} note={t('backtest.equity_note')}>
        <LineChart label={t('backtest.equity')} height={300} x={chart.x} split={{ at: d.split_at * 1000, label: code('backtest', 'out_of_sample') }} baseline={Number(r.config.initial_capital)} formatX={(v) => date(v, false)} formatY={(v) => formatMoney(v)} series={[{ name: t('common.strategy'), color: 'var(--c1)', points: chart.strategy }, { name: t('backtest.hold'), color: 'var(--c2)', dashed: true, points: chart.hold }]} />
        {chart.under.some((v) => v !== null) && <div className="mt-5"><h3 className="text-sm font-medium">{t('backtest.underwater')}</h3><LineChart label={t('backtest.underwater')} height={150} x={chart.x} baseline={0} formatX={(v) => date(v, false)} formatY={(v) => formatPercent(v, 1)} series={[{ name: t('backtest.underwater'), color: 'var(--c1)', points: chart.under }]} /></div>}
      </Card>
      {!!d.monthly_returns?.length && <Card title={t('backtest.monthly')} note={t('backtest.monthly_note')}><Monthly rows={d.monthly_returns} label={t('backtest.monthly')} /></Card>}
      <div className="grid items-start gap-5 xl:grid-cols-2">
        <Card title={t('backtest.metrics')}>
          <Table caption={t('backtest.metrics')} rows={[...ROWS]} id={(k) => k} columns={[{ head: '', cell: (k) => code('bt_metric', k) }, ...(['full', 'in_sample', 'out_of_sample'] as const).map((s) => ({ head: code('backtest', s), end: true, cell: (k: string) => <N>{show(k, r.metrics[s]?.[k])}</N> }))]} />
        </Card>
        <div className="grid gap-5">
          <Card title={t('backtest.walk')} note={t('backtest.walk_note')}>
            {!d.walk_forward ? <p className="text-sm text-muted">{t('backtest.not_enough')}</p> : <><p className="mb-2 text-sm">{t('backtest.walk_total')} <Pnl value={d.walk_forward.combined_test_return} text={formatPercent(d.walk_forward.combined_test_return, 1, true)} /></p><Table caption={t('backtest.walk')} rows={d.walk_forward.folds} id={(f) => String(f.fold)} columns={[
              { head: t('backtest.period'), cell: (f) => <><span className="whitespace-nowrap">{date(f.test_from * 1000, false)} –</span> <span className="whitespace-nowrap">{date(f.test_to * 1000, false)}</span></> }, { head: t('strategy.params'), cell: (f) => <N>{Object.entries(f.params).map(([k, v]) => `${k}=${v}`).join(' ')}</N> },
              { head: t('backtest.train_sharpe'), end: true, cell: (f) => <N>{show('sharpe', f.train_sharpe)}</N> }, { head: t('backtest.test_sharpe'), end: true, cell: (f) => <N>{show('sharpe', f.test_sharpe)}</N> }, { head: t('backtest.test_return'), end: true, cell: (f) => <Pnl value={f.test_return} text={formatPercent(f.test_return, 1, true)} /> },
            ]} /></>}
          </Card>
          <Card title={t('backtest.monte')} note={t('backtest.monte_note')}>
            {!d.monte_carlo ? <p className="text-sm text-muted">{t('backtest.not_enough')}</p> : <Stats>{([['bad_return', d.monte_carlo.final_return['5']], ['median_return', d.monte_carlo.final_return['50']], ['good_return', d.monte_carlo.final_return['95']], ['median_drawdown', d.monte_carlo.max_drawdown['50']], ['bad_drawdown', d.monte_carlo.max_drawdown['95'] ], ['probability_of_loss', d.monte_carlo.probability_of_loss]] as const).map(([k, v]) => <Stat key={k} label={code('monte', k)}><N>{formatPercent(v, 1)}</N></Stat>)}</Stats>}
          </Card>
        </div>
      </div>
      {!!d.optimisation?.rows.length && (
        <Card title={t('backtest.optimisation')} note={t('backtest.optimisation_note')}>
          <p className="mb-3 text-sm">{t('backtest.rank', { value: formatNumber(d.optimisation.rank_correlation, { maximumFractionDigits: 2, minimumFractionDigits: 2 }) })}</p>
          <div className="max-h-96 overflow-y-auto">
            <Table caption={t('backtest.optimisation')} rows={d.optimisation.rows} id={(_, i) => String(i)} columns={[
              { head: '#', cell: (x) => <N>{d.optimisation!.rows.indexOf(x) + 1}</N> },
              { head: t('strategy.params'), cell: (x) => <><N>{Object.entries(x.params).map(([k, v]) => `${k}=${v}`).join(' ')}</N>{x.is_default && <> <Badge>{t('backtest.default_params')}</Badge></>}</> },
              { head: `Sharpe · ${code('backtest', 'in_sample')}`, end: true, cell: (x) => <N>{show('sharpe', x.in_sample.sharpe)}</N> },
              { head: `Sharpe · ${code('backtest', 'out_of_sample')}`, end: true, cell: (x) => <N>{show('sharpe', x.out_of_sample.sharpe)}</N> },
            ]} />
          </div>
        </Card>
      )}
      {sensitivity.size > 0 && <Card title={t('backtest.sensitivity')} note={t('backtest.sensitivity_note')}><div className="grid gap-5 md:grid-cols-2">{[...sensitivity].map(([name, rows]) => <div key={name}><h3 className="num mb-1 text-sm">{name}</h3><Table caption={`${t('backtest.sensitivity')} ${name}`} rows={rows} id={(s) => String(s.value)} columns={[{ head: t('common.value'), cell: (s) => <N>{formatNumber(s.value)}</N> }, { head: 'Sharpe', end: true, cell: (s) => <N>{show('sharpe', s.sharpe)}</N> }, { head: code('bt_metric', 'total_return'), end: true, cell: (s) => <N>{formatPercent(s.total_return, 1, true)}</N> }]} /></div>)}</div></Card>}
      {r.trades.length > 0 && <Card title={t('backtest.distribution')} note={t('backtest.distribution_note')}><Histogram label={t('backtest.distribution')} unit="%" step={niceStep((r.trades as { return_pct: number }[]).map((x) => x.return_pct * 100))} values={(r.trades as { return_pct: number }[]).map((x) => x.return_pct * 100)} /></Card>}
      <Card title={t('performance.trades')}>
        <Table caption={t('performance.trades')} rows={(r.trades as { entry_ts: number; exit_ts: number; direction: number; entry_price: number; exit_price: number; pnl: number; return_pct: number; fees?: number; slippage?: number; reason: string }[]).slice(-200).reverse()} id={(_, i) => String(i)} columns={[
          { head: t('journal.opened'), cell: (x) => date(x.entry_ts * 1000) }, { head: t('journal.closed'), cell: (x) => date(x.exit_ts * 1000) }, { head: t('common.direction'), cell: (x) => <Direction value={x.direction > 0 ? 'long' : 'short'} /> },
          { head: t('journal.entry'), end: true, cell: (x) => <N>{formatPrice(x.entry_price)}</N> }, { head: t('journal.exit'), end: true, cell: (x) => <N>{formatPrice(x.exit_price)}</N> }, { head: t('common.fees'), end: true, cell: (x) => <N>{formatMoney((x.fees ?? 0) + (x.slippage ?? 0))}</N> }, { head: t('common.net_pnl'), end: true, cell: (x) => <Pnl value={x.pnl} /> }, { head: t('backtest.reason'), cell: (x) => code('exit_reason', x.reason) },
        ]} />
      </Card>
      <Card title={t('backtest.reproduce')}>
        <Stats>
          <Stat label={t('common.source')}>{info.source}</Stat><Stat label={code('bt_metric', 'bars')}><N>{info.bars}</N></Stat><Stat label={t('backtest.missing')}><N>{info.missing_bars}</N></Stat>
          <Stat label={t('risk.fee')}><N>{formatPercent(r.config.fee_rate as number)}</N></Stat><Stat label={t('risk.slippage')}><N>{formatPercent(r.config.slippage_rate as number)}</N></Stat><Stat label={t('backtest.allocation')}><N>{formatPercent(r.config.allocation as number, 0)}</N></Stat>
        </Stats>
        <p className="mt-3 text-xs text-muted">{t('backtest.assumptions')}</p>
        {!!d.limitations?.length && <ul className="prose-w mt-2 list-disc ps-5 text-xs text-muted">{d.limitations.map((l) => <li key={l}>{code('bt_limit', l)}</li>)}</ul>}
      </Card>
    </>
  )
}

export function BacktestPage() {
  const { id } = useParams()
  const { t, code } = useT()
  const date = useDate()
  const go = useNavigate()
  const q = useApi<RunDetail>(`/backtests/${id}`, { refetchInterval: (x) => (['queued', 'running'].includes(x.state.data?.status ?? '') ? 1500 : false) })
  const remove = useSave(['/backtests'], () => go(`/strategies/${q.data?.strategy_id}`))
  return (
    <Load q={q}>
      {(r) => (
        <Page title={t('backtest.title', { symbol: r.symbol, timeframe: r.timeframe })} intro={`${date(r.range_start, false)} – ${date(r.range_end, false)} · v${r.version_number}`} actions={<><Badge tone="info">{t('backtest.simulated')}</Badge><LinkButton to={`/strategies/${r.strategy_id}`} variant="secondary">{t('common.strategy')}</LinkButton>{!['queued', 'running'].includes(r.status) && <ConfirmButton label={t('common.delete')} title={t('backtest.delete_title')} body={t('backtest.delete_body')} onConfirm={() => remove.mutate({ method: 'DELETE', path: `/backtests/${r.id}` })} />}</>}>
          <ErrorNote error={remove.error} />
          {r.status === 'succeeded' ? <Result r={r} /> : r.status === 'failed' ? <Notice tone="bad" role="alert"><p>{code('error', String(r.error?.code), (r.error?.params ?? {}) as Record<string, unknown>)}</p></Notice> : <Card><p role="status" className="flex items-center gap-2 text-sm"><StatusBadge group="run_status" value={r.status} /> {t('backtest.waiting')}</p></Card>}
        </Page>
      )}
    </Load>
  )
}

interface Comparison { runs: { run: S['RunOut']; strategy: string; curve: [number, number][] }[]; differences: string[] }
/** Finished runs side by side, with a warning about everything besides the strategy that differs. */
export function CompareBacktests() {
  const { t, code } = useT()
  const date = useDate()
  const ids = new URLSearchParams(useLocation().search).getAll('ids')
  const q = useApi<Comparison>(ids.length > 1 ? `/backtests/compare?${ids.map((i) => `ids=${encodeURIComponent(i)}`).join('&')}` : null)
  return (
    <Page title={t('backtest.compare')} intro={t('backtest.compare_intro')} actions={<LinkButton to="/strategies" variant="secondary">{t('nav.strategies')}</LinkButton>}>
      {ids.length < 2 ? <Notice tone="warn">{t('error.not_comparable')}</Notice> : <Load q={q}>
        {(d) => {
          const name = (x: Comparison['runs'][number], i: number) => `${i + 1}. ${x.strategy} v${x.run.version_number}`
          // Curves can start at different moments, so they are laid on the union of their times.
          const x = [...new Set(d.runs.flatMap((r) => r.curve.map((p) => p[0])))].sort((a, b) => a - b)
          const on = (curve: [number, number][]) => { const at = new Map(curve); return x.map((v) => at.get(v) ?? null) }
          const same = d.runs.every((r) => r.curve.length === x.length)
          return (
            <>
              {d.differences.length > 0 && <Notice tone="warn">{t('backtest.differs', { list: d.differences.map((k) => code('bt_config', k)).join('، ') })}</Notice>}
              {same && <Card title={t('backtest.compare_chart')} note={t('backtest.compare_chart_note')}><LineChart label={t('backtest.compare_chart')} height={300} x={x.map((v) => v * 1000)} baseline={0} formatX={(v) => date(v, false)} formatY={(v) => formatPercent(v, 0, true)} series={d.runs.map((r, i) => ({ name: name(r, i), color: `var(--c${i + 1})`, points: on(r.curve) }))} /></Card>}
              <Card title={t('backtest.metrics')}>
                <Table caption={t('backtest.metrics')} rows={['symbol', 'range', ...ROWS] as string[]} id={(k) => k} columns={[
                  { head: '', cell: (k) => (k === 'symbol' ? t('common.instrument') : k === 'range' ? t('backtest.range') : code('bt_metric', k)) },
                  ...d.runs.map((r, i) => ({ head: name(r, i), end: true, cell: (k: string) => (k === 'symbol' ? <TextLink to={`/backtests/${r.run.id}`}>{`${r.run.symbol} ${r.run.timeframe}`}</TextLink> : k === 'range' ? <span className="whitespace-nowrap text-xs">{date(r.run.range_start, false)} – {date(r.run.range_end, false)}</span> : <N>{show(k, (r.run.metrics as Record<string, Record<string, number | null>>).full?.[k])}</N>) })),
                ]} />
              </Card>
            </>
          )
        }}
      </Load>}
    </Page>
  )
}
