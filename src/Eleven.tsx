import { Portrait } from './Portrait'
import { useEffect, useState } from 'react'
import {
  ArrowLeftRight,
  Ban,
  CircleAlert,
  LockKeyhole,
  LockKeyholeOpen,
  Plane,
  RotateCcw,
  SlidersHorizontal,
} from 'lucide-react'
import { defaults, fmt, labels, roleTitle } from './domain'
import type { Plan, Strategy, Work } from './domain'
import type { Player } from './types'
import { Assistant } from './Assistant'
import { LineupPlan } from './LineupPlan'
import { type WorkspaceProps } from './shared'
import './eleven.css'

interface Props {
  ctx: WorkspaceProps
  members: Player[]
  plan: Plan
  work: Work
  update: (delta: Partial<Plan>) => Promise<void>
  profile: (id: string) => void
  strategy: Strategy
  onStrategy: (s: Strategy) => void
}

const strategies: Strategy[] = ['balanced', 'batting', 'bowling']
const titles = { balanced: 'Balanced', batting: 'Batting', bowling: 'Bowling' }
const limits = [
  { key: 'max_overseas', label: 'Max overseas', min: 0, max: 8 },
  { key: 'min_batters', label: 'Min batters', min: 1, max: 11 },
  { key: 'min_bowlers', label: 'Min bowlers', min: 1, max: 11 },
] as const

// Standard cricket ground coordinates in % (left/top) mapped generously to avoid pin overlap.
const FIELD_COORDS: { x: number; y: number; zone: string }[] = [
  { x: 32, y: 38, zone: 'Striker / extra cover' },
  { x: 68, y: 38, zone: 'Non-striker / mid-wicket' },
  { x: 18, y: 27, zone: 'Deep cover' },
  { x: 82, y: 27, zone: 'Deep mid-wicket' },
  { x: 14, y: 54, zone: 'Backward point' },
  { x: 86, y: 54, zone: 'Square leg' },
  { x: 50, y: 14, zone: 'Wicketkeeper' },
  { x: 31, y: 69, zone: 'Mid-off' },
  { x: 69, y: 69, zone: 'Mid-on' },
  { x: 20, y: 84, zone: 'Third man' },
  { x: 80, y: 84, zone: 'Fine leg' },
]

function shortName(name: string) {
  const parts = name.trim().split(/\s+/)
  return parts.length > 1 ? parts[parts.length - 1] : parts[0]
}

