import { useState } from 'react'
import { useNavigate } from 'react-router'
import { useSave, type S } from '@/api/client'
import { usePrefs, useT } from '@/i18n'
import { Button, Card, Check, ErrorNote, Field, LinkButton, N, Notice, Page, Select, Stat, Stats, Table, toast } from '@/ui'
import { asOptions, CURRENCIES } from './shared'

interface Report { total: number; valid: number; invalid: number; duplicates: number; errors: { line: number; errors: { field: string; code: string; value: string }[] }[] }

export function ImportPage() {
  const { t, code } = useT()
  const { timezone } = usePrefs()
  const go = useNavigate()
  const [mapping, setMapping] = useState<Record<string, string>>({})
  const [o, setO] = useState({ date_format: 'auto', decimal_comma: false, skip_invalid: false, create_missing_class: '', create_missing_currency: 'USD', timezone })
  const check = useSave<Report>([])
  const upload = useSave<S['UploadOut']>([], (u) => { setMapping(u.mapping); check.reset() })
  const commit = useSave<{ imported: number }>(['/journal', '/performance', '/overview', '/learning', '/instruments'], (r) => { toast(t('import.done', { n: r.imported })); go('/journal') })
  const file = upload.data
  const body = { mapping: Object.fromEntries(Object.entries(mapping).filter(([, v]) => v)), date_format: o.date_format, decimal_comma: o.decimal_comma, skip_invalid: o.skip_invalid, timezone: o.timezone, ...(o.create_missing_class ? { create_missing_class: o.create_missing_class, create_missing_currency: o.create_missing_currency } : {}) }
  const change = (f: () => void) => { f(); check.reset() }
  const report = check.data
  return (
    <Page title={t('import.title')} intro={t('import.intro')} actions={<LinkButton to="/journal" variant="secondary">{t('nav.journal')}</LinkButton>}>
      <Card title={t('import.step1')}>
        <Field label={t('import.file')} hint={t('import.file_hint')}><input type="file" accept=".csv,text/csv,text/plain" className="text-sm" onChange={(e) => { const x = e.target.files?.[0]; if (!x) return; const form = new FormData(); form.set('file', x); upload.mutate({ path: '/journal/imports', body: form }) }} /></Field>
        <ErrorNote error={upload.error} />
      </Card>
      {file && (
        <Card title={t('import.step2')} note={t('import.rows', { n: file.rows })}>
          <Table caption={t('import.preview')} rows={file.preview.slice(0, 5)} id={(_, i) => String(i)} columns={file.columns.map((c, i) => ({ head: c, cell: (r: string[]) => <N>{r[i]}</N> }))} />
          <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {file.fields.map((f) => <Field key={f} label={`${code('field', f)}${file.required.includes(f) ? ' *' : ''}`}><Select value={mapping[f] ?? ''} onChange={(v) => change(() => setMapping({ ...mapping, [f]: v }))} options={[['', t('import.not_mapped')], ...asOptions(file.columns)]} /></Field>)}
          </div>
          <div className="mt-4 grid gap-3 border-t border-line pt-4 sm:grid-cols-2 lg:grid-cols-4">
            <Field label={t('import.dates')} hint={t('import.dates_hint')}><Select value={o.date_format} onChange={(v) => change(() => setO({ ...o, date_format: v }))} options={[['auto', 'YYYY-MM-DD'], ['dmy', 'DD/MM/YYYY'], ['mdy', 'MM/DD/YYYY']]} /></Field>
            <Field label={t('import.missing')} hint={t('import.missing_hint')}><Select value={o.create_missing_class} onChange={(v) => change(() => setO({ ...o, create_missing_class: v }))} options={[['', t('import.missing_reject')], ...(['crypto', 'forex', 'stock', 'etf', 'index', 'commodity', 'future'] as const).map((a) => [a, code('asset', a)] as const)]} /></Field>
            {o.create_missing_class && <Field label={t('common.currency')}><Select value={o.create_missing_currency} onChange={(v) => change(() => setO({ ...o, create_missing_currency: v }))} options={asOptions(CURRENCIES)} /></Field>}
            <div><Check label={t('import.comma')} checked={o.decimal_comma} onChange={(e) => change(() => setO({ ...o, decimal_comma: e.target.checked }))} /><p className="text-xs text-muted">{t('import.zone', { zone: o.timezone })}</p></div>
          </div>
          <div className="mt-4 grid gap-3"><ErrorNote error={check.error} /><div><Button variant="secondary" busy={check.isPending} disabled={file.required.some((f) => !mapping[f])} onClick={() => check.mutate({ path: `/journal/imports/${file.id}/validate`, body })}>{t('import.validate')}</Button></div></div>
        </Card>
      )}
      {file && report && (
        <Card title={t('import.step3')}>
          <Stats><Stat label={t('import.valid')}><N>{report.valid}</N></Stat><Stat label={t('import.invalid')}><N>{report.invalid}</N></Stat><Stat label={t('import.duplicates')}><N>{report.duplicates}</N></Stat></Stats>
          {report.errors.length > 0 && (
            <div className="mt-4 grid gap-3">
              <Table caption={t('import.errors')} rows={report.errors.slice(0, 50)} id={(r) => String(r.line)} columns={[{ head: t('import.line'), cell: (r) => <N>{r.line}</N> }, { head: t('import.problem'), cell: (r) => r.errors.map((e, i) => <div key={i}>{code('field', e.field)}: {code('row_error', e.code)} {e.value && <N>({e.value})</N>}</div>) }]} />
              <Check label={t('import.skip')} checked={o.skip_invalid} onChange={(e) => setO({ ...o, skip_invalid: e.target.checked })} />
            </div>
          )}
          <div className="mt-4 grid gap-3">
            {report.valid === 0 && <Notice tone="warn">{t('import.nothing')}</Notice>}
            <ErrorNote error={commit.error} />
            <div><Button busy={commit.isPending} disabled={report.valid === 0 || (report.invalid > 0 && !o.skip_invalid)} onClick={() => commit.mutate({ path: `/journal/imports/${file.id}/commit`, body })}>{t('import.commit', { n: report.valid })}</Button></div>
          </div>
        </Card>
      )}
    </Page>
  )
}
