import { useState } from 'react'
import { useNavigate, useParams } from 'react-router'
import { useApi, useSave, type S } from '@/api/client'
import type { Answer, Fact } from '@/api/types'
import { useT } from '@/i18n'
import { useDate } from '@/i18n/format'
import { Button, Card, Check, ConfirmButton, Empty, ErrorNote, Field, Input, Load, Page, Select, Table } from '@/ui'
import { AnswerView } from './Research'
import { TextLink } from './shared'

const KINDS = ['performance', 'risk', 'full'] as const

export function Reports() {
  const { t, code } = useT()
  const date = useDate()
  const go = useNavigate()
  const q = useApi<S['ReportOut'][]>('/reports')
  const status = useApi<{ llm_usable: boolean; model: string | null }>('/research/status')
  const [f, setF] = useState({ kind: 'full', title: '', use_ai: false })
  const make = useSave<S['ReportOut']>(['/reports', '/me/entitlements'], (r) => go(`/reports/${r.id}`))
  return (
    <Page title={t('nav.reports')} intro={t('reports.intro')}>
      <Card title={t('reports.new')}>
        <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); make.mutate({ path: '/reports', body: { ...f, title: f.title || `${code('report', f.kind)} — ${date(new Date(), false)}` } }) }}>
          <Field label={t('common.type')} className="w-56"><Select value={f.kind} onChange={(v) => setF({ ...f, kind: v })} options={KINDS.map((k) => [k, code('report', k)] as const)} /></Field>
          <Field label={t('reports.title')} className="w-72 max-w-full"><Input maxLength={120} placeholder={t('common.optional')} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
          {status.data?.llm_usable && <Check label={t('research.use_model', { model: status.data.model ?? '' })} checked={f.use_ai} onChange={(e) => setF({ ...f, use_ai: e.target.checked })} />}
          <Button type="submit" busy={make.isPending}>{t('reports.create')}</Button>
        </form>
        <div className="mt-3"><ErrorNote error={make.error} /></div>
      </Card>
      <Card title={t('reports.saved')}>
        <Load q={q} empty={<Empty title={t('reports.none')}>{t('reports.none_body')}</Empty>}>
          {(rows) => <Table caption={t('reports.saved')} rows={rows} id={(r) => r.id} columns={[{ head: t('reports.title'), cell: (r) => <TextLink to={`/reports/${r.id}`}>{r.title}</TextLink> }, { head: t('common.type'), cell: (r) => code('report', r.kind) }, { head: t('common.created'), cell: (r) => date(r.created_at) }]} />}
        </Load>
      </Card>
    </Page>
  )
}

export function ReportPage() {
  const { id } = useParams()
  const { t, code } = useT()
  const date = useDate()
  const go = useNavigate()
  const q = useApi<S['ReportOut']>(`/reports/${id}`)
  const remove = useSave(['/reports'], () => go('/reports'))
  return (
    <Load q={q}>
      {(r) => (
        <Page title={r.title} intro={`${code('report', r.kind)} · ${date(r.created_at)}`} actions={<><Button onClick={() => print()}>{t('reports.print')}</Button><ConfirmButton label={t('common.delete')} title={t('reports.delete_title')} body={r.title} onConfirm={() => remove.mutate({ method: 'DELETE', path: `/reports/${r.id}` })} /></>}>
          <ErrorNote error={remove.error} />
          <Card><AnswerView a={r.content as unknown as Answer} facts={r.content.facts as Fact[]} /></Card>
          <p className="prose-w text-xs text-muted">{t('reports.frozen')}</p>
        </Page>
      )}
    </Load>
  )
}
