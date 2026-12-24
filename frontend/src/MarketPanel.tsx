import { AlertTriangle, CheckCircle2, ExternalLink, Scale, Sparkles, Wallet } from 'lucide-react'
import { date, lakh, money, roleTitle, ruleLabel } from './domain'
import type { Market, Need, Recommendation, TeamReport } from './planTypes'
import type { Player } from './types'
import { Badge, Identity, ScoreboardNumber } from './shared'

export function AffordabilityBadge({ status }: { status?: string | null }) {
  const clean = (status || '').trim()
  const lower = clean.toLowerCase()
  if (lower === 'cannot afford' || lower === 'unaffordable' || lower === 'over budget') {
    return (
      <span className="pill afford-pill is-blocked">
        <AlertTriangle size={12} aria-hidden="true" /> Cannot afford
      </span>
    )
  }
  if (lower === 'stretch') {
    return (
      <span className="pill afford-pill amber">
        <Scale size={12} aria-hidden="true" /> Stretch
      </span>
    )
  }
  return (
    <span className="pill afford-pill is-fit">
      <CheckCircle2 size={12} aria-hidden="true" /> {clean || 'Fits'}
    </span>
  )
}

export function MarketBuzzNote({ buzz }: { buzz?: Recommendation['market_buzz'] }) {
  if (!buzz) return null
  const s = (buzz.sentiment || 'mixed').toLowerCase()
  const pillClass = s === 'positive' ? 'is-positive' : s === 'negative' ? 'is-caution' : 'is-mixed'
  const label = s === 'positive' ? 'Positive buzz' : s === 'negative' ? 'Form caution' : 'Mixed buzz'
  const modeLabel = buzz.mode === 'gemini' ? 'AI-generated' : 'Local summary'
  return (
    <div className="buzz-card" aria-label="Market buzz summary">
      <div className="spread">
        <span className="row">
          <span className={'pill buzz-pill ' + pillClass}>
            <Sparkles size={12} aria-hidden="true" /> Market buzz · {label}
          </span>
          <span className="pill ai-chip">{modeLabel}</span>
        </span>
        {buzz.updated && <small className="muted">Updated {date(buzz.updated.slice(0, 10))}</small>}
      </div>
      <p className="pretty-copy">{buzz.note}</p>
      {!!buzz.sources?.length && (
        <div className="row buzz-sources">
          {buzz.sources.map((src) => (
            <a key={src.url + src.date} href={src.url} target="_blank" rel="noreferrer">
              {src.title} ({date(src.date)}) <ExternalLink size={11} aria-hidden="true" />
            </a>
          ))}
        </div>
      )}
    </div>
  )
}

