import { CheckCircle2, CircleDashed, TriangleAlert, XCircle } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router'
import { query, request, useApi, useInvalidate, useSave, type ApiError, type S } from '@/api/client'
import type { Assessment, Decision, Event, Strategy } from '@/api/types'
import { useT } from '@/i18n'
import { formatMoney, formatNumber, formatPercent, formatPrice, useDate } from '@/i18n/format'
import { Area, Badge, Button, Card, Check, ConfirmButton, Dialog, Empty, ErrorNote, Field, Input, LinkButton, Load, N, Notice, Num, Page, Pager, Scale, Select, Stat, Stats, Table, Tabs, toast } from '@/ui'
import { RuleSettings } from './RuleSettings'
import { Direction, EMOTIONS, InstrumentSelect, ScenarioTable, StatusBadge, TextLink, TimeframeSelect, toTick, useCheckText, useInstruments, useProfiles } from './shared'

export function Decisions() {
  const { t, code } = useT()
  const date = useDate()
  const [tab, setTab] = useState<'plans' | 'rules'>('plans')
  const [status, setStatus] = useState('')
  const [offset, setOffset] = useState(0)
  const q = useApi<S['Page_DecisionOut_']>(`/decisions${query({ status, limit: 25, offset })}`)
  return (
    <Page title={t('nav.decisions')} intro={t('decisions.intro')} actions={<LinkButton to="/decisions/new">{t('decisions.new')}</LinkButton>}>
      <Tabs label={t('nav.decisions')} value={tab} onChange={setTab} tabs={[['plans', t('decisions.plans')], ['rules', t('decisions.rules')]]} />
      {tab === 'rules' ? <RuleSettings /> : (
        <Card>
          <div className="mb-3 w-48"><Field label={t('common.status')}><Select value={status} onChange={(v) => { setStatus(v); setOffset(0) }} options={[['', t('common.all')], ...(['draft', 'committed', 'closed', 'abandoned'] as const).map((s) => [s, code('decision_status', s)] as const)]} /></Field></div>
          <Load q={q} empty={(d) => d.total === 0 && <Empty title={t('decisions.none')} action={<LinkButton to="/decisions/new">{t('decisions.new')}</LinkButton>}>{t('decisions.none_body')}</Empty>}>
            {(d) => (
              <>
                <Table caption={t('decisions.plans')} rows={d.items} id={(x) => x.id} columns={[
                  { head: t('common.instrument'), cell: (x) => <TextLink to={`/decisions/${x.id}`}>{x.symbol}</TextLink> },
                  { head: t('common.direction'), cell: (x) => <Direction value={x.direction} /> },
                  { head: t('common.timeframe'), cell: (x) => <N>{x.timeframe}</N> },
                  { head: t('decisions.entry'), end: true, cell: (x) => <N>{formatPrice(x.entry_price)}</N> },
                  { head: t('decisions.stop'), end: true, cell: (x) => <N>{formatPrice(x.stop_loss)}</N> },
                  { head: t('decisions.score'), end: true, cell: (x) => <N>{x.snapshot ? formatPercent(x.snapshot.score, 0) : '—'}</N> },
                  { head: t('common.status'), cell: (x) => <StatusBadge group="decision_status" value={x.status} /> },
                  { head: t('common.created'), cell: (x) => <span className="whitespace-nowrap">{date(x.created_at)}</span> },
                ]} />
                <Pager total={d.total} limit={25} offset={offset} onChange={setOffset} />
              </>
            )}
          </Load>
        </Card>
      )}
    </Page>
  )
}

