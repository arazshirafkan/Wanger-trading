import { ArrowDown, ArrowUp, X } from 'lucide-react'
import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { useApi, useSave } from '@/api/client'
import type { Watchlist } from '@/api/types'
import { useT } from '@/i18n'
import { Button, Card, ConfirmButton, Dialog, Empty, ErrorNote, Field, IconButton, Input, Load, Page, Tabs } from '@/ui'
import { RowTable } from './rows'
import { InstrumentSelect } from './shared'

function View({ list }: { list: Watchlist }) {
  const { t } = useT()
  const [, setParams] = useSearchParams()
  const [adding, setAdding] = useState('')
  const [name, setName] = useState<string | null>(null)
  const save = useSave(['/watchlists'], () => setName(null))
  const remove = useSave(['/watchlists'], () => setParams({}))
  const ids = list.items.map((i) => i.instrument_id)
  const put = (instrument_ids: string[]) => save.mutate({ method: 'PUT', path: `/watchlists/${list.id}/items`, body: { instrument_ids } })
  const move = (i: number, by: number) => { const next = [...ids]; [next[i], next[i + by]] = [next[i + by]!, next[i]!]; put(next) }
  const title = list.is_favourites ? t('watch.favourites') : list.name
  return (
    <Card title={title} actions={<>{!list.is_favourites && <Button variant="secondary" onClick={() => setName(list.name)}>{t('watch.rename')}</Button>}<ConfirmButton label={t('common.delete')} title={t('watch.delete_title')} body={title} onConfirm={() => remove.mutate({ method: 'DELETE', path: `/watchlists/${list.id}` })} /></>}>
      <form className="mb-4 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (adding) put([...ids, adding]); setAdding('') }}>
        <div className="w-full sm:w-80"><InstrumentSelect value={adding} onChange={setAdding} only={(i) => !ids.includes(i.id)} /></div>
        <Button type="submit" variant="secondary" busy={save.isPending}>{t('common.add')}</Button>
      </form>
      <ErrorNote error={save.error ?? remove.error} />
      {list.items.length === 0 ? <p className="text-sm text-muted">{t('watch.empty')}</p> : <RowTable rows={list.items} caption={title} extra={[{ head: t('common.actions'), end: true, cell: (r) => { const i = ids.indexOf(r.instrument_id); return <span className="flex justify-end"><IconButton label={t('watch.up', { symbol: r.symbol })} disabled={i === 0 || save.isPending} onClick={() => move(i, -1)}><ArrowUp size={16} /></IconButton><IconButton label={t('watch.down', { symbol: r.symbol })} disabled={i === ids.length - 1 || save.isPending} onClick={() => move(i, 1)}><ArrowDown size={16} /></IconButton><IconButton label={t('watch.remove', { symbol: r.symbol })} disabled={save.isPending} onClick={() => put(ids.filter((x) => x !== r.instrument_id))}><X size={16} /></IconButton></span> } }]} />}
      <Dialog title={t('watch.rename')} open={name !== null} onClose={() => setName(null)}>
        <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); save.mutate({ method: 'PATCH', path: `/watchlists/${list.id}`, body: { name } }) }}>
          <Field label={t('common.name')}><Input required maxLength={60} value={name ?? ''} onChange={(e) => setName(e.target.value)} /></Field>
          <ErrorNote error={save.error} />
          <Button type="submit" busy={save.isPending}>{t('common.save')}</Button>
        </form>
      </Dialog>
    </Card>
  )
}

export function Watchlists() {
  const { t } = useT()
  const [params, setParams] = useSearchParams()
  const [name, setName] = useState<string | null>(null)
  const q = useApi<Watchlist[]>('/watchlists', { refetchInterval: 60_000 })
  const add = useSave<Watchlist>(['/watchlists'], (w) => { setName(null); setParams({ id: w.id }) })
  return (
    <Page title={t('nav.watchlists')} intro={t('watch.intro')} actions={<Button onClick={() => setName('')}>{t('watch.new')}</Button>}>
      <Load q={q} empty={<Empty title={t('watch.none')} action={<Button onClick={() => setName('')}>{t('watch.new')}</Button>}>{t('watch.none_body')}</Empty>}>
        {(lists) => {
          const list = lists.find((w) => w.id === params.get('id')) ?? lists[0]!
          return (
            <>
              <Tabs label={t('nav.watchlists')} value={list.id} onChange={(id) => setParams({ id })} tabs={lists.map((w) => [w.id, w.is_favourites ? `★ ${t('watch.favourites')}` : w.name] as const)} />
              <View key={list.id} list={list} />
            </>
          )
        }}
      </Load>
      <Dialog title={t('watch.new')} open={name !== null} onClose={() => setName(null)}>
        <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); add.mutate({ path: '/watchlists', body: { name } }) }}>
          <Field label={t('common.name')}><Input required maxLength={60} value={name ?? ''} onChange={(e) => setName(e.target.value)} /></Field>
          <ErrorNote error={add.error} />
          <Button type="submit" busy={add.isPending}>{t('common.save')}</Button>
        </form>
      </Dialog>
    </Page>
  )
}
