import { useState, useEffect, useRef } from 'react'
import {
  Check,
  ChevronRight,
  GitCompareArrows,
  Plus,
  RotateCcw,
  Undo2,
  Archive,
  Sigma,
  Gavel,
} from 'lucide-react'
import {
  api,
  fmt,
  labels,
  lakh,
  money,
  normalizeConfidence,
  roleTitle,
  type AuctionReview,
  type Plan,
  type Work,
} from './domain'
import { Brief, Gaps, Identity, Initials, ScoreboardNumber, removeBids, type WorkspaceProps } from './shared'
import { Balance } from './Squad'
import { AffordabilityBadge, CandidateMarketCard, MarketBuzzNote, PortfolioBudgetPlan } from './MarketPanel'
import { Assistant } from './Assistant'
import type { Player } from './types'

interface Props {
  ctx: WorkspaceProps
  filter: string
  selectFilter: (key: string) => void
  lot: string
  choose: (id: string) => void
  review?: AuctionReview
  clearReview: () => void
  compare: string[]
  setCompare: (ids: string[]) => void
  math: (id: string) => void
  scenarios: () => void
  busy: boolean
}

type Candidate = Player & Work['candidates'][number]

function PaddleMark() {
  return (
    <svg width="16" height="16" viewBox="0 0 18 18" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <rect x="3" y="2.5" width="12" height="9" rx="4" />
      <path d="M9 11.5v4.5" strokeLinecap="round" />
    </svg>
  )
}

function useCoverReview(
  review: AuctionReview | undefined,
  plan: Plan,
  work: Work,
): { rows?: Work['candidates']; error?: string } {
  const [result, setResult] = useState<{
    plan: Plan
    player: string
    rows?: Work['candidates']
    error?: string
  }>()
  useEffect(() => {
    if (!review || review.retained) return
    const { player } = review
    let active = true
    api<Work['candidates']>('workspace/cover?' + new URLSearchParams({ cover_for: player }), plan)
      .then((rows) => {
        if (active) setResult({ plan, player, rows })
      })
      .catch((e) => {
        if (active) setResult({ plan, player, error: e.message })
      })
    return () => {
      active = false
    }
  }, [review, plan])
  if (!review) return { rows: work.candidates }
  if (review.retained) {
    const remaining = new Set(work.candidates.map((c) => c.id))
    return { rows: review.retained.filter((c) => remaining.has(c.id)) }
  }
  return result?.plan === plan && result.player === review.player ? result : {}
}

