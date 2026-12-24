import { CareerEvidence } from './CareerEvidence'
import { Portrait, Credit } from './Portrait'
import { Assistant } from './Assistant'
import { isAuctionProspect, type Plan } from './domain'
import { useState, type ReactNode } from 'react'
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ChartNoAxesColumn,
  Check,
  ChevronLeft,
  ChevronRight,
  GitCompareArrows,
  Plus,
  Search,
  Sigma,
  SlidersHorizontal,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react'
import type { Player, Similar, Model, Stats, Metrics, Phase } from './types'
import './scout.css'

export interface ScoutProps {
  plan: Plan
  evidenceTools: ReactNode
  bought: string[]
  players: Player[]
  selected: Player
  compare: Player[]
  setCompare: (ids: string[]) => void
  profile: (id: string) => void
  go: (page: 'compare' | 'players' | 'auction' | 'discover') => void
  math: (id: string) => void
  bid: (id: string) => void
  similar: Similar[]
  models: Record<string, Model>
  talents: Player[]
  query: string
  setQuery: (s: string) => void
}

const colors = ['#086648', '#97511a', '#3e579d']
const roles: Record<string, string> = {
  batter: 'Batter',
  keeper: 'Wicketkeeper',
  allrounder: 'All-rounder',
  bowler: 'Bowler',
}

function title(value?: string | null) {
  if (!value) return 'Unknown'
  return roles[value] || (value[0].toUpperCase() + value.slice(1)).replaceAll('_', ' ')
}
function fmt(value?: number | null, digits = 1) {
  return value == null ? '—' : value.toFixed(digits)
}
function signed(value: number) {
  return (value > 0 ? '+' : '') + fmt(value, 2)
}
function cost(lakh: number | null) {
  return lakh == null ? '—' : '₹' + lakh.toLocaleString('en-IN') + ' L'
}
function caps(p: Player) {
  return p.capped == null ? 'Unknown' : p.capped ? 'Capped' : 'Uncapped'
}
function roleLabel(p: Player) {
  if (p.role_inferred) return title(p.role) + ' · inferred'
  return title(p.role) + (/^R\d+$/.test(p.id) ? ' · analyst' : '')
}
function flag(value?: boolean | null) {
  return value == null ? 'Unknown' : value ? 'Yes' : 'No'
}
function ballLabel(p: Player) {
  if (p.sample == null) return 'Unknown sample'
  const unit = p.role === 'bowler' ? 'bowled' : p.role === 'allrounder' ? 'in smaller sample' : 'faced'
  return p.sample + ' balls ' + unit
}
function dateLabel(value: string, year = true) {
  return new Date(value + 'T00:00:00').toLocaleDateString('en-GB', {
    day: 'numeric',
    month: 'short',
    year: year ? 'numeric' : undefined,
  })
}

function PlayerLink({ p, open, detail }: { p: Player; open: ScoutProps['profile']; detail?: string }) {
  return (
    <button type="button" className="link scout-link" onClick={() => open(p.id)}>
      <Portrait p={p} />
      <span>
        {p.name}
        <small>{detail ?? roleLabel(p)}</small>
      </span>
    </button>
  )
}

function CompareToggle({ p, ctx, full }: { p: Player; ctx: ScoutProps; full?: boolean }) {
  const ids = ctx.compare.map((x) => x.id)
  const active = ids.includes(p.id)
  const disabled = !active && ids.length >= 3
  const label = disabled
    ? 'Remove a player to compare another'
    : active
      ? 'Remove from comparison'
      : 'Add to comparison'
  return (
    <button
      type="button"
      className={'scout-add' + (active ? ' scout-marked' : '')}
      disabled={disabled}
      title={label}
      aria-label={(full ? (active ? 'Added to compare' : 'Compare') : label) + ' · ' + p.name}
      aria-pressed={active}
      onClick={() => ctx.setCompare(active ? ids.filter((id) => id !== p.id) : [...ids, p.id])}
    >
      {active ? <Check size={17} /> : <Plus size={17} />}
      {full && (active ? 'Added to compare' : 'Compare')}
    </button>
  )
}

function CompareTray({ ctx }: { ctx: ScoutProps }) {
  return (
    <div className="row scout-tray">
      {ctx.compare.map((p) => (
        <button
          type="button"
          key={p.id}
          aria-label={'Remove ' + p.name}
          onClick={() => ctx.setCompare(ctx.compare.filter((x) => x.id !== p.id).map((x) => x.id))}
        >
          {p.name}
          <X size={15} />
        </button>
      ))}
      <button type="button" className="primary" onClick={() => ctx.go('compare')}>
        <GitCompareArrows size={17} aria-hidden="true" /> Compare
        {ctx.compare.length ? ' (' + ctx.compare.length + ')' : ''}
      </button>
    </div>
  )
}

