import { Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useNavigate, useParams } from 'react-router'
import { useApi, useSave, type S } from '@/api/client'
import type { Strategy } from '@/api/types'
import { useT, type Key } from '@/i18n'
import { formatNumber, formatPercent, useDate } from '@/i18n/format'
import { Area, Badge, Button, Card, Check, ConfirmButton, Empty, ErrorNote, Field, IconButton, Input, LinkButton, Load, N, Num, Page, Select, Table, Tabs, toast } from '@/ui'
import { InstrumentSelect, StatusBadge, TextLink, TimeframeSelect } from './shared'

type Operand = { kind: 'indicator'; name: string; period: string; higher?: string; ago?: string } | { kind: 'price'; field: string; higher?: string } | { kind: 'const'; value: string }
interface Cond { left: Operand; op: string; right: Operand }
interface Group { match: 'all' | 'any'; conditions: Cond[] }
const GROUPS = ['entry_long', 'exit_long', 'entry_short', 'exit_short'] as const
type Rules = Partial<Record<(typeof GROUPS)[number], Group>>
interface Param { name: string; default: string; min: string; max: string; step: string }
interface Draft { kind: 'rules' | 'python'; rules: Rules; code: string; params: Param[]; changelog: string }

const ind = (name: string, period: string): Operand => ({ kind: 'indicator', name, period })
const price = (field: string): Operand => ({ kind: 'price', field })
const above = (a: Operand, b: Operand): Cond => ({ left: a, op: '>', right: b })
const TEMPLATES: Record<string, { rules: Rules; params: Param[] }> = {
  trend: {
    rules: { entry_long: { match: 'all', conditions: [{ left: ind('sma', '$fast'), op: 'crosses_above', right: ind('sma', '$slow') }] }, exit_long: { match: 'all', conditions: [{ left: ind('sma', '$fast'), op: 'crosses_below', right: ind('sma', '$slow') }] } },
    params: [{ name: 'fast', default: '20', min: '10', max: '40', step: '5' }, { name: 'slow', default: '60', min: '50', max: '120', step: '10' }],
  },
  reversion: {
    rules: { entry_long: { match: 'all', conditions: [{ left: ind('rsi', '$length'), op: '<', right: { kind: 'const', value: '30' } }] }, exit_long: { match: 'all', conditions: [{ left: ind('rsi', '$length'), op: '>', right: { kind: 'const', value: '55' } }] } },
    params: [{ name: 'length', default: '14', min: '7', max: '21', step: '2' }],
  },
  breakout: {
    // A close cannot exceed the high of its own bar, so the window ends one bar earlier.
    rules: { entry_long: { match: 'all', conditions: [above(price('close'), { ...ind('highest', '$lookback'), ago: '1' } as Operand)] }, exit_long: { match: 'all', conditions: [{ left: price('close'), op: '<', right: { ...ind('lowest', '$exit'), ago: '1' } as Operand }] } },
    params: [{ name: 'lookback', default: '40', min: '20', max: '60', step: '10' }, { name: 'exit', default: '15', min: '10', max: '30', step: '5' }],
  },
  confirmed: {
    rules: {
      entry_long: { match: 'all', conditions: [above(ind('ema', '$fast'), ind('ema', '$slow')), above({ kind: 'price', field: 'close', higher: '5' }, { kind: 'indicator', name: 'sma', period: '20', higher: '5' })] },
      exit_long: { match: 'any', conditions: [{ left: ind('ema', '$fast'), op: '<', right: ind('ema', '$slow') }] },
    },
    params: [{ name: 'fast', default: '12', min: '8', max: '20', step: '4' }, { name: 'slow', default: '26', min: '22', max: '50', step: '4' }],
  },
}
const CODE = `from wanger_sdk import Strategy


class Breakout(Strategy):
    params = {"lookback": 20}

    def on_bar(self, ctx):
        n = int(self.p["lookback"])
        high = ctx.highest(n, ago=1)   # the previous n bars, not this one
        low = ctx.lowest(n, ago=1)
        if high is None or low is None:
            return None
        if ctx.close > high:
            return "long"
        if ctx.close < low:
            return "flat"
        return None                    # keep the current position
`
const fresh = (): Draft => ({ kind: 'rules', ...structuredClone(TEMPLATES.trend!), code: CODE, changelog: '' })

