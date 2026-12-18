import { useEffect, useState } from 'react'
import { Lock, Unlock, ClipboardList, Pencil, RotateCcw, ArrowRight } from 'lucide-react'
import { api, roleTitle } from './domain'
import { BallIcon, BatIcon, GlovesIcon, StumpsIcon, type WorkspaceProps } from './shared'
import type { TeamReport, PlanSlot } from './planTypes'
import { Portrait } from './Portrait'
import { Assistant } from './Assistant'

export const wording = (s?: string | null) => roleTitle(s)

export function SlotMark({ slot, playerRole }: { slot: PlanSlot; playerRole?: string | null }) {
  if (!slot.id || slot.status === 'Vacant') return <StumpsIcon size={18} />
  if (slot.role === 'keeper' || playerRole === 'keeper') return <GlovesIcon size={17} />
  if (/pace|spin|bowl/.test(slot.role)) return <BallIcon size={16} />
  return <BatIcon size={17} />
}

function hasStartingVacancies(report: TeamReport) {
  return (
    !report.feasible ||
    report.slots.some((s) => !s.id || s.status === 'Vacant') ||
    Object.values(report.bowling?.gaps ?? {}).some((n) => n > 0)
  )
}

export function LineupPlan({
  ctx,
  reportOverride,
  initialTarget = '',
  onReviewBid,
}: {
  ctx: WorkspaceProps
  reportOverride?: TeamReport
  initialTarget?: string
  onReviewBid?: (id: string, role?: string) => void
}) {
  const { work, plan, season, members, profile, update, find } = ctx
  const baseReport = reportOverride ?? work.report
  const hasVacancies = hasStartingVacancies(baseReport)

  const [target, setTarget] = useState(initialTarget)
  const [preview, setPreview] = useState<TeamReport>()
  const [tacticalMap, setTacticalMap] = useState<Record<string, string>>(plan.tactical ?? {})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [active, setActive] = useState<'current' | 'projected'>(
    initialTarget || hasVacancies ? 'projected' : 'current',
  )
  const [position, setPosition] = useState(1)
  const [tacticalPlayer, setTacticalPlayer] = useState('')
  const [absent, setAbsent] = useState('')
  const [creaseBanner, setCreaseBanner] = useState('')
  const [flashIds, setFlashIds] = useState<string[]>([])

  function highlightCrease(ids: string[], note: string) {
    setFlashIds(ids)
    setCreaseBanner(note)
  }

  useEffect(() => {
    if (!flashIds.length) return
    const timer = window.setTimeout(() => setFlashIds([]), 1500)
    return () => window.clearTimeout(timer)
  }, [flashIds])

  useEffect(() => {
    if (!initialTarget) return
    setTarget(initialTarget)
    setActive('projected')
    let live = true
    setBusy(true)
    setError('')
    api<TeamReport>('plan', { ...plan, preview: initialTarget, tactical: tacticalMap })
      .then((rep) => {
        if (live) {
          setPreview(rep)
          highlightCrease([initialTarget], 'Preview updated — see how this target slots into the batting order')
        }
      })
      .catch((e) => {
        if (live) setError((e as Error).message)
      })
      .finally(() => {
        if (live) setBusy(false)
      })
    return () => {
      live = false
    }
  }, [initialTarget])

  const report = active === 'projected' && preview ? preview : baseReport
  const people = new Map(season.players.map((p) => [p.id, p]))
  const candidate = people.get(target)
  const gaps = Object.entries(report.bowling?.gaps ?? {}).filter(([, n]) => n > 0)
  const tacticalActive = Object.keys(tacticalMap).length > 0

  async function runPreview(nextTarget: string, nextTactical: Record<string, string>) {
    setError('')
    setBusy(true)
    try {
      const nextReport = await api<TeamReport>('plan', {
        ...plan,
        ...(nextTarget ? { preview: nextTarget } : {}),
        tactical: nextTactical,
      })
      setPreview(nextReport)
      if (nextTarget) setActive('projected')
      const movedIds = [nextTarget, ...Object.values(nextTactical)].filter(Boolean)
      if (movedIds.length) {
        highlightCrease(movedIds, 'Batting order updated — roles & 20-over workload balanced')
      }
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  function applyTactical() {
    if (!tacticalPlayer) return
    // Remove player from any existing tactical slot so no one can ever be duplicated.
    const cleaned = Object.fromEntries(Object.entries(tacticalMap).filter(([, id]) => id !== tacticalPlayer))
    const nextTactical = { ...cleaned, [String(position)]: tacticalPlayer }
    setTacticalMap(nextTactical)
    setActive('projected')
    void runPreview(target, nextTactical)
  }

  function resetTactical() {
    setTacticalMap({})
    setTacticalPlayer('')
    if (target) {
      void runPreview(target, {})
    } else {
      setPreview(undefined)
    }
  }

  const openVacancies = report.slots.filter((s) => !s.id || s.status === 'Vacant')

  return (
    <div className="lineup-plan">
      <section className="panel lineup-panel" aria-labelledby="lineup-plan-heading">
        <div className="spread">
          <div>
            <h2 id="lineup-plan-heading">
              {active === 'current' ? 'Current squad XI' : 'Auction lineup plan'}
            </h2>
            <small className="muted">
              {openVacancies.length > 0
                ? `${openVacancies.length} open starting ${openVacancies.length === 1 ? 'position' : 'positions'} exposed`
                : 'All 11 batting positions covered'}
            </small>
          </div>
          <span className={'pill ' + (report.feasible ? '' : 'amber')}>
            {report.feasible ? 'Feasible XI' : 'Unfilled duties'}
          </span>
        </div>

        <div className="segmented" role="group" aria-label="Lineup view">
          <button type="button" aria-pressed={active === 'current'} onClick={() => setActive('current')}>
            Current squad XI
          </button>
          <button type="button" aria-pressed={active === 'projected'} onClick={() => setActive('projected')}>
            Auction lineup plan
          </button>
        </div>

        {active === 'projected' && (
          <div className="project-controls">
            <label>
              Preview auction target
              <select
                aria-label="Preview auction target"
                value={target}
                onChange={(e) => {
                  const nextId = e.target.value
                  setTarget(nextId)
                  if (!nextId && !tacticalActive) setPreview(undefined)
                }}
              >
                <option value="">Choose a target</option>
                {work.report.recommendations.map((r) => (
                  <option value={r.id} key={r.id}>
                    {r.name} · {wording(r.role)}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              className="primary"
              disabled={!target || busy}
              onClick={() => void runPreview(target, tacticalMap)}
            >
              {busy ? 'Simulating…' : 'Preview lineup'}
            </button>
            {preview && target && (
              <button
                type="button"
                onClick={() => {
                  setTarget('')
                  if (tacticalActive) void runPreview('', tacticalMap)
                  else setPreview(undefined)
                }}
              >
                Clear target
              </button>
            )}
          </div>
        )}

        {active === 'projected' && preview && target && candidate && (
          <div className="form-note spread" role="status">
            <div>
              <strong>Auction target, not bought · {candidate.name}</strong>
              <small>Previewing lineup placement and 20-over bowling without spending purse or filling a slot.</small>
            </div>
            <button
              type="button"
              className="link"
              onClick={() => (onReviewBid ? onReviewBid(candidate.id) : find('', candidate.id))}
            >
              Review bid <ArrowRight size={14} />
            </button>
          </div>
        )}

        {active === 'projected' && preview && tacticalActive && (
          <div className="form-note spread" role="status">
            <div>
              <strong>Tactical choice preview</strong>
              <small>
                Preview-only reordering of existing squad members. Does not buy or duplicate any player.
              </small>
            </div>
            <button type="button" className="link" onClick={resetTactical}>
              Reset tactical moves
            </button>
          </div>
        )}

        {creaseBanner && (
          <p className="crease-banner" role="status">
            {creaseBanner}
          </p>
        )}

        <ol key={active} className="projected-order lineup-switch" aria-label="Planned batting order">
          {report.slots.map((s) => {
            const p = s.id ? people.get(s.id) : undefined
            const isPreviewTarget = active === 'projected' && !!target && target === s.id
            const isTactical = s.status === 'Tactical choice'
            const isVacant = !p || s.status === 'Vacant'
            const enteringCrease = !!s.id && flashIds.includes(s.id)
            return (
              <li
                key={s.position}
                className={(isVacant ? 'vacant' : '') + (enteringCrease ? ' is-entering-crease' : '')}
              >
                <span className="order-number">{s.position}</span>
                {p ? (
                  <button type="button" className="link person" onClick={() => profile(p.id)}>
                    <Portrait p={p} />
                    <span>
                      {p.name}
                      <small>
                        {wording(s.role)}
                        {isPreviewTarget ? ' · Auction target, not bought' : ''}
                        {p.overseas ? ' · Overseas' : ''}
                      </small>
                    </span>
                  </button>
                ) : (
                  <div className="vacancy">
                    <SlotMark slot={s} />
                    <div>
                      <b>{wording(s.role)} required</b>
                      <small>{s.reason}</small>
                    </div>
                    <button
                      type="button"
                      className="link"
                      onClick={() => (onReviewBid ? onReviewBid('', s.role) : find(s.role))}
                    >
                      Find target <ArrowRight size={13} />
                    </button>
                  </div>
                )}
                <small
                  className={
                    'slot-badge ' +
                    (isVacant ? 'is-vacant' : isTactical ? 'is-tactical' : isPreviewTarget ? 'is-target' : '')
                  }
                >
                  <SlotMark slot={s} playerRole={p?.role} />
                  {isPreviewTarget ? 'Auction target, not bought' : s.status}
                </small>
                <details>
                  <summary>Evidence</summary>
                  <p className="pretty-copy">{s.reason}</p>
                </details>
              </li>
            )
          })}
        </ol>

        {report.conflicts.length > 0 && (
          <div className="caution" role="note">
            {report.conflicts.map((c) => (
              <p key={c}>{c}</p>
            ))}
          </div>
        )}
        {error && (
          <p className="caution" role="alert">
            {error}
          </p>
        )}
      </section>

      <aside className="stack">
        <section className="panel overs" aria-labelledby="bowling-plan-heading">
          <div className="spread">
            <h2 id="bowling-plan-heading">20-over bowling plan</h2>
            <b className={'pill ' + (report.bowling.total < 20 ? 'amber' : '')}>
              {report.bowling.total} / 20 overs
            </b>
          </div>
          <div className="scroll" tabIndex={0} role="region" aria-label="20-over bowling allocation">
            <table>
              <thead>
                <tr>
                  <th>Bowler</th>
                  <th>PP</th>
                  <th>Mid</th>
                  <th>Death</th>
                  <th>Total</th>
                </tr>
              </thead>
              <tbody>
                {report.bowling.allocations
                  .filter((a) => a.total > 0)
                  .map((a) => (
                    <tr key={a.id}>
                      <td>
                        <button type="button" className="link" onClick={() => profile(a.id)}>
                          {a.name}
                        </button>
                      </td>
                      <td>{a.powerplay}</td>
                      <td>{a.middle}</td>
                      <td>{a.death}</td>
                      <td>
                        <b>{a.total}</b>
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
          {gaps.length > 0 && (
            <p className="caution">
              {gaps.map(([phase, n]) => wording(phase) + ' · ' + n + ' overs uncovered').join(' / ')}
            </p>
          )}
          <small className="muted">Powerplay 1–6 (6 ov) · Middle 7–15 (9 ov) · Death 16–20 (5 ov)</small>
        </section>

        <section className="panel selection" aria-labelledby="selection-settings-heading">
          <h2 id="selection-settings-heading">
            <ClipboardList size={18} aria-hidden="true" /> Selection settings
          </h2>
          <div className="manager-inputs">
            <label>
              Strategy
              <select
                aria-label="Lineup strategy"
                value={plan.strategy ?? 'balanced'}
                onChange={(e) => update({ strategy: e.target.value as typeof plan.strategy })}
              >
                {['balanced', 'batting', 'bowling'].map((s) => (
                  <option key={s} value={s}>
                    {wording(s)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Pitch
              <select
                aria-label="Lineup pitch"
                value={plan.pitch}
                onChange={(e) => update({ pitch: e.target.value as typeof plan.pitch })}
              >
                {['neutral', 'pace', 'spin', 'flat'].map((s) => (
                  <option key={s} value={s}>
                    {wording(s)}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <Assistant plan={plan} topic="pitch" label="Explain conditions" />
          <details>
            <summary>Test an absence</summary>
            <div className="project-controls">
              <label>
                Squad member
                <select value={absent} onChange={(e) => setAbsent(e.target.value)}>
                  <option value="">Choose a player</option>
                  {members
                    .filter((p) => !plan.excluded.includes(p.id))
                    .map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                </select>
              </label>
              <button
                type="button"
                disabled={!absent}
                onClick={() => {
                  update({ excluded: [...plan.excluded, absent] })
                  setAbsent('')
                }}
              >
                Exclude
              </button>
              {plan.excluded.map((id) => (
                <button
                  type="button"
                  key={id}
                  onClick={() => update({ excluded: plan.excluded.filter((p) => p !== id) })}
                >
                  Restore {people.get(id)?.name}
                </button>
              ))}
            </div>
          </details>
          <details>
            <summary>Tactical choices and locks (preview-only)</summary>
            <div className="project-controls">
              <label>
                Batting position
                <select
                  aria-label="Tactical batting position"
                  value={position}
                  onChange={(e) => setPosition(Number(e.target.value))}
                >
                  {report.slots.map((s) => (
                    <option key={s.position} value={s.position}>
                      No. {s.position} · {wording(s.role)}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Player
                <select
                  aria-label="Tactical player"
                  value={tacticalPlayer}
                  onChange={(e) => setTacticalPlayer(e.target.value)}
                >
                  <option value="">Choose a player</option>
                  {members.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </label>
              <button type="button" disabled={!tacticalPlayer || busy} onClick={applyTactical}>
                <Pencil size={14} aria-hidden="true" /> Preview tactical choice
              </button>
              <button
                type="button"
                disabled={!tacticalPlayer}
                onClick={() =>
                  update({
                    locked: plan.locked.includes(tacticalPlayer)
                      ? plan.locked.filter((id) => id !== tacticalPlayer)
                      : [...plan.locked, tacticalPlayer],
                  })
                }
              >
                {plan.locked.includes(tacticalPlayer) ? <Unlock size={14} /> : <Lock size={14} />}{' '}
                {plan.locked.includes(tacticalPlayer) ? 'Unlock' : 'Lock'} player
              </button>
              <button
                type="button"
                onClick={() => {
                  setTacticalMap({})
                  setTarget('')
                  setPreview(undefined)
                  update({ tactical: {}, locked: [], excluded: [], pitch: 'neutral', strategy: 'balanced' })
                }}
              >
                <RotateCcw size={14} aria-hidden="true" /> Reset selection
              </button>
            </div>
          </details>
        </section>
      </aside>
    </div>
  )
}
