import { lazy, Suspense, useEffect } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router'
import { ApiError, request, setCsrf, type S } from './api/client'
import { useQuery } from '@tanstack/react-query'
import { usePrefs, useT } from './i18n'
import { Shell } from './Shell'
import { ErrorNote, Toasts } from './ui'

const page = <K extends string>(load: () => Promise<Record<NoInfer<K>, React.ComponentType>>, name: K) => lazy(async () => ({ default: (await load())[name] }))
const Auth = page(() => import('./pages/Auth'), 'Auth')
const EmailLink = page(() => import('./pages/Auth'), 'EmailLink')
const Landing = page(() => import('./pages/Landing'), 'Landing')
const Markets = page(() => import('./pages/Markets'), 'Markets')
const Charts = page(() => import('./pages/Charts'), 'Charts')
const Scanner = page(() => import('./pages/Scanner'), 'Scanner')
const Watchlists = page(() => import('./pages/Watchlists'), 'Watchlists')
const Alerts = page(() => import('./pages/Alerts'), 'Alerts')
const CompareBacktests = page(() => import('./pages/Backtest'), 'CompareBacktests')
const Overview = page(() => import('./pages/Overview'), 'Overview')
const Market = page(() => import('./pages/Market'), 'Market')
const Decisions = page(() => import('./pages/Decisions'), 'Decisions')
const DecisionPage = page(() => import('./pages/Decisions'), 'DecisionPage')
const Risk = page(() => import('./pages/Risk'), 'Risk')
const Journal = page(() => import('./pages/Journal'), 'Journal')
const TradePage = page(() => import('./pages/Journal'), 'TradePage')
const ImportPage = page(() => import('./pages/ImportTrades'), 'ImportPage')
const Performance = page(() => import('./pages/Performance'), 'Performance')
const Strategies = page(() => import('./pages/Strategies'), 'Strategies')
const StrategyPage = page(() => import('./pages/Strategies'), 'StrategyPage')
const BacktestPage = page(() => import('./pages/Backtest'), 'BacktestPage')
const Paper = page(() => import('./pages/Paper'), 'Paper')
const PortfolioPage = page(() => import('./pages/Portfolio'), 'PortfolioPage')
const Research = page(() => import('./pages/Research'), 'Research')
const ReplayList = page(() => import('./pages/Replay'), 'ReplayList')
const ReplayPage = page(() => import('./pages/Replay'), 'ReplayPage')
const Learning = page(() => import('./pages/Learning'), 'Learning')
const LessonPage = page(() => import('./pages/Learning'), 'LessonPage')
const Reports = page(() => import('./pages/Reports'), 'Reports')
const ReportPage = page(() => import('./pages/Reports'), 'ReportPage')
const Settings = page(() => import('./pages/Settings'), 'Settings')
const NotFound = page(() => import('./pages/NotFound'), 'NotFound')

export function useSession() {
  return useQuery<S['SessionOut'] | null, ApiError>({
    queryKey: ['/auth/session'],
    staleTime: Infinity,
    queryFn: async () => {
      try {
        const s = await request<S['SessionOut']>('GET', '/auth/session')
        setCsrf(s.csrf_token)
        return s
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null
        throw e
      }
    },
  })
}

function useDocumentPrefs() {
  const { locale, theme } = usePrefs()
  useEffect(() => {
    document.documentElement.lang = locale
    document.documentElement.dir = locale === 'fa' ? 'rtl' : 'ltr'
  }, [locale])
  useEffect(() => {
    const media = matchMedia('(prefers-color-scheme: dark)')
    const apply = () => (document.documentElement.dataset.theme = theme === 'system' ? (media.matches ? 'dark' : 'light') : theme)
    apply()
    media.addEventListener('change', apply)
    return () => media.removeEventListener('change', apply)
  }, [theme])
}

export function App() {
  useDocumentPrefs()
  const { t } = useT()
  const session = useSession()
  const user = session.data?.user
  const setPrefs = usePrefs((s) => s.set)
  useEffect(() => {
    if (user) setPrefs({ locale: user.locale as 'en' | 'fa', calendar: user.calendar as 'gregorian' | 'persian', timezone: user.timezone })
  }, [user, setPrefs])

  const waiting = <p role="status" className="p-8 text-sm text-muted">{t('common.loading')}</p>
  if (session.isPending) return waiting
  if (session.error) return <div className="mx-auto max-w-lg p-8"><ErrorNote error={session.error} /></div>
  return (
    <BrowserRouter>
      <Suspense fallback={waiting}>
        <Routes>
          <Route path="reset" element={<EmailLink />} />
          <Route path="verify" element={<EmailLink />} />
          {session.data ? (
            <Route element={<Shell />}>
              <Route index element={<Overview />} />
              <Route path="market" element={<Market />} />
              <Route path="markets" element={<Markets />} />
              <Route path="charts" element={<Charts />} />
              <Route path="scanner" element={<Scanner />} />
              <Route path="watchlists" element={<Watchlists />} />
              <Route path="alerts" element={<Alerts />} />
              <Route path="decisions" element={<Decisions />} />
              <Route path="decisions/:id" element={<DecisionPage />} />
              <Route path="risk" element={<Risk />} />
              <Route path="journal" element={<Journal />} />
              <Route path="journal/import" element={<ImportPage />} />
              <Route path="journal/:id" element={<TradePage />} />
              <Route path="performance" element={<Performance />} />
              <Route path="strategies" element={<Strategies />} />
              <Route path="strategies/:id" element={<StrategyPage />} />
              <Route path="backtests/compare" element={<CompareBacktests />} />
              <Route path="backtests/:id" element={<BacktestPage />} />
              <Route path="paper" element={<Paper />} />
              <Route path="portfolio" element={<PortfolioPage />} />
              <Route path="research" element={<Research />} />
              <Route path="replay" element={<ReplayList />} />
              <Route path="replay/:id" element={<ReplayPage />} />
              <Route path="learning" element={<Learning />} />
              <Route path="learning/:id" element={<LessonPage />} />
              <Route path="reports" element={<Reports />} />
              <Route path="reports/:id" element={<ReportPage />} />
              <Route path="settings" element={<Settings />} />
              <Route path="login" element={<Navigate to="/" replace />} />
              <Route path="register" element={<Navigate to="/" replace />} />
              <Route path="*" element={<NotFound />} />
            </Route>
          ) : (
            <>
              <Route index element={<Landing />} />
              {/* Any other address asks for a sign-in and then shows the page that was wanted. */}
              <Route path="*" element={<Auth />} />
            </>
          )}
        </Routes>
      </Suspense>
      <Toasts />
    </BrowserRouter>
  )
}
