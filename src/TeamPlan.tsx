import { useEffect, useState } from 'react'
import {
  ArrowRight,
  Check,
  Download,
  GitCompareArrows,
  Gavel,
  Plus,
  RotateCcw,
  Sparkles,
  Eye,
} from 'lucide-react'
import {
  api,
  date,
  lakh,
  money,
  normalizeConfidence,
  roleTitle,
  ruleLabel,
} from './domain'
import type { Recommendation, TeamReport } from './planTypes'
import { Badge, Identity, ScoreboardNumber, type WorkspaceProps } from './shared'
import { TeamGapReport } from './TeamGapReport'
import { LineupPlan } from './LineupPlan'
import { CandidateMarketCard, MarketBuzzNote, PortfolioBudgetPlan } from './MarketPanel'
import { Assistant, useAIStatus } from './Assistant'

export interface Focus {
  absent: string[]
  focus: string
  needId: string
  onlyRated: boolean
}

export const defaultFocus: Focus = { absent: [], focus: '', needId: '', onlyRated: false }

interface Props {
  historyVersion: string
  digest: string
  options: Focus
  setOptions: (o: Focus) => void
  ctx: WorkspaceProps
  onBuzzUpdated?: () => void
  compare: (ids: string[]) => void
}

function confidenceClass(label: ReturnType<typeof normalizeConfidence>) {
  if (label === 'Strong fit') return 'is-strong'
  if (label === 'Moderate fit') return 'is-moderate'
  return 'amber'
}