function CricketFieldDiagram({
  lineup,
  profile,
}: {
  lineup: Work['lineups'][Strategy]
  profile: (id: string) => void
}) {
  const [focusedId, setFocusedId] = useState(lineup.players[0]?.id ?? '')
  const players = lineup.players
  const keeperIdx = players.findIndex((p) => p.role === 'keeper')

  // Place the wicketkeeper behind the stumps at coordinate slot 6, and assign remaining positions cleanly.
  const coordsByPlayer = new Map<string, { x: number; y: number; zone: string }>()
  const remainingCoords = FIELD_COORDS.filter((_, idx) => idx !== 6)
  let ptr = 0
  for (let i = 0; i < players.length; i++) {
    const p = players[i]
    if (i === keeperIdx) {
      coordsByPlayer.set(p.id, FIELD_COORDS[6])
    } else {
      coordsByPlayer.set(p.id, remainingCoords[ptr++] ?? FIELD_COORDS[i % FIELD_COORDS.length])
    }
  }

  const focused = players.find((p) => p.id === focusedId) ?? players[0]

  return (
    <section className="panel xi-field-card" aria-labelledby="xi-field-heading">
      <div className="spread">
        <div>
          <h2 id="xi-field-heading">Field &amp; batting placement</h2>
          <small className="muted">
            Interactive ground layout · Select any player pin or use the accessible batting order below
          </small>
        </div>
        <span className="pill">{players.length} plotted</span>
      </div>

      <div className="field-diagram-wrap">
        <div className="field-canvas">
          <svg viewBox="0 0 460 460" aria-hidden="true" className="field-svg">
            <circle cx="230" cy="230" r="218" className="field-turf" />
            <circle cx="230" cy="230" r="184" className="field-ring-band" />
            <circle cx="230" cy="230" r="144" className="field-ring-band is-alt" />
            <circle cx="230" cy="230" r="208" className="field-boundary" />
            <circle cx="230" cy="230" r="106" className="field-thirty-yard" />
            <rect x="215" y="180" width="30" height="100" rx="4" className="field-pitch" />
            <line x1="208" y1="194" x2="252" y2="194" className="field-crease" />
            <line x1="208" y1="266" x2="252" y2="266" className="field-crease" />
            <line x1="215" y1="186" x2="245" y2="186" className="field-crease" />
            <line x1="215" y1="274" x2="245" y2="274" className="field-crease" />
            <circle cx="226" cy="186" r="1.6" className="field-stump" />
            <circle cx="230" cy="186" r="1.6" className="field-stump" />
            <circle cx="234" cy="186" r="1.6" className="field-stump" />
            <circle cx="226" cy="274" r="1.6" className="field-stump" />
            <circle cx="230" cy="274" r="1.6" className="field-stump" />
            <circle cx="234" cy="274" r="1.6" className="field-stump" />
          </svg>

          {players.map((p) => {
            const coord = coordsByPlayer.get(p.id) ?? FIELD_COORDS[0]
            const isSelected = focused?.id === p.id
            const duty = p.duty ? roleTitle(p.duty) : roleTitle(p.role)
            return (
              <button
                key={p.id}
                type="button"
                className={'field-pin' + (isSelected ? ' is-active' : '') + (p.role === 'keeper' ? ' is-keeper' : '')}
                style={{ left: coord.x + '%', top: coord.y + '%' }}
                aria-pressed={isSelected}
                onClick={() => setFocusedId(p.id)}
              >
                <span className="pin-num">{p.position}</span>{' '}
                <span className="pin-name">{shortName(p.name)}</span>
                <span className="sr-only">
                  {' '}
                  — {p.name}, {duty}, {coord.zone}
                </span>
              </button>
            )
          })}
        </div>

        {focused && (
          <div className="field-focus-readout" role="status">
            <div>
              <strong>
                #{focused.position} {focused.name}
              </strong>
              <small>
                {roleTitle(focused.role)}
                {focused.duty ? ' · ' + roleTitle(focused.duty) : ''} · {fmt(focused.points)} pts
              </small>
              <small>{focused.form.summary}</small>
            </div>
            <button type="button" className="link" onClick={() => profile(focused.id)}>
              Open profile
            </button>
          </div>
        )}
      </div>
    </section>
  )
}

function SelectionRules({ plan, update }: Pick<Props, 'plan' | 'update'>) {
  const [pending, setPending] = useState<Partial<Plan>>({})
  function reset() {
    const { max_overseas, min_batters, min_bowlers, allow_unknown, reward_coverage, pitch } = defaults(
      plan.version,
      plan.team,
    )
    update({
      max_overseas,
      min_batters,
      min_bowlers,
      allow_unknown,
      reward_coverage,
      pitch,
      locked: [],
      excluded: [],
    })
  }
  return (
    <section className="panel xi-rules">
      <div className="spread">
        <h2>
          <SlidersHorizontal size={18} aria-hidden="true" /> Selection rules
        </h2>
        <button type="button" className="link" onClick={reset} aria-label="Reset XI rules and player choices">
          <RotateCcw size={14} aria-hidden="true" /> Reset
        </button>
      </div>
      <label className="xi-pitch">
        Pitch
        <select
          aria-label="Pitch"
          value={plan.pitch}
          onChange={(e) => update({ pitch: e.target.value as Plan['pitch'] })}
        >
          <option value="neutral">Neutral</option>
          <option value="flat">Flat</option>
          <option value="pace">Pace-friendly</option>
          <option value="spin">Spin-friendly</option>
        </select>
      </label>
      <div className="xi-limits">
        {limits.map(({ key, label, min, max }) => (
          <label key={key}>
            {label}
            <select
              aria-label={label}
              value={plan[key]}
              onChange={(e) => update({ [key]: Number(e.target.value) })}
            >
              {Array.from({ length: max - min + 1 }, (_, i) => (
                <option key={i}>{i + min}</option>
              ))}
            </select>
          </label>
        ))}
      </div>
      <label className="xi-check">
        <input
          type="checkbox"
          checked={pending.allow_unknown ?? plan.allow_unknown}
          disabled={Object.keys(pending).length > 0}
          onChange={(e) => {
            const delta = { allow_unknown: e.target.checked }
            setPending(delta)
            void update(delta).finally(() => setPending({}))
          }}
        />
        Allow unconfirmed availability
      </label>
      <Assistant plan={plan} topic="pitch" label="Explain pitch & conditions" />
      <p className="pretty-copy">
        Exactly 11 players, including a wicketkeeper. Overseas and role limits are planning assumptions.
      </p>
      <details>
        <summary>How selection works</summary>
        <p className="pretty-copy">
          All-rounders count for both disciplines. Keepers count as batters. Unavailable players always sit
          out.
        </p>
        <p className="pretty-copy">
          Each strategy maximizes its own points. Form uses recorded IPL, SMAT and men’s T20I results since
          2024. Unmeasured players carry no 35 or 50 fallback score. Batting adds 8 for batters and keepers.
          Bowling adds 8 for bowlers. Both add 4 for all-rounders. Balanced adds no role bonus.
        </p>
        <p className="pretty-copy">
          Recent economy below 9 can earn up to four extra points per four-over spell, with credit limited to
          20 overs. The score discounts small samples via empirical-Bayes shrinkage.
        </p>
        <p className="pretty-copy">
          Pitch conditions are hypothetical. Pace uses death economy, spin uses middle economy, and flat
          tracks reward powerplay scoring. Up to two observed openers lead the order, followed by average entry
          position or a role estimate.
        </p>
      </details>
    </section>
  )
}

