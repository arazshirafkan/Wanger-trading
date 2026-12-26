import { Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { useApi, useSave, type S } from '@/api/client'
import type { Answer, Fact, Strategy } from '@/api/types'
import { useT } from '@/i18n'
import { formatMoney, formatNumber, formatPercent, formatPrice, useDate } from '@/i18n/format'
import { Area, Badge, Button, Card, Check, ConfirmButton, Empty, ErrorNote, Field, LinkButton, Load, Notice, Page, Select } from '@/ui'
import { InstrumentSelect, TimeframeSelect } from './shared'

const WORKFLOWS = ['market_research', 'indicator_explanation', 'historical_comparison', 'macro_overview', 'portfolio_review', 'risk_explanation', 'journal_analysis', 'strategy_review', 'learning_assistant', 'report_generation'] as const
const ABOUT_INSTRUMENT = ['market_research', 'indicator_explanation', 'historical_comparison']

/** Fact codes carry raw values; this renders them in the reader's language. */
function useFactText() {
  const { t, code } = useT()
  return (f: Pick<Fact, 'code' | 'params'>) => {
    const p = f.params as Record<string, string | number | null>
    const pct = (v: unknown, d = 1) => formatPercent(v as number, d)
    const values: Record<string, unknown> = { ...p }
    for (const k of ['last', 'high', 'low']) if (k in p) values[k] = formatPrice(p[k])
    for (const k of ['change', 'annualised', 'confidence', 'share', 'daily_loss_used', 'daily_loss_limit', 'weekly_loss_used', 'weekly_loss_limit', 'total_return', 'max_drawdown', 'buy_and_hold', 'fee_rate', 'slippage_rate', 'distance', 'recent', 'previous', 'year_ago', 'weight', 'risk_share', 'var_95', 'cvar_95']) if (k in p && f.code !== 'insight') values[k] = pct(p[k], k.includes('rate') ? 2 : 1)
    for (const k of ['equity', 'gross', 'net', 'expectancy']) if (k in p) values[k] = formatMoney(p[k], p.currency as string)
    if ('freshness' in p) values.freshness = code('freshness', p.freshness as string)
    if ('label' in p && 'aspect' in p) { values.label = code('regime', p.label as string); values.aspect = code('regime_part', p.aspect as string) }
    if ('state' in p) values.state = code('risk_state', p.state as string)
    if ('segment' in p) values.segment = code('backtest', p.segment as string)
    if ('flag' in p) values.flag = code('flag', p.flag as string)
    if ('insight' in p) { values.insight = code('insight_name', p.insight as string); values.confidence = code('confidence', p.confidence as string) }
    if (f.code === 'metric') {
      const m = p.metric as string
      values.metric = code('metric', m)
      values.value = ['win_rate', 'max_drawdown_pct'].includes(m) ? pct(p.value) : ['net_pnl', 'expectancy'].includes(m) ? formatMoney(p.value, p.currency as string) : formatNumber(p.value, { maximumFractionDigits: 2 })
    }
    if (f.code === 'analysis_score') Object.assign(values, { label: code('bias', p.label as string), score: formatNumber(p.score, { minimumFractionDigits: 2, signDisplay: 'exceptZero' }), confirmation: code('confirmation', p.confirmation as string) })
    if (f.code === 'indicator') Object.assign(values, { name: code('indicator_name', p.name as string), value: formatNumber(p.value, { maximumFractionDigits: 4 }) })
    if (f.code === 'definition') return code('definition', p.name as string)
    if (f.code === 'level') Object.assign(values, { kind: code('structure', p.kind as string), price: formatPrice(p.price) })
    if (f.code === 'market_risk') return `${p.symbol}: ${code('market_risk', p.risk as string, { percentile: pct(p.percentile, 0), rsi: formatNumber(p.rsi, { maximumFractionDigits: 0 }), ratio: formatNumber(p.ratio, { maximumFractionDigits: 2 }), kurtosis: formatNumber(p.excess_kurtosis, { maximumFractionDigits: 1 }) })}`
    if (f.code === 'portfolio_value') values.value = formatMoney(p.value, p.currency as string)
    if (f.code === 'macro') return code('fact', p.points == null && p.change == null ? 'macro_plain' : 'macro', { series: code('macro_name', p.series as string), value: 'rate' in p ? pct(p.rate, 2) : formatNumber(p.value, { maximumFractionDigits: 2 }), change: 'points' in p ? t('macro.points', { value: formatNumber(p.points, { maximumFractionDigits: 2, minimumFractionDigits: 2, signDisplay: 'exceptZero' }) }) : formatPercent(p.change, 1, true), since: code('macro_since', p.change_kind as string) })
    if (f.code === 'metric' && p.metric === 'sharpe') return code('fact', 'metric_daily', values)
    return code('fact', f.code, values)
  }
}

export function AnswerView({ a, facts }: { a: Answer; facts: Fact[] }) {
  const { t, code } = useT()
  const date = useDate()
  const text = useFactText()
  const cites = (list: string[]) => list.map((c) => <a key={c} href={`#fact-${c}`} className="num ms-1 rounded bg-raised px-1 text-xs underline">{c}</a>)
  const reading = (r: Answer['readings'][number]) => {
    const p = r.params as Record<string, string | number>
    const ratio = ['low', 'high', 'share', 'used', 'confidence', 'strategy', 'benchmark', 'recent', 'previous', 'weight']
    return code('reading', r.code, { ...Object.fromEntries(Object.entries(p).map(([k, v]) => [k, ratio.includes(k) ? formatPercent(v, 0) : v])), label: code('regime', p.label as string), flag: code('flag', p.flag as string), value: p.currency ? formatMoney(p.value, p.currency as string) : formatNumber(p.value, { maximumFractionDigits: 1 }), series: code('macro_name', p.series as string), freshness: code('freshness', p.freshness as string) })
  }
  return (
    <div className="grid gap-4 text-sm">
      {a.notice && <Notice tone="warn">{code('ai_notice', a.notice)}</Notice>}
      {a.statements && (
        <section className="grid gap-3">
          <h3 className="font-medium">{t('research.model_says')} <Badge tone="info">{a.engine}</Badge></h3>
          {(['facts', 'interpretation', 'speculation'] as const).map((c) => {
            const rows = a.statements!.filter((s) => s.category === c)
            return rows.length > 0 && <div key={c}><p className="mb-1 text-xs text-muted">{code('statement', c)}</p><ul className="prose-w list-disc space-y-1 ps-5">{rows.map((s, i) => <li key={i}>{s.text}{cites(s.cites)}</li>)}</ul></div>
          })}
        </section>
      )}
      <section>
        <h3 className="font-medium">{t('research.readings')}</h3>
        <p className="mb-1 text-xs text-muted">{t('research.readings_note')}</p>
        {a.readings.length === 0 ? <p className="text-muted">{t('research.no_readings')}</p> : <ul className="prose-w list-disc space-y-1 ps-5">{a.readings.map((r, i) => <li key={i}>{reading(r)}{cites(r.cites)}</li>)}</ul>}
      </section>
      <section>
        <h3 className="mb-1 font-medium">{t('research.facts')}</h3>
        <ol className="grid gap-1.5">
          {facts.map((f) => <li key={f.key} id={`fact-${f.key}`} className="grid grid-cols-[2.5rem_1fr] gap-2 border-b border-line pb-1.5"><span className="num text-muted">{f.key}</span><span><span className="block">{text(f)}</span><span className="text-xs text-muted">{code('fact_category', f.category)} · {f.source.startsWith('learning:') ? code('method', f.source.slice(9)) : code('fact_source', f.source)}{f.as_of && ` · ${date(f.as_of)}`}</span></span></li>)}
        </ol>
      </section>
      {a.unavailable.length > 0 && <section><h3 className="mb-1 font-medium">{t('research.missing')}</h3><ul className="list-disc ps-5 text-muted">{a.unavailable.map((u, i) => <li key={i}>{code('what', u.what)}: {code('reason', u.reason, { n: '' })}</li>)}</ul></section>}
    </div>
  )
}

interface Status { llm_configured: boolean; model: string | null; is_local: boolean | null; consent: boolean; llm_usable: boolean }

export function Research() {
  const { t, code } = useT()
  const date = useDate()
  const [params, setParams] = useSearchParams()
  const id = params.get('s')
  const status = useApi<Status>('/research/status')
  const sessions = useApi<S['SessionSummary'][]>('/research/sessions')
  const session = useApi<S['SessionDetail']>(id ? `/research/sessions/${id}` : null)
  const strategies = useApi<Strategy[]>('/strategies')
  const [f, setF] = useState({ workflow: WORKFLOWS.find((w) => w === params.get('w')) ?? 'market_research', question: '', instrument_id: params.get('i') ?? '', strategy_id: '', timeframe: '1d', use_ai: true })
  const ask = useSave<S['SessionDetail']>(['/research', '/me/entitlements'], (s) => { setParams({ s: s.id }); setF((x) => ({ ...x, question: '' })) })
  const remove = useSave(['/research'], () => setParams({}))
  const workflow = session.data?.workflow ?? f.workflow
  const usable = !!status.data?.llm_usable
  return (
    <Page title={t('nav.research')} intro={t('research.intro')} actions={id && <Button variant="secondary" onClick={() => setParams({})}>{t('research.new')}</Button>}>
      {status.data && !usable && <Notice>{status.data.llm_configured ? <>{t('research.consent_needed')} <LinkButton to="/settings" variant="ghost">{t('nav.settings')}</LinkButton></> : t('research.rules_only')}</Notice>}
      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_18rem]">
        <div className="grid gap-5">
          {id && <Load q={session}>{(s) => <>{s.messages.map((m) => (m.role === 'user' ? <p key={m.id} className="justify-self-end rounded-lg bg-raised px-4 py-2.5 text-sm">{String(m.content.text)}</p> : <Card key={m.id} note={date(m.created_at)}><AnswerView a={m.content as unknown as Answer} facts={m.citations.map((c) => ({ key: c.key, category: c.category, source: c.source, as_of: c.as_of, code: String(c.fact.code), params: c.fact.params as Record<string, unknown> }))} /></Card>))}</>}</Load>}
          <Card title={id ? t('research.follow_up') : t('research.ask')}>
            <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); ask.mutate({ path: '/research/ask', body: { workflow, question: f.question, instrument_id: f.instrument_id || null, strategy_id: f.strategy_id || null, timeframe: f.timeframe, session_id: id, use_ai: f.use_ai && usable } }) }}>
              <div className="grid gap-3 sm:grid-cols-3">
                {!id && <Field label={t('research.workflow')} hint={code('workflow_help', workflow)}><Select value={f.workflow} onChange={(w) => setF({ ...f, workflow: w as typeof f.workflow })} options={WORKFLOWS.map((w) => [w, code('workflow', w)] as const)} /></Field>}
                {ABOUT_INSTRUMENT.includes(workflow) && <><InstrumentSelect value={f.instrument_id} onChange={(v) => setF({ ...f, instrument_id: v })} only={(i) => !!i.source_id} /><TimeframeSelect value={f.timeframe} onChange={(v) => setF({ ...f, timeframe: v })} /></>}
                {workflow === 'strategy_review' && <Field label={t('common.strategy')}><Select required value={f.strategy_id} onChange={(v) => setF({ ...f, strategy_id: v })} options={[['', t('common.choose')], ...(strategies.data ?? []).map((s) => [s.id, s.name] as const)]} /></Field>}
              </div>
              {!id && f.question === '' && <div className="flex flex-wrap gap-2" role="group" aria-label={t('research.examples')}>{[1, 2].map((n) => <Button key={n} variant="secondary" className="!min-h-9 text-start" onClick={() => setF({ ...f, question: code('example_question', `${workflow}_${n}`) })}>{code('example_question', `${workflow}_${n}`)}</Button>)}</div>}
              <Field label={t('research.question')}><Area required minLength={3} maxLength={1000} value={f.question} onChange={(e) => setF({ ...f, question: e.target.value })} /></Field>
              {usable && <Check label={t('research.use_model', { model: status.data!.model ?? '' })} checked={f.use_ai} onChange={(e) => setF({ ...f, use_ai: e.target.checked })} />}
              <ErrorNote error={ask.error} />
              <div><Button type="submit" busy={ask.isPending}>{t('research.submit')}</Button></div>
            </form>
          </Card>
        </div>
        <Card title={t('research.history')}>
          <Load q={sessions} empty={<Empty title={t('research.none')} />}>
            {(rows) => <ul className="grid gap-1">{rows.map((s) => <li key={s.id} className="flex items-center gap-1"><button type="button" aria-current={s.id === id || undefined} onClick={() => setParams({ s: s.id })} className={`min-h-10 min-w-0 flex-1 rounded-md px-2 py-1 text-start text-sm hover:bg-raised ${s.id === id ? 'bg-raised font-medium' : ''}`}><span className="block truncate">{s.title}</span><span className="text-xs text-muted">{code('workflow', s.workflow)}</span></button><ConfirmButton label={t('common.delete')} title={t('research.delete_title')} body={s.title} onConfirm={() => remove.mutate({ method: 'DELETE', path: `/research/sessions/${s.id}` })}><Trash2 size={15} /></ConfirmButton></li>)}</ul>}
          </Load>
        </Card>
      </div>
      <p className="prose-w text-xs text-muted">{t('research.limits')}</p>
    </Page>
  )
}
