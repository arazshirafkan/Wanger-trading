import { useApi } from '@/api/client'
import type { Analysis, EvidenceRow, Instrument, Quality } from '@/api/types'
import { useT } from '@/i18n'
import { formatNumber, formatPercent, formatPrice, useDate } from '@/i18n/format'
import { Badge, Card, Load, N, Notice, Stat, Stats, Table } from '@/ui'
import { Freshness, useInstruments } from './shared'

const TONE = { bullish: 'good', bearish: 'bad', neutral: 'neutral' } as const
export function Bias({ value }: { value: string }) {
  const { code } = useT()
  return <Badge tone={TONE[value as keyof typeof TONE] ?? 'neutral'}>{value === 'bullish' ? '▲' : value === 'bearish' ? '▼' : '■'} {code('bias', value)}</Badge>
}

/** The score on the product's graduated scale, from every condition bearish to every condition bullish. */
export function ScoreScale({ value, threshold, label }: { value: number; threshold: number; label: string }) {
  const at = (x: number) => `${((x + 1) / 2) * 100}%`
  return (
    <div role="img" aria-label={label} dir="ltr" className="relative h-9">
      <div className="absolute inset-x-0 bottom-0 h-1.5 rounded bg-line" />
      <div className="absolute bottom-0 h-1.5 bg-line-strong" style={{ left: at(-threshold), width: `${threshold * 100}%` }} />
      {Array.from({ length: 21 }, (_, i) => <span key={i} className="absolute bottom-2 w-px bg-line-strong" style={{ left: `${i * 5}%`, height: i % 5 ? 5 : 12 }} />)}
      <span className="absolute bottom-0 w-1 -translate-x-1/2 rounded" style={{ left: at(value), height: 28, background: value >= threshold ? 'var(--up)' : value <= -threshold ? 'var(--down)' : 'var(--brass)' }} />
    </div>
  )
}

const PRICE = new Set(['price', 'average', 'sma_50', 'sma_200', 'range_high', 'range_low'])
export function useEvidenceText() {
  const { code } = useT()
  return (e: Pick<EvidenceRow, 'code' | 'tone' | 'params'>) => {
    const p = Object.fromEntries(Object.entries(e.params).map(([k, v]) => [k, typeof v === 'string' ? code('structure', v) : PRICE.has(k) ? formatPrice(v) : formatNumber(v, { maximumFractionDigits: 2 })]))
    return code('evidence_text', `${e.code}_${e.tone}`, p)
  }
}

export function useAnalysis(instrument: Instrument | undefined, timeframe: string) {
  return useApi<Analysis>(instrument?.source_id ? `/analysis/${instrument.id}?timeframe=${timeframe}` : null, { refetchInterval: 60_000 })
}

