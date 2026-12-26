import { useApi } from '@/api/client'
import type { Overview as Data, RiskStatus } from '@/api/types'
import { LineChart } from '@/charts'
import { useT } from '@/i18n'
import { formatMoney, formatNumber, formatPercent, formatPrice, useDate } from '@/i18n/format'
import { Badge, Card, Empty, LinkButton, Load, N, Notice, Page, Pnl, Scale, Stat, Stats, Table } from '@/ui'
import { Direction, MetricValue, StatusBadge, TextLink } from './shared'

export function RiskToday({ s }: { s: RiskStatus }) {
  const { t } = useT()
  const periods = [['risk.daily_loss', 'risk.daily_loss_label', s.daily_loss_used, s.daily_loss_limit], ['risk.weekly_loss', 'risk.weekly_loss_label', s.weekly_loss_used, s.weekly_loss_limit]] as const
  const breached = periods.find(([, , used, limit]) => used !== null && Number(used) >= Number(limit))?.[0]
  return (
    <div className="grid gap-3">
      {(s.state === 'warning' || s.state === 'breached') && <Notice tone={s.state === 'breached' ? 'bad' : 'warn'} role="alert">{t(breached === 'risk.weekly_loss' ? 'risk.week_breached' : breached ? 'risk.breached' : 'risk.near_limit')}</Notice>}
      {periods.map(([label, spoken, used, limit]) => (
        <div key={label}>
          <div className="mb-1 flex justify-between text-sm"><span>{t(label)}</span><N>{used === null ? '—' : `${formatPercent(used)} / ${formatPercent(limit)}`}</N></div>
          <Scale value={Number(used ?? 0)} limit={Number(limit)} tone={Number(used ?? 0) >= Number(limit) ? 'down' : 'brass'} label={t(spoken, { used: formatPercent(used), limit: formatPercent(limit) })} />
        </div>
      ))}
      <Stats>
        <Stat label={t('risk.realised_today')}><Pnl value={s.realised_today} currency={s.currency} /></Stat>
        <Stat label={t('risk.realised_week')}><Pnl value={s.realised_week} currency={s.currency} /></Stat>
        <Stat label={t('risk.open_positions')}><N>{s.open_positions} / {s.open_positions_limit}</N></Stat>
        <Stat label={t('risk.trades_today')}><N>{s.trades_today}</N></Stat>
      </Stats>
    </div>
  )
}