// No redundant Status filter in default scouting tables.
const filters = {
  Role: (p: Player) => title(p.role),
  Country: (p: Player) => p.country || 'Unknown',
  Caps: caps,
  Availability: (p: Player) => title(p.availability),
  'Record status': (p: Player) => (!p.stats ? 'No record' : p.rating == null ? 'Stats only' : 'Rated'),
}
type Filter = keyof typeof filters
const filterNames = Object.keys(filters) as Filter[]
const cols = {
  Matches: (p: Player) => p.stats?.matches,
  Runs: (p: Player) => p.stats?.runs,
  'Strike rate': (p: Player) => p.stats?.strike_rate,
  Wickets: (p: Player) => p.stats?.wickets,
  Economy: (p: Player) => p.stats?.economy,
  Rating: (p: Player) => p.rating,
  'Scout score': (p: Player) => p.talent_score,
  'Reserve (₹ L)': (p: Player) => p.base,
  'Value / ₹ L': (p: Player) => p.value,
}
type Sort = keyof typeof cols | 'Player'
const mainCols = ['Matches', 'Runs', 'Strike rate', 'Wickets', 'Economy', 'Rating'] as const
const digits = { Matches: 0, Runs: 0, 'Strike rate': 1, Wickets: 0, Economy: 2, Rating: 1 }

