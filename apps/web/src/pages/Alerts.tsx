import { Pause, Pencil, Play, Plus, Trash2, X } from 'lucide-react'
import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { useApi, useSave, type S } from '@/api/client'
import { useCatalogue, useIndicatorName } from '@/charts/AssetChart'
import { useT } from '@/i18n'
import { formatNumber, formatPercent, formatPrice, useDate } from '@/i18n/format'
import { Badge, Button, Card, Check, ConfirmButton, Dialog, Empty, ErrorNote, Field, IconButton, Input, Load, N, Num, Page, Pager, Select, Table, toast } from '@/ui'
import { InstrumentSelect, TextLink, TimeframeSelect } from './shared'

type Alert = S['AlertOut']
interface Operand { kind: 'price' | 'close' | 'change' | 'indicator' | 'value'; value?: number | null; bars?: number | null; name?: string | null; output?: string | null }
interface Condition { left: Operand; op: string; right: Operand }
const OPS = ['above', 'below', 'crosses_above', 'crosses_below'] as const

export function useConditionText() {
  const { t, code } = useT()
  const indicator = useIndicatorName()
  const operand = (o: Operand, other: Operand) =>
    o.kind === 'value' ? (other.kind === 'change' ? formatPercent(o.value, 1) : formatNumber(o.value))
    : o.kind === 'change' ? t('alerts.change_over', { n: o.bars })
    : o.kind === 'indicator' ? `${indicator(o.name ?? '')}${o.output && o.output !== 'line' && o.output !== o.name?.split(':')[0] ? ` (${code('ind_output', o.output)})` : ''}`
    : code('operand', o.kind)
  return (c: Condition) => `${operand(c.left, c.right)} ${code('alert_op', c.op)} ${operand(c.right, c.left)}`
}

/** Numbers are kept as typed text until the form is sent. */
interface Side { kind: Operand['kind']; value: string; bars: string; name: string; params: string[]; output: string }
interface Line { left: Side; op: string; right: Side }
const side = (kind: Side['kind'], value = ''): Side => ({ kind, value, bars: '1', name: 'sma', params: ['50'], output: '' })
const fromOperand = (o: Operand, other: Operand): Side => {
  const [name = 'sma', ...params] = (o.name ?? '').split(':')
  return { kind: o.kind, value: o.value == null ? '' : String(other.kind === 'change' ? +(o.value * 100).toFixed(6) : o.value), bars: String(o.bars ?? 1), name: name || 'sma', params, output: o.output ?? '' }
}
const toOperand = (s: Side, other: Side): Operand =>
  s.kind === 'value' ? { kind: 'value', value: other.kind === 'change' ? Number(s.value) / 100 : Number(s.value) }
  : s.kind === 'change' ? { kind: 'change', bars: Number(s.bars) }
  : s.kind === 'indicator' ? { kind: 'indicator', name: [s.name, ...s.params].join(':'), ...(s.output ? { output: s.output } : {}) }
  : { kind: s.kind }