function Comparison({ work, strategy, onStrategy }: Pick<Props, 'work' | 'strategy' | 'onStrategy'>) {
  const current = work.lineups[strategy].players
  return (
    <section className="panel xi-compare">
      <h2>Compare strategies</h2>
      <table>
        <thead>
          <tr>
            <th>Strategy</th>
            <th>Bat</th>
            <th>Bowl</th>
            <th>Keep</th>
          </tr>
        </thead>
        <tbody>
          {strategies.map((key) => {
            const lineup = work.lineups[key]
            return (
              <tr key={key} className={key === strategy ? 'xi-active' : ''}>
                <th scope="row">
                  <button
                    type="button"
                    className="link"
                    aria-pressed={key === strategy}
                    onClick={() => onStrategy(key)}
                    aria-label={'Show ' + titles[key] + ' selection'}
                  >
                    {titles[key]}
                  </button>
                </th>
                <td>{lineup.batters ?? '—'}</td>
                <td>{lineup.bowlers ?? '—'}</td>
                <td>{lineup.keepers ?? '—'}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
      {strategies
        .filter((key) => key !== strategy)
        .map((key) => {
          const alternative = work.lineups[key].players
          const incoming = alternative.filter((p) => !current.some((other) => other.id === p.id))
          const outgoing = current.filter((p) => !alternative.some((other) => other.id === p.id))
          return (
            <p key={key}>
              <strong>{titles[key]}</strong>
              {incoming.length
                ? ' brings in ' +
                  incoming.map((p) => p.name).join(', ') +
                  ' for ' +
                  outgoing.map((p) => p.name).join(', ') +
                  '.'
                : ' picks the same eleven.'}
            </p>
          )
        })}
    </section>
  )
}

function toggle(list: string[], id: string) {
  return list.includes(id) ? list.filter((value) => value !== id) : [...list, id]
}

export default function Eleven({ ctx, members, plan, work, update, profile, strategy, onStrategy }: Props) {
  const [viewMode, setViewMode] = useState<'field' | 'plan'>('field')
  const [swap, setSwap] = useState<string | null>(null)
  const [lastSwap, setLastSwap] = useState<{
    before: string[]
    after: string[]
    team: string
    version: string
  }>()
  const [explain, setExplain] = useState(false)

  const lineup = work.lineups[strategy]
  const selected = lineup.players.map((player) => player.id)
  const reserves = members.filter((player) => !selected.includes(player.id))
  const fullLock = plan.locked.length === 11
  const canUndo =
    fullLock &&
    lastSwap?.team === plan.team &&
    lastSwap.version === plan.version &&
    lastSwap.after.every((id) => plan.locked.includes(id)) &&
    lastSwap.before.every((id) => work.ids.includes(id) && !plan.excluded.includes(id))
  const canChoose = (p: Player) =>
    p.availability === 'available' || (plan.allow_unknown && p.availability === 'unknown')
  const replacements = reserves.filter((p) => canChoose(p) && !plan.excluded.includes(p.id))
  const report = work.report
  const bowlingGaps = Object.entries(report?.bowling?.gaps ?? {}).filter(([, n]) => n > 0)
  const vacantSlots = (report?.slots ?? []).filter((s) => !s.id || s.status === 'Vacant')

  const [recentInId, setRecentInId] = useState('')
  const [swapNote, setSwapNote] = useState('')

  useEffect(() => {
    if (!recentInId) return
    const timer = window.setTimeout(() => setRecentInId(''), 1500)
    return () => window.clearTimeout(timer)
  }, [recentInId])

  function change(delta: Partial<Plan>) {
    setSwap(null)
    setLastSwap(undefined)
    setSwapNote('')
    return update(delta)
  }

  function replace(outgoing: string, incoming: string) {
    if (!incoming) return
    const locked = selected.map((id) => (id === outgoing ? incoming : id))
    const inName = members.find((m) => m.id === incoming)?.name ?? 'New player'
    setLastSwap({ before: plan.locked, after: locked, team: plan.team, version: plan.version })
    setSwap(null)
    setRecentInId(incoming)
    setSwapNote(`${inName} takes guard in the XI — balance and overseas rules re-checked`)
    update({ locked })
  }

  function chooseStrategy(key: Strategy) {
    setSwap(null)
    onStrategy(key)
  }

  function identity(p: Player) {
    const specialty = p.department === 'pace' || p.department === 'spin' ? labels[p.department] : ''
    const role = [labels[p.role] ?? roleTitle(p.role), specialty].filter(Boolean).join(' · ')
    return (
      <div className="xi-person">
        <Portrait p={p} />
        <button type="button" className="link" onClick={() => profile(p.id)}>
          {p.name}
          {p.overseas && (
            <span title="Overseas" aria-label="Overseas" role="img">
              <Plane size={14} />
            </span>
          )}
        </button>
        <div>
          {role}
          {plan.bids.some((bid) => bid.id === p.id) && <span className="xi-sim"> · Simulated</span>}
        </div>
      </div>
    )
  }

  function alternate(p: Player) {
    if (strategy !== 'balanced') return null
    const job = work.cover.find((row) => row.id === p.id)
    if (!job) return null
    const reserve = members.find((m) => m.id === job.deputy)
    return (
      <div className="xi-deputy">
        {job.fallback}
        {reserve && (
          <>
            <small>{reserve.form.summary}</small>
            <small>
              {reserve.form.reason} ·{' '}
              {reserve.form.score == null ? 'No form score' : fmt(reserve.form.score) + ' form'}
            </small>
          </>
        )}
      </div>
    )
  }

  function controls(p: Player) {
    const locked = plan.locked.includes(p.id)
    const excluded = plan.excluded.includes(p.id)
    const lockLabel = (locked ? 'Unlock ' : 'Lock ') + p.name
    const excludeLabel = (excluded ? 'Allow ' : 'Exclude ') + p.name
    return (
      <div className="xi-actions">
        <button
          type="button"
          title={lockLabel}
          aria-label={lockLabel}
          aria-pressed={locked}
          disabled={!locked && !canChoose(p)}
          onClick={() =>
            change({ locked: toggle(plan.locked, p.id), excluded: plan.excluded.filter((id) => id !== p.id) })
          }
        >
          {locked ? <LockKeyhole size={16} /> : <LockKeyholeOpen size={16} />}
        </button>
        <button
          type="button"
          title={excludeLabel}
          aria-label={excludeLabel}
          aria-pressed={excluded}
          className="xi-exclude"
          onClick={() =>
            change({ excluded: toggle(plan.excluded, p.id), locked: plan.locked.filter((id) => id !== p.id) })
          }
        >
          <Ban size={16} />
        </button>
      </div>
    )
  }

  return (
    <div className="xi">
      <div className="xi-toolbar spread">
        <div className="row">
          <div className="xi-strategies" role="group" aria-label="Playing XI mode">
            <button type="button" aria-pressed={viewMode === 'field'} onClick={() => setViewMode('field')}>
              Smart XI &amp; Field
            </button>
            <button type="button" aria-pressed={viewMode === 'plan'} onClick={() => setViewMode('plan')}>
              Lineup &amp; 20-over plan
            </button>
          </div>
          {viewMode === 'field' && (
            <div className="xi-strategies" role="group" aria-label="Playing XI strategy">
              {strategies.map((key) => (
                <button
                  type="button"
                  key={key}
                  aria-pressed={key === strategy}
                  onClick={() => chooseStrategy(key)}
                >
                  {titles[key]}
                </button>
              ))}
            </div>
          )}
        </div>
        <div className="row">
          <span className="muted">
            {plan.locked.length} locked · {plan.excluded.length} excluded
          </span>
          {canUndo && (
            <button type="button" onClick={() => change({ locked: lastSwap.before })}>
              Undo swap
            </button>
          )}
          {plan.locked.length > 0 && (
            <button type="button" onClick={() => change({ locked: [] })}>
              Release all locks
            </button>
          )}
          {plan.excluded.length > 0 && (
            <button type="button" onClick={() => change({ excluded: [] })}>
              Clear exclusions
            </button>
          )}
        </div>
      </div>

      {(vacantSlots.length > 0 || bowlingGaps.length > 0) && viewMode === 'field' && (
        <div className="caution spread" role="status">
          <span>
            Role-strict lineup plan flags{' '}
            {vacantSlots.length > 0 ? `${vacantSlots.length} open batting roles` : ''}
            {vacantSlots.length > 0 && bowlingGaps.length > 0 ? ' and ' : ''}
            {bowlingGaps.length > 0
              ? bowlingGaps.map(([ph, n]) => `${n} ${ph} overs uncovered`).join(', ')
              : ''}
            .
          </span>
          <button type="button" className="link" onClick={() => setViewMode('plan')}>
            Inspect vacancies &amp; 20-over plan
          </button>
        </div>
      )}

      {viewMode === 'plan' ? (
        <LineupPlan ctx={ctx} onReviewBid={(id, role) => ctx.find(role ?? '', id)} />
      ) : (
        <div className="xi-layout">
          <div className="xi-primary stack">
            {lineup.feasible && <CricketFieldDiagram lineup={lineup} profile={profile} />}

            {lineup.feasible ? (
              <section className="panel xi-picks">
                <header className="spread">
                  <h2>{fullLock ? 'Locked XI' : 'Recommended batting order'}</h2>
                  <strong className="xi-total" aria-live="polite">
                    Team strength {fmt(lineup.objective)} · {strategy}
                  </strong>
                </header>
                <div className="xi-totals">
                  <span>
                    <b>{lineup.batters}</b> batting options
                  </span>
                  <span>
                    <b>{lineup.bowlers}</b> bowling options
                  </span>
                  <span>
                    <b>{lineup.keepers}</b> {lineup.keepers === 1 ? 'keeper' : 'keepers'}
                  </span>
                  <span>
                    <b>
                      {lineup.overseas}/{plan.max_overseas}
                    </b>{' '}
                    overseas
                  </span>
                </div>
                <small>All T20 competitions · 2024–26 · Accessible batting &amp; duty list</small>
                {lineup.weaknesses.length > 0 && (
                  <div className="xi-caution">
                    <CircleAlert size={16} aria-hidden="true" />
                    <span>{lineup.weaknesses.join(' · ')}</span>
                  </div>
                )}
                <div className="xi-legend spread">
                  <label className="xi-check">
                    <input type="checkbox" checked={explain} onChange={(e) => setExplain(e.target.checked)} />
                    Show form breakdown
                  </label>
                  <span>
                    <LockKeyholeOpen size={14} aria-hidden="true" /> Lock <Ban size={14} aria-hidden="true" />{' '}
                    Exclude <ArrowLeftRight size={14} aria-hidden="true" /> Swap
                  </span>
                </div>
                {swapNote && (
                  <p className="crease-banner" role="status">
                    {swapNote}
                  </p>
                )}
                <ol className="xi-order" aria-label="Accessible Playing XI batting order">
                  {lineup.players.map((p) => (
                    <li key={p.id} className={recentInId === p.id ? 'is-entering-crease' : undefined}>
                      <div className="xi-line">
                        <span className="xi-num">{p.position}</span>
                        {identity(p)}
                        <span className="xi-points" title={p.rationale}>
                          {fmt(p.points)}
                          <small> pts</small>
                        </span>
                        {controls(p)}
                        <button
                          type="button"
                          className="xi-swap"
                          aria-label={'Swap ' + p.name}
                          title={'Swap ' + p.name}
                          aria-expanded={swap === p.id}
                          onClick={() => setSwap(swap === p.id ? null : p.id)}
                        >
                          <ArrowLeftRight size={16} />
                        </button>
                      </div>
                      <div className="xi-form">
                        <b>{p.form.trust}</b> · {p.form.summary}
                        {explain && (
                          <div className="xi-reason">
                            {p.form.phase}
                            <br />
                            {p.form.reason}
                            <br />
                            {Object.entries(p.form.components)
                              .map(([k, v]) => k + ' ' + fmt(v, 2))
                              .join(' · ')}
                            <br />
                            {p.rationale}
                            {alternate(p)}
                          </div>
                        )}
                      </div>
                      {swap === p.id && (
                        <div className="xi-change">
                          {plan.locked.includes(p.id) && !fullLock ? (
                            <p>Unlock {p.name} to swap this player.</p>
                          ) : replacements.length === 0 ? (
                            <p>No eligible replacements. Check availability and exclusions.</p>
                          ) : (
                            <>
                              <p>
                                Choose a replacement to lock this eleven. The optimizer checks every constraint.
                              </p>
                              <select
                                aria-label={'Replacement for ' + p.name}
                                value=""
                                onChange={(e) => replace(p.id, e.target.value)}
                              >
                                <option value="">Choose replacement</option>
                                {replacements.map((r) => (
                                  <option key={r.id} value={r.id}>
                                    {r.name} · {labels[r.role] ?? roleTitle(r.role)}
                                    {r.overseas ? ' · Overseas' : ''}
                                  </option>
                                ))}
                              </select>
                            </>
                          )}
                          <button type="button" onClick={() => setSwap(null)}>
                            Cancel
                          </button>
                        </div>
                      )}
                    </li>
                  ))}
                </ol>
              </section>
            ) : (
              <section className="panel xi-error" role="alert">
                <h2>
                  <CircleAlert size={20} aria-hidden="true" /> No feasible XI
                </h2>
                <p>{lineup.reason}</p>
                <p>Review your player choices below or adjust the selection rules.</p>
                {fullLock && (
                  <button type="button" onClick={() => change({ locked: [] })}>
                    Recalculate without locks
                  </button>
                )}
              </section>
            )}
          </div>

          <div className="xi-settings">
            <SelectionRules plan={plan} update={change} />
            {lineup.feasible && <Comparison work={work} strategy={strategy} onStrategy={chooseStrategy} />}
            {report && (
              <section className="panel overs" aria-labelledby="xi-bowling-summary">
                <div className="spread">
                  <h2 id="xi-bowling-summary">20-over bowling split</h2>
                  <b className={'pill ' + (report.bowling.total < 20 ? 'amber' : '')}>
                    {report.bowling.total} / 20 ov
                  </b>
                </div>
                <div className="scroll" tabIndex={0} role="region" aria-label="Playing XI 20-over bowling plan">
                  <table>
                    <thead>
                      <tr>
                        <th>Bowler</th>
                        <th>PP</th>
                        <th>Mid</th>
                        <th>Death</th>
                        <th>Tot</th>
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
                {bowlingGaps.length > 0 && (
                  <p className="caution">
                    {bowlingGaps.map(([ph, n]) => roleTitle(ph) + ' · ' + n + ' overs uncovered').join(' / ')}
                  </p>
                )}
              </section>
            )}
          </div>

          <section className="panel xi-bench">
            <h2>
              {lineup.feasible ? 'Reserves' : 'Squad choices'} ({reserves.length})
            </h2>
            {reserves.length === 0 && <p>All squad members are in the XI.</p>}
            <ul>
              {reserves.map((p) => (
                <li key={p.id} className="xi-line">
                  {identity(p)}
                  <span className="xi-status">
                    {plan.excluded.includes(p.id)
                      ? 'Excluded'
                      : plan.locked.includes(p.id)
                        ? 'Locked'
                        : p.availability === 'unknown'
                          ? 'Unconfirmed'
                          : p.availability}
                  </span>
                  {controls(p)}
                  <small className="xi-signal">
                    {p.form.trust} · {p.form.summary}
                  </small>
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}
    </div>
  )
}
