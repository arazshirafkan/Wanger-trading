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
  daily_loss_used: string | null; daily_loss_limit: string; open_positions: number; open_positions_limit: number; trades_today: number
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