function fromVersion(v: S['VersionOut']): Draft {
  const params = v.parameters.map((p) => ({ name: p.name, default: String(p.default), min: String(p.min), max: String(p.max), step: String(p.step) }))
  const rules: Rules = {}
  for (const g of GROUPS) {
    const group = (v.definition as Record<string, { match?: 'all' | 'any'; conditions: { left: Record<string, unknown>; op: string; right: Record<string, unknown> }[] } | null> | null)?.[g]
    const side = (o: Record<string, unknown>) => Object.fromEntries(Object.entries(o).map(([k, x]) => [k, String(x)])) as unknown as Operand
    if (group) rules[g] = { match: group.match ?? 'all', conditions: group.conditions.map((c) => ({ left: side(c.left), op: c.op, right: side(c.right) })) }
  }
  return { kind: v.kind as 'rules' | 'python', rules, params, code: v.code ?? CODE, changelog: '' }
}
function toBody(d: Draft) {
  const side = (o: Operand) => (o.kind === 'indicator' ? { ...o, period: o.period.startsWith('$') ? o.period : Number(o.period), higher: Number(o.higher ?? 1), ago: Number(o.ago ?? 0) } : o.kind === 'const' ? { ...o, value: Number(o.value) } : { kind: o.kind, field: o.field, higher: Number(o.higher ?? 1) })
  const parameters = d.params.map((p) => ({ name: p.name, default: Number(p.default), min: Number(p.min), max: Number(p.max), step: Number(p.step), integer: [p.default, p.min, p.max, p.step].every((x) => Number.isInteger(Number(x))) }))
  return { kind: d.kind, changelog: d.changelog, parameters, ...(d.kind === 'python' ? { code: d.code } : { definition: Object.fromEntries(GROUPS.flatMap((g) => (d.rules[g]?.conditions.length ? [[g, { match: d.rules[g].match, conditions: d.rules[g].conditions.map((c) => ({ left: side(c.left), op: c.op, right: side(c.right) })) }]] : []))) }) }
}

function OperandInput({ value, params, onChange, label }: { value: Operand; params: Param[]; onChange: (o: Operand) => void; label: string }) {
  const { t, code } = useT()
  const extreme = (n: string) => n === 'highest' || n === 'lowest'
  const id = value.kind === 'indicator' ? (extreme(value.name) && Number(value.ago ?? 0) === 0 ? `${value.name}:now` : value.name) : value.kind === 'price' ? `price:${value.field}` : 'const'
  const choices = [...['open', 'high', 'low', 'close', 'volume'].map((f) => [`price:${f}`, code('chart', f)] as const), ...['sma', 'ema', 'rsi', 'atr', 'roc', 'highest', 'lowest', 'highest:now', 'lowest:now'].map((i) => [i, code('indicator', i.replace(':', '_'))] as const), ['const', t('strategy.number')] as const]
  const pick = (v: string) => onChange(v === 'const' ? { kind: 'const', value: '0' } : v.startsWith('price:') ? { kind: 'price', field: v.slice(6), higher: value.kind === 'const' ? '1' : value.higher } : { kind: 'indicator', name: v.split(':')[0]!, ago: extreme(v) ? '1' : '0', period: value.kind === 'indicator' ? value.period : '14', higher: value.kind === 'const' ? '1' : value.higher })
  return (
    <span className="flex min-w-0 gap-1.5">
      <Select aria-label={label} value={id} onChange={pick} options={choices} className="!w-auto min-w-0 flex-1" />
      {value.kind === 'indicator' && <><Input aria-label={t('strategy.period')} list="periods" dir="ltr" className="num !w-24" required pattern="\$?[a-z0-9_]+" value={value.period} onChange={(e) => onChange({ ...value, period: e.target.value })} /><datalist id="periods">{params.map((p) => <option key={p.name} value={`$${p.name}`} />)}</datalist></>}
      {value.kind !== 'const' && <Select aria-label={t('strategy.higher')} title={t('strategy.higher_help')} className="num !w-20" value={value.higher ?? '1'} onChange={(higher) => onChange({ ...value, higher })} options={[...new Set(['1', '4', '5', '7', '12', '24', value.higher ?? '1'])].map((x) => [x, x === '1' ? '1×' : `${x}×`] as const)} />}
      {value.kind === 'const' && <Num aria-label={t('strategy.number')} className="!w-24" required value={value.value} onChange={(v) => onChange({ kind: 'const', value: v })} />}
    </span>
  )
}

