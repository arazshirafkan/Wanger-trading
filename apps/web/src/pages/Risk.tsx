import { Pencil, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useApi, useSave, type S } from '@/api/client'
import type { Exposure, RiskStatus } from '@/api/types'
import { Bars } from '@/charts'
import { useT, type Key } from '@/i18n'
import { formatMoney, formatNumber, formatPercent, formatPrice } from '@/i18n/format'
import { Badge, Button, Card, Check, ConfirmButton, Dialog, Empty, ErrorNote, Field, Input, Load, N, Notice, Num, Page, Pnl, Scale, Select, Stat, Stats, Table, Tabs, toast } from '@/ui'
import { RiskToday } from './Overview'
import { MarginCard, RiskAnalyticsCard, VolatilityCard } from './RiskTools'
import { asOptions, CURRENCIES, InstrumentSelect, toTick, useInstruments, useProfiles } from './shared'

type Profile = S['ProfileOut']
const pct = (v: string) => String(+(Number(v) * 100).toFixed(6))
const frac = (v: string) => String(+(Number(v) / 100).toFixed(8))

function ProfileForm({ profile, onDone }: { profile?: Profile; onDone: () => void }) {
  const { t } = useT()
  const [f, setF] = useState({
    name: profile?.name ?? t('risk.main'), account_equity: profile?.account_equity ?? '10000', currency: profile?.currency ?? 'USD', fee: profile ? pct(profile.fee_rate) : '0.1', slip: profile ? pct(profile.slippage_rate) : '0.05', is_default: profile?.is_default ?? true,
    risk: profile ? pct(profile.limits.max_risk_per_trade) : '1', daily: profile ? pct(profile.limits.max_daily_loss) : '3', weekly: profile ? pct(profile.limits.max_weekly_loss) : '6', leverage: profile?.limits.max_leverage ?? '1', positions: String(profile?.limits.max_open_positions ?? 5), rr: profile?.limits.min_reward_risk ?? '1.5',
  })
  const save = useSave<Profile>(['/risk', '/overview', '/decisions'], () => { toast(t('common.saved')); onDone() })
  const num = (k: Exclude<keyof typeof f, 'name' | 'currency' | 'is_default'>, label: Key, hint?: Key) => <Field label={t(label)} hint={hint && t(hint)}><Num required value={f[k]} onChange={(v) => setF({ ...f, [k]: v })} /></Field>
  const body = { name: f.name, account_equity: f.account_equity, currency: f.currency, fee_rate: frac(f.fee), slippage_rate: frac(f.slip), is_default: f.is_default, limits: { max_risk_per_trade: frac(f.risk), max_daily_loss: frac(f.daily), max_weekly_loss: frac(f.weekly), max_leverage: f.leverage, max_open_positions: Number(f.positions), min_reward_risk: f.rr } }
  return (
    <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); save.mutate(profile ? { method: 'PUT', path: `/risk/profiles/${profile.id}`, body } : { path: '/risk/profiles', body }) }}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t('common.name')}><Input required maxLength={80} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <Field label={t('common.currency')}><Select value={f.currency} onChange={(v) => setF({ ...f, currency: v })} options={asOptions(CURRENCIES)} /></Field>
        {num('account_equity', 'risk.equity', 'risk.equity_hint')}
        {num('risk', 'risk.max_risk')}
        {num('daily', 'risk.max_daily')}
        {num('weekly', 'risk.max_weekly', 'risk.weekly_hint')}
        {num('leverage', 'risk.max_leverage')}
        {num('positions', 'risk.max_positions')}
        {num('rr', 'risk.min_rr')}
        {num('fee', 'risk.fee')}
        {num('slip', 'risk.slippage')}
      </div>
      <Check label={t('risk.make_default')} checked={f.is_default} onChange={(e) => setF({ ...f, is_default: e.target.checked })} />
      <ErrorNote error={save.error} />
      <Button type="submit" busy={save.isPending}>{t('common.save')}</Button>
    </form>
  )
}

