import { useApi, type S } from '@/api/client'
import type { MacroRow } from '@/api/types'
import { useT } from '@/i18n'
import { formatNumber, formatPercent, useDate } from '@/i18n/format'
import { LineChart } from '@/charts'
import { useState } from 'react'
import { Link } from 'react-router'
import { Badge, Card, Dialog, Empty, LinkButton, Load, N, Page } from '@/ui'
import { assetLink, Change, RowTable, Spark } from './rows'

export type Scan = S['ScanOut']

/** Values as FRED publishes them: percent series are already in percent. */
export function useMacroText() {
  const { t } = useT()
  return {
    value: (m: MacroRow) => (m.value === null ? '—' : m.unit === 'percent' ? `${formatNumber(m.value, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}%` : formatNumber(m.value, { maximumFractionDigits: 2 })),
    change: (m: MacroRow) => (m.change === null ? '—' : m.change_kind === 'difference' ? t('macro.points', { value: formatNumber(m.change, { maximumFractionDigits: 2, minimumFractionDigits: 2, signDisplay: 'exceptZero' }) }) : formatPercent(m.change, 1, true)),
  }
}

export function MacroPanel() {
  const { t, code } = useT()
  const date = useDate()
  const text = useMacroText()
  const q = useApi<MacroRow[]>('/market/macro', { staleTime: 600_000 })
  const [open, setOpen] = useState<MacroRow | null>(null)
  return (
    <Card title={t('macro.title')} note={t('macro.note')}>
      <Load q={q} empty={<p className="text-sm text-muted">{t('macro.none')}</p>}>
        {(rows) => (
          <ul className="grid grid-cols-2 gap-px overflow-hidden rounded-md border border-line bg-line md:grid-cols-4 xl:grid-cols-7">
            {rows.map((m) => (
              <li key={m.series} className="bg-surface">
                <button type="button" onClick={() => setOpen(m)} disabled={m.value === null} className="grid h-full w-full content-start gap-1 p-3 text-start hover:bg-raised">
                  <span className="text-xs text-muted">{code('macro_name', m.series)}</span>
                  <span className="num text-lg font-semibold">{text.value(m)}</span>
                  {m.value === null ? <span className="text-xs text-muted">{code('error', m.error ?? 'market_data_unavailable')}</span> : <span className="text-xs text-muted"><N>{text.change(m)}</N> · {date(m.day, false)}</span>}
                  {m.stale && <span><Badge tone="warn">{t('freshness.stale')}</Badge></span>}
                </button>
              </li>
            ))}
          </ul>
        )}
      </Load>
      <Dialog wide title={open ? code('macro_name', open.series) : ''} open={!!open} onClose={() => setOpen(null)}>
        {open && (
          <div className="grid gap-3 text-sm">
            <p>{code('macro_help', open.series)}</p>
            <LineChart label={code('macro_name', open.series)} x={open.history.map(([d]) => Date.parse(d))} series={[{ name: code('macro_name', open.series), color: 'var(--c1)', points: open.history.map(([, v]) => Number(v)) }]} formatX={(v) => date(v, false)} formatY={(v) => formatNumber(v, { maximumFractionDigits: 2 })} />
            <p className="text-muted">{t(`macro.k_${open.change_kind}`)}{open.compared_with && ` (${date(open.compared_with, false)})`}. <a className="underline" href={open.url} target="_blank" rel="noreferrer">{t('macro.source')}</a></p>
          </div>
        )}
      </Dialog>
    </Card>
  )
}

function Movers({ title, sort, descending }: { title: string; sort: string; descending: boolean }) {
  const { t, code } = useT()
  const q = useApi<Scan>(`/scanner?timeframe=1d&sort=${sort}&descending=${descending}`)
  return (
    <Card title={title}>
      <Load q={q} empty={(d) => d.items.length === 0 && <p className="text-sm text-muted">{t('scan.not_yet')}</p>}>
        {(d) => {
          const rows = d.items.filter((r) => (sort === 'volume_ratio' ? r.snapshot?.unusual.includes('volume') : descending ? (r.snapshot?.change ?? 0) > 0 : (r.snapshot?.change ?? 0) < 0)).slice(0, 5)
          return rows.length === 0 ? <p className="text-sm text-muted">{t('markets.none')}</p> : <ul className="divide-y divide-line text-sm">
            {rows.map((r) => (
              <li key={r.instrument_id} className="flex items-center justify-between gap-2 py-2">
                <span className="min-w-0"><Link to={assetLink(r)} className="num font-medium underline decoration-line-strong underline-offset-4">{r.symbol}</Link><span className="block truncate text-xs text-muted">{code('asset', r.asset_class)}</span></span>
                <Spark points={r.snapshot?.spark ?? []} />
                {sort === 'volume_ratio' ? <N>{formatNumber(r.snapshot?.volume_ratio, { maximumFractionDigits: 1 })}×</N> : <Change value={r.snapshot?.change} />}
              </li>
            ))}
          </ul>
        }}
      </Load>
    </Card>
  )
}

export function Markets() {
  const { t, code } = useT()
  const date = useDate()
  const q = useApi<Scan>('/scanner?timeframe=1d&sort=symbol&descending=false', { refetchInterval: 120_000 })
  return (
    <Page title={t('nav.markets')} intro={t('markets.intro')} actions={<LinkButton to="/scanner" variant="secondary">{t('nav.scanner')}</LinkButton>}>
      <MacroPanel />
      <div className="grid gap-5 lg:grid-cols-3">
        <Movers title={t('markets.gainers')} sort="change" descending />
        <Movers title={t('markets.losers')} sort="change" descending={false} />
        <Movers title={t('markets.busy')} sort="volume_ratio" descending />
      </div>
      <Load q={q} empty={(d) => d.items.length === 0 && <Empty title={t('scan.not_yet')}>{t('scan.not_yet_body')}</Empty>}>
        {(d) => (
          <>
            {[...Map.groupBy(d.items, (r) => r.asset_class)].map(([group, rows]) => <Card key={group} title={code('asset', group)}><RowTable rows={rows} caption={code('asset', group)} /></Card>)}
            <p className="text-xs text-muted">{t('scan.oldest', { at: date(d.oldest) })}</p>
          </>
        )}
      </Load>
    </Page>
  )
}
