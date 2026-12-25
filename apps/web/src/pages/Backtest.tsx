import { useMemo } from 'react'
import { useNavigate, useParams } from 'react-router'
import { useApi, useSave } from '@/api/client'
import type { RunDetail } from '@/api/types'
import { LineChart } from '@/charts'
import { useT } from '@/i18n'
import { formatMoney, formatNumber, formatPercent, formatPrice, useDate } from '@/i18n/format'
import { Badge, Card, ConfirmButton, ErrorNote, LinkButton, Load, N, Notice, Page, Pnl, Scale, Stat, Stats, Table } from '@/ui'
import { Direction, StatusBadge } from './shared'

interface Diagnostics {
  flags: { code: string; severity: string; value: number; threshold: number }[]; trials: number; split_at: number; deflated_sharpe_probability: number | null
  walk_forward: { folds: { fold: number; params: Record<string, number>; test_from: number; test_to: number; train_sharpe: number | null; test_sharpe: number | null; test_return: number; test_trades: number }[]; combined_test_return: number } | null
  sensitivity: { parameter: string; value: number; sharpe: number | null; total_return: number }[]; monte_carlo: { runs: number; final_return: Record<string, number>; max_drawdown: Record<string, number>; probability_of_loss: number } | null
}
const ROWS = ['total_return', 'buy_and_hold_return', 'cagr', 'max_drawdown', 'sharpe', 'sortino', 'win_rate', 'profit_factor', 'average_trade_return', 'exposure', 'trades', 'bars'] as const
const RATIO = new Set(['sharpe', 'sortino', 'profit_factor'])
const show = (k: string, v: number | null | undefined) => (v == null ? '—' : k === 'trades' || k === 'bars' ? formatNumber(v) : RATIO.has(k) ? formatNumber(v, { maximumFractionDigits: 2 }) : formatPercent(v, 1, k.endsWith('return')))

function Result({ r }: { r: RunDetail }) {
  const { t, code } = useT()
  const date = useDate()
  const d = r.diagnostics as unknown as Diagnostics
  const info = r.data_info as { bars: number; source: string; first: string; last: string; missing_bars: number; price_kind: string }
  const chart = useMemo(() => {
    const e = r.equity as [number, number, number][]
    return { x: e.map((p) => p[0] * 1000), strategy: e.map((p) => p[1]), hold: e.map((p) => p[2]) }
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
      </Card>
      <div className="grid items-start gap-5 xl:grid-cols-2">
        <Card title={t('backtest.metrics')}>
          <Table caption={t('backtest.metrics')} rows={[...ROWS]} id={(k) => k} columns={[{ head: '', cell: (k) => code('bt_metric', k) }, ...(['full', 'in_sample', 'out_of_sample'] as const).map((s) => ({ head: code('backtest', s), end: true, cell: (k: string) => <N>{show(k, r.metrics[s]?.[k])}</N> }))]} />
        </Card>
        <div className="grid gap-5">
          <Card title={t('backtest.walk')} note={t('backtest.walk_note')}>
            {!d.walk_forward ? <p className="text-sm text-muted">{t('backtest.not_enough')}</p> : <><p className="mb-2 text-sm">{t('backtest.walk_total')} <Pnl value={d.walk_forward.combined_test_return} text={formatPercent(d.walk_forward.combined_test_return, 1, true)} /></p><Table caption={t('backtest.walk')} rows={d.walk_forward.folds} id={(f) => String(f.fold)} columns={[
              { head: t('backtest.period'), cell: (f) => `${date(f.test_from * 1000, false)} – ${date(f.test_to * 1000, false)}` }, { head: t('strategy.params'), cell: (f) => <N>{Object.entries(f.params).map(([k, v]) => `${k}=${v}`).join(' ')}</N> },
              { head: t('backtest.train_sharpe'), end: true, cell: (f) => <N>{show('sharpe', f.train_sharpe)}</N> }, { head: t('backtest.test_sharpe'), end: true, cell: (f) => <N>{show('sharpe', f.test_sharpe)}</N> }, { head: t('backtest.test_return'), end: true, cell: (f) => <Pnl value={f.test_return} text={formatPercent(f.test_return, 1, true)} /> },
            ]} /></>}
          </Card>
          <Card title={t('backtest.monte')} note={t('backtest.monte_note')}>
            {!d.monte_carlo ? <p className="text-sm text-muted">{t('backtest.not_enough')}</p> : <Stats>{([['bad_return', d.monte_carlo.final_return['5']], ['median_return', d.monte_carlo.final_return['50']], ['good_return', d.monte_carlo.final_return['95']], ['median_drawdown', d.monte_carlo.max_drawdown['50']], ['bad_drawdown', d.monte_carlo.max_drawdown['95'] ], ['probability_of_loss', d.monte_carlo.probability_of_loss]] as const).map(([k, v]) => <Stat key={k} label={code('monte', k)}><N>{formatPercent(v, 1)}</N></Stat>)}</Stats>}
          </Card>
        </div>
      </div>
      {sensitivity.size > 0 && <Card title={t('backtest.sensitivity')} note={t('backtest.sensitivity_note')}><div className="grid gap-5 md:grid-cols-2">{[...sensitivity].map(([name, rows]) => <div key={name}><h3 className="num mb-1 text-sm">{name}</h3><Table caption={`${t('backtest.sensitivity')} ${name}`} rows={rows} id={(s) => String(s.value)} columns={[{ head: t('common.value'), cell: (s) => <N>{formatNumber(s.value)}</N> }, { head: 'Sharpe', end: true, cell: (s) => <N>{show('sharpe', s.sharpe)}</N> }, { head: code('bt_metric', 'total_return'), end: true, cell: (s) => <N>{formatPercent(s.total_return, 1, true)}</N> }]} /></div>)}</div></Card>}
      <Card title={t('performance.trades')}>
        <Table caption={t('performance.trades')} rows={(r.trades as { entry_ts: number; exit_ts: number; direction: number; entry_price: number; exit_price: number; pnl: number; return_pct: number; reason: string }[]).slice(-200).reverse()} id={(_, i) => String(i)} columns={[
          { head: t('journal.opened'), cell: (x) => date(x.entry_ts * 1000) }, { head: t('journal.closed'), cell: (x) => date(x.exit_ts * 1000) }, { head: t('common.direction'), cell: (x) => <Direction value={x.direction > 0 ? 'long' : 'short'} /> },
          { head: t('journal.entry'), end: true, cell: (x) => <N>{formatPrice(x.entry_price)}</N> }, { head: t('journal.exit'), end: true, cell: (x) => <N>{formatPrice(x.exit_price)}</N> }, { head: t('common.net_pnl'), end: true, cell: (x) => <Pnl value={x.pnl} /> }, { head: t('backtest.reason'), cell: (x) => code('exit_reason', x.reason) },
        ]} />
      </Card>
      <Card title={t('backtest.reproduce')}>
        <Stats>
          <Stat label={t('common.source')}>{info.source}</Stat><Stat label={code('bt_metric', 'bars')}><N>{info.bars}</N></Stat><Stat label={t('backtest.missing')}><N>{info.missing_bars}</N></Stat>
          <Stat label={t('risk.fee')}><N>{formatPercent(r.config.fee_rate as number)}</N></Stat><Stat label={t('risk.slippage')}><N>{formatPercent(r.config.slippage_rate as number)}</N></Stat><Stat label={t('backtest.allocation')}><N>{formatPercent(r.config.allocation as number, 0)}</N></Stat>
        </Stats>
        <p className="mt-3 text-xs text-muted">{t('backtest.assumptions')}</p>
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