function Limits() {
  const { t } = useT()
  const status = useApi<RiskStatus | { configured: false }>('/risk/status')
  const profiles = useProfiles()
  const [edit, setEdit] = useState<Profile | 'new' | null>(null)
  const remove = useSave(['/risk', '/overview'])
  return (
    <>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title={t('overview.risk_today')}><Load q={status}>{(s) => (s.configured ? <RiskToday s={s} /> : <Empty title={t('risk.no_profile')} action={<Button onClick={() => setEdit('new')}>{t('risk.create_profile')}</Button>}>{t('risk.no_profile_body')}</Empty>)}</Load></Card>
        <Card title={t('risk.profiles')} note={t('risk.profiles_note')} actions={<Button variant="secondary" onClick={() => setEdit('new')}>{t('risk.create_profile')}</Button>}>
          <Load q={profiles} empty={<p className="text-sm text-muted">{t('risk.no_profile')}</p>}>
            {(rows) => (
              <Table caption={t('risk.profiles')} rows={rows} id={(p) => p.id} columns={[
                { head: t('common.name'), cell: (p) => <>{p.name} {p.is_default && <Badge>{t('risk.default')}</Badge>}</> },
                { head: t('risk.equity'), end: true, cell: (p) => <N>{formatMoney(p.account_equity, p.currency)}</N> },
                { head: t('risk.per_trade'), end: true, cell: (p) => <N>{formatPercent(p.limits.max_risk_per_trade)}</N> },
                { head: t('risk.daily'), end: true, cell: (p) => <N>{formatPercent(p.limits.max_daily_loss)}</N> },
                { head: t('risk.weekly'), end: true, cell: (p) => <N>{formatPercent(p.limits.max_weekly_loss)}</N> },
                { head: t('common.actions'), end: true, cell: (p) => <span className="flex justify-end"><button type="button" aria-label={`${t('common.edit')} ${p.name}`} className="grid size-10 place-items-center text-muted hover:text-ink" onClick={() => setEdit(p)}><Pencil size={16} /></button><ConfirmButton label={t('common.delete')} title={t('risk.delete_title')} body={p.name} onConfirm={() => remove.mutate({ method: 'DELETE', path: `/risk/profiles/${p.id}` })}><Trash2 size={16} /></ConfirmButton></span> },
              ]} />
            )}
          </Load>
          <ErrorNote error={remove.error} />
        </Card>
      </div>
      <Dialog title={edit === 'new' ? t('risk.create_profile') : t('risk.edit_profile')} open={edit !== null} onClose={() => setEdit(null)}>{edit && <ProfileForm profile={edit === 'new' ? undefined : edit} onDone={() => setEdit(null)} />}</Dialog>
    </>
  )
}