const BLANK = {
  instrument_id: '', direction: 'long', timeframe: '4h', order_type: 'market', entry_price: '', stop_loss: '', targets: [''], quantity: '', thesis: '', entry_rationale: '', invalidation: '',
  holding_hours: '', evidence: '', emotional_state: '', risk_profile_id: '', strategy_version_id: '',
}
type Form = typeof BLANK
const fromDecision = (d: Decision): Form => ({
  instrument_id: d.instrument_id, direction: d.direction, timeframe: d.timeframe, order_type: d.order_type, entry_price: d.entry_price, stop_loss: d.stop_loss ?? '', targets: d.take_profits.length ? d.take_profits : [''],
  quantity: d.quantity ?? '', thesis: d.thesis, entry_rationale: d.entry_rationale, invalidation: d.invalidation, holding_hours: d.holding_hours ?? '', evidence: d.evidence.join('\n'),
  emotional_state: d.emotional_state ?? '', risk_profile_id: d.risk_profile_id ?? '', strategy_version_id: d.strategy_version_id ?? '',
})
const toBody = ({ targets, evidence, ...f }: Form) => ({
  ...Object.fromEntries(Object.entries(f).map(([k, v]) => [k, v === '' && !['thesis', 'entry_rationale', 'invalidation'].includes(k) ? null : v])),
  take_profits: targets.filter(Boolean), evidence: evidence.split('\n').map((x) => x.trim()).filter(Boolean),
})

function Sizer({ form, onSize }: { form: Form; onSize: (q: string) => void }) {
  const { t } = useT()
  const profiles = useProfiles()
  const profile = profiles.data?.find((p) => p.id === form.risk_profile_id) ?? profiles.data?.find((p) => p.is_default)
  const [risk, setRisk] = useState('')
  const percent = risk || (profile ? String(+(Number(profile.limits.max_risk_per_trade) * 100).toFixed(4)) : '1')
  const calc = useSave<{ size: Record<string, string>; quote_currency: string; currency: string }>([], (r) => onSize(r.size.quantity!))
  const ready = profile && form.instrument_id && form.entry_price && form.stop_loss
  return (
    <div className="grid gap-2 rounded-md bg-raised p-3">
      <div className="flex items-end gap-2">
        <Field label={t('decisions.risk_percent')} className="flex-1"><Num value={percent} onChange={setRisk} /></Field>
        <Button variant="secondary" disabled={!ready} busy={calc.isPending} onClick={() => calc.mutate({ path: '/risk/position-size', body: { instrument_id: form.instrument_id, direction: form.direction, entry_price: form.entry_price, stop_loss: form.stop_loss, equity: profile!.account_equity, currency: profile!.currency, risk_fraction: String(Number(percent) / 100), fee_rate: profile!.fee_rate, slippage_rate: profile!.slippage_rate } })}>{t('decisions.calculate')}</Button>
      </div>
      {!ready && <p className="text-xs text-muted">{t('decisions.size_needs')}</p>}
      {calc.data && <p className="text-xs">{t('decisions.size_result', { risk: formatMoney(calc.data.size.actual_risk, calc.data.currency), notional: formatMoney(calc.data.size.notional, calc.data.currency), leverage: formatNumber(calc.data.size.leverage, { maximumFractionDigits: 2 }) })}</p>}
      <ErrorNote error={calc.error} />
    </div>
  )
}

