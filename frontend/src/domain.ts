import type { TeamReport } from './planTypes'
import type { Player, Model, Squad, Basket, Lineup } from './types'

export type Strategy = 'balanced' | 'batting' | 'bowling'
export type Page =
  | 'overview'
  | 'players'
  | 'compare'
  | 'discover'
  | 'squad'
  | 'auction'
  | 'eleven'
  | 'data'
  | 'plan'

export type Competition = 'ALL' | 'IPL' | 'SMAT' | 'T20I' | 'U19' | 'VH' | 'STATE_T20' | 'FC'
export type Window = 'recent' | 'career' | '2024-25'

export interface Evidence {
  version: string
  window: Window
  competition: Competition
}

export interface Plan extends Evidence {
  tactical?: Record<string, string>
  strategy?: Strategy
  team: string
  bids: { id: string; amount: number }[]
  targets: Record<string, number>
  budget: number | null
  pitch: 'neutral' | 'pace' | 'spin' | 'flat'
  locked: string[]
  excluded: string[]
  max_overseas: number
  min_batters: number
  min_bowlers: number
  allow_unknown: boolean
  reward_coverage: boolean
}

export interface Cover {
  id: string
  name: string
  place: string
  job: string
  fallback: string
  deputy: string | null
  priority: number
}

export interface Work {
  report: TeamReport
  cover: Cover[]
  team: string
  before: Squad
  after: Squad
  purse: number
  slots: number
  overseas: number
  budget: number
  basket: Basket
  lineups: Record<Strategy, Lineup>
  ids: string[]
  candidates: {
    tradeoff: string
    fallback: string
    assignment: string
    reason: string
    backup_for: string | null
    id: string
    fit: number
    value: number | null
    fills: string[]
  }[]
  roster_digest?: string
  cutoff?: string
  scoring_version?: string
}

export interface AuctionReview {
  player: string
  retained?: Work['candidates']
}

export interface Franchise {
  code: string
  name: string
  purse: number
  size: number
  overseas: number
  analysis: Squad
}

export interface Season {
  players: Player[]
  teams: Franchise[]
  talents: Player[]
  math: Record<string, Model>
  phase: string
  retrieved_at: string
  listed: number
  total_purse: number
  version: string
  effective: string
  targets: Record<string, number>
  scoring: string
  source: string
  sources: Record<string, { date: string; title: string; url: string; quality: string }>
}

export interface Catalog {
  current: string
  versions: { version: string; effective: string; digest: string; published: string }[]
  scenarios: { id: number; version: string; team: string; title: string; saved: string }[]
  runs: { at: string; result: string; detail: string }[]
  available_competitions?: string[]
  history: {
    version: string
    retrieved_at: string
    published_at: string
    cutoff: string
    competitions: Record<string, { start: string; end: string; players: number; matches: number }>
    sources: { url: string; sha256: string; retrieved_at: string }[]
  }
}

export function defaults(version: string, team: string): Plan {
  return {
    version,
    team,
    competition: 'ALL',
    window: 'recent',
    strategy: 'balanced',
    tactical: {},
    bids: [],
    targets: {},
    budget: null,
    locked: [],
    excluded: [],
    pitch: 'neutral',
    max_overseas: 4,
    min_batters: 5,
    min_bowlers: 5,
    allow_unknown: true,
    reward_coverage: false,
  }
}

export const teamColors: Record<string, { primary: string; secondary: string }> = {
  CSK: { primary: '#915b04', secondary: '#1c3b6f' },
  DC: { primary: '#1648a9', secondary: '#b22938' },
  GT: { primary: '#11375a', secondary: '#8b6e2f' },
  KKR: { primary: '#68408b', secondary: '#96722b' },
  LSG: { primary: '#017488', secondary: '#b04823' },
  MI: { primary: '#0054a6', secondary: '#9a7121' },
  PBKS: { primary: '#a62239', secondary: '#6c737c' },
  RR: { primary: '#ac2769', secondary: '#1a428a' },
  RCB: { primary: '#a92f2e', secondary: '#1f2933' },
  SRH: { primary: '#ac4706', secondary: '#262b30' },
}