interface SizeResult { size: Record<string, string>; reward_risk: { target: string; gross_ratio: string; net_ratio: string; breakeven_win_rate: string | null }[]; currency: string; quote_currency: string; fx: { rate: string; as_of: string; source: string } }
function Calculator() {
  const { t, code } = useT()
  const { byId } = useInstruments()
  const profile = useProfiles().data?.find((p) => p.is_default)
  const [f, setF] = useState({ instrument_id: '', direction: 'long', entry_price: '', stop_loss: '', target: '', risk: '', equity: '', mode: 'percent' })
  const calc = useSave<SizeResult>([])
  const equity = f.equity || profile?.account_equity || '10000'
  const risk = f.risk || (f.mode === 'percent' ? (profile ? pct(profile.limits.max_risk_per_trade) : '1') : '100')
  const currency = profile?.currency ?? 'USD'
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v })
  const quote = useApi<S['QuoteOut']>(byId.get(f.instrument_id)?.source_id ? `/market/${f.instrument_id}/quote` : null)
  const r = calc.data
  return (
    <Card title={t('risk.calculator')} note={t('risk.calculator_note')}>
      <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); calc.mutate({ path: '/risk/position-size', body: { instrument_id: f.instrument_id, direction: f.direction, entry_price: f.entry_price, stop_loss: f.stop_loss, take_profits: f.target ? [f.target] : [], equity, currency, ...(f.mode === 'percent' ? { risk_fraction: frac(risk) } : { risk_amount: risk }), fee_rate: profile?.fee_rate ?? '0.001', slippage_rate: profile?.slippage_rate ?? '0.0005' } }) }}>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <InstrumentSelect value={f.instrument_id} onChange={set('instrument_id')} />
          <Field label={t('common.direction')}><Select value={f.direction} onChange={set('direction')} options={[['long', code('side', 'long')], ['short', code('side', 'short')]]} /></Field>
          <Field label={t('decisions.entry')} hint={quote.data && <button type="button" className="underline" onClick={() => set('entry_price')(toTick(quote.data!.last, byId.get(f.instrument_id)?.tick_size))}>{t('decisions.use_market')} <N>{formatPrice(quote.data.last)}</N></button>}><Num required value={f.entry_price} onChange={set('entry_price')} /></Field>
          <Field label={t('decisions.stop')}><Num required value={f.stop_loss} onChange={set('stop_loss')} /></Field>
          <Field label={t('decisions.target_n', { n: 1 })} hint={t('common.optional')}><Num value={f.target} onChange={set('target')} /></Field>
          <Field label={`${t('risk.equity')} (${currency})`}><Num required value={equity} onChange={set('equity')} /></Field>
          <Field label={t('risk.mode')}><Select value={f.mode} onChange={(v) => setF({ ...f, mode: v, risk: '' })} options={[['percent', t('risk.mode_percent')], ['amount', t('risk.mode_amount')]]} /></Field>
          <Field label={f.mode === 'percent' ? t('decisions.risk_percent') : `${t('risk.amount')} (${currency})`}><Num required value={risk} onChange={set('risk')} /></Field>
        </div>
        <ErrorNote error={calc.error} />
        <div><Button type="submit" busy={calc.isPending}>{t('decisions.calculate')}</Button></div>
      </form>
      {r && (
        <div className="mt-4 border-t border-line pt-4" role="status">
          <Stats>
            <Stat label={t('common.quantity')}><N>{formatNumber(r.size.quantity)}</N></Stat>
            <Stat label={t('decisions.at_risk')} note={formatPercent(r.size.actual_risk_fraction)}><N>{formatMoney(r.size.actual_risk, r.currency)}</N></Stat>
            <Stat label={t('decisions.notional')}><N>{formatMoney(r.size.notional, r.currency)}</N></Stat>
            <Stat label={t('decisions.leverage')}><N>{formatNumber(r.size.leverage, { maximumFractionDigits: 2 })}×</N></Stat>
            <Stat label={t('risk.costs_at_stop')}><N>{formatMoney(Number(r.size.fees_at_stop) + Number(r.size.slippage_at_stop), r.currency)}</N></Stat>
            {r.reward_risk[0] && <Stat label={t('risk.net_rr')} note={r.reward_risk[0].breakeven_win_rate && t('decisions.breakeven', { p: formatPercent(r.reward_risk[0].breakeven_win_rate, 0) })}><N>{formatNumber(r.reward_risk[0].net_ratio, { maximumFractionDigits: 2 })}</N></Stat>}
          </Stats>
          {r.currency !== r.quote_currency && <p className="mt-2 text-xs text-muted">{t('risk.fx_used', { rate: formatNumber(r.fx.rate, { maximumFractionDigits: 6 }), source: r.fx.source })}</p>}
        </div>
      )}
    </Card>
  )
}

export function ExposureView({ e, currency }: { e: Exposure; currency: string }) {
  const { t, code } = useT()
  if (Number(e.gross) === 0) return <p className="text-sm text-muted">{t('risk.no_exposure')}</p>
  const rows = (s: Exposure['by_instrument'], label = (k: string) => k) => s.map((x) => ({ key: x.key, label: label(x.key), value: Math.abs(Number(x.share)), text: formatPercent(x.share, 1), note: formatMoney(x.value, currency) }))
  return (
    <div className="grid gap-4">
      <Stats>
        <Stat label={t('risk.gross')}><N>{formatMoney(e.gross, currency)}</N></Stat>
        <Stat label={t('risk.net')}><N>{formatMoney(e.net, currency)}</N></Stat>
        <Stat label={t('decisions.leverage')}><N>{e.gross_leverage === null ? '—' : `${formatNumber(e.gross_leverage, { maximumFractionDigits: 2 })}×`}</N></Stat>
        <Stat label={t('risk.effective')} note={t('risk.effective_note')}><N>{formatNumber(e.effective_positions, { maximumFractionDigits: 1 })}</N></Stat>
      </Stats>
      <div className="grid gap-5 md:grid-cols-3">
        <div><h3 className="mb-2 text-sm font-medium">{t('risk.by_instrument')}</h3><Bars label={t('risk.by_instrument')} rows={rows(e.by_instrument)} /></div>
        <div><h3 className="mb-2 text-sm font-medium">{t('risk.by_class')}</h3><Bars label={t('risk.by_class')} rows={rows(e.by_asset_class, (k) => code('asset', k))} /></div>
        <div><h3 className="mb-2 text-sm font-medium">{t('risk.by_currency')}</h3><Bars label={t('risk.by_currency')} rows={rows(e.by_currency)} /></div>
      </div>
    </div>
  )
}