function BidPanel({
  p,
  ctx,
  busy,
  math,
  players,
  onSelectCandidate,
}: {
  p: Candidate
  ctx: WorkspaceProps
  busy: boolean
  math: Props['math']
  players: Map<string, Player>
  onSelectCandidate: (id: string) => void
}) {
  const { plan, work, profile, update } = ctx
  const [input, setInput] = useState(String(p.base ?? ''))
  const amount = Number(input)
  const market = work.report?.market?.[p.id]
  const rec = work.report?.recommendations.find((r) => r.id === p.id)

  const reason = !work.slots
    ? 'Squad full. Choose another franchise or undo a simulated purchase.'
    : p.overseas && !work.overseas
      ? 'No overseas places remain.'
      : !Number.isSafeInteger(amount) || !p.base || amount < p.base
        ? 'Enter whole lakh at or above reserve.'
        : amount > work.purse
          ? 'Bid exceeds the remaining purse.'
          : ''

  return (
    <section className="panel bid-panel" id="bid-panel" tabIndex={-1}>
      <a className="return-lots" href="#candidates">
        Back to candidates
      </a>

      <div className="auction-lot-banner">
        <div className="spread">
          <span className="paddle-badge">
            <PaddleMark /> Hypothetical bid · {p.id}
          </span>
          <button type="button" className="link" onClick={() => math(p.id)}>
            <Sigma size={15} aria-hidden="true" />
            Math mode
          </button>
        </div>

        <div className="row bid-id">
          <Initials p={p} />
          <div>
            <h2>{p.name}</h2>
            <small>
              {p.country} · {labels[p.role] ?? roleTitle(p.role)} · {p.overseas ? 'Overseas' : 'Domestic'}
            </small>
          </div>
        </div>

        {market && (
          <div className="auction-walk-away">
            <div>
              <small>Reserve</small>
              <strong>{lakh(p.base)}</strong>
            </div>
            <div>
              <small>Walk-away ceiling</small>
              <strong>
                <ScoreboardNumber value={market.walk_away} formatted={lakh(market.walk_away)} />
              </strong>
            </div>
            <AffordabilityBadge status={market.status} />
          </div>
        )}
      </div>

      <div className="bid-reason">
        <b>{rec ? `${roleTitle(rec.role)} · ${normalizeConfidence(rec.confidence)}` : p.assignment}</b>
        <p className="pretty-copy">{rec ? rec.reason : `${p.reason} ${p.tradeoff} ${p.fallback}`}</p>
      </div>
      {rec?.market_buzz && <MarketBuzzNote buzz={rec.market_buzz} />}

      <div className="evidence-line">
        <div>
          <small>Role rating</small>
          <b>{fmt(p.rating)}</b>
        </div>
        <div>
          <small>T20 games</small>
          <b>{p.stats?.matches ?? '—'}</b>
        </div>
        <div>
          <small>Confidence</small>
          <b>{rec ? normalizeConfidence(rec.confidence) : p.confidence}</b>
        </div>
      </div>

      <button type="button" className="link" onClick={() => profile(p.id)}>
        View full evidence <ChevronRight size={15} aria-hidden="true" />
      </button>

      <CandidateMarketCard
        player={p}
        market={market}
        players={players}
        onSelectCandidate={onSelectCandidate}
        onProfile={profile}
      />

      <Assistant plan={plan} topic="news" subject={p.id} label="Recent news & market chatter" />

      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (!reason && !busy) update({ bids: [...plan.bids, { id: p.id, amount }] })
        }}
      >
        <div className="spread">
          <label htmlFor="bid">Bid in ₹ lakh</label>
          <span className="paddle-badge is-reserve">
            <PaddleMark /> Reserve {lakh(p.base)}
          </span>
        </div>
        <input
          id="bid"
          type="number"
          step="1"
          min={p.base ?? 1}
          max={work.purse}
          value={input}
          required
          onChange={(e) => setInput(e.target.value)}
        />
        <div aria-live="polite">
          {reason ? (
            <p className="caution">{reason}</p>
          ) : (
            <p className="muted">
              {money(work.purse - amount)} would remain
              {market && amount > market.walk_away ? ' · Above modeled walk-away ceiling' : ''}
            </p>
          )}
        </div>
        <button type="submit" className="primary" disabled={!!reason || busy}>
          <Gavel size={17} aria-hidden="true" />
          Simulate buy{!reason ? ' · ' + money(amount) : ''}
        </button>
      </form>
    </section>
  )
}

function Budget({ ctx }: { ctx: WorkspaceProps }) {
  const { work, update } = ctx
  const [value, setValue] = useState(work.budget)
  useEffect(() => setValue(work.budget), [work.budget])
  useEffect(() => {
    if (work.budget === value) return
    const timer = setTimeout(() => update({ budget: value === work.purse ? null : value }), 320)
    return () => clearTimeout(timer)
  }, [value, work.budget, work.purse, update])
  return (
    <label className="spending">
      <span className="spread">
        Reserve plan budget <strong>{money(value)}</strong>
      </span>
      <input
        type="range"
        step="1"
        min="0"
        max={work.purse}
        value={value}
        onChange={(e) => setValue(+e.target.value)}
      />
    </label>
  )
}

