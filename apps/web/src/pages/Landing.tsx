import { ArrowRight, BellRing, Bot, BriefcaseBusiness, CandlestickChart, ClipboardCheck, FlaskConical, Gauge, PlayCircle } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { useApi, type S } from '@/api/client'
import { usePrefs, useT } from '@/i18n'
import { formatMoney, formatNumber, formatPercent } from '@/i18n/format'
import { Logo } from '@/Shell'
import { Field, LinkButton, N, Num, Scale } from '@/ui'

/** The first thing a visitor can do is the product's own habit: decide the loss before the size. */
function SizeDemo() {
  const { t } = useT()
  const [f, setF] = useState({ equity: '10000', risk: '1', entry: '100', stop: '96' })
  const [equity, risk, entry, stop] = [f.equity, f.risk, f.entry, f.stop].map(Number) as [number, number, number, number]
  const distance = Math.abs(entry - stop)
  const valid = equity > 0 && risk > 0 && risk <= 100 && entry > 0 && stop > 0 && distance > 0
  const loss = (equity * risk) / 100
  const units = valid ? loss / distance : null
  const field = (k: keyof typeof f, label: 'landing.d_equity' | 'landing.d_risk' | 'landing.d_entry' | 'landing.d_stop') => <Field label={t(label)}><Num value={f[k]} onChange={(v) => setF({ ...f, [k]: v })} /></Field>
  return (
    <section aria-labelledby="demo" className="rounded-xl border border-line bg-surface p-5 text-ink shadow-xl md:p-6">
      <h2 id="demo" className="text-lg font-semibold">{t('landing.demo')}</h2>
      <p className="mt-1 text-sm text-muted">{t('landing.demo_note')}</p>
      <div className="mt-4 grid grid-cols-2 gap-3">{field('equity', 'landing.d_equity')}{field('risk', 'landing.d_risk')}{field('entry', 'landing.d_entry')}{field('stop', 'landing.d_stop')}</div>
      <div role="status" className="mt-5 border-t border-line pt-4">
        {valid && units !== null ? (
          <>
            <p className="text-sm text-muted">{t('landing.d_units')}</p>
            <p className="num text-4xl font-semibold tracking-tight">{formatNumber(units, { maximumFractionDigits: 4 })}</p>
            <p className="mt-2 text-sm">{t('landing.d_result', { loss: formatMoney(loss), value: formatMoney(units * entry), share: formatPercent((units * entry) / equity, 0) })}</p>
            <div className="mt-3"><Scale value={risk / 100} limit={0.02} tone={risk > 2 ? 'down' : 'brass'} label={t('landing.d_scale')} /></div>
            <p className="mt-1 text-xs text-muted">{t('landing.d_scale')}</p>
          </>
        ) : <p className="text-sm text-muted">{t('landing.d_invalid')}</p>}
      </div>
    </section>
  )
}

const FEATURES = [['decide', ClipboardCheck], ['risk', Gauge], ['charts', CandlestickChart], ['alerts', BellRing], ['paper', PlayCircle], ['lab', FlaskConical], ['portfolio', BriefcaseBusiness], ['research', Bot]] as const

