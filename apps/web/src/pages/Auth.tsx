import { useState, type FormEvent, type ReactNode } from 'react'
import { Link, useLocation } from 'react-router'
import { switchSession, useApi, useSave, type S } from '@/api/client'
import { usePrefs, useT } from '@/i18n'
import { Logo } from '@/Shell'
import { Button, ErrorNote, Field, Input, Notice, Scale } from '@/ui'

/** The field appears after the first attempt, so typing can go on without reaching for it. */
const focus = (el: HTMLInputElement | null) => el?.focus()

export function Auth() {
  const { t, code, locale } = useT()
  const { timezone } = usePrefs()
  const providers = useApi<S['ProvidersOut']>('/auth/providers')
  const [mode, setMode] = useState<'login' | 'register' | 'forgot'>(location.pathname === '/register' ? 'register' : 'login')
  const [form, setForm] = useState({ email: '', password: '', display_name: '', code: '' })
  const failure = new URLSearchParams(location.search).get('error')
  const enter = useSave<S['SessionOut']>([], switchSession)
  const forgot = useSave([])
  const needsCode = !!enter.error?.code.startsWith('mfa_') || form.code !== ''
  const submit = (e: FormEvent) => {
    e.preventDefault()
    const { email, password, display_name, code } = form
    if (mode === 'forgot') return forgot.mutate({ path: '/auth/password/forgot', body: { email } })
    enter.mutate(mode === 'login' ? { path: '/auth/login', body: { email, password, code: code || null } } : { path: '/auth/register', body: { email, password, display_name, locale, timezone } })
  }
  const bind = (k: keyof typeof form) => ({ value: form[k], onChange: (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value }) })
  // The optional buttons must not push the form around while someone is about to click.
  if (providers.isPending) return <Frame><p role="status" className="text-sm text-muted">{t('common.loading')}</p></Frame>
  const go = (m: typeof mode) => { setMode(m); setForm({ ...form, code: '' }); enter.reset(); forgot.reset() }
  return (
    <Frame>
          <h2 className="text-xl font-semibold">{t(mode === 'login' ? 'auth.login' : mode === 'register' ? 'auth.register' : 'auth.forgot_title')}</h2>
          {failure && <Notice tone="bad" role="alert">{code('error', failure)}</Notice>}
          <form className="grid gap-3" onSubmit={submit}>
            {mode === 'register' && <Field label={t('auth.name')}><Input required maxLength={80} autoComplete="name" {...bind('display_name')} /></Field>}
            <Field label={t('auth.email')}><Input required type="email" dir="ltr" autoComplete="email" {...bind('email')} /></Field>
            {mode !== 'forgot' && <Field label={t('auth.password')} hint={mode === 'register' ? t('auth.password_hint') : undefined}><Input required type="password" dir="ltr" minLength={mode === 'register' ? 10 : 1} autoComplete={mode === 'login' ? 'current-password' : 'new-password'} {...bind('password')} /></Field>}
            {mode === 'login' && needsCode && <Field label={t('auth.code')} hint={t('auth.code_hint')}><input ref={focus} className="control" required dir="ltr" autoComplete="one-time-code" maxLength={40} {...bind('code')} /></Field>}
            {enter.error?.code === 'mfa_required' ? <Notice role="status">{t('error.mfa_required')}</Notice> : <ErrorNote error={mode === 'forgot' ? forgot.error : enter.error} />}
            {mode === 'forgot' && forgot.isSuccess ? <Notice tone="good" role="status">{t('auth.link_sent')}</Notice> : <Button type="submit" busy={enter.isPending || forgot.isPending}>{t(mode === 'login' ? 'auth.login' : mode === 'register' ? 'auth.register' : 'auth.send_link')}</Button>}
          </form>
          {mode === 'login' && providers.data?.google && <a href="/api/v1/auth/oidc/google/start" className="inline-flex min-h-10 items-center justify-center rounded-md border border-line-strong text-sm font-medium hover:bg-raised">{t('auth.google')}</a>}
          {mode === 'login' && providers.data?.email && <Button variant="ghost" onClick={() => go('forgot')}>{t('auth.forgot')}</Button>}
          {mode === 'forgot' ? <Button variant="ghost" onClick={() => go('login')}>{t('auth.back')}</Button> : providers.data?.registration !== false && <Button variant="ghost" onClick={() => go(mode === 'login' ? 'register' : 'login')}>{mode === 'login' ? t('auth.to_register') : t('auth.to_login')}</Button>}
    </Frame>
  )
}

