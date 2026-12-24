export interface Capability {
  status: string
  reason: string
  score: number | null
  career?: number
  recent?: number
  last?: string | null
  shrinkage?: number | null
  balls?: number | null
  uncertainty?: string | null
  evidence?: string | null
  sample_size?: number | null
  coverage?: string | null
  latest?: string | null
}

export interface PlanSlot {
  position: number
  role: string
  id: string | null
  name: string | null
  status: string
  reason: string
  score?: number | null
}

export interface Need {
  id: string
  role: string
  rule: string
  reason: string
  origin: string | null
  quantity: number
  player: string | null
  candidates: string[]
  priority: number
  fundable?: boolean | null
  evidence?: string | null
}

export interface Recommendation {
  id: string
  name: string
  needs: string[]
  role: string
  reason: string
  confidence: string
  risk: string
  reserve: number
  score: number
  priority?: number
  duties?: string[]
  evidence?: string | null
  adjustment?: string | null
  uncapped?: boolean
  capped?: boolean | null
  value_impact?: {
    xi_runs_gain: number
    match_runs_added: number
    bat_per_100: number | null
    bowl_per_100: number | null
    summary: string
  } | null
  market_buzz?: {
    sentiment: string
    note: string
    reported_teams?: string[]
    sources?: { title: string; url: string; date: string }[]
    updated?: string
    mode?: string
  } | null
}

export interface SourceNote {
  text: string
  date: string
  url: string
  sentiment?: string
  team?: string
}

export interface AnalystNeed {
  label: string
  rule: string
}

export interface Validation {
  analyst: {
    core: string[] | string
    weaknesses: string[] | string
    notes: string[] | string
    purse: number
    slots: number[]
    overseas: number[]
    needs: AnalystNeed[]
  }
  hits: number
  total: number
  matches: { label: string; computed: string[] }[]
  computed_only: string[]
  analyst_only: AnalystNeed[]
  conflicts: string[]
  method_check: AnalystNeed[]
}

export interface Market {
  modeled: string[]
  reported: SourceNote[]
  news: SourceNote[]
  low: number | null
  high: number | null
  walk_away: number
  minimum_reserve: number
  comparable_count: number
  status: string
  method: string
  next: string[]
}

export interface TeamReport {
  team: string
  slots: PlanSlot[]
  feasible: boolean
  conflicts: string[]
  objective?: number | null
  bowling: {
    allocations: { id: string; name: string; powerplay: number; middle: number; death: number; total: number }[]
    gaps: Record<string, number>
    total: number
  }
  needs: Need[]
  recommendations: Recommendation[]
  readiness: Record<string, Record<string, Capability>>
  validation?: Validation
  portfolio?: {
    players: { id: string; amount: number; need: string }[]
    total: number
    remaining: number
    minimum_reserve: number
  }
  market?: Record<string, Market>
  unfilled_reasons?: Record<string, string>
  roster_digest?: string
  cutoff?: string
  scoring_version?: string
}

export interface ManagerCoverageRow {
  kind: string
  rows: number
  detail: string
  missing?: boolean
}

export interface ManagerPack {
  kind: string
  title: string
  format: string
  rows: number
  players: string[] | number
}

export interface ManagerData {
  coverage: ManagerCoverageRow[]
  imports: { kind: string; at: string; count: number; digest: string }[]
  cutoff: string
  available_competitions?: string[]
  missing_notice?: string
  sample_formats: Record<string, unknown>
  packs?: ManagerPack[]
}

export interface StrengthTeamRow {
  code: string
  name: string
  total: number
  batting: number
  bowling: number
  top_contributors: { id: string; name: string; runs_added: number }[]
  unmeasured_in_xi: number
}

export interface StrengthProspectRow {
  id: string
  name: string
  role: string
  overseas: boolean
  base: number | null
  bat_per_100: number | null
  bowl_per_100: number | null
  match_runs_added: number
}

export interface StrengthReport {
  version: string
  cutoff: string
  history_version: string
  model: string
  teams: StrengthTeamRow[]
  top_prospects: StrengthProspectRow[]
  validation: {
    batting_beats_baseline: boolean
    bowling_beats_baseline: boolean
    batting_rmse: number
    batting_baseline_rmse: number
    bowling_rmse: number
    bowling_baseline_rmse: number
  }
  disclaimer: string
}

export type TeamPage = 'plan' | 'squad' | 'eleven' | 'auction'
