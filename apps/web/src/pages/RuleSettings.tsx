import { Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useApi, useSave, type S } from '@/api/client'
import { useT } from '@/i18n'
import { Button, Card, Check, ConfirmButton, Dialog, Empty, ErrorNote, Field, Input, Load, Num, Select, Table, toast } from '@/ui'
import { TIMEFRAMES } from './shared'

const KINDS = ['max_risk_pct', 'min_reward_risk', 'max_trades_per_day', 'min_evidence', 'min_thesis_length', 'allowed_sessions', 'allowed_directions', 'allowed_timeframes', 'blocked_symbols', 'require_strategy'] as const
const CHOICES: Record<string, readonly string[]> = { allowed_sessions: ['asia', 'london', 'london_new_york', 'new_york', 'off_hours'], allowed_directions: ['long', 'short'], allowed_timeframes: TIMEFRAMES }
type Rule = S['RuleOut']

function RuleDialog({ onClose }: { onClose: () => void }) {
  const { t, code } = useT()
  const [kind, setKind] = useState<string>('max_risk_pct')
  const [name, setName] = useState('')
  const [value, setValue] = useState('1')
  const [values, setValues] = useState<string[]>([])
  const save = useSave<Rule>(['/decisions'], () => { toast(t('common.saved')); onClose() })
  const choices = CHOICES[kind]
  const label = (v: string) => (kind === 'allowed_sessions' ? code('session', v) : kind === 'allowed_directions' ? code('side', v) : code('timeframe', v))
  const params = kind === 'require_strategy' ? {} : choices ? { values } : kind === 'blocked_symbols' ? { values: value.split(',').map((x) => x.trim().toUpperCase()).filter(Boolean) } : { value }
  return (
    <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); save.mutate({ path: '/decisions/rules', body: { name: name || code('rule', kind), kind, params } }) }}>
      <Field label={t('rules.kind')}><Select value={kind} onChange={(k) => { setKind(k); setValues([]); setValue(k === 'blocked_symbols' ? '' : '1') }} options={KINDS.map((k) => [k, code('rule', k)] as const)} /></Field>
      {choices ? <fieldset><legend className="text-sm font-medium">{t('rules.allowed')}</legend>{choices.map((c) => <Check key={c} label={label(c)} checked={values.includes(c)} onChange={(e) => setValues(e.target.checked ? [...values, c] : values.filter((x) => x !== c))} />)}</fieldset>
        : kind === 'blocked_symbols' ? <Field label={t('rules.symbols')} hint="BTC-USD, EURUSD"><Input required dir="ltr" value={value} onChange={(e) => setValue(e.target.value)} /></Field>
        : kind !== 'require_strategy' && <Field label={t('common.value')}><Num required value={value} onChange={setValue} /></Field>}
      <Field label={t('common.name')} hint={t('common.optional')}><Input value={name} maxLength={80} onChange={(e) => setName(e.target.value)} /></Field>
      <ErrorNote error={save.error} />
      <Button type="submit" busy={save.isPending} disabled={choices && values.length === 0}>{t('common.save')}</Button>
    </form>
  )
}

function Weights() {
  const { t, code } = useT()
  const q = useApi<{ weights: Record<string, number>; defaults: Record<string, number>; ruleset_version: string }>('/decisions/scoring')
  const [edit, setEdit] = useState<Record<string, string>>({})
  const save = useSave(['/decisions'], () => { setEdit({}); toast(t('common.saved')) })
  return (
    <Card title={t('rules.weights')} note={t('rules.weights_note')}>
      <Load q={q}>
        {(d) => (
          <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); save.mutate({ method: 'PUT', path: '/decisions/scoring', body: { weights: Object.fromEntries(Object.entries({ ...d.weights, ...edit }).map(([k, v]) => [k, Number(v)])) } }) }}>
            <div className="grid gap-x-6 gap-y-2 sm:grid-cols-2 xl:grid-cols-3">
              {Object.entries(d.weights).map(([k, v]) => <label key={k} className="flex items-center justify-between gap-3 text-sm">{code('check', k)}<Num className="!w-20" value={edit[k] ?? String(v)} onChange={(x) => setEdit({ ...edit, [k]: x.replace(/\D/g, '') })} /></label>)}
            </div>
            <ErrorNote error={save.error} />
            <div className="flex gap-2"><Button type="submit" disabled={!Object.keys(edit).length} busy={save.isPending}>{t('common.save')}</Button><Button variant="secondary" onClick={() => save.mutate({ method: 'PUT', path: '/decisions/scoring', body: { weights: d.defaults } })}>{t('rules.reset')}</Button></div>
          </form>
        )}
      </Load>
    </Card>
  )
}

export function RuleSettings() {
  const { t, code } = useT()
  const [adding, setAdding] = useState(false)
  const q = useApi<Rule[]>('/decisions/rules')
  const save = useSave(['/decisions'])
  const show = (r: Rule) => {
    const p = r.params as { value?: string; values?: string[] }
    const group = { allowed_sessions: 'session', allowed_directions: 'side', allowed_timeframes: 'timeframe' }[r.kind]
    return p.values ? p.values.map((v) => (group ? code(group, v) : v)).join('، ') : (p.value ?? '—')
  }
  return (
    <>
      <Card title={t('rules.title')} note={t('rules.note')} actions={<Button variant="secondary" onClick={() => setAdding(true)}>{t('rules.add')}</Button>}>
        <Load q={q} empty={<Empty title={t('rules.none')}>{t('rules.none_body')}</Empty>}>
          {(rows) => (
            <Table caption={t('rules.title')} rows={rows} id={(r) => r.id} columns={[
              { head: t('common.name'), cell: (r) => r.name },
              { head: t('rules.kind'), cell: (r) => code('rule', r.kind) },
              { head: t('common.value'), cell: (r) => show(r) },
              { head: t('rules.active'), cell: (r) => <Check label={<span className="sr-only">{t('rules.active')} {r.name}</span>} checked={r.is_active} onChange={(e) => save.mutate({ method: 'PUT', path: `/decisions/rules/${r.id}`, body: { name: r.name, kind: r.kind, params: r.params, is_active: e.target.checked } })} /> },
              { head: t('common.actions'), end: true, cell: (r) => <ConfirmButton label={t('common.delete')} title={t('rules.delete_title')} body={r.name} onConfirm={() => save.mutate({ method: 'DELETE', path: `/decisions/rules/${r.id}` })}><Trash2 size={16} /></ConfirmButton> },
            ]} />
          )}
        </Load>
        <ErrorNote error={save.error} />
      </Card>
      <Weights />
      <Dialog title={t('rules.add')} open={adding} onClose={() => setAdding(false)}><RuleDialog onClose={() => setAdding(false)} /></Dialog>
    </>
  )
}