export function CandidateMarketCard({
  player,
  market,
  players,
  compact = false,
  onSelectCandidate,
  onProfile,
}: {
  player: Player
  market?: Market
  players: Map<string, Player>
  compact?: boolean
  onSelectCandidate?: (id: string) => void
  onProfile?: (id: string) => void
}) {
  if (!market) {
    return (
      <div className="market-card is-empty">
        <small className="muted">
          Reserve {lakh(player.base)} · Market pricing &amp; rival demand metadata apply to priority Team Plan
          targets.
        </small>
      </div>
    )
  }

  const reserve = player.base ?? market.minimum_reserve
  const hasRange =
    market.low != null &&
    market.high != null &&
    market.comparable_count >= 3 &&
    !/reserve only/i.test(market.method || '')

  return (
    <div
      className={'market-card' + (compact ? ' is-compact' : '')}
      aria-label={'Market intelligence for ' + player.name}
    >
      <div className="spread market-card-head">
        <span className="market-title">Market pricing &amp; rival demand</span>
        <AffordabilityBadge status={market.status} />
      </div>

      <dl className="market-metrics">
        <div>
          <dt>Reserve price</dt>
          <dd>{lakh(reserve)}</dd>
        </div>
        <div>
          <dt>Likely price range</dt>
          <dd>
            {hasRange ? (
              `${lakh(market.low)} – ${lakh(market.high)}`
            ) : (
              <span className="reserve-only">Reserve-only ({lakh(reserve)})</span>
            )}
          </dd>
        </div>
        <div>
          <dt>Walk-away price</dt>
          <dd className="walk-away-cell">
            <ScoreboardNumber value={market.walk_away} formatted={lakh(market.walk_away)} />
          </dd>
        </div>
      </dl>

      <small className="muted market-basis">
        {hasRange
          ? `${market.comparable_count} comparable 2026 sales (${market.method})`
          : `Reserve-only notice: ${market.method || 'fewer than 3 historical comparables'}`}
        {` · Holds ${lakh(market.minimum_reserve)} for remaining minimum squad slots`}
      </small>

      <div className="market-interest-split">
        <div>
          <small className="interest-label">Modeled interest (other 9 teams)</small>
          {market.modeled.length > 0 ? (
            <div className="row rival-badges">
              {market.modeled.map((code) => (
                <Badge key={code} code={code} />
              ))}
            </div>
          ) : (
            <small className="muted">No rival priority need modeled at this price</small>
          )}
        </div>

        <div>
          <small className="interest-label">Reported interest</small>
          {market.reported.length > 0 ? (
            <ul className="reported-list">
              {market.reported.map((note, idx) => (
                <li key={idx}>
                  {note.team && <Badge code={note.team} />}
                  <span>{note.text}</span>
                  <small>
                    {note.date}
                    {note.url && (
                      <>
                        {' · '}
                        <a href={note.url} target="_blank" rel="noreferrer">
                          Source <ExternalLink size={11} aria-hidden="true" />
                        </a>
                      </>
                    )}
                  </small>
                </li>
              ))}
            </ul>
          ) : (
            <small className="muted">No verified reported interest on record</small>
          )}
        </div>
      </div>

      {!compact && market.news.length > 0 && (
        <div className="market-news">
          <small className="interest-label">Recent reports</small>
          <ul className="reported-list">
            {market.news.slice(0, 3).map((item, idx) => (
              <li key={idx}>
                <span>{item.text}</span>
                <small>
                  {item.date}
                  {item.sentiment ? ' · ' + item.sentiment : ''}
                  {item.url && (
                    <>
                      {' · '}
                      <a href={item.url} target="_blank" rel="noreferrer">
                        Source <ExternalLink size={11} aria-hidden="true" />
                      </a>
                    </>
                  )}
                </small>
              </li>
            ))}
          </ul>
        </div>
      )}

      {market.next.length > 0 && (
        <div className="market-alternatives">
          <small className="interest-label">If outbid · next-best alternatives</small>
          <div className="row">
            {market.next.map((altId) => {
              const alt = players.get(altId)
              if (!alt) return null
              return (
                <button
                  key={altId}
                  type="button"
                  className="alt-pill"
                  onClick={() => (onSelectCandidate ? onSelectCandidate(altId) : onProfile?.(altId))}
                >
                  {alt.name} · {lakh(alt.base)}
                </button>
              )
            })}
          </div>
        </div>
      )}
    </div>
  )
}

export function PortfolioBudgetPlan({
  portfolio,
  needs = [],
  players,
  onSelectCandidate,
  onProfile,
}: {
  portfolio?: TeamReport['portfolio']
  needs?: Need[]
  players: Map<string, Player>
  onSelectCandidate?: (id: string) => void
  onProfile?: (id: string) => void
}) {
  if (!portfolio) return null
  const needMap = new Map(needs.map((n) => [n.id, n]))
  return (
    <section className="panel portfolio-plan" aria-labelledby="portfolio-heading">
      <div className="spread">
        <h2 id="portfolio-heading">
          <Wallet size={18} aria-hidden="true" /> Multi-target portfolio budget plan
        </h2>
        <span className="pill">Total {money(portfolio.total)}</span>
      </div>
      <p className="muted pretty-copy">
        Feasible combination of priority additions respecting squad slots, overseas cap and{' '}
        {lakh(portfolio.minimum_reserve)} reserved for remaining minimum squad seats.
      </p>

      {portfolio.players.length > 0 ? (
        <>
          <div className="portfolio-rows">
            {portfolio.players.map((entry) => {
              const p = players.get(entry.id)
              if (!p) return null
              const need = needMap.get(entry.need)
              const needLabel = need ? `${roleTitle(need.role)} · ${ruleLabel(need.rule)}` : roleTitle(entry.need)
              return (
                <div key={entry.id} className="ranked">
                  <Identity
                    p={p}
                    profile={(id) => (onSelectCandidate ? onSelectCandidate(id) : onProfile?.(id))}
                    detail={needLabel}
                  />
                  <b>{lakh(entry.amount)}</b>
                </div>
              )
            })}
          </div>
          <div className="spread portfolio-summary">
            <span>
              Planned spend <strong>{money(portfolio.total)}</strong>
            </span>
            <span>
              Remaining after plan <strong>{money(portfolio.remaining)}</strong>
            </span>
          </div>
        </>
      ) : (
        <p className="caution">
          No multi-target package fits within the remaining purse after holding{' '}
          {lakh(portfolio.minimum_reserve)} for mandatory squad seats.
        </p>
      )}
    </section>
  )
}