export function Auction({
  ctx,
  filter,
  selectFilter,
  lot,
  choose,
  review,
  clearReview,
  compare,
  setCompare,
  math,
  scenarios,
  busy,
}: Props) {
  const { plan, season, work, go, profile, update } = ctx

  const [search, setSearch] = useState('')
  const [order, setOrder] = useState('Plan priority')
  const [home, setHome] = useState(false)
  const [scopeMode, setScopeMode] = useState<'all' | 'recommended'>('all')
  const [page, setPage] = useState(0)

  const people = new Map(season.players.map((p) => [p.id, p]))
  const recMap = new Map((work.report?.recommendations ?? []).map((r, idx) => [r.id, { rec: r, rank: idx }]))
  const marketMap = work.report?.market ?? {}

  const { rows, error } = useCoverReview(review, plan, work)
  const candidates = (rows ?? []).map((c) => ({ ...people.get(c.id)!, ...c }))
  const broadRoleAlias = (r: string) =>
    r.endsWith('_pace') || r === 'high_pace'
      ? 'pace'
      : r.endsWith('_spin')
        ? 'spin'
        : r === 'anchor' || r === 'spin_hitter'
          ? 'middle'
          : r === 'pace_allrounder' || r === 'spin_allrounder'
            ? 'allrounder'
            : r
  const needMatchedIds = new Set(
    (work.report?.needs ?? []).filter((n) => n.role === filter || n.id === filter).flatMap((n) => n.candidates),
  )
  const filtered = candidates.filter((p) => {
    if (scopeMode === 'recommended' && !recMap.has(p.id)) return false
    const rec = recMap.get(p.id)?.rec
    const alias = broadRoleAlias(filter)
    const matchesFilter =
      !filter ||
      p.role === filter ||
      p.role === alias ||
      p.fills.includes(filter) ||
      p.fills.includes(alias) ||
      p.departments.includes(filter) ||
      p.departments.includes(alias) ||
      rec?.role === filter ||
      needMatchedIds.has(p.id)
    return matchesFilter && (!home || !p.overseas) && p.name.toLowerCase().includes(search.toLowerCase())
  })

  filtered.sort((a, b) => {
    if (order === 'Best value') return (b.value ?? -1) - (a.value ?? -1) || b.fit - a.fit
    if (order === 'Budget first') return (a.base ?? 0) - (b.base ?? 0) || b.fit - a.fit
    if (order === 'Rating') return (b.rating ?? -1) - (a.rating ?? -1)
    if (order === 'Plan priority') {
      const ra = recMap.get(a.id)?.rank ?? 999
      const rb = recMap.get(b.id)?.rank ?? 999
      if (ra !== rb) return ra - rb
    }
    return b.fit - a.fit
  })

  const selected = filtered.find((p) => p.id === lot) ?? (lot ? candidates.find((p) => p.id === lot) : undefined) ?? filtered[0]

  function inspect(id: string) {
    choose(id)
    if (window.matchMedia('(max-width:875px)').matches) {
      requestAnimationFrame(() => {
        const panel = document.getElementById('bid-panel')
        panel?.focus({ preventScroll: true })
        panel?.scrollIntoView({ block: 'start' })
      })
    }
  }

  const size = 9
  const last = Math.max(0, Math.ceil(filtered.length / size) - 1)
  const current = Math.min(page, last)
  const start = current * size

  function reset() {
    clearReview()
    setSearch('')
    setPage(0)
    selectFilter('')
    setHome(false)
    setScopeMode('all')
    choose('')
  }

  const bought = plan.bids.map((b) => b.id)
  const prevBidLen = useRef(plan.bids.length)
  const [justBought, setJustBought] = useState(false)

  useEffect(() => {
    if (plan.bids.length > prevBidLen.current) {
      setJustBought(true)
      const timer = window.setTimeout(() => setJustBought(false), 2200)
      prevBidLen.current = plan.bids.length
      return () => window.clearTimeout(timer)
    }
    prevBidLen.current = plan.bids.length
  }, [plan.bids.length])

  const lastSigned = plan.bids.length ? people.get(plan.bids[plan.bids.length - 1].id) : undefined

  return (
    <>
      <Brief
        title="Auction room"
        ctx={ctx}
        actions={
          <button type="button" onClick={() => scenarios()}>
            <Archive size={16} aria-hidden="true" />
            Scenarios
          </button>
        }
      />
      <div className="spread subbar">
        <span className="pill amber">Hypothetical auction desk</span>
        <div className="row">
          <button type="button" disabled={!bought.length} onClick={() => update(removeBids(plan, bought.slice(-1)))}>
            <Undo2 size={16} aria-hidden="true" />
            Undo
          </button>
          <button type="button" disabled={!bought.length} onClick={() => update(removeBids(plan, bought))}>
            <RotateCcw size={15} aria-hidden="true" />
            Reset buys
          </button>
        </div>
      </div>

      <Gaps ctx={ctx} />

      {bought.length > 0 && (
        <section className={'receipt' + (justBought ? ' just-bought' : '')} aria-label="Simulated purchases">
          <div className="row">
            {justBought && (
              <span className="gavel-strike" aria-hidden="true">
                <Gavel size={17} />
              </span>
            )}
            <b>{justBought && lastSigned ? `Hammer down · ${lastSigned.name} signed!` : 'Simulated purchases'}</b>
            {plan.bids.map((b) => (
              <button type="button" key={b.id} className="link" onClick={() => profile(b.id)}>
                {people.get(b.id)?.name} · {money(b.amount)}
              </button>
            ))}
          </div>
          <div className="row">
            <span>
              Score {fmt(work.before.score)} → {fmt(work.after.score)}
            </span>
            <button type="button" className="link" onClick={() => go('squad')}>
              Review squad
            </button>
            <button type="button" className="link" onClick={() => go('eleven')}>
              Playing XI
            </button>
            <button type="button" className="link" onClick={() => go('plan')}>
              Team plan
            </button>
          </div>
        </section>
      )}

      <div className="dashboard-grid auction-layout">
        <div className="stack">
          <section className="panel lots" id="candidates" tabIndex={-1}>
            <div className="spread">
              <div>
                <h2>Candidates · {filtered.length}</h2>
                <small className="muted">
                  {recMap.size} priority targets from shared Team Plan
                </small>
              </div>
              <div className="row">
                <div className="segmented is-compact" role="group" aria-label="Candidate pool scope">
                  <button
                    type="button"
                    aria-pressed={scopeMode === 'all'}
                    onClick={() => {
                      setScopeMode('all')
                      setPage(0)
                    }}
                  >
                    All eligible
                  </button>
                  <button
                    type="button"
                    aria-pressed={scopeMode === 'recommended'}
                    onClick={() => {
                      setScopeMode('recommended')
                      setPage(0)
                    }}
                  >
                    Plan targets ({recMap.size})
                  </button>
                </div>
                <button type="button" disabled={compare.length < 2} onClick={() => go('compare')}>
                  <GitCompareArrows size={16} aria-hidden="true" />
                  Compare ({compare.length})
                </button>
              </div>
            </div>

            {review && (
              <div className="form-note cover-review" role="status">
                <strong>Cover for {people.get(review.player)?.name}</strong>
                <small>
                  {review.retained ? 'Retained team plan' : 'Sandbox · Balanced XI'} · {plan.team}
                </small>
              </div>
            )}

            {selected && (
              <button type="button" className="mobile-bid" onClick={() => inspect(selected.id)}>
                Review bid · {selected.name} <ChevronRight size={14} aria-hidden="true" />
              </button>
            )}

            <div className="row lot-filters">
              <input
                type="search"
                aria-label="Find candidate"
                placeholder="Find candidate"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value)
                  setPage(0)
                }}
              />
              <select
                aria-label="Candidate role"
                value={filter}
                onChange={(e) => {
                  selectFilter(e.target.value)
                  setPage(0)
                  choose('')
                }}
              >
                <option value="">All roles</option>
                {Object.entries(labels).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
              <select
                aria-label="Rank candidates"
                value={order}
                onChange={(e) => {
                  setOrder(e.target.value)
                  setPage(0)
                  choose('')
                }}
              >
                {['Plan priority', 'Role fit', 'Best value', 'Budget first', 'Rating'].map((s) => (
                  <option key={s}>{s}</option>
                ))}
              </select>
            </div>

            <div className="spread">
              <label className="row">
                <input
                  type="checkbox"
                  checked={home}
                  onChange={(e) => {
                    setHome(e.target.checked)
                    setPage(0)
                  }}
                />
                Domestic only
              </label>
              <button type="button" className="link" onClick={reset}>
                Clear filters
              </button>
            </div>

            {filtered.length ? (
              <>
                <div className="scroll" tabIndex={0} role="region" aria-label="Auction candidates">
                  <table>
                    <thead>
                      <tr>
                        <th>Shortlisted player</th>
                        <th>Reserve</th>
                        <th>Walk-away</th>
                        <th>Status</th>
                        <th>Compare</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filtered.slice(start, start + size).map((p) => {
                        const active = compare.includes(p.id)
                        const m = marketMap[p.id]
                        const rec = recMap.get(p.id)?.rec
                        return (
                          <tr
                            key={p.id}
                            className={p.id === selected?.id ? 'chosen' : ''}
                            onClick={(e) => {
                              if (!(e.target as Element).closest('button')) inspect(p.id)
                            }}
                          >
                            <td>
                              <Identity
                                p={p}
                                profile={inspect}
                                detail={
                                  (rec ? roleTitle(rec.role) + ' · ' + normalizeConfidence(rec.confidence) : labels[p.role] ?? roleTitle(p.role)) +
                                  ' · ' +
                                  (p.overseas ? p.country : 'India')
                                }
                              />
                            </td>
                            <td>
                              <span className="paddle-badge is-table">{lakh(p.base)}</span>
                            </td>
                            <td>{m ? lakh(m.walk_away) : '—'}</td>
                            <td>
                              {m ? <AffordabilityBadge status={m.status} /> : fmt(p.fit)}
                            </td>
                            <td>
                              <button
                                type="button"
                                className="pick"
                                aria-label={'Compare ' + p.name}
                                aria-pressed={active}
                                disabled={!active && compare.length >= 3}
                                onClick={(e) => {
                                  e.stopPropagation()
                                  setCompare(
                                    active ? compare.filter((id) => id !== p.id) : [...compare, p.id],
                                  )
                                }}
                              >
                                {active ? <Check size={16} /> : <Plus size={16} />}
                              </button>
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>

                <div className="spread pager">
                  <small>
                    {start + 1}–{Math.min(start + size, filtered.length)} of {filtered.length}
                  </small>
                  <div className="row">
                    <button
                      type="button"
                      disabled={!current}
                      onClick={() => {
                        setPage(current - 1)
                        choose(filtered[start - size].id)
                      }}
                    >
                      Previous
                    </button>
                    <button
                      type="button"
                      disabled={current === last}
                      onClick={() => {
                        setPage(current + 1)
                        choose(filtered[start + size].id)
                      }}
                    >
                      Next
                    </button>
                  </div>
                </div>
              </>
            ) : error ? (
              <p className="caution" role="alert">
                {error}
              </p>
            ) : !rows ? (
              <p role="status">Finding cover…</p>
            ) : !rows.length && review ? (
              <p>
                No direct cover available. Check the remaining purse and squad places or clear filters to review
                other roles.
              </p>
            ) : (
              <p>No matching candidates. Clear filters or review another role.</p>
            )}

            <details>
              <summary>Ranking, walk-away and price basis</summary>
              <p className="pretty-copy">
                Priority targets reflect the shared Team Gap Report. Walk-away ceilings reserve ₹30 L per
                remaining minimum squad seat. Likely price ranges require at least three comparable 2026
                auction sales; otherwise the reserve-only notice applies. Bids stay hypothetical until
                simulated.
              </p>
            </details>
          </section>

          <PortfolioBudgetPlan
            portfolio={work.report?.portfolio}
            needs={work.report?.needs}
            players={people}
            onSelectCandidate={inspect}
            onProfile={profile}
          />

          <section className="panel">
            <h2>Optimal reserve plan{review ? ' · Whole squad' : ''}</h2>
            <p className="muted pretty-copy">
              Up to three additions at published reserves. Adjust the plan ceiling separately from your
              simulated bids.
            </p>
            <Budget ctx={ctx} key={work.purse} />
            {work.basket.players.map((p) => (
              <div key={p.id} className="ranked">
                <Identity p={p} profile={profile} detail={p.assignment} />
                <b>{lakh(p.base)}</b>
              </div>
            ))}
            {work.basket.feasible ? (
              <p>
                Total at reserve <strong>{money(work.basket.cost)}</strong> · {fmt(work.basket.objective)} fit
                points
              </p>
            ) : (
              <p className="caution">{work.basket.reason}</p>
            )}
          </section>
        </div>

        <aside className="stack" aria-label="Bid and balance">
          {selected && (
            <BidPanel
              key={selected.id}
              p={selected}
              ctx={ctx}
              busy={busy}
              math={math}
              players={people}
              onSelectCandidate={inspect}
            />
          )}
          <section className="panel">
            <Balance ctx={ctx} />
            <button type="button" onClick={() => go('squad')}>
              Open squad <ChevronRight size={16} aria-hidden="true" />
            </button>
          </section>
        </aside>
      </div>
    </>
  )
}
