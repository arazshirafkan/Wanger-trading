import { useState } from 'react'
import { useParams } from 'react-router'
import { useApi, useSave, type S } from '@/api/client'
import { useT } from '@/i18n'
import { formatNumber, formatPercent, useDate } from '@/i18n/format'
import { LESSONS } from '@/i18n/lessons'
import { Badge, Button, Card, Empty, ErrorNote, LinkButton, Load, N, Notice, Page, toast } from '@/ui'
import { TextLink } from './shared'

interface Lesson { id: string; path: string; pattern: string[]; completed_at: string | null }

export function Learning() {
  const { t, code, locale } = useT()
  const insights = useApi<S['InsightsOut']>('/learning/insights')
  const lessons = useApi<Lesson[]>('/learning/lessons')
  const act = useSave(['/learning', '/overview'])
  const detail = (i: S['InsightOut']) => {
    const p = i.params as Record<string, string | number>
    const pct = ['share', 'after_loss', 'after_win', 'median_risk']
    return code('insight', i.code, { ...Object.fromEntries(Object.entries(p).map(([k, v]) => [k, pct.includes(k) ? formatPercent(v) : typeof v === 'number' ? formatNumber(v, { maximumFractionDigits: 2 }) : v])), group: i.code === 'session_performance' ? code('session', p.group as string) : p.group, relation: p.better ? t('learning.better') : t('learning.worse') })
  }
  const lessonFor = (c: string) => lessons.data?.find((l) => l.pattern.includes(c))
  return (
    <Page title={t('nav.learning')} intro={t('learning.intro')}>
      <Card title={t('learning.patterns')} note={t('learning.patterns_note')}>
        <Load q={insights}>
          {(d) => d.insights.length === 0 ? <Empty title={d.reason === 'insufficient_sample' ? t('learning.need_data', { n: d.trades, min: d.minimum }) : t('learning.no_pattern', { n: d.trades })}>{t('learning.no_pattern_body')}</Empty> : (
            <ul className="grid gap-3">
              {d.insights.map((i) => {
                const lesson = lessonFor(i.code)
                return (
                  <li key={i.id} className={`rounded-md border border-line p-3 text-sm ${i.dismissed ? 'opacity-70' : ''}`}>
                    <div className="flex flex-wrap items-start justify-between gap-2"><h3 className="font-medium">{code('insight_name', i.code)}</h3><Badge tone={i.severity === 'high' ? 'warn' : 'neutral'}>{code('confidence', i.confidence)}</Badge></div>
                    <p className="prose-w mt-1">{detail(i)}</p>
                    <p className="mt-1 text-xs text-muted">{t('learning.sample', { n: i.sample_size })} · {code('method', i.method)}{i.p_value !== null && <> · <N>p {i.p_value < 0.001 ? '< 0.001' : `= ${formatNumber(i.p_value, { maximumFractionDigits: 3 })}`}</N></>}</p>
                    <div className="mt-2 flex flex-wrap items-center gap-3">
                      {lesson && <TextLink to={`/learning/${lesson.id}`}>{LESSONS[locale][lesson.id]?.title}</TextLink>}
                      {i.evidence.length > 0 && <details className="w-full"><summary className="cursor-pointer text-muted">{t('learning.evidence', { n: i.evidence.length })}</summary><ul className="mt-1 flex flex-wrap gap-2">{i.evidence.slice(0, 40).map((id, k) => <li key={id}><TextLink to={`/journal/${id}`}>#{k + 1}</TextLink></li>)}</ul></details>}
                      <Button variant="ghost" onClick={() => act.mutate({ method: 'PATCH', path: `/learning/insights/${i.id}`, body: { dismissed: !i.dismissed } })}>{i.dismissed ? t('learning.restore') : t('learning.dismiss')}</Button>
                    </div>
                  </li>
                )
              })}
            </ul>
          )}
        </Load>
        <ErrorNote error={act.error} />
      </Card>
      <Load q={lessons}>
        {(rows) => (
          <div className="grid gap-5 md:grid-cols-2">
            {[...Map.groupBy(rows, (l) => l.path)].map(([path, items]) => (
              <Card key={path} title={code('path', path)}>
                <ul className="grid gap-3">{items.map((l) => <li key={l.id} className="text-sm"><div className="flex items-start justify-between gap-2"><TextLink to={`/learning/${l.id}`}>{LESSONS[locale][l.id]?.title ?? l.id}</TextLink>{l.completed_at && <Badge tone="good">✓ {t('learning.done')}</Badge>}</div><p className="text-muted">{LESSONS[locale][l.id]?.summary}</p></li>)}</ul>
              </Card>
            ))}
          </div>
        )}
      </Load>
    </Page>
  )
}

export function LessonPage() {
  const { id = '' } = useParams()
  const { t, locale } = useT()
  const date = useDate()
  const lessons = useApi<Lesson[]>('/learning/lessons')
  const [choice, setChoice] = useState<number | null>(null)
  const done = useSave(['/learning/lessons'], () => toast(t('learning.done')))
  const text = LESSONS[locale][id]
  if (!text) return <Page title={t('notfound.title')} intro={t('notfound.body')}><div><LinkButton to="/learning">{t('nav.learning')}</LinkButton></div></Page>
  const state = lessons.data?.find((l) => l.id === id)
  return (
    <Page title={text.title} intro={text.summary} actions={<LinkButton to="/learning" variant="secondary">{t('nav.learning')}</LinkButton>}>
      <Card><div className="prose-w grid gap-4">{text.body.map((p, i) => <p key={i}>{p}</p>)}<p className="rounded-md bg-raised p-3">{text.example}</p></div></Card>
      <Card title={t('learning.check')}>
        <fieldset className="grid gap-2">
          <legend className="mb-2">{text.quiz.question}</legend>
          {text.quiz.options.map((o, i) => <label key={o} className="flex min-h-10 items-center gap-2 text-sm"><input type="radio" name="quiz" checked={choice === i} onChange={() => setChoice(i)} className="size-4 accent-[var(--brass)]" />{o}</label>)}
        </fieldset>
        {choice !== null && <div className="mt-3" role="status"><Notice tone={choice === text.quiz.answer ? 'good' : 'warn'}><b>{choice === text.quiz.answer ? t('learning.right') : t('learning.wrong')}</b> {text.quiz.why}</Notice></div>}
        <div className="mt-4 flex items-center gap-3">{state?.completed_at ? <p className="text-sm text-muted">{t('learning.completed_at', { at: date(state.completed_at) })}</p> : <Button disabled={choice !== text.quiz.answer} busy={done.isPending} onClick={() => done.mutate({ path: `/learning/lessons/${id}/complete` })}>{t('learning.mark_done')}</Button>}</div>
        <ErrorNote error={done.error} />
      </Card>
    </Page>
  )
}