/** Made-up combinations by asset class. They are not replays of real events, and the page says so. */
const PRESETS = [
  ['crypto_crash', { crypto: '-0.5', '*': '-0.05' }],
  ['equity_selloff', { stock: '-0.25', etf: '-0.2', index: '-0.2', crypto: '-0.35', commodity: '-0.1', '*': '-0.02' }],
  ['dollar_up', { forex: '-0.08', commodity: '-0.12', crypto: '-0.1', '*': '-0.03' }],
  ['rally', { crypto: '0.3', stock: '0.12', etf: '0.1', index: '0.1', '*': '0.03' }],
] as const

function ExposureTab() {
  const { t, code } = useT()
  const scopes = useApi<{ scope: string; id: string; name: string }[]>('/risk/scopes')
  const [pick, setPick] = useState('')
  const [shock, setShock] = useState('-20')
  const first = scopes.data?.[0]
  const value = pick || (first ? `${first.scope}/${first.id}` : '')
  const q = useApi<{ exposure: Exposure; currency: string; complete: boolean; equity: string | null }>(value ? `/risk/exposure/${value}` : null)
  const stress = useSave<{ currency: string; total_pnl: string; equity_after: string | null; fraction: string | null; rows: { key: string; shock: string; pnl: string }[]; complete: boolean }>([])
  return (
    <Load q={scopes} empty={<Empty title={t('risk.no_scopes')}>{t('risk.no_scopes_body')}</Empty>}>
      {(list) => (
        <>
          <div className="w-full sm:w-80"><Field label={t('risk.scope')}><Select value={value} onChange={(v) => { setPick(v); stress.reset() }} options={list.map((s) => [`${s.scope}/${s.id}`, `${s.name} (${code('scope', s.scope)})`] as const)} /></Field></div>
          <Card title={t('risk.exposure')}><Load q={q}>{(d) => <>{!d.complete && <div className="mb-3"><Notice tone="warn">{t('risk.incomplete')}</Notice></div>}<ExposureView e={d.exposure} currency={d.currency} /></>}</Load></Card>
          {value && <RiskAnalyticsCard scope={value} />}
          <Card title={t('risk.stress')} note={t('risk.stress_note')}>
            <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); const [scope, scope_id] = value.split('/'); stress.mutate({ path: '/risk/stress', body: { scope, scope_id, shocks: { '*': frac(shock) } } }) }}>
              <Field label={t('risk.shock')} className="w-40"><Num required value={shock} onChange={setShock} /></Field>
              {['-10', '-20', '-35'].map((x) => <Button key={x} variant="ghost" onClick={() => setShock(x)}><N>{x}%</N></Button>)}
              <Button type="submit" busy={stress.isPending}>{t('risk.run_stress')}</Button>
            </form>
            <div className="mt-3 flex flex-wrap items-center gap-2 text-sm" role="group" aria-label={t('risk.presets')}>
              <span className="text-muted">{t('risk.presets')}</span>
              {PRESETS.map(([k, shocks]) => <Button key={k} variant="secondary" disabled={stress.isPending} onClick={() => { const [scope, scope_id] = value.split('/'); stress.mutate({ path: '/risk/stress', body: { scope, scope_id, shocks } }) }}>{code('stress', k)}</Button>)}
            </div>
            <p className="mt-1 text-xs text-muted">{t('risk.presets_note')}</p>
            <ErrorNote error={stress.error} />
            {stress.data && (
              <div className="mt-4 grid gap-3" role="status">
                <Stats><Stat label={t('risk.stress_total')} note={formatPercent(stress.data.fraction, 1, true)}><Pnl value={stress.data.total_pnl} currency={stress.data.currency} /></Stat><Stat label={t('risk.equity_after')}><N>{formatMoney(stress.data.equity_after, stress.data.currency)}</N></Stat></Stats>
                <Table caption={t('risk.stress')} rows={stress.data.rows} id={(r) => r.key} columns={[{ head: t('common.instrument'), cell: (r) => <N>{r.key}</N> }, { head: t('risk.shock'), end: true, cell: (r) => <N>{formatPercent(r.shock, 0, true)}</N> }, { head: t('common.pnl'), end: true, cell: (r) => <Pnl value={r.pnl} currency={stress.data!.currency} /> }]} />
              </div>
            )}
          </Card>
        </>
      )}
    </Load>
  )
}