function RuleGroup({ name, group, params, onChange }: { name: (typeof GROUPS)[number]; group: Group | undefined; params: Param[]; onChange: (g: Group | undefined) => void }) {
  const { t, code } = useT()
  const list = group?.conditions ?? []
  const patch = (i: number, c: Partial<Cond>) => onChange({ match: group!.match, conditions: list.map((x, j) => (j === i ? { ...x, ...c } : x)) })
  return (
    <fieldset className="rounded-md border border-line p-3">
      <legend className="px-1 text-sm font-medium">{code('strategy', name)}</legend>
      <div className="grid gap-2">
        {list.length > 1 && <Select aria-label={t('strategy.match')} className="!w-auto justify-self-start" value={group!.match} onChange={(m) => onChange({ match: m as 'all' | 'any', conditions: list })} options={[['all', t('strategy.match_all')], ['any', t('strategy.match_any')]]} />}
        {list.map((c, i) => (
          <div key={i} className="grid items-center gap-1.5 md:grid-cols-[1fr_auto_1fr_auto]">
            <OperandInput label={t('strategy.left')} value={c.left} params={params} onChange={(left) => patch(i, { left })} />
            <Select aria-label={t('strategy.operator')} className="!w-auto" value={c.op} onChange={(op) => patch(i, { op })} options={(['>', '<', '>=', '<=', 'crosses_above', 'crosses_below'] as const).map((o) => [o, code('operator', o)] as const)} />
            <OperandInput label={t('strategy.right')} value={c.right} params={params} onChange={(right) => patch(i, { right })} />
            <IconButton label={t('strategy.remove_condition')} onClick={() => onChange(list.length === 1 ? undefined : { match: group!.match, conditions: list.filter((_, j) => j !== i) })}><Trash2 size={16} /></IconButton>
          </div>
        ))}
        {list.length === 0 && <p className="text-sm text-muted">{t('strategy.no_condition')}</p>}
        <div><Button variant="ghost" onClick={() => onChange({ match: group?.match ?? 'all', conditions: [...list, { left: { kind: 'price', field: 'close' }, op: '>', right: ind('sma', '50') }] })}><Plus size={16} /> {t('strategy.add_condition')}</Button></div>
      </div>
    </fieldset>
  )
}

function VersionEditor({ draft, onChange }: { draft: Draft; onChange: (d: Draft) => void }) {
  const { t } = useT()
  const set = (p: Partial<Draft>) => onChange({ ...draft, ...p })
  const [short, setShort] = useState(!!(draft.rules.entry_short || draft.rules.exit_short))
  const check = useSave([], () => toast(t('strategy.valid')))
  return (
    <div className="grid gap-4">
      <Tabs label={t('strategy.kind')} value={draft.kind} onChange={(kind) => set({ kind })} tabs={[['rules', t('strategy.rules')], ['python', t('strategy.python')]]} />
      {draft.kind === 'rules' ? (
        <>
          <div className="flex flex-wrap items-center gap-2 text-sm"><span className="text-muted">{t('strategy.template')}</span>{Object.keys(TEMPLATES).map((k) => <Button key={k} variant="secondary" onClick={() => set(structuredClone(TEMPLATES[k]!))}>{t(`strategy.t_${k}` as Key)}</Button>)}</div>
          {GROUPS.filter((g) => short || g.endsWith('long')).map((g) => <RuleGroup key={g} name={g} group={draft.rules[g]} params={draft.params} onChange={(x) => { set({ rules: { ...draft.rules, [g]: x } }) }} />)}
          <Check label={t('strategy.use_short')} checked={short} onChange={(e) => { setShort(e.target.checked); if (!e.target.checked) set({ rules: { entry_long: draft.rules.entry_long, exit_long: draft.rules.exit_long } }) }} />
        </>
      ) : (
        <Field label={t('strategy.code')} hint={t('strategy.code_hint')}>
          <textarea dir="ltr" spellCheck={false} rows={22} maxLength={20000} value={draft.code} onChange={(e) => set({ code: e.target.value })} className="control font-mono text-[13px] leading-relaxed whitespace-pre" />
        </Field>
      )}
      <div>
        <h3 className="text-sm font-medium">{t('strategy.params')}</h3>
        <p className="mb-2 text-xs text-muted">{draft.kind === 'rules' ? t('strategy.params_note') : t('strategy.params_note_python')}</p>
        <div className="grid gap-2">
          {draft.params.map((p, i) => {
            const put = (k: keyof Param) => (v: string) => set({ params: draft.params.map((x, j) => (j === i ? { ...x, [k]: v } : x)) })
            return (
              <div key={i} className="grid grid-cols-2 items-end gap-2 border-b border-line pb-3 sm:grid-cols-[2fr_repeat(4,1fr)_auto] sm:border-0 sm:pb-0">
                <Field label={t('common.name')}><Input dir="ltr" className="num" required pattern="[a-z][a-z0-9_]*" value={p.name} onChange={(e) => put('name')(e.target.value)} /></Field>
                {(['default', 'min', 'max', 'step'] as const).map((k) => <Field key={k} label={t(`strategy.${k}`)}><Num required value={p[k]} onChange={put(k)} /></Field>)}
                <IconButton label={t('common.delete')} onClick={() => set({ params: draft.params.filter((_, j) => j !== i) })}><Trash2 size={16} /></IconButton>
              </div>
            )
          })}
          {draft.params.length < 6 && <div><Button variant="ghost" onClick={() => set({ params: [...draft.params, { name: `p${draft.params.length + 1}`, default: '10', min: '5', max: '20', step: '1' }] })}><Plus size={16} /> {t('strategy.add_param')}</Button></div>}
        </div>
      </div>
      <Field label={t('strategy.changelog')}><Input maxLength={500} value={draft.changelog} onChange={(e) => set({ changelog: e.target.value })} /></Field>
      <ErrorNote error={check.error} />
      <div><Button variant="secondary" busy={check.isPending} onClick={() => check.mutate({ path: '/strategies/validate', body: toBody(draft) })}>{t('strategy.validate')}</Button></div>
    </div>
  )
}