/** Where the links in emails lead. The secret is behind "#", so the browser never sends it in an address. */
export function EmailLink() {
  const { t } = useT()
  const location = useLocation()
  const reset = location.pathname === '/reset'
  const [token] = useState(location.hash.slice(1))
  const [password, setPassword] = useState('')
  // A reset ends every session, this one included.
  const send = useSave(['/auth/session'], () => { if (reset) switchSession(null) })
  return (
    <Frame>
      <h2 className="text-xl font-semibold">{t(reset ? 'auth.reset_title' : 'auth.verify_title')}</h2>
      {send.isSuccess ? (
        <>
          <Notice tone="good" role="status">{t(reset ? 'auth.reset_done' : 'auth.verify_done')}</Notice>
          <Link className="text-sm underline underline-offset-4" to="/login">{t(reset ? 'auth.login' : 'auth.to_app')}</Link>
        </>
      ) : (
        <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); send.mutate(reset ? { path: '/auth/password/reset', body: { token, new_password: password } } : { path: '/auth/email/verify', body: { token } }) }}>
          {reset && <Field label={t('settings.new')} hint={t('auth.password_hint')}><Input required minLength={10} type="password" dir="ltr" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>}
          {token.length < 20 ? <Notice tone="bad" role="alert">{t('error.link_invalid')}</Notice> : <ErrorNote error={send.error} />}
          <Button type="submit" disabled={token.length < 20} busy={send.isPending}>{t(reset ? 'auth.reset_button' : 'auth.verify_button')}</Button>
          <Link className="text-sm underline underline-offset-4" to="/login">{t('auth.back')}</Link>
        </form>
      )}
    </Frame>
  )
}

function Frame({ children }: { children: ReactNode }) {
  const { t, locale } = useT()
  const { set } = usePrefs()
  return (
    <main className="grid min-h-dvh lg:grid-cols-[1.1fr_1fr]">
      <section className="flex flex-col justify-between gap-10 bg-[#0f2b2b] p-6 text-[#e7f0ee] lg:p-12" data-theme="dark">
        <Link to="/"><Logo /></Link>
        <div className="max-w-xl">
          <h1 className="text-3xl font-semibold tracking-tight md:text-4xl">{t('auth.headline')}</h1>
          <p className="mt-4 max-w-[52ch] text-[#b5c9c6]">{t('auth.pitch')}</p>
          <ol className="mt-8 grid gap-5">
            {([['auth.step1', 0.78], ['auth.step2', 0.42], ['auth.step3', 0.9]] as const).map(([k, v]) => (
              <li key={k} className="grid gap-1.5 text-sm"><span>{t(k)}</span><span aria-hidden><Scale value={v} label="" /></span></li>
            ))}
          </ol>
        </div>
        <p className="max-w-[60ch] text-xs text-[#9bb0ae]">{t('app.disclaimer')}</p>
      </section>
      <section className="grid content-center p-6 lg:p-12">
        <div className="mx-auto grid w-full max-w-sm gap-4">
          <button type="button" className="justify-self-end text-sm underline underline-offset-4" onClick={() => set(locale === 'fa' ? { locale: 'en', calendar: 'gregorian' } : { locale: 'fa', calendar: 'persian' })}>{locale === 'fa' ? 'English' : 'فارسی'}</button>
          {children}
        </div>
      </section>
    </main>
  )
}
