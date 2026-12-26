import { useState } from 'react'
import { encode } from 'uqr'
import { queryClient, switchSession, useApi, useSave, type S } from '@/api/client'
import type { SystemStatus } from '@/api/types'
import { useSession } from '@/App'
import { usePrefs, useT } from '@/i18n'
import { formatNumber, useDate } from '@/i18n/format'
import { Badge, Button, Card, Check, ConfirmButton, Dialog, ErrorNote, Field, Input, Load, N, Page, Select, Stat, Stats, Table, Tabs, toast } from '@/ui'
import { asOptions, CURRENCIES } from './shared'

const ZONES = Intl.supportedValuesOf('timeZone')

function Profile() {
  const { t, code } = useT()
  const user = useSession().data!.user
  const prefs = usePrefs()
  const [f, setF] = useState({ display_name: user.display_name, locale: user.locale, calendar: user.calendar, timezone: user.timezone, base_currency: user.base_currency, experience: user.experience })
  const save = useSave<S['UserOut']>(['/overview', '/performance', '/journal'], (u) => { queryClient.setQueryData<S['SessionOut']>(['/auth/session'], (s) => s && { ...s, user: u }); toast(t('common.saved')) })
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v })
  return (
    <Card title={t('settings.profile')}>
      <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); save.mutate({ method: 'PATCH', path: '/me', body: f }) }}>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <Field label={t('auth.name')}><Input required value={f.display_name} onChange={(e) => set('display_name')(e.target.value)} /></Field>
          <Field label={t('auth.email')}><Input disabled dir="ltr" value={user.email} /></Field>
          <Field label={t('settings.language')}><Select value={f.locale} onChange={set('locale')} options={[['en', 'English'], ['fa', 'فارسی']]} /></Field>
          <Field label={t('settings.calendar')}><Select value={f.calendar} onChange={set('calendar')} options={[['gregorian', t('settings.gregorian')], ['persian', t('settings.persian')]]} /></Field>
          <Field label={t('settings.timezone')}><Select value={f.timezone} onChange={set('timezone')} options={asOptions(ZONES.includes(f.timezone) ? ZONES : [f.timezone, ...ZONES])} /></Field>
          <Field label={t('settings.currency')} hint={t('settings.currency_hint')}><Select value={f.base_currency} onChange={set('base_currency')} options={asOptions(CURRENCIES)} /></Field>
          <Field label={t('settings.experience')}><Select value={f.experience} onChange={set('experience')} options={(['beginner', 'intermediate', 'professional'] as const).map((x) => [x, code('experience', x)] as const)} /></Field>
          <Field label={t('settings.theme')}><Select value={prefs.theme} onChange={(v) => prefs.set({ theme: v as 'system' })} options={[['system', t('settings.system')], ['light', t('nav.light')], ['dark', t('nav.dark')]]} /></Field>
        </div>
        <ErrorNote error={save.error} />
        <div><Button type="submit" busy={save.isPending}>{t('common.save')}</Button></div>
      </form>
    </Card>
  )
}

/** Drawn as one path, so the content security policy needs no exception. Always dark on white: scanners expect it. */
function QrCode({ text, label }: { text: string; label: string }) {
  const { data, size } = encode(text, { border: 3 })
  const d = data.flatMap((row, y) => row.map((on, x) => (on ? `M${x} ${y}h1v1h-1z` : ''))).join('')
  return <svg role="img" aria-label={label} viewBox={`0 0 ${size} ${size}`} className="w-48 rounded-md bg-white" shapeRendering="crispEdges"><path d={d} fill="#000" /></svg>
}