export const labels: Record<string, string> = {
  opener: 'Opener',
  batter: 'Batter',
  bowler: 'Bowler',
  top: 'Top order',
  middle: 'Middle order',
  anchor: 'Top-order anchor',
  finisher: 'Finisher',
  spin_hitter: 'Spin hitter',
  flex: 'Lower-order batter / all-rounder',
  keeper: 'Wicketkeeper',
  pace: 'Pace',
  high_pace: 'High pace',
  powerplay_pace: 'Powerplay pace',
  middle_pace: 'Middle-overs pace',
  death_pace: 'Death pace',
  spin: 'Spin',
  wrist_spin: 'Wrist-spin',
  off_spin: 'Off-spin',
  left_spin: 'Left-arm spin',
  allrounder: 'All-rounder',
  pace_allrounder: 'Pace all-rounder',
  spin_allrounder: 'Spin all-rounder',
  bowling: 'Bowler',
  leadership: 'Leadership',
}

export function roleTitle(key?: string | null): string {
  if (!key) return 'Unknown'
  if (labels[key]) return labels[key]
  const clean = key.replace(/_/g, ' ')
  return clean[0].toUpperCase() + clean.slice(1)
}

export function ruleLabel(rule?: string | null): string {
  const normalized = (rule || '').trim().toLowerCase()
  if (normalized === 'lost_role' || normalized === 'lost role') return 'Lost role'
  if (normalized === 'backup' || normalized === 'spof') return 'Backup'
  if (normalized === 'composition' || normalized === 'vacant') return 'Composition'
  if (normalized === 'judgment' || normalized === 'judgment, not data' || normalized === 'leadership') {
    return 'Judgment, not data'
  }
  return roleTitle(rule)
}

export function normalizeConfidence(confidence?: string | null): 'Strong fit' | 'Moderate fit' | 'Needs review' {
  const raw = (confidence || '').toLowerCase()
  if (raw.includes('strong') || raw.includes('high')) return 'Strong fit'
  if (raw.includes('moderate') || raw.includes('medium') || raw.includes('partial')) return 'Moderate fit'
  return 'Needs review'
}

const EXCLUDED_PROSPECT_STATUSES = new Set(['withdrawn', 'removed', 'ineligible', 'retired'])
export function isAuctionProspect(p: Player): boolean {
  return Boolean(
    p.eligible &&
      !p.team &&
      !EXCLUDED_PROSPECT_STATUSES.has((p.status || '').toLowerCase()) &&
      (p.availability || '').toLowerCase() !== 'retired',
  )
}

export const money = (n: number) => '₹' + (n / 100).toFixed(2) + ' Cr'
export const lakh = (n: number | null | undefined) =>
  n == null ? '—' : '₹' + Math.round(n).toLocaleString('en-IN') + ' L'
export const fmt = (n: number | null | undefined, d = 1) => (n == null ? '—' : n.toFixed(d))
export const date = (s: string) =>
  new Date(s).toLocaleDateString('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: 'Asia/Kolkata',
  })
export const stamp = (s: string) =>
  new Date(s).toLocaleString('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    timeZone: 'Asia/Kolkata',
  }) + ' IST'

export function evidence({ window, version, competition }: Evidence) {
  return new URLSearchParams({ window, version, competition }).toString()
}

export async function api<T>(path: string, body?: unknown): Promise<T> {
  const r = await fetch(
    '/api/' + path,
    body
      ? { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }
      : undefined,
  )
  if (!r.ok) {
    const detail = await r
      .json()
      .then((x) => x.detail)
      .catch(() => null)
    throw new Error(
      typeof detail === 'string'
        ? detail
        : detail?.[0]?.msg || 'Local server returned ' + r.status + '. Retry the request.',
    )
  }
  return r.json()
}