function Editor({ decision, initial }: { decision?: Decision; initial?: string }) {
  const { t, code } = useT()
  const go = useNavigate()
  const { byId } = useInstruments()
  const profiles = useProfiles()
  const strategies = useApi<Strategy[]>('/strategies')
  const [f, setF] = useState<Form>(() => (decision ? fromDecision(decision) : { ...BLANK, instrument_id: initial ?? '' }))
  const set = <K extends keyof Form>(k: K) => (v: Form[K]) => setF((x) => ({ ...x, [k]: v }))
  const instrument = byId.get(f.instrument_id)
  const quote = useApi<S['QuoteOut']>(instrument?.source_id ? `/market/${instrument.id}/quote` : null, { refetchInterval: 15_000 })
  const save = useSave<Decision>(['/decisions', '/overview'], (d) => { toast(t('common.saved')); if (!decision) go(`/decisions/${d.id}`, { replace: true }) })
  const submit = () => {
    const { instrument_id, ...body } = toBody(f) as Record<string, unknown>
    save.mutate(decision ? { method: 'PUT', path: `/decisions/${decision.id}`, body } : { path: '/decisions', body: { instrument_id, ...body } })
  }
  const quoted = f.direction === 'long' ? (quote.data?.ask ?? quote.data?.last) : (quote.data?.bid ?? quote.data?.last)
  const price = quoted && toTick(quoted, instrument?.tick_size)
  return (
    <form className="grid gap-5" onSubmit={(e) => { e.preventDefault(); submit() }}>
      <Card title={t('decisions.section_trade')}>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {decision ? <Field label={t('common.instrument')}><Input disabled value={decision.symbol} /></Field> : <InstrumentSelect value={f.instrument_id} onChange={set('instrument_id')} />}
          <Field label={t('common.direction')}><Select value={f.direction} onChange={set('direction')} options={[['long', code('side', 'long')], ['short', code('side', 'short')]]} /></Field>
          <TimeframeSelect value={f.timeframe} onChange={set('timeframe')} />
          <Field label={t('decisions.order_type')}><Select value={f.order_type} onChange={set('order_type')} options={(['market', 'limit', 'stop'] as const).map((x) => [x, code('order_type', x)] as const)} /></Field>
        </div>
        <div className="mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <Field label={t('decisions.entry')} hint={price && <button type="button" className="underline" onClick={() => set('entry_price')(price)}>{t('decisions.use_market')} <N>{formatPrice(price)}</N></button>}><Num required value={f.entry_price} onChange={set('entry_price')} /></Field>
          <Field label={t('decisions.stop')} hint={t('decisions.stop_hint')}><Num value={f.stop_loss} onChange={set('stop_loss')} /></Field>
          {f.targets.map((x, i) => <Field key={i} label={t('decisions.target_n', { n: i + 1 })} hint={i === f.targets.length - 1 && i < 4 ? <button type="button" className="underline" onClick={() => set('targets')([...f.targets, ''])}>{t('decisions.add_target')}</button> : undefined}><Num value={x} onChange={(v) => set('targets')(f.targets.map((y, j) => (j === i ? v : y)))} /></Field>)}
          <Field label={t('common.quantity')} hint={instrument && t('decisions.step_hint', { step: formatNumber(instrument.quantity_step, { maximumFractionDigits: 12 }) })}><Num value={f.quantity} onChange={set('quantity')} /></Field>
        </div>
        <div className="mt-3"><Sizer form={f} onSize={set('quantity')} /></div>
      </Card>
      <Card title={t('decisions.section_why')} note={t('decisions.why_note')}>
        <div className="grid gap-3 lg:grid-cols-2">
          <Field label={t('decisions.thesis')} hint={t('decisions.thesis_hint')}><Area value={f.thesis} onChange={(e) => set('thesis')(e.target.value)} /></Field>
          <Field label={t('decisions.invalidation')} hint={t('decisions.invalidation_hint')}><Area value={f.invalidation} onChange={(e) => set('invalidation')(e.target.value)} /></Field>
          <Field label={t('decisions.rationale')} hint={t('decisions.rationale_hint')}><Area value={f.entry_rationale} onChange={(e) => set('entry_rationale')(e.target.value)} /></Field>
          <Field label={t('decisions.evidence')} hint={t('decisions.evidence_hint')}><Area value={f.evidence} onChange={(e) => set('evidence')(e.target.value)} /></Field>
        </div>
        <div className="mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <Field label={t('decisions.holding')}><Num value={f.holding_hours} onChange={set('holding_hours')} /></Field>
          <Field label={t('decisions.emotion')} hint={t('decisions.emotion_hint')}><Select value={f.emotional_state} onChange={set('emotional_state')} options={[['', t('common.not_set')], ...EMOTIONS.map((e) => [e, code('emotion', e)] as const)]} /></Field>
          <Field label={t('risk.profile')}><Select value={f.risk_profile_id} onChange={set('risk_profile_id')} options={[['', t('risk.default_profile')], ...(profiles.data ?? []).map((p) => [p.id, p.name] as const)]} /></Field>
          <Field label={t('common.strategy')}><Select value={f.strategy_version_id} onChange={set('strategy_version_id')} options={[['', t('common.not_set')], ...(strategies.data ?? []).flatMap((s) => s.versions.map((v) => [v.id, `${s.name} v${v.number}`] as const))]} /></Field>
        </div>
      </Card>
      <ErrorNote error={save.error} />
      <div><Button type="submit" busy={save.isPending}>{decision ? t('decisions.save_recheck') : t('decisions.save_check')}</Button></div>
    </form>
  )
}