export function Overview() {
  const { t, code } = useT()
  const date = useDate()
  const curve = (start: unknown) => (start ? t('performance.account_curve') : t('performance.equity'))
  const q = useApi<Data>('/overview', { refetchInterval: 30_000 })
  return (
    <Page title={t('nav.overview')} intro={t('overview.intro')} actions={<LinkButton to="/decisions/new">{t('decisions.new')}</LinkButton>}>
      <Load q={q}>
        {(d) => {
          const steps = [
            [d.risk.configured, 'overview.step_risk', '/risk'],
            [d.paper_accounts.length > 0, 'overview.step_paper', '/paper'],
            [d.decisions.length > 0, 'overview.step_decision', '/decisions/new'],
            [d.trades.length > 0, 'overview.step_journal', '/journal'],
          ] as const
          const p = d.performance
          return (
            <>
              {steps.some(([done]) => !done) && (
                <Card title={t('overview.start')}>
                  <ol className="grid gap-2 text-sm sm:grid-cols-2 xl:grid-cols-4">
                    {steps.map(([done, k, to], i) => (
                      <li key={k} className="flex items-start gap-2"><span className="num grid size-6 shrink-0 place-items-center rounded-full border border-line-strong text-xs">{done ? '✓' : i + 1}</span>{done ? <span className="text-muted">{t(k)}</span> : <TextLink to={to}>{t(k)}</TextLink>}</li>
                    ))}
                  </ol>
                </Card>
              )}
              <div className="grid gap-5 lg:grid-cols-3">
                <Card title={t('overview.risk_today')} className="lg:col-span-1">
                  {d.risk.configured ? <RiskToday s={d.risk} /> : <Empty title={t('risk.no_profile')} action={<LinkButton to="/risk" variant="secondary">{t('risk.create_profile')}</LinkButton>}>{t('risk.no_profile_body')}</Empty>}
                </Card>
                <Card title={t('overview.results')} note={t('overview.results_note', { n: p.sample_size })} className="lg:col-span-2">
                  <Stats>
                    {(['net_pnl', 'win_rate', 'expectancy', 'max_drawdown_pct'] as const).map((k) => <Stat key={k} label={code('metric', k)}><MetricValue name={k} m={p.metrics[k]} currency={p.currency} /></Stat>)}
                  </Stats>
                  {p.equity_curve.length > 1 && (
                    <div className="mt-4"><LineChart label={curve(p.starting_equity)} height={190} x={p.equity_curve.map(([ts]) => Date.parse(ts))} series={[{ name: curve(p.starting_equity), color: 'var(--c1)', points: p.equity_curve.map(([, v]) => +v) }]} baseline={Number(p.starting_equity ?? 0)} formatX={(v) => date(v, false)} formatY={(v) => formatMoney(v)} /></div>
                  )}
                </Card>
              </div>
              <div className="grid gap-5 lg:grid-cols-2">
                <Card title={t('overview.accounts')}>
                  {d.paper_accounts.length + d.portfolios.length === 0 ? <Empty title={t('overview.no_accounts')} action={<LinkButton to="/paper" variant="secondary">{t('paper.create')}</LinkButton>} /> : (
                    <Table caption={t('overview.accounts')} rows={[...d.paper_accounts.map((a) => ({ ...a, kind: 'paper', total: a.equity, n: a.positions })), ...d.portfolios.map((a) => ({ ...a, kind: 'portfolio', total: a.value, n: a.holdings }))]} id={(a) => a.id} columns={[
                      { head: t('common.name'), cell: (a) => <TextLink to={a.kind === 'paper' ? `/paper?account=${a.id}` : `/portfolio?id=${a.id}`}>{a.name}</TextLink> },
                      { head: t('common.type'), cell: (a) => code('scope', a.kind) },
                      { head: t('common.value'), end: true, cell: (a) => (a.complete ? <N>{formatMoney(a.total, a.currency)}</N> : <Badge tone="warn">{t('common.price_missing')}</Badge>) },
                      { head: t('common.unrealised'), end: true, cell: (a) => <Pnl value={a.unrealised_pnl} currency={a.currency} /> },
                    ]} />
                  )}
                </Card>
                <Card title={t('overview.decisions')}>
                  {d.decisions.length === 0 ? <Empty title={t('decisions.none')} action={<LinkButton to="/decisions/new" variant="secondary">{t('decisions.new')}</LinkButton>}>{t('decisions.none_body')}</Empty> : (
                    <Table caption={t('overview.decisions')} rows={d.decisions} id={(x) => x.id} columns={[
                      { head: t('common.instrument'), cell: (x) => <TextLink to={`/decisions/${x.id}`}>{x.symbol}</TextLink> },
                      { head: t('common.direction'), cell: (x) => <Direction value={x.direction} /> },
                      { head: t('decisions.score'), end: true, cell: (x) => <N>{x.snapshot ? formatPercent(x.snapshot.score, 0) : '—'}</N> },
                      { head: t('common.status'), cell: (x) => <StatusBadge group="decision_status" value={x.status} /> },
                    ]} />
                  )}
                </Card>
                <Card title={t('overview.trades')}>
                  {d.trades.length === 0 ? <Empty title={t('journal.none')}>{t('journal.none_body')}</Empty> : (
                    <Table caption={t('overview.trades')} rows={d.trades} id={(x) => x.id} columns={[
                      { head: t('common.instrument'), cell: (x) => <TextLink to={`/journal/${x.id}`}>{x.symbol}</TextLink> },
                      { head: t('common.direction'), cell: (x) => <Direction value={x.direction} /> },
                      { head: t('journal.entry'), end: true, cell: (x) => <N>{formatPrice(x.entry_price)}</N> },
                      { head: t('common.net_pnl'), end: true, cell: (x) => (x.net_pnl === null ? <StatusBadge group="trade_status" value={x.status} /> : <Pnl value={x.net_pnl} currency={x.quote_currency} />) },
                    ]} />
                  )}
                </Card>
                <Card title={t('overview.insights')}>
                  {d.insights.length === 0 ? <p className="text-sm text-muted">{t('overview.no_insights')}</p> : (
                    <ul className="grid gap-2 text-sm">{d.insights.map((i) => <li key={i.id}><TextLink to="/learning">{code('insight_name', i.code)}</TextLink> <span className="text-muted">· {t('learning.sample', { n: i.sample_size })}</span></li>)}</ul>
                  )}
                  <h3 className="mt-4 mb-2 text-sm font-medium">{t('overview.sources')}</h3>
                  <ul className="flex flex-wrap gap-2 text-sm">{d.sources.map((s) => <li key={s.id}><Badge tone={!s.configured ? 'neutral' : s.status === 'ok' ? 'good' : s.status === 'unknown' ? 'neutral' : 'warn'}>{s.name}: {!s.configured ? t('source.not_configured') : code('source', s.status)}{s.latency_ms !== null && s.configured && <N>&nbsp;{formatNumber(s.latency_ms)} ms</N>}</Badge></li>)}</ul>
                </Card>
              </div>
            </>
          )
        }}
      </Load>
    </Page>
  )
}