function SideInput({ value, onChange, label, kinds, percent }: { value: Side; onChange: (s: Side) => void; label: string; kinds: readonly Side['kind'][]; percent: boolean }) {
  const { t, code } = useT()
  const catalogue = useCatalogue()
  const entry = catalogue.data?.find((x) => x.name === value.name)
  const outputs = entry?.outputs.filter((o) => o !== 'lagging') ?? []
  return (
    <div className="flex min-w-0 flex-wrap gap-1.5">
      <Select aria-label={label} className="!w-auto min-w-32 flex-1" value={value.kind} onChange={(kind) => onChange({ ...value, kind: kind as Side['kind'] })} options={kinds.map((k) => [k, code('operand', k)] as const)} />
      {value.kind === 'value' && <Num aria-label={percent ? t('alerts.percent') : t('common.value')} placeholder={percent ? '%' : undefined} required className="!w-28" value={value.value} onChange={(v) => onChange({ ...value, value: v })} />}
      {value.kind === 'change' && <Num aria-label={t('alerts.bars')} required className="!w-20" value={value.bars} onChange={(bars) => onChange({ ...value, bars })} />}
      {value.kind === 'indicator' && catalogue.data && (
        <>
          <Select aria-label={t('workspace.indicator')} className="!w-auto min-w-32 flex-1" value={value.name} onChange={(name) => { const e = catalogue.data!.find((x) => x.name === name)!; onChange({ ...value, name, params: e.params.map((p) => String(p.default)), output: '' }) }} options={catalogue.data.map((x) => [x.name, code('ind', x.name)] as const)} />
          {entry?.params.map((p, i) => <Num key={p.name} aria-label={code('ind_param', p.name)} required className="!w-16" value={value.params[i] ?? String(p.default)} onChange={(v) => onChange({ ...value, params: entry.params.map((q, j) => (j === i ? v : (value.params[j] ?? String(q.default)))) })} />)}
          {outputs.length > 1 && <Select aria-label={t('alerts.line')} className="!w-auto" value={value.output || outputs[0]!} onChange={(output) => onChange({ ...value, output })} options={outputs.map((o) => [o, code('ind_output', o)] as const)} />}
        </>
      )}
    </div>
  )
}

function AlertForm({ alert, instrumentId, onDone }: { alert?: Alert; instrumentId: string; onDone: () => void }) {
  const { t, code } = useT()
  const [f, setF] = useState({ instrument_id: alert?.instrument_id ?? instrumentId, name: alert?.name ?? '', timeframe: alert?.timeframe ?? '1h', match: alert?.match ?? 'all', repeat: alert?.repeat ?? false, cooldown: String(alert?.cooldown_minutes ?? 60), email: alert?.email ?? false, expires: alert?.expires_at?.slice(0, 16) ?? '' })
  const [lines, setLines] = useState<Line[]>(() => (alert ? (alert.conditions as Condition[]).map((c) => ({ left: fromOperand(c.left, c.right), op: c.op, right: fromOperand(c.right, c.left) })) : [{ left: side('price'), op: 'above', right: side('value') }]))
  const session = useApi<S['SessionOut']>('/auth/session', { staleTime: Infinity })
  const providers = useApi<S['ProvidersOut']>('/auth/providers')
  const quote = useApi<S['QuoteOut']>(f.instrument_id ? `/market/${f.instrument_id}/quote` : null)
  const text = useConditionText()
  const save = useSave<Alert>(['/alerts'], () => { toast(t('common.saved')); onDone() })
  const conditions = lines.map((l) => ({ left: toOperand(l.left, l.right), op: l.op, right: toOperand(l.right, l.left) }))
  const name = f.name || (conditions[0] ? text(conditions[0]) : '')
  const mail = providers.data?.email && session.data?.email_verified
  return (
    <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); save.mutate({ method: alert ? 'PUT' : 'POST', path: alert ? `/alerts/${alert.id}` : '/alerts', body: { instrument_id: f.instrument_id, name: name.slice(0, 80), timeframe: f.timeframe, conditions, match: f.match, repeat: f.repeat, cooldown_minutes: Number(f.cooldown), email: f.email, expires_at: f.expires ? `${f.expires}:00Z` : null } }) }}>
      <div className="grid gap-3 sm:grid-cols-2">
        <InstrumentSelect value={f.instrument_id} onChange={(v) => setF({ ...f, instrument_id: v })} only={(i) => !!i.source_id} />
        <TimeframeSelect value={f.timeframe} onChange={(v) => setF({ ...f, timeframe: v })} />
      </div>
      {quote.data && <p className="text-sm text-muted">{t('alerts.now', { price: formatPrice(quote.data.last) })}</p>}
      <fieldset className="grid gap-3">
        <legend className="mb-1 text-sm font-medium">{t('alerts.when')}</legend>
        {lines.length > 1 && <Select aria-label={t('strategy.match')} className="!w-auto justify-self-start" value={f.match} onChange={(match) => setF({ ...f, match })} options={[['all', t('strategy.match_all')], ['any', t('strategy.match_any')]]} />}
        {lines.map((l, i) => {
          const put = (p: Partial<Line>) => setLines(lines.map((x, j) => (j === i ? { ...x, ...p } : x)))
          return (
            <div key={i} className="grid items-start gap-1.5 border-s-2 border-line-strong ps-3 lg:grid-cols-[1fr_auto_1fr]">
              <SideInput label={t('strategy.left')} value={l.left} percent={false} kinds={['price', 'close', 'change', 'indicator']} onChange={(left) => put({ left })} />
              <div className="flex gap-1.5">
                <Select aria-label={t('strategy.operator')} className="!w-auto" value={l.op} onChange={(op) => put({ op })} options={OPS.filter((o) => !o.startsWith('crosses') || (l.left.kind !== 'price' && l.right.kind !== 'price')).map((o) => [o, code('alert_op', o)] as const)} />
                {lines.length > 1 && <IconButton label={t('strategy.remove_condition')} onClick={() => setLines(lines.filter((_, j) => j !== i))}><X size={16} /></IconButton>}
              </div>
              <SideInput label={t('strategy.right')} value={l.right} percent={l.left.kind === 'change'} kinds={['value', 'close', 'indicator']} onChange={(right) => put({ right })} />
            </div>
          )
        })}
        {lines.length < 5 && <div><Button variant="ghost" onClick={() => setLines([...lines, { left: side('indicator'), op: 'above', right: side('value') }])}><Plus size={16} aria-hidden /> {t('strategy.add_condition')}</Button></div>}
        <p className="text-xs text-muted">{t('alerts.closed_note')}</p>
      </fieldset>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t('common.name')} hint={t('alerts.name_hint')}><Input maxLength={80} placeholder={name} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <Field label={t('alerts.expires')} hint={`${t('common.optional')} · UTC`}><Input type="datetime-local" value={f.expires} onChange={(e) => setF({ ...f, expires: e.target.value })} /></Field>
      </div>
      <Check label={t('alerts.repeat')} checked={f.repeat} onChange={(e) => setF({ ...f, repeat: e.target.checked })} />
      {f.repeat && <Field label={t('alerts.cooldown')}><Num required value={f.cooldown} onChange={(v) => setF({ ...f, cooldown: v })} /></Field>}
      {mail ? <Check label={t('alerts.email')} checked={f.email} onChange={(e) => setF({ ...f, email: e.target.checked })} /> : <p className="text-xs text-muted">{t(providers.data?.email ? 'alerts.email_unverified' : 'alerts.email_off')}</p>}
      <ErrorNote error={save.error} />
      <Button type="submit" busy={save.isPending}>{t('common.save')}</Button>
    </form>
  )
}