export function Strategies() {
  const { t } = useT()
  const date = useDate()
  const q = useApi<Strategy[]>('/strategies')
  const runs = useApi<S['RunOut'][]>('/backtests', { refetchInterval: whileRunning })
  return (
    <Page title={t('nav.strategies')} intro={t('strategy.intro')} actions={<LinkButton to="/strategies/new">{t('strategy.new')}</LinkButton>}>
      <Card title={t('strategy.list')}>
        <Load q={q} empty={<Empty title={t('strategy.none')} action={<LinkButton to="/strategies/new">{t('strategy.new')}</LinkButton>}>{t('strategy.none_body')}</Empty>}>
          {(rows) => <Table caption={t('strategy.list')} rows={rows} id={(s) => s.id} columns={[
            { head: t('common.name'), cell: (s) => <><TextLink to={`/strategies/${s.id}`}>{s.name}</TextLink> {s.archived && <Badge>{t('paper.archived')}</Badge>}</> },
            { head: t('common.description'), cell: (s) => <span className="line-clamp-2 max-w-96">{s.description || '—'}</span> },
            { head: t('strategy.versions'), end: true, cell: (s) => <N>{s.versions.length}</N> },
            { head: t('common.updated'), cell: (s) => <span className="whitespace-nowrap">{date(s.updated_at)}</span> },
          ]} />}
        </Load>
      </Card>
      {!!runs.data?.length && <Card title={t('strategy.recent_runs')}><RunTable runs={runs.data.slice(0, 15)} /></Card>}
    </Page>
  )
}

/** A list with unfinished runs keeps itself current. */
const whileRunning = (q: { state: { data?: S['RunOut'][] } }) => (q.state.data?.some((r) => r.status === 'queued' || r.status === 'running') ? 2000 : false)

