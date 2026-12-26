import { Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useApi, useSave, type S } from '@/api/client'
import { AssetChart, DEFAULT_PANE, type PaneConfig } from '@/charts/AssetChart'
import { useT } from '@/i18n'
import { Button, Card, ConfirmButton, Dialog, ErrorNote, Field, Input, Load, Page, Select, toast } from '@/ui'
import { InstrumentSelect, useInstruments } from './shared'

type Layout = S['LayoutOut']
interface Pane extends PaneConfig { instrument_id: string }
const START = ['BTC-USD', 'ETH-USD', 'EURUSD', 'SPY']

export function Charts() {
  const { t } = useT()
  const { list, byId, q } = useInstruments()
  const layouts = useApi<Layout[]>('/charts/layouts')
  const [current, setCurrent] = useState<string>('')
  const [edited, setEdited] = useState<Pane[] | null>(null)
  const [naming, setNaming] = useState<string | null>(null)
  const usable = list.filter((i) => i.source_id)
  const first = START.map((s) => usable.find((i) => i.symbol === s)).filter((i) => !!i)
  const saved = layouts.data?.find((l) => l.id === current)
  const panes = edited ?? (saved ? (saved.config.panes as Pane[]) : first.slice(0, 2).map((i) => ({ ...DEFAULT_PANE, instrument_id: i.id })))
  const save = useSave<Layout>(['/charts/layouts'], (l) => { setCurrent(l.id); setEdited(null); setNaming(null); toast(t('common.saved')) })
  const remove = useSave(['/charts/layouts'], () => { setCurrent(''); setEdited(null) })
  const resize = (n: number) => {
    const spare = [...first, ...usable].filter((i) => !panes.some((p) => p.instrument_id === i.id))
    setEdited(Array.from({ length: n }, (_, i) => panes[i] ?? { ...DEFAULT_PANE, instrument_id: (spare[i - panes.length] ?? usable[0]!).id }))
  }
  const body = (name: string) => ({ name, config: { panes } })
  return (
    <Page title={t('nav.charts')} intro={t('charts.intro')}>
      <Load q={q}>
        {() => (
          <>
            <div className="flex flex-wrap items-end gap-3">
              <Field label={t('charts.layout')} className="w-full sm:w-64"><Select value={current} onChange={(v) => { setCurrent(v); setEdited(null) }} options={[['', t('charts.unsaved')], ...(layouts.data ?? []).map((l) => [l.id, l.name] as const)]} /></Field>
              <Field label={t('charts.count')} className="w-28"><Select value={String(panes.length)} onChange={(v) => resize(Number(v))} options={(['1', '2', '3', '4'] as const).map((x) => [x, x] as const)} /></Field>
              {saved && <Button variant="secondary" disabled={!edited} busy={save.isPending} onClick={() => save.mutate({ method: 'PUT', path: `/charts/layouts/${saved.id}`, body: body(saved.name) })}>{t('charts.update')}</Button>}
              <Button variant="secondary" onClick={() => setNaming('')}>{t('charts.save_as')}</Button>
              {saved && <ConfirmButton label={t('common.delete')} title={t('charts.delete_title')} body={saved.name} onConfirm={() => remove.mutate({ method: 'DELETE', path: `/charts/layouts/${saved.id}` })}><Trash2 size={16} /></ConfirmButton>}
            </div>
            <ErrorNote error={save.error ?? remove.error} />
            <div className={panes.length > 1 ? 'grid gap-5 2xl:grid-cols-2' : 'grid gap-5'}>
              {panes.map((p, i) => {
                const instrument = byId.get(p.instrument_id)
                const config: PaneConfig = { timeframe: p.timeframe, chart: p.chart, scale: p.scale, volume: p.volume, indicators: p.indicators }
                const put = (patch: Partial<Pane>) => setEdited(panes.map((x, j) => (j === i ? { ...x, ...patch } : x)))
                return (
                  <Card key={i}>
                    <div className="mb-3 sm:w-72"><InstrumentSelect label={t('charts.pane', { n: i + 1 })} value={p.instrument_id} onChange={(v) => v && put({ instrument_id: v })} only={(x) => !!x.source_id} /></div>
                    {instrument ? <AssetChart key={instrument.id} instrument={instrument} config={config} onConfig={put} height={panes.length > 1 ? 340 : 520} /> : <p className="text-sm text-muted">{t('charts.gone')}</p>}
                  </Card>
                )
              })}
            </div>
          </>
        )}
      </Load>
      <Dialog title={t('charts.save_as')} open={naming !== null} onClose={() => setNaming(null)}>
        <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); save.mutate({ path: '/charts/layouts', body: body(naming ?? '') }) }}>
          <Field label={t('common.name')}><Input required maxLength={60} value={naming ?? ''} onChange={(e) => setNaming(e.target.value)} /></Field>
          <ErrorNote error={save.error} />
          <Button type="submit" busy={save.isPending}>{t('common.save')}</Button>
        </form>
      </Dialog>
    </Page>
  )
}
