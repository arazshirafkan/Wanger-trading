/** Shapes of the endpoints whose OpenAPI response is a free-form object. */
import type { S } from './client'

export type Instrument = S['InstrumentOut']
export type Trade = S['TradeOut']
export type Decision = S['DecisionOut']
export type Account = S['AccountOut']
export type Portfolio = S['PortfolioOut']
export type Strategy = S['StrategyOut']
export type RunDetail = S['RunDetail']

export interface Metric { value: string | number | null; n: number; reason: string | null }
export type Metrics = Record<string, Metric>
export interface GroupRow { key: string; n: number; net_pnl: string; win_rate: string | null; win_rate_ci: [number, number] | null; expectancy: string | null; average_r: string | null }
export interface Performance {
  sample_size: number; wins: number; losses: number; breakeven: number; date_from: string | null; date_to: string | null
  win_rate_ci: [number, number] | null; metrics: Metrics; equity_curve: [string, string][]; currency: string; starting_equity: string | null
  missing: Record<string, number>; groups: Record<string, GroupRow[]>; r_multiples: number[]
  minimums: { trades: number; ratio_trades: number; days: number }
  open: { paper_accounts: { id: string; name: string; currency: string; positions: number; unrealised_pnl: string | null; complete: boolean }[]; open_manual_trades: number }
}
export interface RiskStatus {
  configured: boolean; state: 'ok' | 'warning' | 'breached' | 'unknown'; currency: string; equity: string; realised_today: string | null
  daily_loss_used: string | null; daily_loss_limit: string; realised_week: string | null; weekly_loss_used: string | null; weekly_loss_limit: string; open_positions: number; open_positions_limit: number; trades_today: number
}
export interface Slice { key: string; value: string; share: string }
export interface Exposure {
  gross: string; net: string; long: string; short: string; gross_leverage: string | null; by_instrument: Slice[]; by_asset_class: Slice[]; by_currency: Slice[]
  hhi: string | null; effective_positions: string | null; largest_share: string | null
}
export interface Check { code: string; status: 'pass' | 'fail' | 'skipped'; severity: 'blocker' | 'warning' | 'info'; weight: number; params: Record<string, unknown> }
export interface Scenario { code: string; exit_price: string; net_pnl: string; return_on_equity: string; r_multiple: string | null }
export interface Assessment {
  ruleset_version: string; score: string; checks: Check[]; blockers: number; warnings: number; earned: number; max_score: number; currency: string
  risk: { risk_amount: string | null; risk_fraction: string | null; notional: string | null; leverage: string | null; equity: string
    reward_risk: { target: string; gross: string; net: string; breakeven_win_rate: string | null }[] }
  scenarios: Scenario[]; limitations: string[]; frozen: boolean
}
export interface RegimePart { label: string; confidence: number; evidence: Record<string, number> }
export interface Regime {
  model_version: string; trend: RegimePart | null; volatility: RegimePart | null; liquidity: RegimePart | null; correlation: RegimePart | null
  thresholds: Record<string, number>; bars: number; limitations: string[]; range_start: string; range_end: string; source: string; freshness: string
  benchmark: string | null; history: { ts: string; trend: string; volatility: string }[]
}
export interface Event { id?: string; at: string; kind: string; detail: Record<string, unknown> }
export interface Bar { ts: string; o: string; h: string; l: string; c: string; closed: boolean }
export interface Replay {
  id: string; status: string; decided_at: string; integrity: { hash: string; verified: boolean }; events: Event[]; trade_id: string | null
  content: {
    plan: { direction: string; timeframe: string; entry_price: string; stop_loss: string | null; take_profits: string[]; quantity: string; thesis: string
      entry_rationale: string; invalidation: string; evidence: string[]; holding_hours: string | null; emotional_state: string | null }
    instrument: { symbol: string; spec: { quote_currency: string } }; market: { quote: { last: string; source: string; freshness: string } | null; candles: Bar[]; regime: Regime | null; source: string }
    assessment: Omit<Assessment, 'currency' | 'frozen' | 'limitations'>; risk_profile: { name: string; equity: string; currency: string }; acknowledged_blockers: string[]
  }
  after: { available: boolean; reason: string | null; candles: Bar[] }
  analysis: {
    decision: { score: string; blockers: number; warnings: number; good: boolean; acknowledged: string[] }
    execution: { status: string; findings: { code: string; ok: boolean; params: Record<string, string | null> }[]; score?: string; exit_kind?: string | null }
    outcome: { status: string; net_pnl?: string; currency?: string; r_multiple?: string | null; fees?: string; exit_price?: string; mae_r?: string | null; mfe_r?: string | null }
    quadrant: string | null
  }
  review: { decision_rating: number | null; execution_rating: number | null; lessons: string; updated_at: string } | null
  limitations: string[]
}
export interface Fact { key: string; code: string; category: string; source: string; as_of: string | null; params: Record<string, unknown> }
export interface Answer {
  readings: { code: string; params: Record<string, unknown>; cites: string[] }[]; statements: { category: string; text: string; cites: string[] }[] | null
  notice: string | null; engine: string; unavailable: { what: string; reason: string }[]; generated_at: string
}
export interface Overview {
  portfolios: { id: string; name: string; currency: string; value: string | null; unrealised_pnl: string | null; complete: boolean; holdings: number }[]
  paper_accounts: { id: string; name: string; currency: string; balance: string; equity: string | null; unrealised_pnl: string | null; complete: boolean; positions: number }[]
  risk: RiskStatus | { configured: false }
  performance: Pick<Performance, 'sample_size' | 'metrics' | 'equity_curve' | 'currency' | 'starting_equity' | 'win_rate_ci'>
  decisions: Decision[]; trades: Trade[]; insights: S['InsightOut'][]; sources: S['SourceOut'][]
}
export interface SystemStatus {
  version: string; worker: string; redis: string; queue: { queued: number; running: number; failed: number; oldest_wait_seconds: number }; sources: S['SourceOut'][]
  ingestions: { at: string; source: string; timeframe: string; status: string; rows: number | null; rejected: number | null }[]
}

