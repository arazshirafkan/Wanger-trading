import { useState } from 'react'
import { query, useApi } from '@/api/client'
import type { Watchlist } from '@/api/types'
import { useT, type Key } from '@/i18n'
import { useDate } from '@/i18n/format'
import { Button, Card, Check, Empty, Field, Load, Num, Page, Select } from '@/ui'
import type { Scan } from './Markets'
import { RowTable } from './rows'

const BLANK = { timeframe: '1d', asset_class: '', watchlist_id: '', bias: '', breakout: '', unusual: false, change_min: '', change_max: '', volume_ratio_min: '', volatility_min: '', volatility_max: '', rsi_min: '', rsi_max: '', sort: 'score', descending: true }
const PRESETS: [Key, Partial<typeof BLANK>][] = [
  ['scan.p_breakout', { breakout: 'breakout_up', sort: 'volume_ratio' }],
  ['scan.p_breakdown', { breakout: 'breakout_down', sort: 'volume_ratio' }],
  ['scan.p_unusual', { unusual: true, sort: 'volume_ratio' }],
  ['scan.p_oversold', { rsi_max: '30', sort: 'rsi', descending: false }],
  ['scan.p_overbought', { rsi_min: '70', sort: 'rsi' }],
  ['scan.p_quiet', { volatility_max: '15', sort: 'volatility', descending: false }],
]

export function Scanner() {
  const { t, code } = useT()
  const date = useDate()
  const [f, setF] = useState(BLANK)
  const set = (k: keyof typeof f) => (v: string) => setF({ ...f, [k]: v })
  const lists = useApi<Watchlist[]>('/watchlists')
  const share = (v: string) => (v === '' || Number.isNaN(Number(v)) ? null : Number(v) / 100)
  const plain = (v: string) => (v === '' || Number.isNaN(Number(v)) ? null : Number(v))
  const path = `/scanner${query({ timeframe: f.timeframe, asset_class: f.asset_class, watchlist_id: f.watchlist_id, bias: f.bias, breakout: f.breakout, unusual: f.unusual ? 'true' : null, change_min: share(f.change_min), change_max: share(f.change_max), volume_ratio_min: plain(f.volume_ratio_min), volatility_min: share(f.volatility_min), volatility_max: share(f.volatility_max), rsi_min: plain(f.rsi_min), rsi_max: plain(f.rsi_max), sort: f.sort, descending: String(f.descending) })}`
  const q = useApi<Scan>(path, { refetchInterval: 60_000 })
  const any = [['', t('common.all')]] as const
  const num = (k: 'change_min' | 'change_max' | 'volume_ratio_min' | 'volatility_min' | 'volatility_max' | 'rsi_min' | 'rsi_max') => <Field label={code('scan', k)}><Num value={f[k]} onChange={set(k)} /></Field>
  return (
    <Page title={t('nav.scanner')} intro={t('scan.intro')}>
      <Card title={t('scan.filters')} actions={<Button variant="ghost" onClick={() => setF(BLANK)}>{t('common.clear')}</Button>}>
        <div className="mb-4 flex flex-wrap gap-2" role="group" aria-label={t('scan.presets')}>{PRESETS.map(([k, p]) => <Button key={k} variant="secondary" onClick={() => setF({ ...BLANK, timeframe: f.timeframe, ...p })}>{t(k)}</Button>)}</div>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
          <Field label={t('common.timeframe')}><Select value={f.timeframe} onChange={set('timeframe')} options={(['1h', '1d'] as const).map((x) => [x, code('timeframe', x)] as const)} /></Field>
          <Field label={t('common.type')}><Select value={f.asset_class} onChange={set('asset_class')} options={[...any, ...(['crypto', 'forex', 'stock', 'etf', 'index', 'commodity'] as const).map((x) => [x, code('asset', x)] as const)]} /></Field>
          <Field label={t('scan.watchlist')}><Select value={f.watchlist_id} onChange={set('watchlist_id')} options={[...any, ...(lists.data ?? []).map((w) => [w.id, w.is_favourites ? t('watch.favourites') : w.name] as const)]} /></Field>
          <Field label={t('scan.bias')}><Select value={f.bias} onChange={set('bias')} options={[...any, ...(['bullish', 'bearish', 'neutral'] as const).map((x) => [x, code('bias', x)] as const)]} /></Field>
          <Field label={t('scan.breakout')}><Select value={f.breakout} onChange={set('breakout')} options={[...any, ...(['breakout_up', 'breakout_down', 'inside_range'] as const).map((x) => [x, code('structure', x)] as const)]} /></Field>
          {num('change_min')}{num('change_max')}{num('volume_ratio_min')}{num('volatility_min')}{num('volatility_max')}{num('rsi_min')}{num('rsi_max')}
          <Field label={t('scan.sort')}><Select value={f.sort} onChange={set('sort')} options={(['score', 'change', 'change_5', 'change_20', 'volume_ratio', 'volatility', 'rsi', 'symbol'] as const).map((x) => [x, code('scan', x)] as const)} /></Field>
          <div className="self-end"><Check label={t('scan.descending')} checked={f.descending} onChange={(e) => setF({ ...f, descending: e.target.checked })} /></div>
          <div className="self-end"><Check label={t('scan.unusual_only')} checked={f.unusual} onChange={(e) => setF({ ...f, unusual: e.target.checked })} /></div>
        </div>
      </Card>
      <Card title={t('scan.results')} note={q.data && t('scan.found', { n: q.data.items.length, of: q.data.total_measured })}>
        <Load q={q} empty={(d) => d.items.length === 0 && <Empty title={d.total_measured ? t('scan.nothing') : t('scan.not_yet')}>{d.total_measured ? t('scan.nothing_body') : t('scan.not_yet_body')}</Empty>}>
          {(d) => <><RowTable rows={d.items} caption={t('scan.results')} timeframe={f.timeframe} /><p className="mt-3 text-xs text-muted">{t('scan.method')} {t('scan.oldest', { at: date(d.oldest) })}</p></>}
        </Load>
      </Card>
    </Page>
  )
}
