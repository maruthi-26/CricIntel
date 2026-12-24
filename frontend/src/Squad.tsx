import { useState } from 'react'
import { ArrowRight, ClipboardList, Gavel, UsersRound } from 'lucide-react'
import { Brief, Gaps, Identity, ScoreboardNumber, removeBids, type WorkspaceProps } from './shared'
import { fmt, labels, lakh, money, normalizeConfidence, roleTitle } from './domain'

export function Balance({ ctx }: { ctx: WorkspaceProps }) {
  const {
    work: { before, after },
  } = ctx
  const entries = [
    ['Players', before.count, after.count],
    ['Overseas', before.overseas, after.overseas],
    ['Measured form', before.rated, after.rated],
    ['Squad score', before.score, after.score],
  ] as const
  return (
    <div className="balance">
      <h2>Squad balance</h2>
      <table>
        <thead>
          <tr>
            <th>Measure</th>
            <th>Official</th>
            <th>Sandbox</th>
          </tr>
        </thead>
        <tbody>
          {entries.map(([key, start, end], i) => (
            <tr key={key}>
              <td>{key}</td>
              <td>{fmt(start, i < 3 ? 0 : 1)}</td>
              <td>
                <strong>
                  <ScoreboardNumber value={end ?? '—'} formatted={fmt(end, i < 3 ? 0 : 1)} />
                </strong>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted pretty-copy">
        {after.rated} of {after.count} have measured form across the 2024–26 T20 window. Unmeasured squad
        members stay excluded from mean scores.
      </p>
    </div>
  )
}

export function SquadPage({ ctx }: { ctx: WorkspaceProps }) {
  const { plan, work, season, go, find, members, profile, update } = ctx
  const [focus, setFocus] = useState('')
  const [expanded, setExpanded] = useState(false)
  const people = new Map(season.players.map((p) => [p.id, p]))
  const chosen = work.after.departments.find((d) => d.key === focus)
  const visible = members.filter((p) => !chosen || chosen.ids.includes(p.id))
  const recommendations = work.report?.recommendations ?? []

  return (
    <>
      <Brief
        title="Squad intelligence"
        ctx={ctx}
        actions={
          <>
            <button type="button" onClick={() => go('plan')}>
              <ClipboardList size={16} aria-hidden="true" />
              Team plan
            </button>
            <button type="button" className="primary" onClick={() => go('auction')}>
              <Gavel size={16} aria-hidden="true" />
              Auction room
            </button>
          </>
        }
      />
      <Gaps ctx={ctx} />

      <div className="dashboard-grid">
        <section className="panel">
          <h2>Where cover matters</h2>
          <p className="muted pretty-copy">
            A starter’s recent form and the strength of the next available in-house option determine these
            priorities.
          </p>
          {(expanded ? work.cover : work.cover.slice(0, 4)).map((j) => {
            const p = members.find((m) => m.id === j.id)!
            return (
              <div className="cover-line" key={j.id}>
                <div className="spread">
                  <Identity p={p} profile={profile} detail={j.place + ' · ' + j.job} />
                  <button
                    type="button"
                    className="link"
                    aria-label={'Review cover for ' + p.name}
                    onClick={() => find('', '', { player: j.id })}
                  >
                    Review cover <ArrowRight size={14} aria-hidden="true" />
                  </button>
                </div>
                <p className="pretty-copy">{p.form.summary}</p>
                <small>{j.fallback}</small>
              </div>
            )
          })}
          {work.cover.length > 4 && (
            <button type="button" className="link" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
              {expanded ? 'Show top four' : 'Show all ' + work.cover.length + ' cover options'}
            </button>
          )}
          {!work.cover.length && <p>No available players in this scenario.</p>}
        </section>

        <div className="stack">
          <section className="panel">
            <Balance ctx={ctx} />
            <h2>Form by role</h2>
            <small>Choose a role to filter the squad. A dash means no measured form.</small>
            <div className="role-form">
              {work.after.departments.map((d) => (
                <button
                  type="button"
                  key={d.key}
                  aria-pressed={focus === d.key}
                  onClick={() => setFocus(focus === d.key ? '' : d.key)}
                >
                  {labels[d.key] ?? roleTitle(d.key)} <strong>{fmt(d.strength)}</strong>
                </button>
              ))}
            </div>
            <button type="button" className="primary" onClick={() => go('eleven')}>
              <UsersRound size={17} aria-hidden="true" />
              Build Playing XI
            </button>
          </section>

          <section className="panel">
            <div className="spread">
              <h2>Shared auction shortlist</h2>
              <button type="button" className="link" onClick={() => go('plan')}>
                Full plan <ArrowRight size={14} aria-hidden="true" />
              </button>
            </div>
            {recommendations.length > 0 ? (
              recommendations.slice(0, 4).map((rec) => {
                const p = people.get(rec.id)
                if (!p) return null
                return (
                  <div className="ranked" key={rec.id}>
                    <Identity
                      p={p}
                      profile={profile}
                      detail={`${roleTitle(rec.role)} · ${normalizeConfidence(rec.confidence)} · ${lakh(rec.reserve)}`}
                    />
                    <button type="button" className="link" onClick={() => find(rec.role, rec.id)}>
                      Review bid <ArrowRight size={14} aria-hidden="true" />
                    </button>
                  </div>
                )
              })
            ) : (
              <p className="muted">No priority auction recommendations active for this squad.</p>
            )}
          </section>
        </div>
      </div>

      <section className="panel roster">
        <div className="spread">
          <h2>
            {chosen ? labels[focus] ?? roleTitle(focus) : 'Squad'} · {visible.length}
          </h2>
          {chosen && (
            <button type="button" onClick={() => setFocus('')}>
              Show full squad
            </button>
          )}
        </div>
        <div className="scroll" tabIndex={0} role="region" aria-label="Squad members">
          <table>
            <thead>
              <tr>
                <th>Player</th>
                <th>Recent form and match phase</th>
                <th>Membership</th>
                <th>Evidence</th>
                <th>Form</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((p) => {
                const bid = plan.bids.find((b) => b.id === p.id)
                return (
                  <tr key={p.id}>
                    <td>
                      <Identity p={p} profile={profile} />
                    </td>
                    <td className="form-results">
                      {p.form.summary}
                      <small>{p.form.phase}</small>
                    </td>
                    <td>
                      {bid ? (
                        <>
                          <span className="pill amber">Simulated · {money(bid.amount)}</span>{' '}
                          <button type="button" className="link" onClick={() => update(removeBids(plan, [p.id]))}>
                            Remove
                          </button>
                        </>
                      ) : (
                        p.status
                      )}
                    </td>
                    <td className="form-results">
                      <b>{p.form.trust}</b>
                      <small>{p.form.reason}</small>
                      <small>Availability · {p.availability}</small>
                    </td>
                    <td>{fmt(p.form.score)}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        {!visible.length && (
          <p>
            No available players cover this department.{' '}
            <button type="button" className="link" onClick={() => find(focus)}>
              Find candidates
            </button>
          </p>
        )}
      </section>
    </>
  )
}