function RunTable({ runs }: { runs: S['RunOut'][] }) {
  const { t, code } = useT()
  const date = useDate()
  const go = useNavigate()
  const [chosen, setChosen] = useState<string[]>([])
  return (
    <>
    <Table caption={t('strategy.recent_runs')} rows={runs} id={(r) => r.id} columns={[
      { head: t('backtest.pick'), cell: (r) => r.status === 'succeeded' && <input type="checkbox" className="size-4 accent-[var(--brass)]" aria-label={t('backtest.pick_run', { symbol: r.symbol, at: date(r.created_at) })} checked={chosen.includes(r.id)} disabled={chosen.length >= 6 && !chosen.includes(r.id)} onChange={(e) => setChosen(e.target.checked ? [...chosen, r.id] : chosen.filter((x) => x !== r.id))} /> },
      { head: t('common.created'), cell: (r) => <TextLink to={`/backtests/${r.id}`}>{date(r.created_at)}</TextLink> },
      { head: t('common.instrument'), cell: (r) => <N>{r.symbol} {r.timeframe}</N> },
      { head: t('strategy.version'), cell: (r) => <N>v{r.version_number}</N> },
      { head: t('common.status'), cell: (r) => <StatusBadge group="run_status" value={r.status} /> },
      { head: code('backtest', 'out_of_sample'), end: true, cell: (r) => <N>{formatPercent(r.metrics.out_of_sample?.total_return, 1, true)}</N> },
      { head: code('bt_metric', 'max_drawdown'), end: true, cell: (r) => <N>{formatPercent(r.metrics.full?.max_drawdown, 1)}</N> },
      { head: code('bt_metric', 'trades'), end: true, cell: (r) => <N>{formatNumber(r.metrics.full?.trades)}</N> },
    ]} />
    {runs.length > 1 && <div className="mt-3"><Button variant="secondary" disabled={chosen.length < 2} onClick={() => void go(`/backtests/compare?${chosen.map((x) => `ids=${x}`).join('&')}`)}>{t('backtest.compare_n', { n: chosen.length })}</Button></div>}
    </>
  )
}

function RunForm({ strategy }: { strategy: Strategy }) {
  const { t } = useT()
  const go = useNavigate()
  const versions = [...strategy.versions].sort((a, b) => b.number - a.number)
  const [f, setF] = useState({ version: versions[0]?.id ?? '', instrument_id: '', timeframe: '1d', from: '', to: '', capital: '10000', fee: '0.1', slip: '0.05', allocation: '100', stop: '', take: '', short: false })
  const run = useSave<S['RunOut']>(['/backtests', '/me/entitlements'], (r) => go(`/backtests/${r.id}`))
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v })
  const num = (k: 'capital' | 'fee' | 'slip' | 'allocation' | 'stop' | 'take', label: Key, optional = false) => <Field label={t(label)} hint={optional ? t('common.optional') : undefined}><Num required={!optional} value={f[k]} onChange={set(k)} /></Field>
  return (
    <Card title={t('backtest.run_title')} note={t('backtest.run_note')}>
      <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); run.mutate({ path: '/backtests', body: { version_id: f.version, instrument_id: f.instrument_id, timeframe: f.timeframe, range_start: f.from ? `${f.from}T00:00:00Z` : null, range_end: f.to ? `${f.to}T00:00:00Z` : null, config: { initial_capital: Number(f.capital), fee_rate: Number(f.fee) / 100, slippage_rate: Number(f.slip) / 100, allocation: Number(f.allocation) / 100, allow_short: f.short, stop_loss: f.stop ? Number(f.stop) / 100 : null, take_profit: f.take ? Number(f.take) / 100 : null } } }) }}>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Field label={t('strategy.version')}><Select value={f.version} onChange={set('version')} options={versions.map((v) => [v.id, `v${v.number}`] as const)} /></Field>
          <InstrumentSelect value={f.instrument_id} onChange={set('instrument_id')} only={(i) => !!i.source_id} />
          <TimeframeSelect value={f.timeframe} onChange={set('timeframe')} />
          {num('capital', 'backtest.capital')}
          <Field label={t('journal.from')} hint={t('backtest.range_hint')}><Input type="date" value={f.from} onChange={(e) => set('from')(e.target.value)} /></Field>
          <Field label={t('journal.to')}><Input type="date" value={f.to} onChange={(e) => set('to')(e.target.value)} /></Field>
          {num('fee', 'risk.fee')}
          {num('slip', 'risk.slippage')}
          {num('allocation', 'backtest.allocation')}
          {num('stop', 'backtest.stop', true)}
          {num('take', 'backtest.take', true)}
          <div className="self-end"><Check label={t('backtest.allow_short')} checked={f.short} onChange={(e) => setF({ ...f, short: e.target.checked })} /></div>
        </div>
        <ErrorNote error={run.error} />
        <div><Button type="submit" busy={run.isPending}>{t('backtest.run')}</Button></div>
      </form>
    </Card>
  )
}