function TwoFactor() {
  const { t } = useT()
  const session = useSession().data!
  const refresh = () => queryClient.refetchQueries({ queryKey: ['/auth/session'] })
  const [password, setPassword] = useState('')
  const [codeText, setCode] = useState('')
  const [codes, setCodes] = useState<string[]>()
  const clear = () => { setPassword(''); setCode('') }
  const start = useSave<S['TwoFactorStart']>([], clear)
  const confirm = useSave<S['RecoveryCodes']>(['/me'], (r) => { setCodes(r.codes); start.reset(); clear(); void refresh() })
  const off = useSave(['/me'], () => { clear(); void refresh() })
  const passwordField = <Field label={t('settings.current')}><Input required type="password" dir="ltr" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
  const codeField = <Field label={t('settings.mfa_code')} hint={session.two_factor ? t('auth.code_hint') : undefined}><Input required minLength={6} maxLength={40} dir="ltr" autoComplete="one-time-code" value={codeText} onChange={(e) => setCode(e.target.value)} /></Field>
  return (
    <Card title={t('settings.mfa')} note={t('settings.mfa_note')} actions={session.two_factor && <Badge tone="good">{t('settings.mfa_on')}</Badge>}>
      {codes ? (
        <div className="grid justify-items-start gap-3">
          <h3 className="text-sm font-semibold">{t('settings.mfa_codes')}</h3>
          <p className="text-sm text-muted">{t('settings.mfa_codes_note')}</p>
          <ul className="num grid gap-1 text-sm sm:grid-cols-2 sm:gap-x-6" dir="ltr">{codes.map((c) => <li key={c}>{c}</li>)}</ul>
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" onClick={() => void navigator.clipboard.writeText(codes.join('\n')).then(() => toast(t('settings.mfa_copied')))}>{t('settings.mfa_copy')}</Button>
            <Button onClick={() => setCodes(undefined)}>{t('settings.mfa_saved')}</Button>
          </div>
        </div>
      ) : session.two_factor ? (
        <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); off.mutate({ path: '/me/2fa/disable', body: { password, code: codeText } }) }}>
          <p className="text-sm">{t('settings.mfa_left', { n: session.recovery_codes_left })}</p>
          {passwordField}{codeField}
          <ErrorNote error={off.error} />
          <div><Button type="submit" variant="danger" busy={off.isPending}>{t('settings.mfa_off')}</Button></div>
        </form>
      ) : start.data ? (
        <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); confirm.mutate({ path: '/me/2fa/confirm', body: { code: codeText } }) }}>
          <p className="text-sm">{t('settings.mfa_scan')}</p>
          <QrCode text={start.data.uri} label={t('settings.mfa_qr')} />
          <p className="text-sm">{t('settings.mfa_key')}: <code className="num !whitespace-normal break-all" dir="ltr">{start.data.secret}</code></p>
          {codeField}
          <ErrorNote error={confirm.error} />
          <div><Button type="submit" busy={confirm.isPending}>{t('settings.mfa_confirm')}</Button></div>
        </form>
      ) : session.has_password ? (
        <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); start.mutate({ path: '/me/2fa/start', body: { password } }) }}>
          {passwordField}
          <ErrorNote error={start.error} />
          <div><Button type="submit" busy={start.isPending}>{t('settings.mfa_start')}</Button></div>
        </form>
      ) : <p className="text-sm text-muted">{t('settings.mfa_need_password')}</p>}
    </Card>
  )
}

