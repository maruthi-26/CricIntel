import { photos } from './Portrait'
import { ExternalLink, CalendarDays } from 'lucide-react'
import { date, stamp, money, type Season, type Catalog, type Plan } from './domain'
import type { ManagerData } from './planTypes'
import { DataManager } from './DataManager'

export default function Sources({
  season,
  catalog,
  plan,
  profile,
  onImported,
  onManagerLoaded,
}: {
  season: Season
  catalog: Catalog
  plan: Plan
  profile: (id: string) => void
  onImported: () => void
  onManagerLoaded?: (info: ManagerData) => void
}) {
  const { history } = catalog
  const players = season.players
  const version = catalog.versions.find((s) => s.version === season.version) ?? catalog.versions[0]
  const unknown = players.filter((p) => !p.cricsheet)
  const stale = Date.now() - Date.parse(season.retrieved_at) > 86400000 || season.version !== catalog.current
  const statuses = [
    'Retained',
    'Traded',
    'Shortlisted',
    'Removed',
    'Withdrawn',
    'Disputed',
    'Replacement',
    'Registered',
  ]

  return (
    <div className="stack sources">
      <header className="spread page-title">
        <div>
          <h1>Data sources</h1>
          <small className="muted">
            Read-only pre-auction evidence cutoff, checksums, coverage and reviewed imports
          </small>
        </div>
        <span className="pill">
          <CalendarDays size={14} aria-hidden="true" /> Decision date · {date(season.effective)}
        </span>
      </header>

      <section className="panel">
        <div className="spread">
          <h2>IPL 2027 · {season.phase}</h2>
          <span className={'pill ' + (stale ? 'amber' : '')}>
            {stale ? 'Dated snapshot' : 'Current snapshot'}
          </span>
        </div>
        <p className="pretty-copy">
          Read-only decision date <strong>{date(season.effective)}</strong> · Source check{' '}
          {stamp(season.retrieved_at)} · Local publication {stamp(version.published)}
        </p>
        <p className="pretty-copy">
          {season.teams.length} teams · {players.filter((p) => p.team).length} squad members ·{' '}
          {money(season.total_purse)} remaining · {season.listed} shortlisted in this edition.
        </p>
        <div className="row">
          {statuses.map((status) => {
            const count = players.filter((p) => p.status === status).length
            return count ? (
              <span key={status} className="pill">
                {status} · {count}
              </span>
            ) : null
          })}
        </div>
        <p className="pretty-copy">
          The registration notice reports 1,220 names. Individual identities outside the published lists are
          unavailable. Removed and retained records stay excluded from auction scouting tables while remaining
          searchable from team views and Ctrl+K.
        </p>
        <details>
          <summary>Version and audit metadata</summary>
          <p>
            Active edition {version.version} · SHA-256 <code>{version.digest}</code>
          </p>
          {catalog.versions.length > 1 && (
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    <th>Version</th>
                    <th>Effective</th>
                    <th>Published</th>
                    <th>SHA-256</th>
                  </tr>
                </thead>
                <tbody>
                  {catalog.versions.map((v) => (
                    <tr key={v.version}>
                      <td>{v.version}</td>
                      <td>{date(v.effective)}</td>
                      <td>{stamp(v.published)}</td>
                      <td>
                        <code>{v.digest.slice(0, 16)}…</code>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </details>
      </section>

      <DataManager plan={plan} onImported={onImported} onLoaded={onManagerLoaded} />

      <div className="dashboard-grid">
        <section className="panel">
          <h2>Evidence coverage</h2>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Archive</th>
                  <th>Matches</th>
                  <th>From</th>
                  <th>Through</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(history.competitions).map(([c, s]) => (
                  <tr key={c}>
                    <td>{c}</td>
                    <td>{s.matches}</td>
                    <td>{date(s.start)}</td>
                    <td>{date(s.end)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="pretty-copy">
            Last historical publication {stamp(history.published_at)}. Team planning uses all available IPL,
            SMAT and men’s T20I matches through {date(season.effective)}.
          </p>
          <p className="pretty-copy">
            SMAT has incomplete earlier seasons and Cricsheet withholds some T20Is. Two matches with
            conflicting identifiers were excluded. Twelve auction appearance totals differ from the career
            archive; profiles separate career totals from recent form.
          </p>
          <p className="pretty-copy">
            Player profiles link to reviewed sources for hand, bowling style and listed role. Unknown
            availability stays provisional. The 2025–27 regulations retain the Impact Player rule; the Playing XI
            models eleven starters with configurable overseas assumptions.
          </p>
          <details>
            <summary>Cricsheet checksums</summary>
            <p>{history.version}</p>
            {history.sources.map((s) => (
              <p key={s.url}>
                <a href={s.url}>{s.url}</a>
                <br />
                {s.sha256} · {stamp(s.retrieved_at)}
              </p>
            ))}
          </details>
        </section>

        <section className="panel">
          <h2>Coverage by player</h2>
          {[
            ['Cricsheet links', players.length - unknown.length],
            [plan.competition + ' stats', players.filter((p) => p.stats).length],
            ['Rated', players.filter((p) => p.rating != null).length],
            ['Licensed portraits', players.filter((p) => photos[p.id]).length],
          ].map(([label, count]) => (
            <div className="ranked" key={label}>
              <span>{label}</span>
              <b>
                {count} / {players.length}
              </b>
            </div>
          ))}
          <p className="pretty-copy">
            Initials indicate a missing licensed portrait. Missing observations appear as a dash. Ratings use{' '}
            {season.scoring}.
          </p>
          <details>
            <summary>{unknown.length} unresolved identities</summary>
            {unknown.map((p) => (
              <button type="button" key={p.id} className="link" onClick={() => profile(p.id)}>
                {p.name}
              </button>
            ))}
          </details>
        </section>
      </div>

      <section className="panel">
        <h2>Roster references</h2>
        {Object.entries(season.sources).map(([k, s]) => (
          <div className="spread source" key={k}>
            <a target="_blank" rel="noreferrer" href={s.url}>
              {s.title} <ExternalLink size={13} aria-hidden="true" />
            </a>
            <small>
              {k} · {s.quality} · {date(s.date)}
            </small>
          </div>
        ))}
      </section>

      <section className="panel">
        <h2>Local import log</h2>
        {catalog.runs.map((r, i) => (
          <p key={i}>
            {stamp(r.at)} · {r.result} · {r.detail}
          </p>
        ))}
      </section>
    </div>
  )
}