function NewStrategy() {
  const { t } = useT()
  const go = useNavigate()
  const [f, setF] = useState({ name: '', description: '' })
  const [draft, setDraft] = useState(fresh)
  const save = useSave<Strategy>(['/strategies', '/me/entitlements'], (s) => go(`/strategies/${s.id}`, { replace: true }))
  return (
    <Page title={t('strategy.new')} intro={t('strategy.new_intro')}>
      <form className="grid gap-5" onSubmit={(e) => { e.preventDefault(); save.mutate({ path: '/strategies', body: { ...f, version: toBody(draft) } }) }}>
        <Card><div className="grid gap-3"><Field label={t('common.name')}><Input required maxLength={80} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field><Field label={t('common.description')}><Area rows={2} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field></div></Card>
        <Card title={t('strategy.logic')}><VersionEditor draft={draft} onChange={setDraft} /></Card>
        <ErrorNote error={save.error} />
        <div><Button type="submit" busy={save.isPending}>{t('strategy.create')}</Button></div>
      </form>
    </Page>
  )
}

function VersionTab({ strategy }: { strategy: Strategy }) {
  const { t } = useT()
  const date = useDate()
  const versions = [...strategy.versions].sort((a, b) => b.number - a.number)
  const [draft, setDraft] = useState(() => fromVersion(versions[0]!))
  const [base, setBase] = useState(0)
  const save = useSave(['/strategies'], () => toast(t('strategy.version_saved')))
  return (
    <>
      <Card title={t('strategy.versions')} note={t('strategy.immutable')}>
        <Table caption={t('strategy.versions')} rows={versions} id={(v) => v.id} columns={[
          { head: t('strategy.version'), cell: (v) => <N>v{v.number}</N> }, { head: t('strategy.kind'), cell: (v) => (v.kind === 'rules' ? t('strategy.rules') : 'Python') }, { head: t('strategy.changelog'), cell: (v) => v.changelog || '—' }, { head: t('common.created'), cell: (v) => date(v.created_at) },
          { head: t('common.actions'), end: true, cell: (v) => <Button variant="secondary" onClick={() => { setDraft(fromVersion(v)); setBase((n) => n + 1) }}>{t('strategy.edit_from')}</Button> },
        ]} />
      </Card>
      <Card title={t('strategy.new_version')}>
        <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); save.mutate({ path: `/strategies/${strategy.id}/versions`, body: toBody(draft) }) }}>
          <VersionEditor key={base} draft={draft} onChange={setDraft} />
          <ErrorNote error={save.error} />
          <div><Button type="submit" busy={save.isPending}>{t('strategy.save_version')}</Button></div>
        </form>
      </Card>
    </>
  )
}

export function StrategyPage() {
  const { id } = useParams()
  const { t } = useT()
  const go = useNavigate()
  const [tab, setTab] = useState<'test' | 'versions'>('test')
  const isNew = id === 'new'
  const q = useApi<Strategy>(isNew ? null : `/strategies/${id}`)
  const runs = useApi<S['RunOut'][]>(isNew ? null : `/backtests?strategy_id=${id}`, { refetchInterval: whileRunning })
  const act = useSave(['/strategies'])
  const remove = useSave(['/strategies', '/backtests'], () => go('/strategies'))
  if (isNew) return <NewStrategy />
  return (
    <Load q={q}>
      {(s) => (
        <Page title={s.name} intro={s.description} actions={<><Button variant="secondary" busy={act.isPending} onClick={() => act.mutate({ method: 'PATCH', path: `/strategies/${s.id}`, body: { archived: !s.archived } })}>{s.archived ? t('paper.restore') : t('paper.archive')}</Button><ConfirmButton label={t('common.delete')} title={t('strategy.delete_title')} body={t('strategy.delete_body')} onConfirm={() => remove.mutate({ method: 'DELETE', path: `/strategies/${s.id}` })} /></>}>
          <ErrorNote error={act.error ?? remove.error} />
          <Tabs label={s.name} value={tab} onChange={setTab} tabs={[['test', t('strategy.tab_test')], ['versions', t('strategy.tab_versions')]]} />
          {tab === 'versions' ? <VersionTab strategy={s} /> : (
            <>
              <RunForm strategy={s} />
              <Card title={t('strategy.recent_runs')}><Load q={runs} empty={<p className="text-sm text-muted">{t('strategy.no_runs')}</p>}>{(r) => <RunTable runs={r} />}</Load></Card>
            </>
          )}
        </Page>
      )}
    </Load>
  )
}
