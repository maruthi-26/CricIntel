import type { Player } from './types'
import { date, fmt } from './domain'

export function CareerEvidence({ player }: { player: Player }) {
  const s = player.career_stats
  return (
    <section className="career-evidence" aria-label={'Career and recent performance of ' + player.name}>
      <div className="evidence-block">
        <h3>Career record</h3>
        {s ? (
          <>
            <small>
              {date(s.start)} – {date(s.end)} · {s.matches} matches
            </small>
            <dl className="career-figures">
              {Object.entries({
                Runs: s.runs,
                'Batting average': fmt(s.average),
                'Strike rate': fmt(s.strike_rate),
                Wickets: s.wickets,
                Economy: fmt(s.economy, 2),
                'Bowling average': fmt(s.bowl_average),
              }).map(([k, v]) => (
                <div key={k}>
                  <dt>{k}</dt>
                  <dd>{v ?? '—'}</dd>
                </div>
              ))}
            </dl>
            <small>
              {Object.entries(s.competitions ?? { [s.competition]: s.matches })
                .map(([k, n]) => k + ' · ' + n)
                .join(' / ')}{' '}
              · Reviewed archive
            </small>
          </>
        ) : (
          <p className="muted pretty-copy">Career totals unavailable in the reviewed archive.</p>
        )}
      </div>

      <div className="evidence-block">
        <h3>Recent form</h3>
        <p className="pretty-copy">{player.form.summary}</p>
        <small>{player.form.reason}</small>
        {player.form.phase && <p className="pretty-copy">{player.form.phase}</p>}
      </div>
    </section>
  )
}