function Security() {
  const { t, code } = useT()
  const date = useDate()
  const session = useSession().data!
  const [f, setF] = useState({ current_password: '', new_password: '' })
  const sessions = useApi<S['SessionRow'][]>('/me/sessions')
  const identities = useApi<{ id: string; provider: string; email: string | null }[]>('/me/identities')
  const providers = useApi<S['ProvidersOut']>('/auth/providers')
  const audit = useApi<S['AuditOut'][]>('/me/audit')
  const password = useSave(['/me'], () => { setF({ current_password: '', new_password: '' }); void queryClient.refetchQueries({ queryKey: ['/auth/session'] }); toast(t('settings.password_changed')) })
  const act = useSave(['/me'])
  const verify = useSave([], () => toast(t('settings.email_sent')))
  return (
    <>
      <div className="grid items-start gap-5 lg:grid-cols-2">
        <Card title={t('settings.password')} note={t('settings.password_note')}>
          <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); password.mutate({ path: '/me/password', body: { ...f, current_password: f.current_password || null } }) }}>
            <input type="email" autoComplete="username" value={session.user.email} readOnly hidden />
            {session.has_password && <Field label={t('settings.current')}><Input required type="password" dir="ltr" autoComplete="current-password" value={f.current_password} onChange={(e) => setF({ ...f, current_password: e.target.value })} /></Field>}
            <Field label={t('settings.new')} hint={t('auth.password_hint')}><Input required minLength={10} type="password" dir="ltr" autoComplete="new-password" value={f.new_password} onChange={(e) => setF({ ...f, new_password: e.target.value })} /></Field>
            <ErrorNote error={password.error} />
            <div><Button type="submit" busy={password.isPending}>{t('settings.change')}</Button></div>
          </form>
        </Card>
        <TwoFactor />
        {(providers.data?.email || session.email_verified) && (
          <Card title={t('settings.email_status')} actions={<Badge tone={session.email_verified ? 'good' : 'warn'}>{t(session.email_verified ? 'settings.email_ok' : 'settings.email_open')}</Badge>}>
            <p className="text-sm break-all" dir="auto">{session.user.email}</p>
            {!session.email_verified && <div className="mt-3 grid justify-items-start gap-2"><ErrorNote error={verify.error} /><Button variant="secondary" busy={verify.isPending} onClick={() => verify.mutate({ path: '/me/email/verify' })}>{t('settings.email_send')}</Button></div>}
          </Card>
        )}
        <Card title={t('settings.google')}>
          {providers.data && !providers.data.google ? <p className="text-sm text-muted">{t('settings.google_off')}</p> : (
            <>
              {(identities.data ?? []).map((i) => <div key={i.id} className="flex items-center justify-between gap-2 text-sm"><span dir="ltr">{i.provider}: {i.email}</span><ConfirmButton label={t('settings.unlink')} title={t('settings.unlink')} body={i.email} onConfirm={() => act.mutate({ method: 'DELETE', path: `/me/identities/${i.id}` })} /></div>)}
              {identities.data?.length === 0 && <a className="text-sm underline" href="/api/v1/auth/oidc/google/start?link=true">{t('settings.link_google')}</a>}
            </>
          )}
        </Card>
      </div>
      <Card title={t('settings.sessions')}>
        <Load q={sessions}>{(rows) => <Table caption={t('settings.sessions')} rows={rows} id={(s) => s.id} columns={[
          { head: t('settings.device'), cell: (s) => <span className="line-clamp-1 max-w-md" dir="ltr">{s.user_agent ?? '—'}</span> }, { head: t('settings.last_seen'), cell: (s) => date(s.last_seen_at) },
          { head: t('common.actions'), end: true, cell: (s) => (s.current ? <Badge tone="good">{t('settings.this_device')}</Badge> : <Button variant="secondary" onClick={() => act.mutate({ method: 'DELETE', path: `/me/sessions/${s.id}` })}>{t('settings.sign_out')}</Button>) },
        ]} />}</Load>
        <ErrorNote error={act.error} />
      </Card>
      <Card title={t('settings.audit')} note={t('settings.audit_note')}><Load q={audit}>{(rows) => <Table caption={t('settings.audit')} rows={rows.slice(0, 50)} id={(a) => a.id} columns={[{ head: t('chart.time'), cell: (a) => date(a.created_at) }, { head: t('settings.action'), cell: (a) => code('audit', a.action.replace('.', '_')) }]} />}</Load></Card>
    </>
  )
}

