import { AlertTriangle, CheckCircle2, HelpCircle, Scale, ShieldAlert } from 'lucide-react'
import { date, lakh, roleTitle, ruleLabel, type Plan } from './domain'
import type { TeamReport } from './planTypes'
import type { Player } from './types'
import { Assistant } from './Assistant'

interface Props {
  plan: Plan
  report: TeamReport
  players: Map<string, Player>
  activeNeed?: string
  onSelectNeed?: (needId: string, role: string) => void
  onReviewNeed?: (role: string, candidateId?: string) => void
}

function RuleBadge({ rule }: { rule: string }) {
  const label = ruleLabel(rule)
  const isJudgment = label === 'Judgment, not data'
  const isLost = label === 'Lost role'
  return (
    <span className={'pill rule-pill ' + (isJudgment ? 'amber' : isLost ? 'is-lost' : '')}>
      {isJudgment && <HelpCircle size={12} aria-hidden="true" />}
      {isLost && <ShieldAlert size={12} aria-hidden="true" />}
      {label}
    </span>
  )
}

export function TeamGapReport({ plan, report, players, activeNeed, onSelectNeed, onReviewNeed }: Props) {
  const needs = [...(report.needs ?? [])].sort((a, b) => a.priority - b.priority)
  const validation = report.validation
  const readinessEntries = Object.entries(report.readiness ?? {})

  return (
    <section className="panel gap-report" aria-labelledby="gap-report-heading">
      <div className="spread gap-report-head">
        <div>
          <h2 id="gap-report-heading">Team Gap Report &amp; Analyst Validation</h2>
          <small>
            Computed from squad roster, role evidence and purse rules
            {report.cutoff ? ' · Cutoff ' + date(report.cutoff) : ''}
            {report.scoring_version ? ' · ' + report.scoring_version : ''}
          </small>
        </div>
        {validation && (
          <span
            className={'pill validation-pill ' + (validation.conflicts.length > 0 ? 'amber' : '')}
            title="Computed needs matched against owner analyst reference"
          >
            <Scale size={14} aria-hidden="true" />
            Validation overlap {validation.hits} / {validation.total}
          </span>
        )}
      </div>

      <div className="gap-report-grid">
        <div className="gap-needs-col">
          <div className="spread">
            <h3>Computed squad needs ({needs.length})</h3>
            {activeNeed && onSelectNeed && (
              <button type="button" className="link" onClick={() => onSelectNeed('', '')}>
                Show all needs
              </button>
            )}
          </div>

          {!needs.length ? (
            <p className="muted pretty-copy">
              No critical role gaps identified in this squad under current availability and budget rules.
            </p>
          ) : (
            <ul className="need-list">
              {needs.map((need) => {
                const targetPlayer = need.player ? players.get(need.player) : undefined
                const selected = activeNeed === need.id
                const unfundable = need.fundable === false
                return (
                  <li key={need.id} className={'need-item' + (selected ? ' is-selected' : '')}>
                    <div className="spread need-top">
                      <div className="row need-title-row">
                        <span className="priority-tag">P{need.priority}</span>
                        <strong>
                          {roleTitle(need.role)}
                          {need.quantity > 1 ? ` × ${need.quantity}` : ''}
                        </strong>
                        {need.origin && need.origin !== 'any' && (
                          <span className="pill origin-pill">{roleTitle(need.origin)}</span>
                        )}
                        <RuleBadge rule={need.rule} />
                      </div>
                      <span className={'pill fund-pill ' + (unfundable ? 'amber' : '')}>
                        {unfundable ? (
                          <>
                            <AlertTriangle size={12} aria-hidden="true" /> Purse tight
                          </>
                        ) : (
                          <>
                            <CheckCircle2 size={12} aria-hidden="true" /> Fundable
                          </>
                        )}
                      </span>
                    </div>

                    {targetPlayer && (
                      <small className="need-target">
                        Linked player · <b>{targetPlayer.name}</b>
                      </small>
                    )}

                    <p className="pretty-copy need-reason">{need.reason}</p>
                    {need.evidence && <small className="muted">{need.evidence}</small>}

                    <div className="spread need-actions">
                      <div className="row">
                        {onSelectNeed && (
                          <button
                            type="button"
                            className="compact-btn"
                            aria-pressed={selected}
                            onClick={() => onSelectNeed(selected ? '' : need.id, selected ? '' : need.role)}
                          >
                            {selected ? 'Showing all' : `Filter targets (${need.candidates.length})`}
                          </button>
                        )}
                        {onReviewNeed && (
                          <button
                            type="button"
                            className="link"
                            onClick={() => onReviewNeed(need.role, need.candidates[0])}
                          >
                            Review in auction
                          </button>
                        )}
                      </div>
                    </div>
                    <Assistant plan={plan} topic="need" subject={need.id} label="Explain need" />
                  </li>
                )
              })}
            </ul>
          )}
        </div>

        <div className="gap-validation-col">
          <h3>Analyst reference &amp; validation</h3>
          {validation ? (
            <div className="validation-box">
              <div className="analyst-context">
                <p className="pretty-copy">
                  <strong>Analyst core:</strong>{' '}
                  {Array.isArray(validation.analyst.core)
                    ? validation.analyst.core.join(', ')
                    : validation.analyst.core || '—'}
                </p>
                <p className="pretty-copy">
                  <strong>Analyst weaknesses:</strong>{' '}
                  {Array.isArray(validation.analyst.weaknesses)
                    ? validation.analyst.weaknesses.join(', ')
                    : validation.analyst.weaknesses || '—'}
                </p>
                {validation.analyst.notes && (
                  <small className="pretty-copy">
                    <strong>Notes:</strong>{' '}
                    {Array.isArray(validation.analyst.notes)
                      ? validation.analyst.notes.join(' · ')
                      : validation.analyst.notes}
                  </small>
                )}
                <small className="analyst-meta">
                  Reference purse {lakh(validation.analyst.purse)} · Slots{' '}
                  {validation.analyst.slots.join('–')} · Overseas {validation.analyst.overseas.join('–')}
                </small>
              </div>

              {validation.conflicts.length > 0 && (
                <div className="caution validation-conflicts" role="note" aria-label="Validation conflicts">
                  <strong>Conflicts &amp; discrepancies ({validation.conflicts.length})</strong>
                  {validation.conflicts.map((conflict) => (
                    <p key={conflict}>{conflict}</p>
                  ))}
                </div>
              )}

              <details className="validation-breakdown">
                <summary>
                  Rule breakdown ({validation.matches.length} matched · {validation.computed_only.length} extra ·{' '}
                  {validation.analyst_only.length} analyst-only)
                </summary>
                <div className="validation-metrics">
                  <div>
                    <small>Matches ({validation.matches.length})</small>
                    {validation.matches.length ? (
                      <ul>
                        {validation.matches.map((m) => (
                          <li key={m.label}>
                            <span>{m.label}</span>
                            <small>{m.computed.join(', ')}</small>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="muted">No direct overlaps recorded.</p>
                    )}
                  </div>

                  <div>
                    <small>Extra from squad data ({validation.computed_only.length})</small>
                    {validation.computed_only.length ? (
                      <ul>
                        {validation.computed_only.map((item) => (
                          <li key={item}>{item}</li>
                        ))}
                      </ul>
                    ) : (
                      <p className="muted">None.</p>
                    )}
                  </div>

                  <div>
                    <small>Analyst notes only ({validation.analyst_only.length})</small>
                    {validation.analyst_only.length ? (
                      <ul>
                        {validation.analyst_only.map((item) => (
                          <li key={item.label}>
                            {item.label} <span className="pill">{ruleLabel(item.rule)}</span>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="muted">None.</p>
                    )}
                  </div>

                  <div>
                    <small>Judgment rules ({validation.method_check.length})</small>
                    {validation.method_check.length ? (
                      <ul>
                        {validation.method_check.map((item) => (
                          <li key={item.label}>
                            {item.label} <span className="pill amber">{ruleLabel(item.rule)}</span>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="muted">No judgment-only items.</p>
                    )}
                  </div>
                </div>
              </details>
            </div>
          ) : (
            <p className="muted pretty-copy">
              Analyst reference validation is unavailable for this view. Computed needs above still govern
              lineup planning and auction targets.
            </p>
          )}
        </div>
      </div>

      {readinessEntries.length > 0 && (
        <details className="readiness-audit">
          <summary>Squad role readiness matrix ({readinessEntries.length} players evaluated)</summary>
          <div className="scroll" tabIndex={0} role="region" aria-label="Squad role readiness">
            <table>
              <thead>
                <tr>
                  <th>Player</th>
                  <th>Ready roles</th>
                  <th>Backup roles</th>
                  <th>Notes</th>
                </tr>
              </thead>
              <tbody>
                {readinessEntries.map(([pid, rolesMap]) => {
                  const p = players.get(pid)
                  const entries = Object.entries(rolesMap)
                  const ready = entries
                    .filter(([, cap]) => cap.status === 'Ready')
                    .map(([r]) => roleTitle(r))
                  const backup = entries
                    .filter(([, cap]) => cap.status === 'Backup')
                    .map(([r]) => roleTitle(r))
                  const primaryEntry =
                    entries.find(([, cap]) => cap.status === 'Ready' || cap.status === 'Backup')?.[1] ??
                    entries[0]?.[1]
                  const sampleReason = primaryEntry?.evidence || primaryEntry?.reason
                  const extraMeta = [
                    primaryEntry?.sample_size != null ? `${primaryEntry.sample_size} balls/inn` : '',
                    primaryEntry?.uncertainty ?? '',
                  ]
                    .filter(Boolean)
                    .join(' · ')
                  return (
                    <tr key={pid}>
                      <th scope="row">{p?.name ?? pid}</th>
                      <td>{ready.join(', ') || '—'}</td>
                      <td>{backup.join(', ') || '—'}</td>
                      <td className="readiness-note">
                        {sampleReason || '—'}
                        {extraMeta && <small>{extraMeta}</small>}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </section>
  )
}