export interface Provenance { source: string; timeframe: string; freshness: string; price_kind: string; fetched_at: string | null; first_bar: string | null; last_bar: string | null; missing_bars: number; expected_bars: number; error: string | null; fallback: boolean }
export interface LevelRow { price: number; low: number; high: number; touches: number; distance: number; last_touch: string | null }
export interface EvidenceRow { code: string; group: string; tone: 'bullish' | 'bearish' | 'neutral'; points: number; weight: number; params: Record<string, string | number> }
export interface ScenarioRow { code: 'bullish' | 'bearish' | 'neutral'; trigger?: number | null; next_levels?: number[]; invalidation?: number | null; supported_by?: string[]; opposed_by?: string[]; range_low?: number | null; range_high?: number | null }
export interface Analysis {
  status: 'ok' | 'insufficient_data'; symbol: string; currency: string; computed_at: string; required_bars: number; data: Provenance; bars: number; model_version: string
  readings: Record<string, number | null>; structure: { label: string }; supports: LevelRow[]; resistances: LevelRow[]
  breakout: { label: string; range_high: number; range_low: number; beyond_atr: number | null; window: number }; reversal: { label: string }
  volatility: { atr: number; atr_fraction: number; percentile: number | null; label: string }
  statistics: Record<'bars' | 'mean_return' | 'mean_low' | 'mean_high' | 'volatility' | 'annualised_volatility' | 'skew' | 'excess_kurtosis' | 'autocorrelation' | 'worst' | 'best', number> & { autocorrelation_significant: boolean }
  evidence: EvidenceRow[]; score: { value: number; label: string; threshold: number; conditions: number; bullish: number; bearish: number; neutral: number }
  scenarios: ScenarioRow[]; risks: { code: string; params: Record<string, number> }[]; limitations: string[]
  relative_strength: { excess_20: number; excess_60: number; correlation: number | null; beta: number | null; bars: number; benchmark: string } | null
  timeframes: { timeframe: string; score: { value: number; label: string } | null; structure?: string; rsi?: number | null; reason: string | null }[]; confirmation: string
}
export interface Quality {
  source: string; calendar: string; exchange_timezone: string; stored_timezone: string; currency: string; price_kind: string; bars: number; first: string | null; last: string | null
  gaps_checked: boolean; expected: number | null; missing: number | null; gaps: { start: string; end: string; bars: number }[]; fetched_at: string | null; fetches: number; failed_fetches: number
  rejected_rows: number; duplicate_rows: number; last_error: string | null; corporate_actions: string; checked_at: string
}
export interface MacroRow { series: string; unit: 'percent' | 'index' | 'points'; change_kind: 'difference' | 'yearly_percent' | 'percent'; monthly: boolean; source: string; error: string | null; url: string; value: number | null; day: string | null; change: number | null; compared_with: string | null; fetched_at: string | null; stale: boolean; history: [string, number][] }
export type Row = S['RowOut']
export type Watchlist = S['WatchlistOut']
export interface Tail { confidence: number; horizon_days: number; tail_observations: number; historical_var: number | null; historical_cvar: number | null; parametric_var: number; parametric_cvar: number; historical_var_amount: string | null; historical_cvar_amount: string | null; parametric_var_amount: string; parametric_cvar_amount: string }
export interface RiskAnalytics {
  status: string; equity: string | null; currency: string; window: { from: string; to: string } | null; observations: number; annual_volatility: number; daily_volatility: number; max_drawdown: number
  average_correlation: number | null; diversification_ratio: number | null; tail: Tail[]; holdings: { symbol: string; weight: number; value: string; risk_share: number; annual_volatility: number }[]
  benchmark: { symbol: string; beta: number | null; correlation: number | null; [k: string]: unknown } | null; foreign_currencies: string[]; limitations: string[]; worst_day: number; best_day: number; missing: string[]
}