export function AssessmentView({ a }: { a: Pick<Assessment, 'score' | 'checks' | 'blockers' | 'warnings' | 'risk' | 'scenarios' | 'ruleset_version'> & { currency: string; limitations: string[] } }) {
  const { t, code } = useT()
  const text = useCheckText()
  const order = { fail: 0, pass: 2, skipped: 1 }
  const checks = [...a.checks].sort((x, y) => order[x.status] - order[y.status] || (x.severity === 'blocker' ? -1 : 1) - (y.severity === 'blocker' ? -1 : 1))
  const r = a.risk
  return (
    <>
      <Card title={t('decisions.score')} note={t('decisions.score_note')}>
        <div className="flex items-end justify-between gap-3"><span className="num text-4xl font-semibold">{formatPercent(a.score, 0)}</span><span className="text-sm">{a.blockers > 0 ? <Badge tone="bad">{t('decisions.blockers', { n: a.blockers })}</Badge> : <Badge tone="good">{t('decisions.no_blockers')}</Badge>} {a.warnings > 0 && <Badge tone="warn">{t('decisions.warnings', { n: a.warnings })}</Badge>}</span></div>
        <div className="mt-2"><Scale value={Number(a.score)} label={`${t('decisions.score')}: ${formatPercent(a.score, 0)}`} /></div>
        <ul className="mt-4 grid gap-2.5 text-sm">
          {checks.map((c) => {
            const Icon = c.status === 'pass' ? CheckCircle2 : c.status === 'skipped' ? CircleDashed : c.severity === 'blocker' ? XCircle : TriangleAlert
            const tone = c.status === 'pass' ? 'text-up' : c.status === 'skipped' ? 'text-muted' : c.severity === 'blocker' ? 'text-down' : 'text-brass'
            return (
              <li key={c.code} className="flex gap-2.5"><Icon size={17} className={`mt-0.5 shrink-0 ${tone}`} aria-label={code('check_status', c.status === 'fail' ? c.severity : c.status)} /><div><span className="font-medium">{code('check', c.code)}</span><p className="text-muted">{text(c)}</p></div></li>
            )
          })}
        </ul>
        <p className="mt-3 text-xs text-muted">{t('decisions.ruleset', { version: a.ruleset_version })}</p>
      </Card>
      <Card title={t('decisions.risk_title')}>
        <Stats>
          <Stat label={t('decisions.at_risk')}><N>{formatMoney(r.risk_amount, a.currency)}</N></Stat>
          <Stat label={t('decisions.of_equity')}><N>{formatPercent(r.risk_fraction)}</N></Stat>
          <Stat label={t('decisions.notional')}><N>{formatMoney(r.notional, a.currency)}</N></Stat>
          <Stat label={t('decisions.leverage')}><N>{r.leverage === null ? '—' : `${formatNumber(r.leverage, { maximumFractionDigits: 2 })}×`}</N></Stat>
          {r.reward_risk.map((x, i) => <Stat key={i} label={t('decisions.rr_n', { n: i + 1 })} note={x.breakeven_win_rate && t('decisions.breakeven', { p: formatPercent(x.breakeven_win_rate, 0) })}><N>{formatNumber(x.net, { maximumFractionDigits: 2 })}</N></Stat>)}
        </Stats>
        {a.scenarios.length > 0 && <div className="mt-4"><h3 className="text-sm font-medium">{t('decisions.scenarios')}</h3><p className="mb-1 text-xs text-muted">{t('decisions.scenarios_note')}</p><ScenarioTable scenarios={a.scenarios} currency={a.currency} /></div>}
        {a.limitations.length > 0 && <ul className="mt-3 list-disc ps-5 text-xs text-muted">{a.limitations.map((l) => <li key={l}>{code('limitation', l)}</li>)}</ul>}
      </Card>
    </>
  )
}