const STATUS = { active: 'good', paused: 'neutral', done: 'info', expired: 'warn' } as const
export function Alerts() {
  const { t, code } = useT()
  const date = useDate()
  const text = useConditionText()
  const [params, setParams] = useSearchParams()
  const [edit, setEdit] = useState<Alert | 'new' | null>(params.get('i') ? 'new' : null)
  const [offset, setOffset] = useState(0)
  const q = useApi<Alert[]>('/alerts', { refetchInterval: 30_000 })
  const events = useApi<S['Page_EventOut_']>(`/alerts/events?limit=20&offset=${offset}`, { refetchInterval: 30_000 })
  const act = useSave(['/alerts'])
  const close = () => { setEdit(null); if (params.get('i')) setParams({}, { replace: true }) }
  return (
    <Page title={t('nav.alerts')} intro={t('alerts.intro')} actions={<Button onClick={() => setEdit('new')}>{t('alerts.new')}</Button>}>
      <Card title={t('alerts.list')}>
        <ErrorNote error={act.error} />
        <Load q={q} empty={<Empty title={t('alerts.none')} action={<Button variant="secondary" onClick={() => setEdit('new')}>{t('alerts.new')}</Button>}>{t('alerts.none_body')}</Empty>}>
          {(rows) => (
            <Table caption={t('alerts.list')} rows={rows} id={(a) => a.id} columns={[
              { head: t('common.name'), cell: (a) => <span className="block min-w-48"><span className="font-medium">{a.name}</span>{(a.conditions as Condition[]).map((c, i) => <span key={i} className="block text-xs text-muted">{i > 0 && `${t(a.match === 'all' ? 'alerts.and' : 'alerts.or')} `}{text(c)}</span>)}</span> },
              { head: t('common.instrument'), cell: (a) => <TextLink to={`/market?i=${a.instrument_id}&tf=${a.timeframe}`}>{`${a.symbol} ${a.timeframe}`}</TextLink> },
              { head: t('common.status'), cell: (a) => <><Badge tone={STATUS[a.status as keyof typeof STATUS] ?? 'neutral'}>{code('alert_status', a.status)}</Badge>{a.problem && <span className="block text-xs text-brass">{code('reason', a.problem)}</span>}</> },
              { head: t('alerts.checked'), cell: (a) => <span className="whitespace-nowrap">{date(a.checked_at)}</span> },
              { head: t('alerts.fired'), cell: (a) => <span className="whitespace-nowrap"><N>{a.trigger_count}</N>{a.triggered_at && ` · ${date(a.triggered_at)}`}</span> },
              { head: t('common.actions'), end: true, cell: (a) => <span className="flex justify-end">
                {a.status === 'active' ? <IconButton label={t('alerts.pause')} onClick={() => act.mutate({ method: 'PATCH', path: `/alerts/${a.id}`, body: { status: 'paused' } })}><Pause size={16} /></IconButton> : <IconButton label={t('alerts.resume')} onClick={() => act.mutate({ method: 'PATCH', path: `/alerts/${a.id}`, body: { status: 'active' } })}><Play size={16} /></IconButton>}
                <IconButton label={`${t('common.edit')} ${a.name}`} onClick={() => setEdit(a)}><Pencil size={16} /></IconButton>
                <ConfirmButton label={t('common.delete')} title={t('alerts.delete_title')} body={a.name} onConfirm={() => act.mutate({ method: 'DELETE', path: `/alerts/${a.id}` })}><Trash2 size={16} /></ConfirmButton>
              </span> },
            ]} />
          )}
        </Load>
      </Card>
      <Card title={t('alerts.history')} note={t('alerts.history_note')}>
        <Load q={events} empty={(d) => d.total === 0 && <p className="text-sm text-muted">{t('alerts.no_history')}</p>}>
          {(d) => (
            <>
              <Table caption={t('alerts.history')} rows={d.items} id={(e) => e.id} columns={[
                { head: t('chart.time'), cell: (e) => <span className="whitespace-nowrap">{date(e.created_at)}</span> },
                { head: t('common.name'), cell: (e) => e.name },
                { head: t('common.instrument'), cell: (e) => <N>{e.symbol}</N> },
                { head: t('common.price'), end: true, cell: (e) => <N>{formatPrice(e.price)}</N> },
                { head: t('alerts.values'), cell: (e) => <span className="block min-w-48 text-xs">{(e.readings as { condition: Condition; left: number | null; right: number | null }[]).map((r, i) => <span key={i} className="block">{text(r.condition)}: <N>{r.condition.left.kind === 'change' ? formatPercent(r.left, 2, true) : formatNumber(r.left, { maximumFractionDigits: 4 })}</N></span>)}</span> },
                { head: t('common.source'), cell: (e) => code('fact_source', e.source_id) },
              ]} />
              <Pager total={d.total} limit={20} offset={offset} onChange={setOffset} />
            </>
          )}
        </Load>
      </Card>
      <Dialog wide title={edit === 'new' ? t('alerts.new') : t('common.edit')} open={edit !== null} onClose={close}>{edit && <AlertForm alert={edit === 'new' ? undefined : edit} instrumentId={params.get('i') ?? ''} onDone={close} />}</Dialog>
    </Page>
  )
}