export function Landing() {
  const { t, code, locale } = useT()
  const { set } = usePrefs()
  const providers = useApi<S['ProvidersOut']>('/auth/providers')
  const open = providers.data?.registration !== false
  useEffect(() => { document.title = `${t('app.name')} · ${t('auth.headline')}` })
  return (
    <div>
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:z-50 focus:m-2 focus:rounded focus:bg-surface focus:p-3">{t('nav.skip')}</a>
      <div className="bg-[#0f2b2b] text-[#e7f0ee]">
        <header className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-4 md:px-6">
          <Logo />
          <nav aria-label={t('nav.label')} className="flex items-center gap-1 text-sm">
            <button type="button" lang={locale === 'fa' ? 'en' : 'fa'} className="min-h-10 rounded-md px-3 hover:bg-white/10" onClick={() => set(locale === 'fa' ? { locale: 'en', calendar: 'gregorian' } : { locale: 'fa', calendar: 'persian' })}>{locale === 'fa' ? 'English' : 'فارسی'}</button>
            <Link to="/login" className="inline-flex min-h-10 items-center rounded-md px-3 font-medium hover:bg-white/10">{t('auth.login')}</Link>
          </nav>
        </header>
        <div className="mx-auto grid max-w-6xl items-center gap-10 px-4 pt-10 pb-16 md:px-6 lg:grid-cols-[1.2fr_1fr] lg:pt-16 lg:pb-24">
          <div>
            <h1 className="text-4xl font-semibold tracking-tight md:text-5xl md:leading-[1.1] rtl:md:leading-[1.35]">{t('auth.headline')}</h1>
            <p className="mt-5 max-w-[54ch] text-lg text-[#b5c9c6]">{t('landing.pitch')}</p>
            <div className="mt-8 flex flex-wrap gap-3" data-theme="dark">
              <LinkButton to={open ? '/register' : '/login'}>{t(open ? 'landing.start' : 'auth.login')} <ArrowRight size={16} aria-hidden className="rtl:-scale-x-100" /></LinkButton>
            </div>
            <p className="mt-6 max-w-[54ch] text-sm text-[#9bb0ae]">{t('app.paper_note')}</p>
          </div>
          <SizeDemo />
        </div>
      </div>
      <main id="main" tabIndex={-1} className="outline-none">
        <section className="mx-auto max-w-6xl px-4 py-14 md:px-6">
          <h2 className="text-2xl font-semibold tracking-tight">{t('landing.how')}</h2>
          <ol className="mt-6 grid gap-6 md:grid-cols-3">
            {([1, 2, 3] as const).map((n) => <li key={n} className="border-t-2 border-brass pt-4"><span className="num text-sm text-muted">{n}</span><p className="mt-1 font-medium">{t(`auth.step${n}`)}</p></li>)}
          </ol>
        </section>
        <section className="border-y border-line bg-surface">
          <div className="mx-auto max-w-6xl px-4 py-14 md:px-6">
            <h2 className="text-2xl font-semibold tracking-tight">{t('landing.inside')}</h2>
            <ul className="mt-6 grid gap-x-8 gap-y-7 sm:grid-cols-2 lg:grid-cols-4">
              {FEATURES.map(([k, Icon]) => <li key={k}><Icon size={22} aria-hidden className="text-brass" /><h3 className="mt-2 font-medium">{code('feature', k)}</h3><p className="mt-1 text-sm text-muted">{code('feature_body', k)}</p></li>)}
            </ul>
          </div>
        </section>
        <section className="mx-auto grid max-w-6xl gap-10 px-4 py-14 md:px-6 lg:grid-cols-2">
          <div>
            <h2 className="text-2xl font-semibold tracking-tight">{t('landing.never')}</h2>
            <ul className="mt-4 grid gap-3">{([1, 2, 3, 4] as const).map((n) => <li key={n} className="border-s-2 border-line-strong ps-4">{t(`landing.never${n}`)}</li>)}</ul>
          </div>
          <div>
            <h2 className="text-2xl font-semibold tracking-tight">{t('landing.data')}</h2>
            <p className="mt-4 text-muted">{t('landing.data_body')}</p>
            <ul className="mt-4 flex flex-wrap gap-x-6 gap-y-2 text-sm">{['Coinbase', 'Kraken', 'Frankfurter (ECB)', 'FRED', 'Twelve Data'].map((s) => <li key={s}><N>{s}</N></li>)}</ul>
          </div>
        </section>
      </main>
      <footer className="border-t border-line bg-surface"><p className="mx-auto max-w-6xl px-4 py-8 text-xs text-muted md:px-6">{t('app.disclaimer')}</p></footer>
    </div>
  )
}