function Commit({ d, a }: { d: Decision; a: Assessment }) {
  const { t, code } = useT()
  const [open, setOpen] = useState(false)
  const [ack, setAck] = useState(false)
  const failing = a.checks.filter((c) => c.status === 'fail' && c.severity === 'blocker')
  const commit = useSave<Decision>(['/decisions', '/overview', '/replay'], () => { setOpen(false); toast(t('decisions.committed')) })
  const abandon = useSave<Decision>(['/decisions', '/overview'])
  const go = useNavigate()
  const remove = useSave(['/decisions', '/overview'], () => go('/decisions'))
  return (
    <div className="flex flex-wrap gap-2">
      <Button onClick={() => setOpen(true)}>{t('decisions.commit')}</Button>
      <Button variant="secondary" busy={abandon.isPending} onClick={() => abandon.mutate({ path: `/decisions/${d.id}/abandon`, body: { reason: '' } })}>{t('decisions.abandon')}</Button>
      <ConfirmButton label={t('common.delete')} title={t('decisions.delete_title')} body={t('decisions.delete_body')} onConfirm={() => remove.mutate({ method: 'DELETE', path: `/decisions/${d.id}` })} />
      <Dialog title={t('decisions.commit_title')} open={open} onClose={() => setOpen(false)}>
        <div className="grid gap-3 text-sm">
          <p>{t('decisions.commit_body')}</p>
          {failing.length > 0 && (
            <Notice tone="bad"><p className="font-medium">{t('decisions.commit_blockers')}</p><ul className="list-disc ps-5">{failing.map((c) => <li key={c.code}>{code('check', c.code)}</li>)}</ul><Check label={t('decisions.acknowledge')} checked={ack} onChange={(e) => setAck(e.target.checked)} /></Notice>
          )}
          <ErrorNote error={commit.error} />
          <Button busy={commit.isPending} disabled={failing.length > 0 && !ack} onClick={() => commit.mutate({ path: `/decisions/${d.id}/commit`, body: { acknowledge_blockers: ack } })}>{t('decisions.commit_confirm')}</Button>
        </div>
      </Dialog>
      <ErrorNote error={abandon.error ?? remove.error} />
    </div>
  )
}

function SendToPaper({ d }: { d: Decision }) {
  const { t } = useT()
  const go = useNavigate()
  const accounts = useApi<S['AccountOut'][]>('/paper/accounts')
  const usable = (accounts.data ?? []).filter((a) => !a.archived)
  const [account, setAccount] = useState('')
  const id = account || usable[0]?.id || ''
  const key = useMemo(() => crypto.randomUUID(), [])
  const order = useSave<S['OrderOut']>(['/paper', '/decisions', '/overview', '/journal'], () => { toast(t('paper.order_sent')); go(`/paper?account=${id}`) })
  if (accounts.data && !usable.length) return <Empty title={t('paper.none')} action={<LinkButton to="/paper">{t('paper.create')}</LinkButton>} />
  const send = () =>
    order.mutate({ path: `/paper/accounts/${id}/orders`, body: { instrument_id: d.instrument_id, side: d.direction === 'long' ? 'buy' : 'sell', type: d.order_type, quantity: d.quantity, thesis_id: d.id, client_key: key, stop_loss: d.stop_loss, take_profit: d.take_profits[0] ?? null, ...(d.order_type === 'limit' ? { limit_price: d.entry_price } : d.order_type === 'stop' ? { stop_price: d.entry_price } : {}) } })
  return (
    <div className="grid gap-3">
      <p className="text-sm text-muted">{t('decisions.paper_note')}</p>
      <div className="flex flex-wrap items-end gap-2">
        <Field label={t('paper.account')} className="w-56"><Select value={id} onChange={setAccount} options={usable.map((a) => [a.id, a.name] as const)} /></Field>
        <Button busy={order.isPending} disabled={!id} onClick={send}>{t('decisions.send_paper')}</Button>
      </div>
      <ErrorNote error={order.error} />
    </div>
  )
}

export function Timeline({ events }: { events: Event[] }) {
  const { code } = useT()
  const date = useDate()
  return (
    <ol className="grid gap-3 border-s border-line-strong ps-4 text-sm">
      {events.map((e, i) => (
        <li key={i} className="relative before:absolute before:-start-[21px] before:top-1.5 before:size-2 before:rounded-full before:bg-line-strong">
          <span className="font-medium">{code('event', e.kind)}</span>
          {typeof e.detail.text === 'string' && <p className="whitespace-pre-wrap">{e.detail.text}</p>}
          {e.detail.price != null && <> <N>{formatNumber(e.detail.quantity as string)} @ {formatPrice(e.detail.price as string)}</N></>}
          <div className="text-xs text-muted">{date(e.at)}</div>
        </li>
      ))}
    </ol>
  )
}

