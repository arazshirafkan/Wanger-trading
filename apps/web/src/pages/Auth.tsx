import { useState, type FormEvent } from 'react'
import { queryClient, setCsrf, useApi, useSave, type S } from '@/api/client'
import { usePrefs, useT } from '@/i18n'
import { Logo } from '@/Shell'
import { Button, ErrorNote, Field, Input, Notice, Scale } from '@/ui'

export function Auth() {
  const { t, code, locale } = useT()
  const { set, timezone } = usePrefs()
  const providers = useApi<S['ProvidersOut']>('/auth/providers')
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [form, setForm] = useState({ email: '', password: '', display_name: '' })
  const failure = new URLSearchParams(location.search).get('error')
  const enter = useSave<S['SessionOut']>([], (s) => {
    setCsrf(s.csrf_token)
    queryClient.clear()
    queryClient.setQueryData(['/auth/session'], s)
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    const { email, password, display_name } = form
    enter.mutate(mode === 'login' ? { path: '/auth/login', body: { email, password } } : { path: '/auth/register', body: { email, password, display_name, locale, timezone } })
  }
  const bind = (k: keyof typeof form) => ({ value: form[k], onChange: (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value }) })
  return (
    <main className="grid min-h-dvh lg:grid-cols-[1.1fr_1fr]">
      <section className="flex flex-col justify-between gap-10 bg-[#0f2b2b] p-6 text-[#e7f0ee] lg:p-12" data-theme="dark">
        <Logo />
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
          <h2 className="text-xl font-semibold">{mode === 'login' ? t('auth.login') : t('auth.register')}</h2>
          {failure && <Notice tone="bad" role="alert">{code('error', failure)}</Notice>}
          <form className="grid gap-3" onSubmit={submit}>
            {mode === 'register' && <Field label={t('auth.name')}><Input required maxLength={80} autoComplete="name" {...bind('display_name')} /></Field>}
            <Field label={t('auth.email')}><Input required type="email" dir="ltr" autoComplete="email" {...bind('email')} /></Field>
            <Field label={t('auth.password')} hint={mode === 'register' ? t('auth.password_hint') : undefined}><Input required type="password" dir="ltr" minLength={mode === 'register' ? 10 : 1} autoComplete={mode === 'login' ? 'current-password' : 'new-password'} {...bind('password')} /></Field>
            <ErrorNote error={enter.error} />
            <Button type="submit" busy={enter.isPending}>{mode === 'login' ? t('auth.login') : t('auth.register')}</Button>
          </form>
          {providers.data?.google && <a href="/api/v1/auth/oidc/google/start" className="inline-flex min-h-10 items-center justify-center rounded-md border border-line-strong text-sm font-medium hover:bg-raised">{t('auth.google')}</a>}
          {providers.data?.registration !== false && <Button variant="ghost" onClick={() => { setMode(mode === 'login' ? 'register' : 'login'); enter.reset() }}>{mode === 'login' ? t('auth.to_register') : t('auth.to_login')}</Button>}
        </div>
      </section>
    </main>
  )
}
