import { useEffect, useState } from 'react'
import {
  ArrowRight,
  ChevronRight,
  Gavel,
  UsersRound,
  Wallet,
  Armchair,
  ScanSearch,
  ArrowUpDown,
  CalendarDays,
  TrendingUp,
} from 'lucide-react'
import { Badge, Identity, type WorkspaceProps } from './shared'
import { api, fmt, money, date, lakh, normalizeConfidence, roleTitle, type Franchise } from './domain'
import type { StrengthReport } from './planTypes'

const orders: Record<string, (a: Franchise, b: Franchise) => number> = {
  Purse: (a, b) => b.purse - a.purse,
  'Open slots': (a, b) => a.size - b.size,
  'Squad score': (a, b) => (b.analysis.score ?? -1) - (a.analysis.score ?? -1),
  Name: (a, b) => a.name.localeCompare(b.name),
}

export function Overview({ ctx, openTeam }: { ctx: WorkspaceProps; openTeam: (code: string) => void }) {
  const { season, work, go, profile, plan } = ctx
  const [order, setOrder] = useState('Purse')
  const teams = [...season.teams].sort(orders[order])
  const max = Math.max(...teams.map((t) => t.purse), 1)
  const slots = teams.reduce((sum, t) => sum + 25 - t.size, 0)
  const facts = [
    { label: 'Players tracked', value: season.players.length, icon: UsersRound },
    { label: 'Auction shortlist', value: season.listed, icon: Gavel },
    { label: 'Combined purse', value: money(season.total_purse), icon: Wallet },
    { label: 'Open slots', value: slots, icon: Armchair },
  ]
  const people = new Map(season.players.map((p) => [p.id, p]))
  const report = work.report
  const prospects = (report?.recommendations ?? []).slice(0, 5)
  const [strength, setStrength] = useState<StrengthReport>()
  const [strengthTab, setStrengthTab] = useState<'teams' | 'prospects'>('teams')

  useEffect(() => {
    let active = true
    api<StrengthReport>('prediction/strength?' + new URLSearchParams({ version: plan.version }))
      .then((res) => {
        if (active) setStrength(res)
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [plan.version])

  return (
    <div className="overview">
      <section className="hero">
        <h1>
          The Intelligence
          <br />
          Behind Every <em>XI.</em>
        </h1>
        <p className="pretty-copy">
          AI-powered player scouting, auction strategy and squad intelligence.
        </p>
        <div className="row">
          <button type="button" className="primary" onClick={() => go('plan')}>
            Build team plan <ArrowRight size={17} aria-hidden="true" />
          </button>
          <button type="button" onClick={() => go('players')}>
            Explore prospects
          </button>
        </div>
      </section>

      <section className="fact-line" aria-label="Snapshot totals">
        {facts.map(({ label, value, icon: Icon }) => (
          <div key={label}>
            <span className="fact-icon" aria-hidden="true">
              <Icon size={21} />
            </span>
            <div>
              <small>{label}</small>
              <strong>{value}</strong>
            </div>
          </div>
        ))}
      </section>

      <div className="dashboard-grid">
        <section className="panel board">
          <header className="spread">
            <h2>Franchise overview</h2>
            <label className="sort">
              <ArrowUpDown size={15} aria-hidden="true" />
              <select
                value={order}
                aria-label="Sort franchises by"
                onChange={(e) => setOrder(e.target.value)}
              >
                {Object.keys(orders).map((k) => (
                  <option key={k}>{k}</option>
                ))}
              </select>
            </label>
          </header>
          <div className="scroll" tabIndex={0} role="region" aria-label="Franchise purse and slots">
            <table>
              <thead>
                <tr>
                  <th>Franchise</th>
                  <th>Purse left</th>
                  <th>Squad</th>
                  <th>Open slots</th>
                  <th aria-label="Open squad" />
                </tr>
              </thead>
              <tbody>
                {teams.map((t) => (
                  <tr key={t.code} onClick={() => openTeam(t.code)}>
                    <td>
                      <button type="button" className="link">
                        <Badge code={t.code} />
                        {t.name}
                      </button>
                    </td>
                    <td>
                      <div className="purse-bar" title={t.name + ' · ' + money(t.purse)}>
                        {money(t.purse)}
                        <span>
                          <i style={{ width: (100 * t.purse) / max + '%' }} />
                        </span>
                      </div>
                    </td>
                    <td>
                      {t.size}
                      <span className="muted"> / 25</span>
                    </td>
                    <td>{25 - t.size}</td>
                    <td>
                      <ChevronRight size={16} aria-hidden="true" />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <footer className="row">
            <CalendarDays size={15} aria-hidden="true" />
            {season.phase} · {date(season.effective)} · Snapshot totals
          </footer>
        </section>

        <section className="panel radar">
          <div className="spread">
            <h2>{plan.team} shortlist</h2>
            <ScanSearch size={20} aria-hidden="true" />
          </div>
          <p className="muted">
            {report?.needs.length ?? 0} priority gaps · Unified team plan
          </p>
          {prospects.map((rec) => {
            const p = people.get(rec.id)
            if (!p) return null
            return (
              <div className="ranked" key={rec.id}>
                <Identity
                  p={p}
                  profile={profile}
                  detail={`${roleTitle(rec.role)} · ${normalizeConfidence(rec.confidence)}`}
                />
                <strong title="Reserve price">{lakh(rec.reserve || p.base)}</strong>
              </div>
            )
          })}
          {!prospects.length && (
            <p className="muted">
              No eligible auction targets qualify within current purse and overseas limits.
            </p>
          )}
          <button type="button" className="link" onClick={() => go('plan')}>
            See full team plan <ArrowRight size={16} aria-hidden="true" />
          </button>
        </section>
      </div>

      {strength && (
        <section className="panel ridge-strength" aria-labelledby="ridge-strength-heading">
          <div className="spread">
            <div>
              <h2 id="ridge-strength-heading">
                <TrendingUp size={18} aria-hidden="true" /> Pre-auction Runs-Above-Par model
              </h2>
              <small className="muted">
                Measures how each 15 Dec 2026 squad&apos;s Best 11 compares in runs per match vs IPL par ·{' '}
                {strength.model}
              </small>
            </div>
            <div className="segmented is-compact" role="group" aria-label="Prediction model view">
              <button
                type="button"
                aria-pressed={strengthTab === 'teams'}
                onClick={() => setStrengthTab('teams')}
              >
                Squad rankings
              </button>
              <button
                type="button"
                aria-pressed={strengthTab === 'prospects'}
                onClick={() => setStrengthTab('prospects')}
              >
                Top auction impact
              </button>
            </div>
          </div>

          {strengthTab === 'teams' ? (
            <div className="scroll" tabIndex={0} role="region" aria-label="Pre-auction squad power table">
              <table>
                <thead>
                  <tr>
                    <th>#</th>
                    <th>Team</th>
                    <th>Net / match</th>
                    <th>Batting</th>
                    <th>Bowling</th>
                    <th>Biggest contributors</th>
                  </tr>
                </thead>
                <tbody>
                  {strength.teams.map((row, idx) => (
                    <tr key={row.code} onClick={() => openTeam(row.code)}>
                      <td>{idx + 1}</td>
                      <td>
                        <button type="button" className="link">
                          <Badge code={row.code} />
                          {row.name}
                        </button>
                      </td>
                      <td>
                        <span className={'pill runs-pill ' + (row.total >= 0 ? 'is-plus' : 'is-minus')}>
                          {row.total >= 0 ? '+' : ''}
                          {fmt(row.total)}
                        </span>
                      </td>
                      <td>
                        {row.batting >= 0 ? '+' : ''}
                        {fmt(row.batting)}
                      </td>
                      <td>
                        {row.bowling >= 0 ? '+' : ''}
                        {fmt(row.bowling)}
                      </td>
                      <td>{row.top_contributors.map((c) => `${c.name} (${c.runs_added >= 0 ? '+' : ''}${fmt(c.runs_added)})`).join(', ')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="scroll" tabIndex={0} role="region" aria-label="Top auction impact targets">
              <table>
                <thead>
                  <tr>
                    <th>#</th>
                    <th>Shortlisted player</th>
                    <th>Net runs / match</th>
                    <th>Bat / 100b</th>
                    <th>Bowl saved / 100b</th>
                    <th>Reserve</th>
                  </tr>
                </thead>
                <tbody>
                  {strength.top_prospects.map((row, idx) => {
                    const p = people.get(row.id)
                    return (
                      <tr key={row.id} onClick={() => profile(row.id)}>
                        <td>{idx + 1}</td>
                        <td>
                          {p ? (
                            <Identity
                              p={p}
                              profile={profile}
                              detail={`${roleTitle(row.role)} · ${row.overseas ? 'Overseas' : 'India'}`}
                            />
                          ) : (
                            row.name
                          )}
                        </td>
                        <td>
                          <span className={'pill runs-pill ' + (row.match_runs_added >= 0 ? 'is-plus' : 'is-minus')}>
                            {row.match_runs_added >= 0 ? '+' : ''}
                            {fmt(row.match_runs_added)}
                          </span>
                        </td>
                        <td>{row.bat_per_100 == null ? '—' : (row.bat_per_100 >= 0 ? '+' : '') + fmt(row.bat_per_100)}</td>
                        <td>{row.bowl_per_100 == null ? '—' : (row.bowl_per_100 >= 0 ? '+' : '') + fmt(row.bowl_per_100)}</td>
                        <td>{lakh(row.base)}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}

          <p className="muted ridge-footnote pretty-copy">
            <small>
              Held-out 2025–26 check: Bowling Ridge RMSE {fmt(strength.validation.bowling_rmse, 2)} (beats
              baseline {fmt(strength.validation.bowling_baseline_rmse, 2)}); Batting Ridge RMSE{' '}
              {fmt(strength.validation.batting_rmse, 2)} (vs baseline{' '}
              {fmt(strength.validation.batting_baseline_rmse, 2)}). {strength.disclaimer}
            </small>
          </p>
        </section>
      )}
    </div>
  )
}