function Committed({ d, a }: { d: Decision; a: Assessment }) {
  const { t, code } = useT()
  const date = useDate()
  const events = useApi<Event[]>(`/decisions/${d.id}/events`)
  const [note, setNote] = useState('')
  const add = useSave([`/decisions/${d.id}`], () => setNote(''))
  return (
    <div className="grid content-start gap-5">
      <Card title={t('decisions.plan')} note={d.snapshot && t('decisions.locked', { at: date(d.snapshot.decided_at) })}>
        <Stats>
          <Stat label={t('decisions.entry')}><N>{formatPrice(d.entry_price)}</N></Stat>
          <Stat label={t('decisions.stop')}><N>{formatPrice(d.stop_loss)}</N></Stat>
          <Stat label={t('decisions.targets')}><N>{d.take_profits.map(formatPrice).join(' / ') || '—'}</N></Stat>
          <Stat label={t('common.quantity')}><N>{formatNumber(d.quantity)}</N></Stat>
        </Stats>
        <dl className="prose-w mt-4 grid gap-3 text-sm">
          {([['decisions.thesis', d.thesis], ['decisions.rationale', d.entry_rationale], ['decisions.invalidation', d.invalidation], ['decisions.evidence', d.evidence.join('\n')]] as const).map(([k, v]) => v && <div key={k}><dt className="text-muted">{t(k)}</dt><dd className="whitespace-pre-wrap">{v}</dd></div>)}
          {d.emotional_state && <div><dt className="text-muted">{t('decisions.emotion')}</dt><dd>{code('emotion', d.emotional_state)}</dd></div>}
        </dl>
      </Card>
      {d.status === 'committed' && a.checks.length > 0 && <Card title={t('decisions.send_title')}><SendToPaper d={d} /></Card>}
      <Card title={t('decisions.timeline')}>
        <Load q={events}>{(e) => <Timeline events={e} />}</Load>
        {d.status !== 'abandoned' && (
          <form className="mt-4 grid gap-2" onSubmit={(e) => { e.preventDefault(); add.mutate({ path: `/decisions/${d.id}/events`, body: { kind: 'note', text: note } }) }}>
            <Field label={t('decisions.add_note')}><Area required rows={2} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
            <ErrorNote error={add.error} />
            <div><Button type="submit" variant="secondary" busy={add.isPending}>{t('common.add')}</Button></div>
          </form>
        )}
      </Card>
    </div>
  )
}

export function DecisionPage() {
  const { id } = useParams()
  const [params] = useSearchParams()
  const { t } = useT()
  const isNew = id === 'new'
  const q = useApi<Decision>(isNew ? null : `/decisions/${id}`)
  const invalidate = useInvalidate()
  // Assessment is recomputed by the server from current prices whenever the saved plan changes.
  const a = useApi<Assessment>(q.data ? `/decisions/${id}#assess-${q.data.updated_at}` : null, { queryFn: () => request<Assessment>('POST', `/decisions/${id}/assess`), staleTime: 60_000 })
  if (isNew) return <Page title={t('decisions.new')} intro={t('decisions.new_intro')}><Editor initial={params.get('i') ?? ''} /></Page>
  return (
    <Load q={q as typeof q & { error: ApiError | null }}>
      {(d) => (
        <Page title={t('decisions.title', { symbol: d.symbol })} actions={<><Direction value={d.direction} /><StatusBadge group="decision_status" value={d.status} />{d.snapshot && <LinkButton to={`/replay/${d.id}`} variant="secondary">{t('decisions.replay')}</LinkButton>}</>}>
          <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
            {d.status === 'draft' ? <Editor key={d.id} decision={d} /> : <Load q={a}>{(x) => <Committed d={d} a={x} />}</Load>}
            <div className="grid content-start gap-5">
              {d.status === 'draft' && a.data && <Card title={t('decisions.next')}><Commit d={d} a={a.data} /></Card>}
              <Load q={a}>{(x) => <AssessmentView a={x} />}</Load>
              {d.status === 'draft' && <div><Button variant="ghost" onClick={() => void invalidate(`/decisions/${id}`)}>{t('decisions.recheck')}</Button></div>}
            </div>
          </div>
        </Page>
      )}
    </Load>
  )
}
