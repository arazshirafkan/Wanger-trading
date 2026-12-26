import clsx from 'clsx'
import { BarChart3, Bell, BellRing, BookOpenText, BriefcaseBusiness, CandlestickChart, ClipboardCheck, FileText, FlaskConical, Gauge, Globe2, GraduationCap, History, LayoutDashboard, LayoutGrid, LogOut, Menu, Moon, NotebookPen, PlayCircle, ScanSearch, Search, Settings as Cog, Star, Sun } from 'lucide-react'
import { Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { queryClient, switchSession, useApi, useSave, type S } from './api/client'
import { usePrefs, useT } from './i18n'
import { formatMoney, formatNumber, formatPrice, useDate } from './i18n/format'
import { Failure } from './Failure'
import { Palette } from './Palette'
import { Dialog, Empty, IconButton, Load } from './ui'

const GROUPS = [
  ['nav.g_overview', [['/', 'nav.overview', LayoutDashboard]]],
  ['nav.g_markets', [['/markets', 'nav.markets', Globe2], ['/market', 'nav.market', CandlestickChart], ['/charts', 'nav.charts', LayoutGrid], ['/scanner', 'nav.scanner', ScanSearch], ['/watchlists', 'nav.watchlists', Star], ['/alerts', 'nav.alerts', BellRing]]],
  ['nav.g_decide', [['/decisions', 'nav.decisions', ClipboardCheck], ['/risk', 'nav.risk', Gauge]]],
  ['nav.g_practise', [['/paper', 'nav.paper', PlayCircle], ['/portfolio', 'nav.portfolio', BriefcaseBusiness], ['/strategies', 'nav.strategies', FlaskConical]]],
  ['nav.g_review', [['/journal', 'nav.journal', NotebookPen], ['/performance', 'nav.performance', BarChart3], ['/replay', 'nav.replay', History], ['/learning', 'nav.learning', GraduationCap]]],
  ['nav.g_research', [['/research', 'nav.research', Search], ['/reports', 'nav.reports', FileText], ['/settings', 'nav.settings', Cog]]],
] as const

export function Logo() {
  return (
    <span className="flex items-center gap-2.5 font-semibold tracking-tight" dir="ltr">
      <img src="/icon.svg" alt="" width="28" height="28" /> Wanger Trading
    </span>
  )
}

function Nav() {
  const { t } = useT()
  return (
    <nav aria-label={t('nav.label')} className="grid gap-4">
      {GROUPS.map(([group, items]) => (
        <div key={group}>
          <p className="px-3 pb-1 text-xs text-muted">{t(group)}</p>
          <ul>
            {items.map(([to, label, Icon]) => (
              <li key={to}>
                <NavLink to={to} end={to === '/'} className={({ isActive }) => clsx('flex min-h-10 items-center gap-3 rounded-md border-s-2 px-3 text-sm', isActive ? 'border-brass bg-raised font-semibold' : 'border-transparent text-muted hover:bg-raised hover:text-ink')}>
                  <Icon size={17} aria-hidden /> {t(label)}
                </NavLink>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  )
}

function Notifications() {
  const { t, code } = useT()
  const date = useDate()
  const [open, setOpen] = useState(false)
  const list = useApi<S['ListOut']>('/notifications', { refetchInterval: 30_000 })
  const read = useSave(['/notifications'])
  const link = (n: S['NotificationOut']) =>
    n.params.run_id ? `/backtests/${n.params.run_id}` : n.params.trade_id ? `/journal/${n.params.trade_id}` : n.params.account_id ? '/paper' : n.kind === 'new_insight' ? '/learning' : n.kind === 'alert_triggered' ? `/market?i=${String(n.params.instrument_id)}` : null
  const text = (n: S['NotificationOut']) =>
    code('notification', n.kind, {
      ...n.params, side: code('side', n.params.side as string), price: formatPrice(n.params.price as string), quantity: formatNumber(n.params.quantity as string),
      pnl: formatMoney(n.params.pnl as string, n.params.currency as string, true), insight: code('insight_name', n.params.code as string),
    })
  const unread = list.data?.unread ?? 0
  return (
    <>
      <IconButton label={t('nav.notifications', { n: unread })} onClick={() => { setOpen(true); void list.refetch() }} className="relative">
        <Bell size={18} />
        {unread > 0 && <span className="num absolute end-1 top-1 rounded-full bg-primary px-1 text-[10px] leading-4 text-inverse">{unread > 99 ? '99+' : unread}</span>}
      </IconButton>
      <Dialog title={t('nav.notifications_title')} open={open} onClose={() => { setOpen(false); if (unread) read.mutate({ path: '/notifications/read', body: {} }) }}>
        <Load q={list} empty={(d) => d.items.length === 0 && <Empty title={t('nav.no_notifications')} />}>
          {(d) => (
            <ul className="divide-y divide-line text-sm">
              {d.items.map((n) => {
                const to = link(n)
                return (
                  <li key={n.id} className={clsx('py-2.5', !n.read_at && 'font-medium')}>
                    {to ? <Link to={to} onClick={() => setOpen(false)} className="underline decoration-line-strong underline-offset-4">{text(n)}</Link> : text(n)}
                    <div className="text-xs font-normal text-muted">{date(n.created_at)}</div>
                  </li>
                )
              })}
            </ul>
          )}
        </Load>
      </Dialog>
    </>
  )
}

export function Shell() {
  const { t, locale } = useT()
  const prefs = usePrefs()
  const { pathname } = useLocation()
  const [menu, setMenu] = useState(false)
  const main = useRef<HTMLElement>(null)
  const saveUser = useSave<S['UserOut']>([], (user) => queryClient.setQueryData<S['SessionOut']>(['/auth/session'], (s) => s && { ...s, user }))
  const go = useNavigate()
  // The page stays in the address for the next sign-in; the root would show the public page instead.
  const logout = useSave([], () => { if (pathname === '/') void go('/login'); switchSession(null) })
  useEffect(() => {
    setMenu(false) // eslint-disable-line react-hooks/set-state-in-effect -- the menu belongs to the page just left
    scrollTo(0, 0)
  }, [pathname])
  const pages = useMemo(() => GROUPS.flatMap(([, items]) => items.map(([to, label]) => [to, t(label)] as const)), [locale]) // eslint-disable-line react-hooks/exhaustive-deps -- `t` changes with the language
  const dark = document.documentElement.dataset.theme === 'dark'
  const other = locale === 'fa' ? 'en' : 'fa'
  return (
    <div className="lg:grid lg:min-h-dvh lg:grid-cols-[15rem_minmax(0,1fr)]">
      <a href="#main" onClick={() => main.current?.focus()} className="sr-only focus:not-sr-only focus:fixed focus:z-50 focus:m-2 focus:rounded focus:bg-surface focus:p-3">{t('nav.skip')}</a>
      <aside className="no-print sticky top-0 hidden h-dvh overflow-y-auto border-e border-line bg-surface p-3 lg:block">
        <Link to="/" className="mb-5 block px-3 pt-2"><Logo /></Link>
        <Nav />
      </aside>
      <div className="min-w-0">
        <header className="no-print sticky top-0 z-20 flex h-14 items-center gap-1 border-b border-line bg-surface px-3">
          <span className="lg:hidden"><IconButton label={t('nav.menu')} aria-expanded={menu} onClick={() => setMenu(true)}><Menu size={20} /></IconButton></span>
          <span className="hidden sm:block lg:hidden"><Logo /></span>
          <Palette pages={pages} />
          <span className="ms-auto rounded border border-line-strong px-2 py-1 text-xs text-muted max-sm:hidden" title={t('app.paper_note')}>{t('app.paper_only')}</span>
          <button type="button" lang={other} className="min-h-10 rounded-md px-2 text-sm hover:bg-raised" onClick={() => { prefs.set({ locale: other, calendar: other === 'fa' ? 'persian' : 'gregorian' }); saveUser.mutate({ method: 'PATCH', path: '/me', body: { locale: other, calendar: other === 'fa' ? 'persian' : 'gregorian' } }) }}>
            {other === 'fa' ? 'فارسی' : 'English'}
          </button>
          <IconButton label={dark ? t('nav.light') : t('nav.dark')} onClick={() => prefs.set({ theme: dark ? 'light' : 'dark' })}>{dark ? <Sun size={18} /> : <Moon size={18} />}</IconButton>
          <Notifications />
          <IconButton label={t('nav.logout')} onClick={() => logout.mutate({ path: '/auth/logout' })}><LogOut size={18} className="rtl:-scale-x-100" /></IconButton>
        </header>
        <main id="main" ref={main} tabIndex={-1} className="outline-none">
          <Suspense fallback={<p role="status" className="p-6 text-sm text-muted">{t('common.loading')}</p>}><Failure where={pathname}><Outlet /></Failure></Suspense>
        </main>
        <footer className="mx-auto flex max-w-[1400px] items-start gap-2 px-4 pb-8 text-xs text-muted md:px-6"><BookOpenText size={14} className="mt-0.5 shrink-0" aria-hidden /><p className="prose-w">{t('app.disclaimer')}</p></footer>
      </div>
      <Dialog title={t('nav.menu')} open={menu} onClose={() => setMenu(false)}><Nav /></Dialog>
    </div>
  )
}