export function TeamPlan({ ctx, compare, options, setOptions, historyVersion, digest, onBuzzUpdated }: Props) {
  const { plan, work, profile, season, go } = ctx
  const { absent, focus, needId, onlyRated } = options
  const [shortlist, setShortlist] = useState<string[]>([])
  const [previewTarget, setPreviewTarget] = useState('')
  const [absenceReport, setAbsenceReport] = useState<TeamReport>()
  const [absenceError, setAbsenceError] = useState('')
  const [absenceBusy, setAbsenceBusy] = useState(false)
  const [buzzBusy, setBuzzBusy] = useState(false)
  const [buzzMessage, setBuzzMessage] = useState('')
  const { status: aiStatus, refresh: refreshAI } = useAIStatus()

  async function runGeminiScout() {
    setBuzzBusy(true)
    setBuzzMessage('')
    try {
      const res = await api<{ mode: string; cached?: boolean; items?: Record<string, unknown> }>(
        'assistant/scout-team',
        plan,
      )
      const count = Object.keys(res.items ?? {}).length
      setBuzzMessage(
        res.mode === 'gemini'
          ? `Gemini scouting check ready (${count} shortlist notes${res.cached ? ', cached' : ''}).`
          : `Local buzz check complete (${count} notes · Gemini key off or unavailable).`,
      )
      refreshAI()
      onBuzzUpdated?.()
    } catch (e) {
      setBuzzMessage((e as Error).message)
    } finally {
      setBuzzBusy(false)
    }
  }

  const team = season.teams.find((t) => t.code === plan.team)!
  const people = new Map(season.players.map((p) => [p.id, p]))
  const retained = season.players.filter((p) => p.team === plan.team)

  useEffect(() => {
    if (!absent.length) {
      setAbsenceReport(undefined)
      setAbsenceError('')
      return
    }
    let active = true
    setAbsenceBusy(true)
    setAbsenceError('')
    const combinedExcluded = [...new Set([...plan.excluded, ...absent])]
    api<TeamReport>('plan', { ...plan, excluded: combinedExcluded })
      .then((rep) => {
        if (active) setAbsenceReport(rep)
      })
      .catch((e) => {
        if (active) setAbsenceError((e as Error).message)
      })
      .finally(() => {
        if (active) setAbsenceBusy(false)
      })
    return () => {
      active = false
    }
  }, [absent, plan])

  const report = absent.length && absenceReport ? absenceReport : work.report
  const needsById = new Map(report.needs.map((n) => [n.id, n]))

  // Filter recommendations by selected need or role focus; cap to 5 per need, 10 overall, max 7 uncapped.
  const baseRecommendations: Recommendation[] = report.recommendations.filter((rec) => {
    const p = people.get(rec.id)
    if (onlyRated && p?.rating == null) return false
    if (needId) return rec.needs.includes(needId)
    if (focus) {
      return (
        rec.role === focus ||
        rec.needs.some((nid) => needsById.get(nid)?.role === focus) ||
        (p?.departments.includes(focus) ?? false)
      )
    }
    return true
  })

  const maxVisible = needId ? 5 : 10
  const visibleRecommendations: Recommendation[] = []
  let uncappedCount = 0
  for (const rec of baseRecommendations) {
    if (visibleRecommendations.length >= maxVisible) break
    const p = people.get(rec.id)
    const isUncapped = rec.uncapped ?? p?.capped === false
    if (isUncapped) {
      if (uncappedCount >= 7) continue
      uncappedCount++
    }
    visibleRecommendations.push(rec)
  }

  const selectedNeed = needId ? needsById.get(needId) : undefined
  const unfilledNeeds = report.needs.filter(
    (n) =>
      (!needId || n.id === needId) &&
      !report.recommendations.some((rec) => rec.needs.includes(n.id)),
  )

  function setAbsent(ids: string[]) {
    setOptions({ ...options, absent: ids })
    setShortlist([])
  }

  function reset() {
    setOptions(defaultFocus)
    setShortlist([])
    setPreviewTarget('')
  }

  function download() {
    const byRating = visibleRecommendations
      .map((s) => ({ id: s.id, name: people.get(s.id)?.name ?? s.name, rating: people.get(s.id)?.rating ?? null }))
      .sort((a, b) => (b.rating ?? -1) - (a.rating ?? -1) || a.id.localeCompare(b.id))

    const data = {
      team: team.name,
      teamCode: plan.team,
      historyVersion,
      snapshotSHA256: digest,
      rosterDigest: report.roster_digest ?? work.roster_digest,
      edition: season.version,
      cutoff: report.cutoff ?? season.effective,
      scoring: report.scoring_version ?? season.scoring,
      focus: focus || needId || 'all',
      absent,
      purseLakh: work.purse,
      needs: report.needs,
      validation: report.validation,
      slots: report.slots,
      bowling: report.bowling,
      feasible: report.feasible,
      conflicts: report.conflicts,
      recommendations: visibleRecommendations,
      baselineByRating: byRating,
      portfolio: report.portfolio,
    }
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
    const link = document.createElement('a')
    link.href = url
    link.download = 'CricIntel-' + plan.team + '-' + (focus || needId || 'plan') + '-' + plan.version + '.json'
    link.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  return (
    <div className="stack team-plan">
      <header className="spread page-title">
        <div>
          <h1>Team plan</h1>
          <small className="muted">
            Shared squad gaps, projected lineup, market pricing and focused auction targets
          </small>
        </div>
        <div className="row">
          <button type="button" onClick={() => go('auction')}>
            <Gavel size={16} aria-hidden="true" />
            Auction room
          </button>
          <button type="button" className="primary" onClick={download} disabled={!report}>
            <Download size={16} aria-hidden="true" />
            Export plan
          </button>
        </div>
      </header>

      <div className="brief">
        <div>
          <div className="row">
            <Badge code={team.code} />
            <strong>{team.name}</strong>
          </div>
          <small>
            Decision date {date(report.cutoff ?? season.effective)}
            {plan.bids.length ? ' · Sandbox active' : ''}
          </small>
        </div>
        <div>
          <small>Remaining purse</small>
          <strong>
            <ScoreboardNumber value={work.purse} formatted={money(work.purse)} />
          </strong>
        </div>
        <div>
          <small>Squad</small>
          <strong>{25 - work.slots} / 25</strong>
        </div>
        <div>
          <small>Overseas open</small>
          <strong>{work.overseas} / 8</strong>
        </div>
        <div>
          <small>Open slots</small>
          <strong>{work.slots}</strong>
        </div>
      </div>

      <nav className="plan-jumps" aria-label="Team plan sections">
        <a href="#gap-report-heading">Gap report</a>
        <a href="#lineup-section">Lineup plan</a>
        <a href="#recommendations">Recommendations</a>
      </nav>

      <section className="panel strategy-bar" aria-label="Plan scenario filters">
        <div className="spread">
          <h2>Scenario &amp; need focus</h2>
          <button type="button" className="link" onClick={reset}>
            <RotateCcw size={15} aria-hidden="true" />
            Reset plan filters
          </button>
        </div>

        <div className="role-options" aria-label="Filter by computed need" role="group">
          <button
            type="button"
            aria-pressed={!focus && !needId}
            onClick={() => {
              setOptions({ ...options, focus: '', needId: '' })
              setShortlist([])
            }}
          >
            All needs
            <span>{report.needs.length} gaps</span>
          </button>
          {report.needs.map((n) => (
            <button
              type="button"
              key={n.id}
              aria-pressed={needId === n.id}
              onClick={() => {
                setOptions({ ...options, needId: needId === n.id ? '' : n.id, focus: '' })
                setShortlist([])
              }}
              title={n.reason}
            >
              {roleTitle(n.role)}
              <span className={n.fundable === false ? 'short' : ''}>{ruleLabel(n.rule)}</span>
            </button>
          ))}
        </div>

        <div className="row absences">
          <label>
            Simulate absence
            <select
              aria-label="Simulate absence"
              value=""
              onChange={(e) => {
                if (e.target.value) setAbsent([...absent, e.target.value])
              }}
            >
              <option value="">Select squad player</option>
              {retained
                .filter((p) => !absent.includes(p.id) && !plan.excluded.includes(p.id))
                .map((p) => (
                  <option value={p.id} key={p.id}>
                    {p.name}
                  </option>
                ))}
            </select>
          </label>
          {absent.map((id) => (
            <button
              type="button"
              className="pill amber"
              key={id}
              aria-label={'Restore ' + people.get(id)?.name}
              onClick={() => setAbsent(absent.filter((a) => a !== id))}
            >
              {people.get(id)?.name} <span aria-hidden="true">×</span>
            </button>
          ))}
          {!absent.length && (
            <small className="muted">Hypothetical absences recalculate gaps and lineup without altering the squad.</small>
          )}
          {absenceBusy && <small role="status">Recalculating gaps…</small>}
        </div>
        {absenceError && (
          <p className="caution" role="alert">
            {absenceError}
          </p>
        )}
      </section>

      <TeamGapReport
        plan={plan}
        report={report}
        players={people}
        activeNeed={needId}
        onSelectNeed={(id, role) => {
          setOptions({ ...options, needId: id, focus: role ? '' : options.focus })
          setShortlist([])
        }}
        onReviewNeed={(role, cid) => ctx.find(role, cid ?? '')}
      />

      <div id="lineup-section" tabIndex={-1}>
        <LineupPlan
          ctx={ctx}
          reportOverride={report}
          initialTarget={previewTarget}
          onReviewBid={(id, role) => ctx.find(role ?? '', id)}
        />
      </div>

      <div className="dashboard-grid">
        <section className="panel recommendations" id="recommendations" tabIndex={-1}>
          <div className="spread">
            <div>
              <h2>
                {selectedNeed
                  ? `${roleTitle(selectedNeed.role)} · targets`
                  : focus
                    ? `${roleTitle(focus)} · targets`
                    : 'Focused auction recommendations'}
              </h2>
              <small className="muted">
                Up to 5 per need · Up to 10 tailored targets per franchise · Up to 7 uncapped prospects
              </small>
            </div>
            <div className="row">
              <button
                type="button"
                className="compact-btn"
                disabled={buzzBusy}
                onClick={() => void runGeminiScout()}
                title={
                  aiStatus && aiStatus.keys > 0 && aiStatus.mode !== 'local'
                    ? 'Fetch one cached Gemini Search grounding brief for this team shortlist'
                    : 'Run local deterministic market buzz summary'
                }
              >
                <Sparkles size={15} aria-hidden="true" />
                {buzzBusy
                  ? 'Checking buzz…'
                  : aiStatus && aiStatus.keys > 0 && aiStatus.mode !== 'local'
                    ? 'Gemini scouting boost'
                    : 'Market buzz check'}
              </button>
              <button type="button" disabled={shortlist.length < 2} onClick={() => compare(shortlist)}>
                <GitCompareArrows size={16} aria-hidden="true" />
                Compare ({shortlist.length})
              </button>
            </div>
          </div>
          {buzzMessage && (
            <p className="muted" role="status">
              <small>{buzzMessage}</small>
            </p>
          )}

          <div className="spread hint">
            <small>
              Showing {visibleRecommendations.length} of {baseRecommendations.length} matching targets
            </small>
            <label className="row">
              <input
                type="checkbox"
                checked={onlyRated}
                onChange={(e) => setOptions({ ...options, onlyRated: e.target.checked })}
              />
              Hide unrated players
            </label>
          </div>

          {visibleRecommendations.map((rec, i) => {
            const p = people.get(rec.id)
            if (!p) return null
            const added = shortlist.includes(rec.id)
            const bought = plan.bids.some((b) => b.id === rec.id)
            const matchedNeeds = rec.needs.map((nid) => needsById.get(nid)).filter(Boolean)
            const confidence = normalizeConfidence(rec.confidence)
            const market = report.market?.[rec.id]
            const isUncapped = rec.uncapped ?? p.capped === false
            const dutiesLabel = rec.duties?.length
              ? rec.duties.map(roleTitle).join(' · ')
              : roleTitle(rec.role)
            const evidenceSummary =
              rec.evidence ||
              (p.stats
                ? `${p.stats.matches} T20s (${Object.entries(p.stats.competitions ?? { [p.stats.competition]: p.stats.matches })
                    .map(([c, m]) => `${c} ${m}`)
                    .join(' · ')}) · Last played ${p.stats.end}`
                : 'No recent T20 archive matches in window')
            const adjustmentSummary =
              rec.adjustment ||
              (p.overseas
                ? 'Uses 1 overseas squad spot — manage with 4-overseas XI cap.'
                : 'Indian signing — keeps overseas XI spots flexible.')
            const needsSummary = matchedNeeds.length
              ? matchedNeeds.map((n) => `${roleTitle(n!.role)} (${ruleLabel(n!.rule)})`).join(' + ')
              : roleTitle(rec.role)

            return (
              <article key={rec.id} className="suggestion">
                <div className="spread">
                  <div className="row">
                    <span className="rank-number">{i + 1}</span>
                    <Identity
                      p={p}
                      profile={profile}
                      detail={`${dutiesLabel} · ${p.overseas ? p.country || 'Overseas' : 'India'}`}
                    />
                  </div>
                  <div className="row">
                    <span className={'pill confidence-pill ' + confidenceClass(confidence)}>{confidence}</span>
                    <button
                      type="button"
                      className="pick"
                      disabled={!added && shortlist.length === 3}
                      aria-pressed={added}
                      aria-label={'Compare ' + p.name}
                      onClick={() =>
                        setShortlist(added ? shortlist.filter((id) => id !== p.id) : [...shortlist, p.id])
                      }
                    >
                      {added ? <Check size={16} /> : <Plus size={16} />}
                    </button>
                  </div>
                </div>

                <div className="row rec-tags">
                  <span className="pill">{needsSummary}</span>
                  {isUncapped && <span className="pill">Uncapped</span>}
                  {rec.value_impact && (
                    <span
                      className={
                        rec.value_impact.xi_runs_gain >= 0.3
                          ? 'pill confidence-pill is-strong tabular-nums'
                          : 'pill tabular-nums'
                      }
                    >
                      {rec.value_impact.xi_runs_gain >= 0
                        ? `+${rec.value_impact.xi_runs_gain.toFixed(1)} runs/XI`
                        : `${rec.value_impact.xi_runs_gain.toFixed(1)} runs/XI`}
                    </span>
                  )}
                  <span className="pill">Reserve {lakh(rec.reserve || p.base)}</span>
                </div>

                <p className="pretty-copy">{rec.reason}</p>

                <dl className="rec-meta-grid">
                  <div>
                    <dt>Track record</dt>
                    <dd>{evidenceSummary}</dd>
                  </div>
                  <div>
                    <dt>Squad impact</dt>
                    <dd>{adjustmentSummary}</dd>
                  </div>
                  {rec.value_impact && (
                    <div>
                      <dt>Runs model</dt>
                      <dd className="tabular-nums">{rec.value_impact.summary}</dd>
                    </div>
                  )}
                  <div>
                    <dt>Watch-out</dt>
                    <dd>{rec.risk || 'Balance overseas spots in match-day XI'}</dd>
                  </div>
                </dl>

                <CandidateMarketCard
                  player={p}
                  market={market}
                  players={people}
                  compact
                  onSelectCandidate={(id) => ctx.find(rec.role, id)}
                  onProfile={profile}
                />
                <MarketBuzzNote buzz={rec.market_buzz} />

                <div className="spread rec-footer">
                  <div className="row">
                    <button
                      type="button"
                      className="compact-btn"
                      onClick={() => {
                        setPreviewTarget(p.id)
                        document.getElementById('lineup-section')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
                      }}
                    >
                      <Eye size={14} aria-hidden="true" /> Preview in lineup
                    </button>
                    <Assistant plan={plan} topic="news" subject={p.id} label="News & view" />
                  </div>
                  <button
                    type="button"
                    className="link"
                    onClick={() => (bought ? go('squad') : ctx.find(rec.role, p.id))}
                  >
                    {bought ? 'In sandbox' : 'Review bid'}
                    <ArrowRight size={14} aria-hidden="true" />
                  </button>
                </div>
              </article>
            )
          })}

          {!visibleRecommendations.length && (
            <div className="caution" role="status">
              <strong>No eligible auction recommendations returned for this filter.</strong>
              {unfilledNeeds.length > 0 ? (
                unfilledNeeds.map((n) => (
                  <p key={n.id}>
                    {roleTitle(n.role)}: {report.unfilled_reasons?.[n.id] || 'No shortlisted prospect cleared role evidence, overseas, and walk-away affordability checks.'}
                  </p>
                ))
              ) : (
                <p>Adjust need filters or disable Rated only to inspect unrated prospects.</p>
              )}
            </div>
          )}

          {visibleRecommendations.length > 0 && unfilledNeeds.length > 0 && (
            <div className="unfilled-box">
              <h3>Unfilled needs ({unfilledNeeds.length})</h3>
              {unfilledNeeds.map((n) => (
                <p key={n.id} className="pretty-copy">
                  <strong>{roleTitle(n.role)}:</strong>{' '}
                  {report.unfilled_reasons?.[n.id] ||
                    'No eligible candidate cleared evidence and walk-away affordability thresholds for this need.'}
                </p>
              ))}
            </div>
          )}
        </section>

        <div className="stack">
          <PortfolioBudgetPlan
            portfolio={report.portfolio}
            needs={report.needs}
            players={people}
            onSelectCandidate={(id) => ctx.find('', id)}
            onProfile={profile}
          />
          <section className="panel">
            <h2>Methodology &amp; scope</h2>
            <p className="pretty-copy">
              Recommendations come from the unified 8-rule needs engine using career and recent 2024–26 T20
              evidence through {date(report.cutoff ?? season.effective)}. Unmeasured players receive no 50 or
              35 fallback score.
            </p>
            <p className="pretty-copy">
              Each franchise sees up to five candidates per need and ten unique targets overall, including up
              to seven uncapped prospects when role evidence supports them. Confidence uses qualitative bands
              without fabricated percentages.
            </p>
          </section>
        </div>
      </div>
    </div>
  )
}
