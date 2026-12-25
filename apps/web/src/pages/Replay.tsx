import { CheckCircle2, ShieldCheck, ShieldX, TriangleAlert } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useParams, useSearchParams } from 'react-router'
import { useApi, useSave, type S } from '@/api/client'
import type { Bar, Replay } from '@/api/types'
import { PriceChart, type Level, type PriceBar } from '@/charts/PriceChart'
import { useT } from '@/i18n'
import { formatNumber, formatPercent, formatPrice, useDate } from '@/i18n/format'
import { Area, Button, Card, Empty, ErrorNote, Field, LinkButton, Load, N, Notice, Page, Pager, Pnl, Scale, Select, Stat, Stats, Table, toast } from '@/ui'
import { AssessmentView, Timeline } from './Decisions'
import { Direction, StatusBadge, TextLink } from './shared'

export function ReplayList() {
  const { t } = useT()
  const date = useDate()
  const [offset, setOffset] = useState(0)
  const q = useApi<S['Page_DecisionOut_']>(`/replay?limit=25&offset=${offset}`)
  return (
    <Page title={t('nav.replay')} intro={t('replay.intro')}>
      <Card>
        <Load q={q} empty={(d) => d.total === 0 && <Empty title={t('replay.none')} action={<LinkButton to="/decisions/new">{t('decisions.new')}</LinkButton>}>{t('replay.none_body')}</Empty>}>
          {(d) => <><Table caption={t('nav.replay')} rows={d.items} id={(x) => x.id} columns={[
            { head: t('replay.decided'), cell: (x) => <TextLink to={`/replay/${x.id}`}>{date(x.snapshot?.decided_at)}</TextLink> },
            { head: t('common.instrument'), cell: (x) => <N>{x.symbol} {x.timeframe}</N> },
            { head: t('common.direction'), cell: (x) => <Direction value={x.direction} /> },
            { head: t('decisions.score'), end: true, cell: (x) => <N>{formatPercent(x.snapshot?.score, 0)}</N> },
            { head: t('common.status'), cell: (x) => <StatusBadge group="decision_status" value={x.status} /> },
          ]} /><Pager total={d.total} limit={25} offset={offset} onChange={setOffset} /></>}
        </Load>
      </Card>
    </Page>
  )
}

const bar = (b: Bar): PriceBar => ({ ts: b.ts, open: b.o, high: b.h, low: b.l, close: b.c })

function Review({ r }: { r: Replay }) {
  const { t } = useT()
  const [f, setF] = useState({ decision: String(r.review?.decision_rating ?? ''), execution: String(r.review?.execution_rating ?? ''), lessons: r.review?.lessons ?? '' })
  const save = useSave<Replay>([`/replay/${r.id}`], () => toast(t('common.saved')))
  const rating = [['', t('common.not_set')], ...[1, 2, 3, 4, 5].map((n) => [String(n), `${n} / 5`] as const)] as const
  return (
    <Card title={t('replay.review')} note={t('replay.review_note')}>
      <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); save.mutate({ method: 'PUT', path: `/replay/${r.id}/review`, body: { decision_rating: f.decision ? Number(f.decision) : null, execution_rating: f.execution ? Number(f.execution) : null, lessons: f.lessons } }) }}>
        <div className="grid grid-cols-2 gap-3">
          <Field label={t('replay.rate_decision')}><Select value={f.decision} onChange={(v) => setF({ ...f, decision: v })} options={rating} /></Field>
          <Field label={t('replay.rate_execution')}><Select value={f.execution} onChange={(v) => setF({ ...f, execution: v })} options={rating} /></Field>
        </div>
        <Field label={t('replay.lessons')}><Area value={f.lessons} onChange={(e) => setF({ ...f, lessons: e.target.value })} /></Field>
        <ErrorNote error={save.error} />
        <div><Button type="submit" busy={save.isPending}>{t('common.save')}</Button></div>
      </form>
    </Card>
  )
}