export function AnalysisPanel({ q }: { q: ReturnType<typeof useAnalysis> }) {
  const { t, code } = useT()
  const date = useDate()
  const evidence = useEvidenceText()
  const pct = (v: number | null | undefined, d = 1, signed = false) => formatPercent(v, d, signed)
  return (
    <Load q={q}>
      {(a) => {
        const source = <p className="text-xs text-muted">{t('analysis.method', { bars: a.bars, source: code('fact_source', a.data.source), at: date(a.computed_at), model: a.model_version })} <Freshness value={a.data.freshness} /></p>
        if (a.status !== 'ok') return <Card title={t('analysis.title')}><Notice tone="warn">{t('analysis.insufficient', { have: a.bars, need: a.required_bars })}</Notice><div className="mt-3">{source}</div></Card>
        const levels = [...a.resistances.map((l) => ({ ...l, kind: 'resistance' })).reverse(), ...a.supports.map((l) => ({ ...l, kind: 'support' }))]
        return (
          <>
            <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
              <Card title={t('analysis.score')} note={t('analysis.score_note')}>
                <div className="flex items-baseline justify-between gap-3"><span className="num text-4xl font-semibold tracking-tight">{formatNumber(a.score.value, { minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: 'exceptZero' })}</span><Bias value={a.score.label} /></div>
                <ScoreScale value={a.score.value} threshold={a.score.threshold} label={t('analysis.score_label', { value: a.score.value.toFixed(2) })} />
                <div className="mt-1 flex justify-between text-xs text-muted" dir="ltr"><span>{t('analysis.all_bearish')}</span><span>{t('analysis.all_bullish')}</span></div>
                <p className="mt-3 text-sm">{t('analysis.counts', { bullish: a.score.bullish, bearish: a.score.bearish, neutral: a.score.neutral })}</p>
                <dl className="mt-4 grid grid-cols-2 gap-3 border-t border-line pt-4">
                  <Stat label={t('analysis.structure')}><span className="text-base">{code('structure', a.structure.label)}</span></Stat>
                  <Stat label={t('analysis.range', { n: a.breakout.window })}><span className="text-base">{code('structure', a.breakout.label)}</span></Stat>
                  <Stat label={t('analysis.volatility')} note={t('analysis.atr', { value: formatPrice(a.volatility.atr), share: pct(a.volatility.atr_fraction) })}><span className="text-base">{code('level', a.volatility.label)}</span></Stat>
                  <Stat label={t('analysis.reversal')}><span className="text-base">{code('structure', a.reversal.label)}</span></Stat>
                </dl>
              </Card>
              <Card title={t('analysis.evidence')} note={t('analysis.evidence_note')}>
                <Table caption={t('analysis.evidence')} rows={a.evidence} id={(e) => e.code} columns={[
                  { head: t('analysis.condition'), cell: (e) => <span className="block min-w-52">{evidence(e)}<span className="block text-xs text-muted">{code('evidence_group', e.group)}</span></span> },
                  { head: t('analysis.reading'), cell: (e) => <Bias value={e.tone} /> },
                  { head: t('analysis.points'), end: true, cell: (e) => <N>{formatNumber(e.points * e.weight, { signDisplay: 'exceptZero', maximumFractionDigits: 1 })} / {e.weight}</N> },
                ]} />
              </Card>
            </div>
            <Card title={t('analysis.scenarios')} note={t('analysis.scenarios_note')}>
              <div className="grid gap-4 md:grid-cols-3">
                {a.scenarios.map((s) => (
                  <section key={s.code} className="border-t-2 pt-3 text-sm" style={{ borderColor: s.code === 'bullish' ? 'var(--up)' : s.code === 'bearish' ? 'var(--down)' : 'var(--line-strong)' }}>
                    <h3 className="mb-2 font-semibold">{code('scenario_name', s.code)}</h3>
                    {s.code === 'neutral' ? <p>{s.range_low != null && s.range_high != null ? t('analysis.neutral_body', { low: formatPrice(s.range_low), high: formatPrice(s.range_high) }) : t('analysis.neutral_open')}</p> : (
                      <dl className="grid gap-1.5">
                        <div className="flex justify-between gap-2"><dt className="text-muted">{t(s.code === 'bullish' ? 'analysis.starts_above' : 'analysis.starts_below')}</dt><dd><N>{s.trigger == null ? t('analysis.no_level') : formatPrice(s.trigger)}</N></dd></div>
                        <div className="flex justify-between gap-2"><dt className="text-muted">{t('analysis.next_levels')}</dt><dd><N>{s.next_levels?.length ? s.next_levels.slice(0, 3).map(formatPrice).join(' · ') : t('analysis.no_level')}</N></dd></div>
                        <div className="flex justify-between gap-2"><dt className="text-muted">{t('analysis.invalid')}</dt><dd><N>{s.invalidation == null ? t('analysis.no_level') : formatPrice(s.invalidation)}</N></dd></div>
                        <div className="flex justify-between gap-2"><dt className="text-muted">{t('analysis.supported')}</dt><dd><N>{s.supported_by?.length ?? 0} / {(s.supported_by?.length ?? 0) + (s.opposed_by?.length ?? 0)}</N></dd></div>
                      </dl>
                    )}
                  </section>
                ))}
              </div>
            </Card>
            <div className="grid items-start gap-5 xl:grid-cols-2">
              <Card title={t('analysis.levels')} note={t('analysis.levels_note')}>
                {levels.length === 0 ? <p className="text-sm text-muted">{t('analysis.no_levels')}</p> : <Table caption={t('analysis.levels')} rows={levels} id={(l) => `${l.kind}${l.price}`} columns={[
                  { head: t('common.type'), cell: (l) => <Badge tone={l.kind === 'support' ? 'good' : 'bad'}>{code('structure', l.kind)}</Badge> },
                  { head: t('common.price'), end: true, cell: (l) => <><N>{formatPrice(l.price)}</N><span className="block whitespace-nowrap text-xs text-muted">{t('analysis.zone')} <N>{formatPrice(l.low)} – {formatPrice(l.high)}</N></span></> },
                  { head: t('analysis.distance'), end: true, cell: (l) => <N>{pct(l.distance, 1, true)}</N> },
                  { head: t('analysis.touches'), end: true, cell: (l) => <N>{l.touches}</N> },
                  { head: t('analysis.last_touch'), cell: (l) => <span className="whitespace-nowrap">{date(l.last_touch, false)}</span> },
                ]} />}
              </Card>
              <div className="grid gap-5">
                <Card title={t('analysis.timeframes')} note={code('confirmation', a.confirmation)}>
                  <Table caption={t('analysis.timeframes')} rows={a.timeframes} id={(x) => x.timeframe} columns={[
                    { head: t('common.timeframe'), cell: (x) => code('timeframe', x.timeframe) },
                    { head: t('analysis.reading'), cell: (x) => (x.score ? <Bias value={x.score.label} /> : <span className="text-muted">{code('reason', x.reason)}</span>) },
                    { head: t('analysis.score'), end: true, cell: (x) => <N>{x.score ? formatNumber(x.score.value, { maximumFractionDigits: 2, minimumFractionDigits: 2, signDisplay: 'exceptZero' }) : '—'}</N> },
                    { head: 'RSI', end: true, cell: (x) => <N>{formatNumber(x.rsi, { maximumFractionDigits: 0 })}</N> },
                  ]} />
                </Card>
                <Card title={t('analysis.risks')}>
                  {a.risks.length === 0 ? <p className="text-sm text-muted">{t('analysis.no_risks')}</p> : <ul className="grid gap-2 text-sm">{a.risks.map((r) => <li key={r.code}>{code('market_risk', r.code, { percentile: pct(r.params.percentile, 0), rsi: formatNumber(r.params.rsi, { maximumFractionDigits: 0 }), ratio: formatNumber(r.params.ratio, { maximumFractionDigits: 2 }), kurtosis: formatNumber(r.params.excess_kurtosis ?? r.params.kurtosis, { maximumFractionDigits: 1 }) })}</li>)}</ul>}
                </Card>
              </div>
            </div>
            <Card title={t('analysis.statistics')} note={t('analysis.statistics_note', { n: a.statistics.bars })}>
              <Stats>
                <Stat label={t('analysis.mean')} note={<N>{pct(a.statistics.mean_low, 2, true)} … {pct(a.statistics.mean_high, 2, true)}</N>}><N>{pct(a.statistics.mean_return, 2, true)}</N></Stat>
                <Stat label={t('analysis.annual_volatility')}><N>{pct(a.statistics.annualised_volatility)}</N></Stat>
                <Stat label={t('analysis.worst')}><N>{pct(a.statistics.worst, 1, true)}</N></Stat>
                <Stat label={t('analysis.best')}><N>{pct(a.statistics.best, 1, true)}</N></Stat>
                <Stat label={t('analysis.skew')}><N>{formatNumber(a.statistics.skew, { maximumFractionDigits: 2 })}</N></Stat>
                <Stat label={t('analysis.kurtosis')}><N>{formatNumber(a.statistics.excess_kurtosis, { maximumFractionDigits: 2 })}</N></Stat>
                <Stat label={t('analysis.autocorrelation')} note={t(a.statistics.autocorrelation_significant ? 'analysis.significant' : 'analysis.not_significant')}><N>{formatNumber(a.statistics.autocorrelation, { maximumFractionDigits: 2 })}</N></Stat>
              </Stats>
              {a.relative_strength && (
                <div className="mt-4 border-t border-line pt-4">
                  <h3 className="mb-2 text-sm font-medium">{t('analysis.relative', { symbol: a.relative_strength.benchmark })}</h3>
                  <Stats>
                    <Stat label={t('analysis.excess', { n: 20 })}><N>{pct(a.relative_strength.excess_20, 1, true)}</N></Stat>
                    <Stat label={t('analysis.excess', { n: 60 })}><N>{pct(a.relative_strength.excess_60, 1, true)}</N></Stat>
                    <Stat label={t('analysis.correlation')}><N>{formatNumber(a.relative_strength.correlation, { maximumFractionDigits: 2 })}</N></Stat>
                    <Stat label="Beta"><N>{formatNumber(a.relative_strength.beta, { maximumFractionDigits: 2 })}</N></Stat>
                  </Stats>
                </div>
              )}
            </Card>
            <Card title={t('analysis.limits')}>
              <ul className="prose-w mb-3 list-disc ps-5 text-sm">{a.limitations.map((l) => <li key={l}>{code('limitation', l)}</li>)}</ul>
              {source}
            </Card>
          </>
        )
      }}
    </Load>
  )
}

