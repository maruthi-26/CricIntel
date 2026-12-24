export type Phase = 'powerplay' | 'middle' | 'death'

export interface Metrics {
  innings: number
  runs: number
  balls: number
  dismissals: number
  fours: number
  sixes: number
  average: number | null
  strike_rate: number | null
  boundary_rate: number | null
  bowl_balls: number
  wickets: number
  conceded: number
  spells: number
  economy: number | null
  bowl_average: number | null
  bowl_strike_rate: number | null
}

export interface Stats extends Metrics {
  competition: string
  matches: number
  match_ids: string[]
  start: string
  end: string
  position: number | null
  openings: number
  consistency: number | null
  stumpings: number
  shortened: number
  changed_powerplay: number
  phases: Record<Phase, Metrics>
  competitions?: Record<string, number>
  recent: Array<{
    competition?: string
    id: string
    date: string
    team: string
    runs: number | null
    balls: number | null
    wickets: number | null
    conceded: number | null
    bowl_balls: number | null
  }>
}

export interface Player {
  id: string
  cricsheet: string | null
  name: string
  role: string
  department: string | null
  team: string | null
  status: string
  overseas: boolean
  country: string | null
  hand: string | null
  style: string | null
  availability: string
  base: number | null
  sold: number | null
  capped: boolean | null
  source: string
  reference?: string | null
  reported_ipl?: number | null
  registration?: boolean | null
  shortlisted?: boolean | null
  eligible: boolean
  competition: string
  bio?: { role: string; source: string; url: string }
  model_competition?: string | null
  form: {
    score: number | null
    trust: string
    summary: string
    reason: string
    phase: string
    components: Record<string, number>
  }
  career_stats?: Stats | null
  stats: Stats | null
  role_inferred: boolean
  departments: string[]
  pool: string
  sample: number | null
  age_days: number | null
  rating: number | null
  confidence: string
  strengths: string[]
  weaknesses: string[]
  cluster: string | null
  pca: [number, number] | null
  vector: number[] | null
  raw: number[] | null
  reduced: number[] | null
  contributions: number[] | null
  shrinkage: number | null
  fit?: number
  value?: number | null
  fills?: string[]
  reasons?: string[]
  talent_score?: number
}

export interface Model {
  features: string[]
  weights: number[]
  mean: number[]
  scale: number[]
  shape: [number, number]
  rank: number
  nullity: number
  rank_tolerance: number
  independent: number[]
  basis: number[][]
  null_space: number[][]
  singular_values: number[]
  dimensions: number
  energy: number | null
  error: number | null
  covariance: number[][]
  eigenvalues: number[]
  eigenvectors: number[][]
  explained: number[]
  preview: number[][]
  preview_ids: string[]
  system: null | {
    indices: number[]
    matrix: number[][]
    rhs: number[]
    determinant: number
    inverse: number[][]
    solution: number[]
    lu_solution: number[]
    polynomial: number[]
    roots: number[]
  }
}

export interface Similar {
  id: string
  score: number
  reduced_score: number | null
  differences: Array<{ metric: string; delta: number; contribution: number }>
}

export interface Department {
  key: string
  count: number
  rated: number
  strength: number | null
  phase: string | null
  ids: string[]
}

export interface Squad {
  score: number | null
  depth: number | null
  quality: number | null
  rated: number
  count: number
  unavailable: number
  overseas: number
  unknown_origin: number
  departments: Department[]
  gaps: Department[]
}

export interface Lineup {
  feasible: boolean
  reason: string
  objective: number | null
  coverage: {
    targets: Record<string, number>
    filled: Record<string, number>
    unit: number
    points: number
  } | null
  players: Array<Player & { position: number; points: number; rationale: string; duty: string | null }>
  strengths: string[]
  weaknesses: string[]
  overseas: number | null
  bowlers: number | null
  batters: number | null
  keepers: number | null
  constraints: {
    size: number
    min_keepers: number
    min_bowlers: number
    min_batters: number
    max_overseas: number
    strategy: string
    pitch: string
    allow_unknown: boolean
    reward_coverage: boolean
    locked: string[]
    excluded: string[]
    role_bonuses: Record<string, number>
    pitch_bonus: number
  }
}

export interface Basket {
  feasible: boolean
  reason: string
  objective: number | null
  cost: number
  players: Array<
    Player & { assignment: string; reason: string; fit: number; fills: string[]; value: number | null }
  >
  constraints: {
    budget: number
    slots: number
    overseas_slots: number
    limit: number
    price_basis: string
    rating_weight: number
    gaps: Record<string, [number, number]>
  }
}