export function ReplayPage() {
  const { id } = useParams()
  const { t, code } = useT()
  const date = useDate()
  const [params, setParams] = useSearchParams()
  // The outcome stays hidden until asked for, so the decision can be judged without hindsight.
  const revealed = params.get('outcome') === '1'
  const q = useApi<Replay>(`/replay/${id}`)
  const r = q.data
  const bars = useMemo(() => (r ? [...r.content.market.candles, ...(revealed ? r.after.candles : [])].map(bar) : []), [r, revealed])
  const plan = r?.content.plan
  const levels = useMemo<Level[]>(() => (plan ? [{ price: plan.entry_price, label: t('decisions.entry'), tone: 'entry' }, ...(plan.stop_loss ? [{ price: plan.stop_loss, label: t('decisions.stop'), tone: 'stop' as const }] : []), ...plan.take_profits.map((p, i) => ({ price: p, label: t('decisions.target_n', { n: i + 1 }), tone: 'target' as const }))] : []), [plan]) // eslint-disable-line react-hooks/exhaustive-deps -- labels follow the plan
  const markers = useMemo(() => (r && revealed && r.content.market.candles.length ? [{ ts: r.content.market.candles.at(-1)!.ts, label: t('replay.decided'), up: r.content.plan.direction === 'long' }] : []), [r, revealed]) // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Load q={q}>
      {(d) => {
        const c = d.content
        const { execution, outcome } = d.analysis
        return (
          <Page title={t('replay.title', { symbol: c.instrument.symbol })} intro={t('replay.at', { at: date(d.decided_at) })} actions={<><Direction value={c.plan.direction} />{d.trade_id && revealed && <LinkButton to={`/journal/${d.trade_id}`} variant="secondary">{t('replay.open_trade')}</LinkButton>}<Button variant={revealed ? 'secondary' : 'primary'} onClick={() => setParams(revealed ? {} : { outcome: '1' }, { replace: true })}>{revealed ? t('replay.hide') : t('replay.reveal')}</Button></>}>
            <Card title={revealed ? t('replay.chart_after') : t('replay.chart_before')} note={revealed ? t('replay.chart_after_note') : t('replay.chart_before_note')}>
              {bars.length ? <PriceChart bars={bars} levels={levels} markers={markers} label={t('replay.title', { symbol: c.instrument.symbol })} /> : <p className="text-sm text-muted">{code('limitation', 'no_market_snapshot')}</p>}
              {revealed && !d.after.available && <p className="mt-2 text-sm text-muted">{code('reason', d.after.reason)}</p>}
            </Card>
            {revealed && (
              <>
                <Card title={t('replay.separate')} note={t('replay.separate_note')}>
                  <div className="grid gap-5 md:grid-cols-3">
                    <div><h3 className="font-medium">{t('replay.decision_quality')}</h3><p className="num text-2xl font-semibold">{formatPercent(d.analysis.decision.score, 0)}</p><Scale value={Number(d.analysis.decision.score)} label={t('replay.decision_quality')} /><p className="mt-1 text-sm text-muted">{t('replay.decision_basis')}</p></div>
                    <div><h3 className="font-medium">{t('replay.execution_quality')}</h3>{execution.score === undefined ? <p className="text-sm text-muted">{t('replay.not_executed')}</p> : <><p className="num text-2xl font-semibold">{formatPercent(execution.score, 0)}</p><Scale value={Number(execution.score)} label={t('replay.execution_quality')} /></>}</div>
                    <div><h3 className="font-medium">{t('replay.outcome')}</h3>{outcome.net_pnl === undefined ? <p className="text-sm text-muted">{t('replay.no_outcome')}</p> : <><p className="text-2xl font-semibold"><Pnl value={outcome.net_pnl} currency={outcome.currency} /></p><p className="text-sm text-muted"><N>{formatNumber(outcome.r_multiple, { maximumFractionDigits: 2, signDisplay: 'exceptZero' })} R</N></p></>}</div>
                  </div>
                  {d.analysis.quadrant && <div className="mt-4"><Notice>{code('quadrant', d.analysis.quadrant)}</Notice></div>}
                </Card>
                {execution.findings.length > 0 && (
                  <Card title={t('replay.findings')}>
                    <ul className="grid gap-2 text-sm">{execution.findings.map((f) => { const p = f.params; const Icon = f.ok ? CheckCircle2 : TriangleAlert; return <li key={f.code} className="flex gap-2"><Icon size={17} className={`mt-1 shrink-0 ${f.ok ? 'text-up' : 'text-brass'}`} aria-label={f.ok ? t('common.yes') : t('common.no')} /><span>{code('finding', f.code, { planned: f.code === 'quantity' ? formatNumber(p.planned) : formatPrice(p.planned), actual: f.code === 'quantity' ? formatNumber(p.actual) : formatPrice(p.actual), slippage: formatNumber(p.slippage_r, { maximumFractionDigits: 3 }), kind: code('exit_kind', p.kind), exit_price: formatPrice(p.exit_price), planned_hours: formatNumber(p.planned_hours, { maximumFractionDigits: 1 }), actual_hours: formatNumber(p.actual_hours, { maximumFractionDigits: 1 }) })}</span></li> })}</ul>
                  </Card>
                )}
              </>
            )}
            <div className="grid items-start gap-5 xl:grid-cols-2">
              <div className="grid gap-5">
                <Card title={t('replay.known')}>
                  <Stats>
                    <Stat label={t('decisions.entry')}><N>{formatPrice(c.plan.entry_price)}</N></Stat><Stat label={t('decisions.stop')}><N>{formatPrice(c.plan.stop_loss)}</N></Stat><Stat label={t('common.quantity')}><N>{formatNumber(c.plan.quantity)}</N></Stat>
                    {c.market.quote && <Stat label={t('replay.market_price')} note={`${c.market.quote.source} · ${code('freshness', c.market.quote.freshness)}`}><N>{formatPrice(c.market.quote.last)}</N></Stat>}
                    {(['trend', 'volatility'] as const).map((k) => c.market.regime?.[k] && <Stat key={k} label={code('regime_part', k)}>{code('regime', c.market.regime[k].label)}</Stat>)}
                  </Stats>
                  <dl className="prose-w mt-4 grid gap-3 text-sm">{([['decisions.thesis', c.plan.thesis], ['decisions.rationale', c.plan.entry_rationale], ['decisions.invalidation', c.plan.invalidation], ['decisions.evidence', c.plan.evidence.join('\n')]] as const).map(([k, v]) => v && <div key={k}><dt className="text-muted">{t(k)}</dt><dd className="whitespace-pre-wrap">{v}</dd></div>)}</dl>
                  {d.limitations.length > 0 && <ul className="mt-3 list-disc ps-5 text-xs text-muted">{d.limitations.map((l) => <li key={l}>{code('limitation', l)}</li>)}</ul>}
                </Card>
                <AssessmentView a={{ ...c.assessment, currency: c.risk_profile.currency, limitations: [] }} />
              </div>
              <div className="grid gap-5">
                <Review key={d.review?.updated_at ?? 'new'} r={d} />
                <Card title={t('decisions.timeline')}><Timeline events={revealed ? d.events : d.events.filter((e) => e.at <= d.decided_at)} /></Card>
                <Card title={t('replay.integrity')}><p className="flex items-start gap-2 text-sm">{d.integrity.verified ? <ShieldCheck size={18} className="shrink-0 text-up" aria-hidden /> : <ShieldX size={18} className="shrink-0 text-down" aria-hidden />}{d.integrity.verified ? t('replay.verified') : t('replay.tampered')}</p><p className="num mt-2 !whitespace-normal text-xs break-all text-muted">SHA-256 {d.integrity.hash}</p></Card>
              </div>
            </div>
          </Page>
        )
      }}
    </Load>
  )
}