function Ruin() {
  const { t, code } = useT()
  const [f, setF] = useState({ win: '45', payoff: '1.8', risk: '1', ruin: '50' })
  const calc = useSave<{ probability: number; edge_per_trade_r: number; kelly_fraction: number; assumptions: string[] }>([])
  const field = (k: keyof typeof f, label: Key) => <Field label={t(label)}><Num required value={f[k]} onChange={(v) => setF({ ...f, [k]: v })} /></Field>
  return (
    <Card title={t('risk.ruin')} note={t('risk.ruin_note')}>
      <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); calc.mutate({ path: '/risk/ruin', body: { win_rate: Number(f.win) / 100, payoff_ratio: Number(f.payoff), risk_fraction: Number(f.risk) / 100, ruin_drawdown: Number(f.ruin) / 100 } }) }}>
        <div className="grid gap-3 sm:grid-cols-4">{field('win', 'risk.win_rate')}{field('payoff', 'risk.payoff')}{field('risk', 'decisions.risk_percent')}{field('ruin', 'risk.ruin_level')}</div>
        <ErrorNote error={calc.error} />
        <div><Button type="submit" busy={calc.isPending}>{t('decisions.calculate')}</Button></div>
      </form>
      {calc.data && (
        <div className="mt-4 grid gap-3" role="status">
          <Scale value={calc.data.probability} tone={calc.data.probability > 0.1 ? 'down' : 'brass'} label={t('risk.ruin_probability')} />
          <Stats>
            <Stat label={t('risk.ruin_probability')}><N>{calc.data.probability < 0.0001 ? '< 0.01%' : formatPercent(calc.data.probability)}</N></Stat>
            <Stat label={t('risk.edge')}><N>{formatNumber(calc.data.edge_per_trade_r, { maximumFractionDigits: 2, signDisplay: 'exceptZero' })} R</N></Stat>
            <Stat label={t('risk.kelly')} note={t('risk.kelly_note')}><N>{formatPercent(calc.data.kelly_fraction, 1)}</N></Stat>
          </Stats>
          <ul className="list-disc ps-5 text-xs text-muted">{calc.data.assumptions.map((a) => <li key={a}>{code('assumption', a)}</li>)}</ul>
        </div>
      )}
    </Card>
  )
}

export function Risk() {
  const { t } = useT()
  const [tab, setTab] = useState<'limits' | 'size' | 'exposure' | 'ruin'>('limits')
  return (
    <Page title={t('nav.risk')} intro={t('risk.intro')}>
      <Tabs label={t('nav.risk')} value={tab} onChange={setTab} tabs={[['limits', t('risk.tab_limits')], ['size', t('risk.tab_size')], ['exposure', t('risk.tab_exposure')], ['ruin', t('risk.tab_ruin')]]} />
      {tab === 'limits' ? <Limits /> : tab === 'size' ? <><Calculator /><div className="grid items-start gap-5 xl:grid-cols-2"><VolatilityCard /><MarginCard /></div></> : tab === 'exposure' ? <ExposureTab /> : <Ruin />}
    </Page>
  )
}