function Catalog({ ctx, discovery }: { ctx: ScoutProps; discovery: boolean }) {
  // Default scouting scope: eligible auction prospects outside current franchise squads.
  const rawSource = discovery ? ctx.talents : ctx.players
  const source = rawSource.filter(isAuctionProspect)
  const [filter, setFilter] = useState<Partial<Record<Filter, string>>>({})
  const [more, setMore] = useState(false)
  const [page, setPage] = useState(0)
  const [sort, setSort] = useState<Sort>(discovery ? 'Scout score' : 'Rating')
  const [asc, setAsc] = useState(false)
  const [localSearch, setLocalSearch] = useState('')
  const { query, setQuery } = discovery ? { query: localSearch, setQuery: setLocalSearch } : ctx
  const needle = query.trim().toLowerCase()
  const rows = source.filter(
    (p) =>
      p.name.toLowerCase().includes(needle) &&
      filterNames.every((k) => !filter[k] || filters[k](p) === filter[k]),
  )
  rows.sort((a, b) => {
    const byName = a.name.localeCompare(b.name)
    if (sort === 'Player') return asc ? byName : -byName
    const x = cols[sort](a),
      y = cols[sort](b)
    if (x == null || y == null) return x == null ? (y == null ? byName : 1) : -1
    return (asc ? x - y : y - x) || byName
  })
  const size = discovery ? 8 : 12
  const last = Math.max(0, Math.ceil(rows.length / size) - 1)
  const current = Math.min(last, page)
  const start = current * size
  const totalFilters = filterNames.filter((k) => filter[k]).length
  const reset = () => {
    setPage(0)
    setQuery('')
    setFilter({})
  }
  function header(key: Sort) {
    const Icon = key !== sort ? ArrowUpDown : asc ? ArrowUp : ArrowDown
    return (
      <th key={key} scope="col" aria-sort={key !== sort ? undefined : asc ? 'ascending' : 'descending'}>
        <button
          type="button"
          className="link"
          onClick={() => {
            setPage(0)
            setSort(key)
            setAsc(sort === key ? !asc : key === 'Player' || key === 'Economy' || key === 'Reserve (₹ L)')
          }}
        >
          {key}
          <Icon size={13} aria-hidden="true" />
        </button>
      </th>
    )
  }
  function choice(key: Filter) {
    const items = new Set(source.map(filters[key]))
    if (filter[key]) items.add(filter[key])
    return (
      <select
        key={key}
        aria-label={key}
        value={filter[key] || ''}
        onChange={(e) => {
          setFilter({ ...filter, [key]: e.target.value })
          setPage(0)
        }}
      >
        <option value="">{key}</option>
        {[...items].sort().map((item) => (
          <option key={item}>{item}</option>
        ))}
      </select>
    )
  }
  return (
    <div className="scout">
      <header className="spread">
        <div>
          <h1>{discovery ? 'Hidden talent' : 'Player intelligence'}</h1>
          <small>
            Eligible auction prospects outside current franchise squads · Retained/traded players remain
            accessible from team pages and Ctrl+K search
          </small>
        </div>
        <CompareTray ctx={ctx} />
      </header>
      {discovery && (
        <details className="scout-method">
          <summary>How players make the shortlist</summary>
          <p className="pretty-copy">
            Only rated eligible prospects above their peer-group baseline (50 on the Z-score scale) qualify.
            They must also be uncapped, have 1–12 matches in this window or have a reserve below the median of
            at least three peer prices. Each 730 days since the last appearance halves the advantage above the
            baseline. Value divides the role rating by the published reserve in lakh.
          </p>
        </details>
      )}
      <section className="panel scout-catalog">
        <div className="row scout-filters">
          <label className="scout-search">
            <Search size={17} aria-hidden="true" />
            <input
              type="search"
              aria-label="Search auction prospects"
              placeholder="Search auction prospects"
              value={query}
              onChange={(e) => {
                setPage(0)
                setQuery(e.target.value)
              }}
            />
          </label>
          {filterNames.slice(0, 3).map(choice)}
          <button type="button" aria-expanded={more} onClick={() => setMore(!more)}>
            <SlidersHorizontal size={16} aria-hidden="true" /> Filters
            {totalFilters ? ' (' + totalFilters + ')' : ''}
          </button>
        </div>
        {more && <div className="row scout-filters">{filterNames.slice(3).map(choice)}</div>}
        <div className="spread scout-results">
          <span role="status">
            {rows.length ? start + 1 + '–' + Math.min(rows.length, start + size) + ' of ' : ''}
            {rows.length} {rows.length === 1 ? 'prospect' : 'prospects'}
          </span>
          {totalFilters || query ? (
            <button type="button" className="link" onClick={reset}>
              Clear all
            </button>
          ) : (
            <span>
              {discovery ? 'Ranked by recent role performance' : 'Open a name for stats and similar players'}
            </span>
          )}
        </div>
        {rows.length ? (
          <>
            <div
              className="scroll"
              tabIndex={0}
              role="region"
              aria-label={discovery ? 'Ranked prospects' : 'Prospect statistics'}
            >
              <table className="scout-table">
                <thead>
                  <tr>
                    {header('Player')}
                    {discovery ? (
                      <>
                        <th scope="col">Why shortlisted</th>
                        <th scope="col">Recent form</th>
                        {header('Reserve (₹ L)')}
                        {header('Value / ₹ L')}
                        {header('Scout score')}
                      </>
                    ) : (
                      <>
                        <th scope="col">Country</th>
                        {mainCols.map(header)}
                      </>
                    )}
                    <th scope="col">Compare</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.slice(start, start + size).map((p) => (
                    <tr key={p.id}>
                      <th scope="row">
                        <PlayerLink p={p} open={ctx.profile} />
                      </th>
                      {discovery ? (
                        <>
                          <td className="scout-reason">
                            {p.reasons?.slice(0, -1).join(' · ')}
                            <small>{p.form.phase || p.strengths[0] || p.form.trust}</small>
                            {p.eligible && (
                              <button type="button" className="link" onClick={() => ctx.bid(p.id)}>
                                {ctx.bought.includes(p.id) ? 'In sandbox' : 'Review bid'}
                              </button>
                            )}
                          </td>
                          <td className="scout-status">
                            {p.form.summary}
                            <small>
                              {p.form.trust} · {p.model_competition ?? p.competition} rating
                            </small>
                            <small>{p.stats && dateLabel(p.stats.end)}</small>
                          </td>
                          <td>{p.base ?? '—'}</td>
                          <td>{fmt(p.value, 2)}</td>
                          <td>
                            <b className="scout-rating">{fmt(p.talent_score)}</b>
                            <small>Rating {fmt(p.rating)}</small>
                          </td>
                        </>
                      ) : (
                        <>
                          <td className="scout-status">{p.country || '—'}</td>
                          {mainCols.map((col) => (
                            <td key={col}>
                              {col === 'Rating' && p.rating != null ? (
                                <b className="scout-rating">{fmt(p.rating)}</b>
                              ) : (
                                fmt(cols[col](p), digits[col])
                              )}
                            </td>
                          ))}
                        </>
                      )}
                      <td>
                        <CompareToggle p={p} ctx={ctx} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <footer className="spread">
              <span className="muted">
                — unavailable or undefined · Ratings are role-relative, on a 0–100 scale.
              </span>
              <div className="row">
                <button
                  type="button"
                  aria-label="Previous page"
                  disabled={!current}
                  onClick={() => setPage(current - 1)}
                >
                  <ChevronLeft size={16} />
                </button>
                <span>
                  {current + 1} / {last + 1}
                </span>
                <button
                  type="button"
                  aria-label="Next page"
                  disabled={current === last}
                  onClick={() => setPage(current + 1)}
                >
                  <ChevronRight size={16} />
                </button>
              </div>
            </footer>
          </>
        ) : (
          <div className="scout-empty">
            {source.length ? (
              <>
                <h3>No prospects match these filters</h3>
                <button type="button" onClick={reset}>
                  Clear filters
                </button>
              </>
            ) : (
              <>
                <h3>{discovery ? 'No prospects qualify in this window' : 'No prospects available'}</h3>
                <p>Try another competition or the career window.</p>
              </>
            )}
          </div>
        )}
      </section>
    </div>
  )
}

export function Players(ctx: ScoutProps) {
  return <Catalog ctx={ctx} discovery={false} />
}

export function Discover(ctx: ScoutProps) {
  return <Catalog ctx={ctx} discovery />
}

type Field = [keyof Metrics, string, number?]
const batting: Field[] = [
  ['innings', 'Innings'],
  ['runs', 'Runs'],
  ['balls', 'Balls faced'],
  ['dismissals', 'Outs'],
  ['average', 'Average', 2],
  ['strike_rate', 'Strike rate', 2],
  ['boundary_rate', 'Boundary %', 1],
]
const bowling: Field[] = [
  ['bowl_balls', 'Legal balls'],
  ['wickets', 'Wickets'],
  ['conceded', 'Conceded'],
  ['economy', 'Economy', 2],
  ['bowl_average', 'Average', 2],
  ['bowl_strike_rate', 'Strike rate', 2],
]
const phases: [Phase, string][] = [
  ['powerplay', '1–6'],
  ['middle', '7–15'],
  ['death', '16–20'],
]

function PhaseTable({ stats, fields, name }: { stats: Stats; fields: Field[]; name: string }) {
  return (
    <div className="scroll" role="region" tabIndex={0} aria-label={name + ' by phase'}>
      <table className="scout-table scout-phase">
        <thead>
          <tr>
            <th scope="col">{name}</th>
            {fields.map(([field, label]) => (
              <th key={field} scope="col">
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">All overs</th>
            {fields.map(([field, , decimals]) => (
              <td key={field}>{fmt(stats[field], decimals ?? 0)}</td>
            ))}
          </tr>
          {phases.map(([phase, overs]) => (
            <tr key={phase}>
              <th scope="row">
                {title(phase)} <span>{overs}</span>
              </th>
              {fields.map(([field, , decimals]) => {
                const value = stats.phases[phase][field]
                const maximum = Math.max(...phases.map(([key]) => stats.phases[key][field] ?? 0))
                const intensity = value != null && maximum ? value / maximum : 0
                return (
                  <td
                    key={field}
                    style={{ backgroundColor: 'rgb(8 102 72 / ' + intensity * 0.15 + ')' }}
                    title={
                      title(phase) + ' · ' + field.replaceAll('_', ' ') + ' ' + fmt(value, decimals ?? 0)
                    }
                  >
                    {fmt(value, decimals ?? 0)}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Recent({ stats, bowler }: { stats: Stats; bowler: boolean }) {
  const [field, setField] = useState<'runs' | 'wickets'>(bowler ? 'wickets' : 'runs')
  const records = stats.recent
  const values = records.map((row) => row[field])
  const hi = Math.max(...values.map((value) => value ?? 0), 1)
  const x = (i: number) => (records.length === 1 ? 183 : 38 + (i * 290) / (records.length - 1))
  const y = (amount: number) => 126 - (amount / hi) * 95
  if (!records.length) return null
  return (
    <section className="scout-recent">
      <div className="spread">
        <h3>Recent form</h3>
        <div className="row">
          {(['runs', 'wickets'] as const).map((k) => (
            <button
              type="button"
              key={k}
              className={field === k ? 'scout-marked' : ''}
              aria-pressed={field === k}
              onClick={() => setField(k)}
            >
              {title(k)}
            </button>
          ))}
        </div>
      </div>
      <div className="scout-chart-grid">
        {values.some((v) => v != null) ? (
          <svg
            viewBox="0 0 366 165"
            role="img"
            aria-label={title(field) + ' across recent matches, listed in the adjacent table'}
          >
            {[0, hi].map((value) => (
              <g key={value}>
                <line x1={28} x2={340} y1={y(value)} y2={y(value)} stroke="var(--line)" />
                <text x={22} y={y(value) + 4} textAnchor="end">
                  {value}
                </text>
              </g>
            ))}
            {records.map((row, i) => {
              const v = values[i],
                prev = values[i - 1]
              return (
                <g key={row.id}>
                  {v != null && prev != null && (
                    <line
                      x1={x(i - 1)}
                      y1={y(prev)}
                      x2={x(i)}
                      y2={y(v)}
                      stroke="var(--green)"
                      strokeWidth={2.5}
                    />
                  )}
                  {v != null && (
                    <circle cx={x(i)} cy={y(v)} r={5} fill="var(--green)" stroke="white" strokeWidth={1.5}>
                      <title>
                        {dateLabel(row.date)} {row.competition} · {row.team} · {v} {field}
                      </title>
                    </circle>
                  )}
                  <text x={x(i)} y={v == null ? 85 : y(v) - 11} textAnchor="middle">
                    {v ?? '—'}
                  </text>
                  <text x={x(i)} y={150} textAnchor="middle">
                    {dateLabel(row.date, false)}
                  </text>
                </g>
              )
            })}
          </svg>
        ) : (
          <p className="muted">No {field === 'runs' ? 'batting' : 'bowling'} appearances in these matches.</p>
        )}
        <div className="scroll">
          <table className="scout-table scout-log">
            <thead>
              <tr>
                <th>Date</th>
                <th>Runs (balls)</th>
                <th>Wkts / runs</th>
              </tr>
            </thead>
            <tbody>
              {records.map((row) => (
                <tr key={row.id}>
                  <th scope="row" title={row.team + ' · Cricsheet match ' + row.id}>
                    {dateLabel(row.date)} {row.competition}
                  </th>
                  <td>{row.runs == null ? '—' : row.runs + ' (' + row.balls + ')'}</td>
                  <td>{row.wickets == null ? '—' : row.wickets + ' / ' + row.conceded}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      <p className="muted">
        {stats.consistency == null
          ? 'Measuring batting consistency requires two innings.'
          : 'Runs per innings have a standard deviation of ' + fmt(stats.consistency) + ' runs.'}{' '}
        Gaps mean no appearance in that discipline.
      </p>
    </section>
  )
}

function Peers({ ctx }: { ctx: ScoutProps }) {
  const { selected: player, similar, models, profile } = ctx
  const lookup = new Map(ctx.players.map((p) => [p.id, p]))
  const model = models[player.pool]
  return (
    <section className="scout-peers">
      <h3>Similar players</h3>
      {similar.length ? (
        <>
          <p className="muted pretty-copy">
            Cosine ranges from −1 to 1. Higher scores mean more similar profiles within this role and
            competition, independent of player quality. SVD uses {model?.dimensions} dimensions
            {model?.energy != null && ' (' + fmt(model.energy * 100) + '% of feature energy)'}. Deltas are
            peer minus selected player.
          </p>
          {similar.map((peer) => {
            const p = lookup.get(peer.id)
            if (!p) return null
            return (
              <div className="scout-peer" key={peer.id}>
                <div className="spread">
                  <PlayerLink
                    p={p}
                    open={profile}
                    detail={(p.team || (p.overseas ? p.country || 'Overseas' : 'India')) + ' · ' + ballLabel(p)}
                  />
                  <div className="row">
                    <span>
                      Cosine <b>{fmt(peer.score, 3)}</b>
                    </span>
                    <span>
                      SVD <b>{fmt(peer.reduced_score, 3)}</b>
                    </span>
                    <button
                      type="button"
                      aria-label={'Compare ' + player.name + ' with ' + p.name}
                      onClick={() => {
                        ctx.setCompare([player.id, p.id])
                        ctx.go('compare')
                      }}
                    >
                      <GitCompareArrows size={16} aria-hidden="true" /> Compare
                    </button>
                  </div>
                </div>
                <details>
                  <summary>Metric differences</summary>
                  <div className="scroll">
                    <table className="scout-table scout-log">
                      <thead>
                        <tr>
                          <th>Feature</th>
                          <th>Difference</th>
                          <th>Cosine term</th>
                        </tr>
                      </thead>
                      <tbody>
                        {peer.differences.map((d) => (
                          <tr key={d.metric}>
                            <th scope="row">{d.metric}</th>
                            <td>{signed(d.delta)}</td>
                            <td>{signed(d.contribution)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </details>
              </div>
            )
          })}
        </>
      ) : (
        <p className="muted">
          No comparable vectors. Similarity needs a nonzero standardized profile and other rated players in
          the same role and competition.
        </p>
      )}
    </section>
  )
}

export function PlayerProfile(ctx: ScoutProps) {
  return <ProfileBody key={ctx.selected.id} ctx={ctx} />
}

function ProfileBody({ ctx }: { ctx: ScoutProps }) {
  const { selected: p, compare, go, math, bid, plan } = ctx
  const s = p.stats
  const [tab, setTab] = useState('Performance')
  const isCandidate = isAuctionProspect(p)
  const facts = [
    ['Franchise', p.team || 'Unassigned'],
    ['Availability', title(p.availability)],
    ['Overseas', flag(p.overseas)],
    [p.bio ? 'Listed role' : 'Role', p.bio?.role || title(p.role)],
    [
      'Batting hand',
      p.hand === 'RHB' ? 'Right-handed' : p.hand === 'LHB' ? 'Left-handed' : p.hand || 'Not listed',
    ],
    [
      'Bowling style',
      p.style
        ?.replace(/^LEFT ARM Slow Orthodox$/i, 'Slow left-arm orthodox')
        .replace(/^RIGHT ARM /, 'Right-arm ')
        .replace(/^LEFT ARM /, 'Left-arm ') || 'Not listed',
    ],
    ['Opening innings', s ? String(s.openings) : null],
    ['Cap status', caps(p)],
    ...(!p.team
      ? [
          ['Reserve price', cost(p.base)],
          ['Registration', flag(p.registration)],
          ['Shortlisted', flag(p.shortlisted)],
          ['IPL games on list', fmt(p.reported_ipl, 0)],
        ]
      : []),
  ]
  return (
    <div className="scout scout-profile">
      <div className="row scout-identity">
        <Portrait p={p} />
        <div>
          <h2>{p.name}</h2>
          <span className="muted">
            {title(p.role)} · {p.country || 'Country unknown'}
          </span>
        </div>
      </div>
      <Credit id={p.id} />
      <CareerEvidence player={p} />
      {isCandidate && (
        <Assistant plan={plan} topic="news" subject={p.id} label="Recent news & scouting chatter" />
      )}
      <dl className="scout-facts">
        {facts.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value || '—'}</dd>
          </div>
        ))}
      </dl>
      {p.bio && (
        <small>
          Profile source ·{' '}
          <a href={p.bio.url} target="_blank" rel="noreferrer">
            {p.bio.source}
          </a>
        </small>
      )}
      {/^R\d+$/.test(p.id) && (
        <p className="muted">
          Analyst tags ·{' '}
          {[title(p.role), ...p.departments.map(title)]
            .filter((item, index, list) => list.indexOf(item) === index)
            .join(' · ')}
        </p>
      )}
      {p.reported_ipl != null && (
        <p className="muted pretty-copy">
          The auction list reports {p.reported_ipl} IPL appearances. Cricsheet totals below reflect the
          selected competition, dates and identity matches.
        </p>
      )}
      <div className="row">
        <CompareToggle ctx={ctx} p={p} full />
        {compare.some((x) => x.id === p.id) && (
          <button type="button" onClick={() => go('compare')}>
            Open comparison
          </button>
        )}
        <button type="button" onClick={() => math(p.id)}>
          <Sigma size={16} aria-hidden="true" /> Math mode
        </button>
        {p.eligible && (
          <button type="button" className="primary" onClick={() => bid(p.id)}>
            {ctx.bought.includes(p.id) ? 'In sandbox' : 'Review bid'}
          </button>
        )}
      </div>
      <div className="row filters profile-filters">
        {ctx.evidenceTools}
        <small>Scouting only · XI stays fixed</small>
      </div>
      <div className="scout-tabs" role="group" aria-label="Player evidence">
        {['Performance', 'Similar players', 'Peer map'].map((item) => (
          <button type="button" key={item} aria-pressed={tab === item} onClick={() => setTab(item)}>
            {item}
          </button>
        ))}
      </div>
      {tab === 'Performance' ? (
        s ? (
          <>
            <h3>
              {s.competition === 'ALL' ? 'All competitions' : s.competition} · {s.matches}{' '}
              {s.matches === 1 ? 'match' : 'matches'}
            </h3>
            <p className="muted">
              {dateLabel(s.start)} – {dateLabel(s.end)} · {ballLabel(p)}
            </p>
            {s.competitions && (
              <small>
                {Object.entries(s.competitions)
                  .map(([k, v]) => k + ' ' + v)
                  .join(' · ')}
                {p.model_competition && ' · Rating and peers use ' + p.model_competition}
              </small>
            )}
            <div className="form-note">
              <b>{p.form.trust}</b> · {p.form.summary}
              <small>{p.form.reason}</small>
            </div>
            {p.rating != null ? (
              <div className="scout-insight">
                <b>Role rating {fmt(p.rating)} / 100</b> · {title(p.confidence)} confidence
                <p>This rating compares measured performances within the player's role and competition.</p>
                <p>
                  <strong>Strengths</strong> {p.strengths.join(' · ') || 'No large positive differences'}
                </p>
                <p>
                  <strong>Watch</strong> {p.weaknesses.join(' · ') || 'No large negative differences'}
                </p>
                <p>SD measures distance from the peer average in standard deviations.</p>
                {p.cluster && (
                  <p>
                    <strong>Performance cluster</strong> {p.cluster}
                  </p>
                )}
              </div>
            ) : (
              <p className="scout-insight">
                Unrated. At least 30 relevant balls, complete features and three players with varying results
                in this role are required. All-rounders need both disciplines.
              </p>
            )}
            <PhaseTable name="Batting" stats={s} fields={batting} />
            <PhaseTable name="Bowling" stats={s} fields={bowling} />
            <p className="muted">
              Deeper shading marks larger values within a column. Fixed phases use overs 1–6, 7–15 and 16–20.
              Shortened games {s.shortened} · Powerplay variations {s.changed_powerplay}. Dashes indicate
              unavailable or undefined values.
            </p>
            <Recent stats={s} bowler={p.role === 'bowler'} />
          </>
        ) : (
          <div className="scout-empty">
            <h3>No matching performance record</h3>
            <p>
              {p.cricsheet
                ? 'Try another competition or switch to Career above.'
                : 'There is no reviewed Cricsheet identity for this player.'}{' '}
              Missing appearances stay unknown.
            </p>
          </div>
        )
      ) : tab === 'Similar players' ? (
        <Peers ctx={ctx} />
      ) : (
        <PeerMap ctx={ctx} focus={p} />
      )}
      <details className="scout-source">
        <summary>Sources and identifiers</summary>
        <p>
          {title(p.source)} · {p.reference || p.id}
        </p>
        <p>Cricsheet player ID · {p.cricsheet || 'No confirmed match'}</p>
        {s && <p>Cricsheet match IDs · {s.match_ids.join(', ')}</p>}
      </details>
    </div>
  )
}

function PeerMap({ ctx, focus }: { ctx: ScoutProps; focus: Player }) {
  const [zoom, setZoom] = useState(1)
  const [filter, setFilter] = useState('')
  const [highlight, setHighlight] = useState(focus.id)
  const model = ctx.models[focus.pool]
  if (!model || !focus.pca)
    return (
      <p className="scout-empty">
        Two independent features and a complete player vector are needed to draw the peer map.
      </p>
    )
  const pool = ctx.players.filter(
    (p): p is Player & { pca: [number, number] } => p.pool === focus.pool && !!p.pca,
  )
  const groups = [...new Set(pool.map((p) => p.cluster).filter((x): x is string => !!x))].sort()
  const center = focus.pca
  const scale =
    zoom *
    Math.min(
      232 / Math.max(0.01, ...pool.map((p) => Math.abs(p.pca[0] - center[0]))),
      112 / Math.max(0.01, ...pool.map((p) => Math.abs(p.pca[1] - center[1]))),
    )
  const points = pool
    .map((p) => ({
      p,
      x: 289 + scale * (p.pca[0] - center[0]),
      y: 127 - scale * (p.pca[1] - center[1]),
    }))
    .filter(
      ({ p, x, y }) =>
        x > 49 && x < 529 && y > 7 && y < 247 && (!filter || filter === p.cluster || focus.id === p.id),
    )
  const hovered = points.find(({ p }) => p.id === highlight)?.p ?? focus
  const coord = (p: Player) => p.name + ' · PC1 ' + fmt(p.pca?.[0], 2) + ' · PC2 ' + fmt(p.pca?.[1], 2)
  return (
    <section className="scout-map">
      <h3>{title(focus.role)} peer map</h3>
      <p className="muted">
        Principal components capture {fmt((model.explained[0] + model.explained[1]) * 100)}% of variation in{' '}
        {model.shape[0]} {focus.model_competition ?? focus.competition} profiles. Clusters describe
        performance patterns. The selected player stays at the centre.
      </p>
      <div className="spread">
        {groups.length > 0 && (
          <select
            aria-label="Filter performance cluster"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          >
            <option value="">All clusters</option>
            {groups.map((group) => (
              <option key={group}>{group}</option>
            ))}
          </select>
        )}
        <div className="row">
          <button type="button" aria-label="Zoom out" disabled={zoom === 1} onClick={() => setZoom(zoom / 2)}>
            <ZoomOut size={16} />
          </button>
          <span>{zoom}×</span>
          <button type="button" aria-label="Zoom in" disabled={zoom === 8} onClick={() => setZoom(zoom * 2)}>
            <ZoomIn size={16} />
          </button>
        </div>
      </div>
      <svg
        viewBox="0 0 545 295"
        role="img"
        aria-label="Principal component coordinates. Choose a plotted player below for exact values."
      >
        {[-2, -1, 0, 1, 2].map((i) => (
          <g key={i}>
            <line x1={289 + 116 * i} x2={289 + 116 * i} y1={15} y2={239} stroke="var(--line)" />
            <line x1={57} x2={521} y1={127 - 56 * i} y2={127 - 56 * i} stroke="var(--line)" />
            <text x={289 + 116 * i} y={263} textAnchor="middle">
              {fmt(center[0] + (116 * i) / scale)}
            </text>
            <text x={42} y={131 - 56 * i} textAnchor="end">
              {fmt(center[1] + (56 * i) / scale)}
            </text>
          </g>
        ))}
        <text x={289} y={287} textAnchor="middle">
          PC1 · {fmt(100 * model.explained[0])}%
        </text>
        <text x={15} y={128} textAnchor="middle" transform="rotate(-90 15 128)">
          PC2 · {fmt(100 * model.explained[1])}%
        </text>
        {points.map(({ p, x, y }) => (
          <circle
            key={p.id}
            cx={x}
            cy={y}
            r={hovered.id === p.id ? 8 : 5}
            stroke="white"
            strokeWidth={1}
            fill={colors[groups.indexOf(p.cluster ?? '')] || colors[0]}
            onMouseEnter={() => setHighlight(p.id)}
            onClick={() => ctx.profile(p.id)}
          >
            <title>
              {coord(p)} · {p.cluster}
            </title>
          </circle>
        ))}
        <circle
          cx={289}
          cy={127}
          r={10}
          fill="none"
          stroke="var(--ink)"
          strokeWidth={2}
          pointerEvents="none"
        />
      </svg>
      <div className="row">
        <select
          aria-label="Inspect a plotted player"
          value={hovered.id}
          onChange={(e) => setHighlight(e.target.value)}
        >
          {points.map(({ p }) => (
            <option key={p.id} value={p.id}>
              {coord(p)}
            </option>
          ))}
        </select>
        <button type="button" onClick={() => ctx.profile(hovered.id)}>
          View profile
        </button>
      </div>
      <p>
        {points.length} visible · {hovered.cluster || 'No cluster assignment'}
      </p>
    </section>
  )
}

function Radar({ players, model }: { players: Player[]; model: Model }) {
  const count = model.features.length
  const limit = Math.max(1, ...players.flatMap((p) => (p.vector ?? []).map((z) => Math.ceil(Math.abs(z)))))
  function point(i: number, radius: number) {
    const turn = (2 * Math.PI * i) / count
    return { x: 152 + radius * Math.sin(turn), y: 125 - radius * Math.cos(turn) }
  }
  const path = (values: number[]) =>
    values
      .map((z, i) => {
        const { x, y } = point(i, 50 * (1 + z / limit))
        return x + ',' + y
      })
      .join(' ')
  return (
    <div className="scout-radar">
      <svg
        viewBox="0 0 304 250"
        role="img"
        aria-label="Standardized role features, detailed in adjacent table"
      >
        {[limit, limit / 2, 0, -limit / 2].map((z) => (
          <polygon
            key={z}
            points={path(Array(count).fill(z))}
            fill={z === limit ? 'var(--wash)' : 'none'}
            stroke={z === 0 ? 'var(--muted)' : 'var(--line)'}
            strokeDasharray={z === 0 ? '4 3' : ''}
          />
        ))}
        {model.features.map((name, i) => {
          const { x, y } = point(i, 100)
          return (
            <g key={name}>
              <line x1={152} y1={125} x2={x} y2={y} stroke="var(--line)" />
              <text x={point(i, 116).x} y={point(i, 116).y + 4} textAnchor="middle">
                {i + 1}
              </text>
            </g>
          )
        })}
        {players.map((p, j) => (
          <g key={p.id}>
            <polygon
              points={path(p.vector ?? [])}
              fill={colors[j]}
              fillOpacity={0.08}
              stroke={colors[j]}
              strokeWidth={2.4}
              strokeDasharray={['', '7 3', '3 3'][j]}
            />
            {p.vector?.map((z, i) => {
              const { x, y } = point(i, 50 * (1 + z / limit))
              return (
                <circle key={i} cx={x} cy={y} r={4} fill={colors[j]}>
                  <title>{p.name + ' · ' + model.features[i] + ' ' + signed(z) + ' SD'}</title>
                </circle>
              )
            })}
          </g>
        ))}
      </svg>
      <div>
        <h3>Role profile</h3>
        <p className="muted">
          Each axis spans −{limit} to +{limit} standard deviations. The dashed middle ring marks the peer
          mean. Farther out means a higher metric, including dismissals and economy.
        </p>
        <div className="scroll">
          <table className="scout-table scout-log">
            <thead>
              <tr>
                <th>Feature</th>
                {players.map((p, i) => (
                  <th key={p.id} style={{ color: colors[i] }}>
                    {p.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {model.features.map((feature, i) => (
                <tr key={feature}>
                  <th scope="row">
                    {i + 1}. {feature}
                  </th>
                  {players.map((p) => (
                    <td key={p.id}>{signed(p.vector![i])}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}

function AbsoluteStats({ players, fields, name }: { players: Player[]; fields: Field[]; name: string }) {
  return (
    <div className="scroll" tabIndex={0} role="region" aria-label={name + ' comparison'}>
      <table className="scout-table scout-absolute">
        <thead>
          <tr>
            <th>{name}</th>
            {players.map((p, i) => (
              <th key={p.id} style={{ color: colors[i] }}>
                {p.name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {fields.map(([field, label, decimals]) => {
            const largest = Math.max(...players.map((p) => p.stats?.[field] ?? 0))
            return (
              <tr key={field}>
                <th scope="row">{label}</th>
                {players.map((p, i) => {
                  const v = p.stats?.[field]
                  const width = largest > 0 && v != null ? (100 * v) / largest : 0
                  return (
                    <td key={p.id} title={p.name + ' · ' + label + ' ' + fmt(v, decimals ?? 0)}>
                      <div className="scout-bar">
                        <span style={{ width: width + '%', backgroundColor: colors[i] }} />
                      </div>
                      {fmt(v, decimals ?? 0)}
                    </td>
                  )
                })}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

export function Compare(ctx: ScoutProps) {
  const { compare, setCompare, players, profile, go, math } = ctx
  const [search, setSearch] = useState('')
  const [role, setRole] = useState('')
  const ids = compare.map((p) => p.id)
  // Default compare pool: eligible auction prospects outside current franchise squads.
  const prospects = players.filter(isAuctionProspect)
  const available = prospects
    .filter(
      (p) =>
        !ids.includes(p.id) &&
        (!role || filters.Role(p) === role) &&
        p.name.toLowerCase().includes(search.trim().toLowerCase()),
    )
    .sort((a, b) => a.name.localeCompare(b.name))
  const focus = compare[0]
  const model = focus && ctx.models[focus.pool]
  const same = model && compare.every((p) => p.pool === focus.pool && p.vector)
  return (
    <div className="scout">
      <header className="spread">
        <div>
          <h1>Player comparison</h1>
          <small>Compare eligible auction prospects side by side within role pools</small>
        </div>
        <button type="button" onClick={() => go('players')}>
          Browse prospects
        </button>
      </header>
      <section className="panel">
        {compare.length < 3 && (
          <div className="row scout-filters">
            <label className="scout-search">
              <Search size={17} aria-hidden="true" />
              <input
                aria-label="Search for a prospect to compare"
                type="search"
                placeholder="Filter prospect names"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </label>
            <select value={role} aria-label="Comparison role" onChange={(e) => setRole(e.target.value)}>
              <option value="">Any role</option>
              {[...new Set(prospects.map(filters.Role))].sort().map((r) => (
                <option key={r}>{r}</option>
              ))}
            </select>
            <select
              aria-label="Add player"
              value=""
              disabled={!available.length}
              onChange={(e) => {
                if (e.target.value) {
                  setCompare([...ids, e.target.value])
                  setSearch('')
                }
              }}
            >
              <option value="">
                {available.length ? 'Add prospect (' + available.length + ')' : 'No matching prospects'}
              </option>
              {available.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} · {title(p.role)} · {p.overseas ? p.country || 'Overseas' : 'India'}
                </option>
              ))}
            </select>
          </div>
        )}
        <div className="scout-shortlist">
          {compare.map((p, i) => (
            <article key={p.id}>
              <div className="spread">
                <PlayerLink p={p} open={profile} />
                <button
                  type="button"
                  aria-label={'Remove ' + p.name}
                  onClick={() => setCompare(ids.filter((id) => id !== p.id))}
                >
                  <X size={16} />
                </button>
              </div>
              <p style={{ color: colors[i] }}>
                <b>{p.rating != null ? 'Rating ' + fmt(p.rating) : 'Unrated'}</b>
                {p.rating != null && ' · ' + title(p.confidence) + ' confidence'}
              </p>
              {p.stats ? (
                <>
                  <div>
                    {p.model_competition
                      ? 'Rating from ' + p.model_competition + ' · All'
                      : p.stats.competition}{' '}
                    · {p.stats.matches} matches · {ballLabel(p)}
                  </div>
                  <small>
                    {dateLabel(p.stats.start)} – {dateLabel(p.stats.end)}
                  </small>
                </>
              ) : (
                <div className="muted">No record in this window</div>
              )}
              <p>
                Reserve {cost(p.base)} · {p.team || (p.overseas ? p.country || 'Overseas' : 'Domestic')}
              </p>
              <div className="row">
                <button type="button" className="link" onClick={() => math(p.id)}>
                  <Sigma size={15} aria-hidden="true" /> Math mode
                </button>
                {p.eligible && (
                  <button type="button" onClick={() => ctx.bid(p.id)}>
                    {ctx.bought.includes(p.id) ? 'In sandbox' : 'Review bid'}
                  </button>
                )}
              </div>
            </article>
          ))}
        </div>
        {compare.length < 2 ? (
          <div className="scout-empty">
            <ChartNoAxesColumn size={32} aria-hidden="true" />
            <h2>{compare.length ? 'Add one more prospect' : 'Choose two or three prospects'}</h2>
            <p>Select a name in the Add prospect menu. Pick the same role for a standardized profile.</p>
          </div>
        ) : (
          <>
            {same ? (
              <Radar players={compare} model={model} />
            ) : (
              <p className="scout-insight">
                The role profile needs rated players in the same role and competition. Ratings are relative to
                each peer group. Compare the underlying numbers below.
              </p>
            )}
            <p className="muted">
              Bars run from zero to the largest observed value in each row. Lower economy and bowling averages
              are preferable. A dash indicates missing data or an undefined rate.
            </p>
            <AbsoluteStats players={compare} fields={batting} name="Batting" />
            <AbsoluteStats players={compare} fields={bowling} name="Bowling" />
          </>
        )}
      </section>
    </div>
  )
}