export function QualityPanel({ instrument, timeframe }: { instrument: Instrument; timeframe: string }) {
  const { t, code } = useT()
  const date = useDate()
  const q = useApi<Quality>(`/market/${instrument.id}/quality?timeframe=${timeframe}`)
  return (
    <Card title={t('quality.title')} note={t('quality.note')}>
      <Load q={q}>
        {(d) => (
          <div className="grid gap-4">
            <Notice tone={!d.gaps_checked ? 'info' : d.missing ? 'warn' : 'good'}>{!d.gaps_checked ? t('quality.not_checked') : d.missing ? t('market.gaps', { missing: d.missing, expected: d.expected }) : t('quality.complete', { n: d.expected })}</Notice>
            <Stats>
              <Stat label={t('common.source')}>{code('fact_source', d.source)}</Stat>
              <Stat label={t('quality.bars')} note={`${date(d.first, false)} – ${date(d.last, false)}`}><N>{formatNumber(d.bars)}</N></Stat>
              <Stat label={t('quality.kind')}><span className="text-base">{code('price_kind', d.price_kind)}</span></Stat>
              <Stat label={t('quality.calendar')} note={d.exchange_timezone}><span className="text-base">{code('calendar', d.calendar)}</span></Stat>
              <Stat label={t('common.currency')}><N>{d.currency}</N></Stat>
              <Stat label={t('quality.fetched')}><span className="text-base">{date(d.fetched_at)}</span></Stat>
              <Stat label={t('quality.fetches')} note={t('quality.failed', { n: d.failed_fetches })}><N>{d.fetches}</N></Stat>
              <Stat label={t('quality.rejected')}><N>{d.rejected_rows}</N></Stat>
              <Stat label={t('quality.duplicates')}><N>{d.duplicate_rows}</N></Stat>
              <Stat label={t('quality.corporate')}><span className="text-base">{code('corporate', d.corporate_actions)}</span></Stat>
            </Stats>
            {d.gaps.length > 0 && <Table caption={t('quality.gaps')} rows={d.gaps} id={(g) => g.start} columns={[{ head: t('journal.from'), cell: (g) => date(g.start) }, { head: t('journal.to'), cell: (g) => date(g.end) }, { head: t('quality.bars'), end: true, cell: (g) => <N>{g.bars}</N> }]} />}
            <p className="text-xs text-muted">{t('quality.checked', { at: date(d.checked_at) })}</p>
          </div>
        )}
      </Load>
    </Card>
  )
}

/** The usual yardstick of an asset class, when the user has one that is not the instrument itself. */
export function useBenchmark(instrument: Instrument) {
  const { list } = useInstruments()
  return list.find((i) => i.asset_class === instrument.asset_class && i.id !== instrument.id && i.source_id === instrument.source_id && ['BTC-USD', 'ETH-USD', 'EURUSD', 'SP500', 'SPY'].includes(i.symbol))
}