function DataPrivacy() {
  const { t, code } = useT()
  const session = useSession().data!
  const status = useApi<{ llm_configured: boolean; model: string | null; is_local: boolean | null }>('/research/status')
  const plan = useApi<{ plan: string; limits: Record<string, number | null>; used_today: Record<string, number> }>('/me/entitlements')
  const [open, setOpen] = useState(false)
  const [f, setF] = useState({ confirm: '', password: '' })
  const consent = useSave<S['UserOut']>(['/research'], (user) => queryClient.setQueryData<S['SessionOut']>(['/auth/session'], (s) => s && { ...s, user }))
  const erase = useSave([], () => switchSession(null))
  return (
    <>
      <Card title={t('settings.ai')} note={t('settings.ai_note')}>
        <p className="text-sm">{!status.data?.llm_configured ? t('settings.ai_off') : status.data.is_local ? t('settings.ai_local', { model: status.data.model ?? '' }) : t('settings.ai_external', { model: status.data.model ?? '' })}</p>
        <Check label={t('settings.ai_consent')} checked={!!session.user.ai_external_consent_at} disabled={consent.isPending} onChange={(e) => consent.mutate({ method: 'PATCH', path: '/me', body: { ai_external_consent: e.target.checked } })} />
        <ErrorNote error={consent.error} />
      </Card>
      <Card title={t('settings.plan')} note={t('settings.plan_note')}>
        <Load q={plan}>{(p) => <><p className="mb-3 text-sm"><Badge>{code('plan', p.plan)}</Badge></p><Stats>{Object.entries(p.limits).map(([k, v]) => <Stat key={k} label={code('limit', k)}><N>{k.endsWith('_per_day') ? `${p.used_today[k] ?? 0} / ` : ''}{v === null ? '∞' : formatNumber(v)}</N></Stat>)}</Stats></>}</Load>
      </Card>
      <Card title={t('settings.export')} note={t('settings.export_note')}><a download="wanger-export.json" href="/api/v1/me/export" className="inline-flex min-h-10 items-center rounded-md border border-line-strong px-3.5 text-sm font-medium hover:bg-raised">{t('settings.export_button')}</a></Card>
      <Card title={t('settings.delete')} note={t('settings.delete_note')}>
        <Button variant="danger" onClick={() => setOpen(true)}>{t('settings.delete')}</Button>
        <Dialog title={t('settings.delete')} open={open} onClose={() => setOpen(false)}>
          <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); erase.mutate({ path: '/me/delete', body: { confirm: f.confirm, password: f.password || null } }) }}>
            <p className="text-sm">{t('settings.delete_body')}</p>
            <Field label={t('settings.delete_type')}><Input required dir="ltr" pattern="DELETE" value={f.confirm} onChange={(e) => setF({ ...f, confirm: e.target.value })} /></Field>
            {session.has_password && <Field label={t('auth.password')}><Input required type="password" dir="ltr" autoComplete="current-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>}
            <ErrorNote error={erase.error} />
            <Button type="submit" variant="danger" busy={erase.isPending} disabled={f.confirm !== 'DELETE'}>{t('settings.delete')}</Button>
          </form>
        </Dialog>
      </Card>
    </>
  )
}

function System() {
  const { t, code } = useT()
  const date = useDate()
  const q = useApi<SystemStatus>('/system/status', { refetchInterval: 15_000 })
  return (
    <Load q={q}>
      {(s) => (
        <>
          <Card title={t('settings.system_state')} note={t('settings.version', { v: s.version })}>
            <Stats><Stat label={t('settings.worker')}>{code('system', s.worker)}</Stat><Stat label="Redis">{code('system', s.redis)}</Stat><Stat label={t('settings.queued')}><N>{s.queue.queued}</N></Stat><Stat label={t('settings.running')}><N>{s.queue.running}</N></Stat><Stat label={t('settings.failed')}><N>{s.queue.failed}</N></Stat></Stats>
          </Card>
          <Card title={t('overview.sources')}>
            <Table caption={t('overview.sources')} rows={s.sources} id={(x) => x.id} columns={[
              { head: t('common.name'), cell: (x) => <a href={x.terms_url} target="_blank" rel="noreferrer" className="underline">{x.name}</a> }, { head: t('common.type'), cell: (x) => x.asset_classes.map((a) => code('asset', a)).join('، ') },
              { head: t('common.status'), cell: (x) => (x.configured ? <Badge tone={x.status === 'ok' ? 'good' : x.status === 'unknown' ? 'neutral' : 'warn'}>{code('source', x.status)}</Badge> : <Badge>{t('source.not_configured')}</Badge>) },
              { head: t('settings.last_ok'), cell: (x) => date(x.last_success_at) }, { head: t('settings.latency'), end: true, cell: (x) => <N>{x.latency_ms === null ? '—' : `${x.latency_ms} ms`}</N> },
            ]} />
          </Card>
        </>
      )}
    </Load>
  )
}

export function Settings() {
  const { t } = useT()
  const [tab, setTab] = useState<'profile' | 'security' | 'data' | 'system'>('profile')
  return (
    <Page title={t('nav.settings')}>
      <Tabs label={t('nav.settings')} value={tab} onChange={setTab} tabs={[['profile', t('settings.profile')], ['security', t('settings.security')], ['data', t('settings.data')], ['system', t('settings.system_tab')]]} />
      {tab === 'profile' ? <Profile /> : tab === 'security' ? <Security /> : tab === 'data' ? <DataPrivacy /> : <System />}
    </Page>
  )
}
