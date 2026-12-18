import '@fontsource-variable/inter/index.css'
import '@fontsource-variable/manrope/index.css'
import './style.css'
import './team.css'
import './cricket-theme.css'
import { useState, useEffect, useRef, type CSSProperties, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import {
  LayoutDashboard,
  UserRoundSearch,
  GitCompareArrows,
  ScanSearch,
  UsersRound,
  Gavel,
  Shirt,
  Database,
  Sigma,
  CalendarDays,
  Menu,
  Search,
  ClipboardList,
  ArrowRight,
  Archive,
  Trophy,
  Check,
  type LucideIcon,
} from 'lucide-react'
import {
  api,
  defaults,
  evidence,
  stamp,
  date,
  teamColors,
  type Page,
  type Plan,
  type Strategy,
  type AuctionReview,
  type Work,
  type Season,
  type Catalog,
} from './domain'
import type { ManagerData } from './planTypes'
import type { Player, Similar } from './types'
import { Players, Discover, PlayerProfile, Compare, type ScoutProps } from './Scout'
import { SquadPage } from './Squad'
import { Auction } from './Auction'
import { Overview } from './Overview'
import { TeamPlan, defaultFocus, type Focus } from './TeamPlan'
import { Brief, Modal, Identity, Badge, type WorkspaceProps } from './shared'
import { AIStatusPill, useAIStatus } from './Assistant'
import Eleven from './Eleven'
import MathMode from './MathMode'
import Sources from './Sources'

const menu: Record<Page, [string, LucideIcon]> = {
  overview: ['Overview', LayoutDashboard],
  players: ['Player intelligence', UserRoundSearch],
  compare: ['Compare players', GitCompareArrows],
  discover: ['Hidden talent', ScanSearch],
  squad: ['Squad intelligence', UsersRound],
  auction: ['Auction room', Gavel],
  eleven: ['Playing XI', Shirt],
  plan: ['Team plan', ClipboardList],
  data: ['Data sources', Database],
}

const groups: [string, Page[]][] = [
  ['', ['overview']],
  ['Scouting', ['players', 'compare', 'discover']],
  ['Team strategy', ['plan', 'squad', 'eleven', 'auction']],
]

type Popup = 'profile' | 'math' | 'scenarios' | 'search' | 'navigation' | null

interface State {
  plan: Plan
  work: Work
  season: Season
  catalog: Catalog
}

function PendingBall() {
  return (
    <svg className="pending-ball" width="38" height="20" viewBox="0 0 38 20" fill="none" aria-hidden="true">
      <path d="M3 16c9-13 21-13 30-1" stroke="currentColor" strokeOpacity="0.45" strokeWidth="1.4" strokeDasharray="2.5 2.5" />
      <path d="M32 18V9m3 9V9" stroke="currentColor" strokeOpacity="0.7" strokeWidth="1.5" strokeLinecap="round" />
      <circle className="ball-dot" cx="8" cy="11" r="3.4" fill="#e5b95c" />
    </svg>
  )
}

function SearchBox({
  people,
  profile,
  all,
}: {
  people: Player[]
  profile: (id: string) => void
  all: (query: string) => void
}) {
  const [text, setText] = useState('')
  const hits = people.filter((p) => p.name.toLowerCase().includes(text.toLowerCase().trim()))
  return (
    <>
      <h2>Find a player</h2>
      <form
        className="row quick"
        onSubmit={(e) => {
          e.preventDefault()
          all(text)
        }}
      >
        <input
          autoFocus
          type="search"
          aria-label="Search all players"
          placeholder="Search all players (retained, traded, auction prospects)"
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <button type="submit" className="primary">
          Explore {hits.length} <ArrowRight size={16} aria-hidden="true" />
        </button>
      </form>
      {hits.slice(0, 8).map((p) => (
        <div key={p.id} className="ranked">
          <Identity p={p} profile={profile} />
          <span>{p.team || p.status}</span>
        </div>
      ))}
      {!hits.length && <p>No matching players. Try a shorter name.</p>}
    </>
  )
}

function App() {
  const [state, setState] = useState<State>()
  const [manager, setManager] = useState<ManagerData>()
  const [page, setPage] = useState<Page>('overview')
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')
  const [popup, setPopup] = useState<Popup>(null)
  const [selection, setSelection] = useState('')
  const [scouting, setScouting] = useState<{ competition: Plan['competition']; window: Plan['window'] }>({
    competition: 'ALL',
    window: 'recent',
  })
  const [results, setResults] = useState<{ key: string; data: Season }>()
  const { status: aiStatus, refresh: refreshAI } = useAIStatus()

  const scoutingKey = state ? evidence({ version: state.plan.version, ...scouting }) : ''
  const teamKey = state ? evidence(state.plan) : ''
  const inScouting = ['players', 'discover', 'compare'].includes(page)
  const showScout = inScouting || popup === 'profile' || popup === 'math'
  const needsScout = showScout && scoutingKey !== teamKey && scoutingKey !== results?.key

  useEffect(() => {
    if (!needsScout) return
    let active = true
    api<Season>('season?' + scoutingKey)
      .then((data) => {
        if (active) setResults({ key: scoutingKey, data })
      })
      .catch((e) => {
        if (active) {
          setError(e.message)
          setScouting({ competition: 'ALL', window: 'recent' })
        }
      })
    return () => {
      active = false
    }
  }, [needsScout, scoutingKey])

  const [peers, setPeers] = useState<Similar[]>([])
  const [query, setQuery] = useState('')
  const [comparison, setComparison] = useState<string[]>([])
  const [lot, setLot] = useState('')
  const [review, setReview] = useState<AuctionReview>()
  const [planFocus, setPlanFocus] = useState<Focus>(defaultFocus)
  const [department, setDepartment] = useState('')
  const [auctionKey, setAuctionKey] = useState(0)
  const [strategy, setStrategy] = useState<Strategy>('balanced')
  const [saved, setSaved] = useState('')
  const request = useRef(0)
  const drafts = useRef(new Map<string, Plan>())
  const main = useRef<HTMLElement>(null)

  const key = (plan: Plan) => plan.version + '-' + plan.team

  const navigate = (next: Page) => {
    setPage(next)
    setPopup(null)
    window.scrollTo(0, 0)
    requestAnimationFrame(() => main.current?.focus({ preventScroll: true }))
  }

  async function load(next?: Plan, destination?: Page, forceReload = false) {
    const token = ++request.current
    setBusy(true)
    setError('')
    setSaved('')
    try {
      const catalog = forceReload || !state?.catalog ? await api<Catalog>('catalog') : state.catalog
      const plan: Plan = {
        ...(next ?? defaults(catalog.current, 'RCB')),
        competition: 'ALL',
        window: 'recent',
        reward_coverage: false,
        targets: {},
      }
      const same = !forceReload && state && evidence(state.plan) === evidence(plan)
      const [season, work, mgr] = await Promise.all([
        same ? state.season : api<Season>('season?' + evidence(plan)),
        api<Work>('workspace', plan),
        forceReload || !manager
          ? api<ManagerData>('manager?' + new URLSearchParams({ version: plan.version })).catch(() => undefined)
          : Promise.resolve(manager),
      ])
      if (request.current !== token) return
      const switched = state && key(state.plan) !== key(plan)
      if (switched || state?.plan.bids !== plan.bids) setReview(undefined)
      if (switched) {
        setStrategy('balanced')
        setComparison([])
        setPlanFocus(defaultFocus)
        setDepartment('')
        setLot('')
        setSelection('')
        setAuctionKey((v) => v + 1)
      }
      if (forceReload) setResults(undefined)
      if (mgr) setManager(mgr)
      drafts.current.set(key(plan), plan)
      setState({ plan, work, season, catalog })
      if (destination) navigate(destination)
    } catch (e) {
      if (request.current === token) setError(e instanceof Error ? e.message : 'Could not load local data.')
    } finally {
      if (request.current === token) setBusy(false)
    }
  }

  useEffect(() => {
    void load()
  }, [])

  useEffect(() => {
    function press(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        if (!popup) setPopup('search')
      }
    }
    window.addEventListener('keydown', press)
    return () => window.removeEventListener('keydown', press)
  }, [popup])

  useEffect(() => {
    if (popup !== 'profile' || !state) return
    let current = true
    setPeers([])
    api<Similar[]>('similar/' + selection + '?' + scoutingKey)
      .then((items) => {
        if (current) setPeers(items)
      })
      .catch((e) => {
        if (current) setError(e.message)
      })
    return () => {
      current = false
    }
  }, [popup, selection, state, scoutingKey])

  if (!state) {
    return (
      <main className="startup">
        <img src="/mark.svg" width={50} alt="" />
        <h1>CricIntel</h1>
        {error ? (
          <>
            <p role="alert">Could not open the local workspace. {error}</p>
            <button type="button" onClick={() => load()}>
              Retry
            </button>
          </>
        ) : (
          <p role="status">Preparing historical evidence…</p>
        )}
      </main>
    )
  }

  const { season, work, plan, catalog } = state
  const byId = new Map(season.players.map((p) => [p.id, p]))
  const members = work.ids.map((id) => byId.get(id)!).filter(Boolean)
  const eligiblePick = work.lineups[strategy].players.find((p) => p.rating != null)
  const scoutSeason = results?.key === scoutingKey ? results.data : season
  const scouted = new Map(scoutSeason.players.map((p) => [p.id, p]))
  const selected =
    scouted.get(selection) ?? scouted.get(eligiblePick?.id ?? members[0]?.id) ?? scoutSeason.players[0]
  const compare = comparison.map((id) => scouted.get(id)).filter((p): p is Player => !!p)

  const update = (delta: Partial<Plan>) => load({ ...plan, ...delta })
  const fixed = !inScouting

  // Only show U-19 or Vijay Hazare competition options when backend reports reviewed imports exist.
  const importedComps = new Set<string>([
    ...(catalog.available_competitions ?? []),
    ...(manager?.available_competitions ?? []),
    ...Object.keys(catalog.history.competitions ?? {}),
    ...(manager?.imports?.map((i) => i.kind.toUpperCase()) ?? []),
  ])
  const hasU19 = importedComps.has('U19') || importedComps.has('U-19')
  const hasVH = importedComps.has('VH') || importedComps.has('VIJAY_HAZARE') || importedComps.has('VHT')
  const hasStateT20 = importedComps.has('STATE_T20') || importedComps.has('STATE-T20')
  const hasFC = importedComps.has('FC') || importedComps.has('FIRST_CLASS')

  function change(code: string, version: string, next?: Page) {
    const initial = defaults(version, code)
    const draft = drafts.current.get(key(initial)) ?? initial
    void load({ ...draft, competition: plan.competition, window: plan.window }, next)
  }

  function go(next: Page) {
    navigate(next)
  }

  function startAuction(role: string, id = '', context?: AuctionReview) {
    setReview(context)
    setDepartment(role)
    setLot(id)
    setAuctionKey((v) => v + 1)
    go('auction')
  }

  function profile(id: string) {
    setSelection(id)
    setPopup('profile')
  }

  function math(id: string) {
    setSelection(id)
    setPopup('math')
  }

  const ctx: WorkspaceProps = { season, work, plan, members, go, profile, find: startAuction, update }

  const evidenceTools = (
    <>
      <label>
        Evidence
        <select
          value={scouting.competition}
          aria-label="Evidence"
          onChange={(e) => setScouting({ ...scouting, competition: e.target.value as Plan['competition'] })}
        >
          <option value="ALL">All competitions</option>
          <option value="IPL">IPL</option>
          <option value="SMAT">SMAT · Domestic</option>
          <option value="T20I">Men’s T20I</option>
          {hasStateT20 && <option value="STATE_T20">State T20</option>}
          {hasU19 && <option value="U19">U-19</option>}
          {hasVH && <option value="VH">Vijay Hazare</option>}
          {hasFC && <option value="FC">First-Class</option>}
        </select>
      </label>
      <select
        aria-label="Performance window"
        value={scouting.window}
        onChange={(e) => setScouting({ ...scouting, window: e.target.value as Plan['window'] })}
      >
        <option value="recent">2024–26</option>
        <option value="2024-25">2024–25</option>
        <option value="career">Career</option>
      </select>
    </>
  )

  const scout: ScoutProps = {
    plan,
    evidenceTools,
    bought: plan.bids.map((b) => b.id),
    players: scoutSeason.players,
    selected,
    compare,
    setCompare: setComparison,
    profile,
    go,
    math,
    bid: (id) => (plan.bids.some((b) => b.id === id) ? go('squad') : startAuction('', id)),
    similar: peers,
    models: scoutSeason.math,
    talents: scoutSeason.talents,
    query,
    setQuery,
  }

  const close = () => setPopup(null)
  const scenarios = () => {
    setSaved('')
    setPopup('scenarios')
  }

  async function save(title: string) {
    setBusy(true)
    setError('')
    try {
      await api('scenarios', { title, plan })
      const nextCatalog = await api<Catalog>('catalog')
      setState((previous) => (previous ? { ...previous, catalog: nextCatalog } : previous))
      setSaved(title)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function restore(id: number) {
    setBusy(true)
    try {
      const restored = await api<Plan>('scenarios/' + id)
      await load(restored, 'auction')
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  function navItem(item: Page) {
    const [name, Icon] = menu[item]
    return (
      <button type="button" key={item} onClick={() => go(item)} aria-current={page === item ? 'page' : undefined}>
        <Icon size={19} aria-hidden="true" />
        {name}
        {item === 'compare' && compare.length > 0 && <b className="pill">{compare.length}</b>}
      </button>
    )
  }

  const navigation = (
    <>
      <button type="button" className="brand" onClick={() => go('overview')}>
        <img src="/mark.svg" alt="" />
        CricIntel
      </button>
      <nav aria-label="Main">
        {groups.map(([group, items]) => (
          <div key={group}>
            {group && <div className="group-label">{group}</div>}
            {items.map(navItem)}
          </div>
        ))}
      </nav>
      <div className="nav-end">
        <button
          type="button"
          onClick={() =>
            math(
              page === 'compare'
                ? compare[0]?.id || selected.id
                : page === 'auction'
                  ? lot || selected.id
                  : selected.id,
            )
          }
        >
          <Sigma size={19} aria-hidden="true" />
          Math mode
        </button>
        {navItem('data')}
        <div className="edition">
          <CalendarDays size={17} aria-hidden="true" />
          <div>
            <b>{date(season.effective)}</b>
            <small>{season.phase} snapshot</small>
          </div>
        </div>
      </div>
    </>
  )

  const warning = error && (
    <div className="caution spread" role="alert">
      {error}
      <button type="button" onClick={() => setError('')}>
        Dismiss
      </button>
    </div>
  )

  const heading = page === 'overview' ? 'Season overview' : menu[page][0]
  const palette = teamColors[plan.team] ?? { primary: '#086648', secondary: '#113e32' }
  const mainStyle = {
    '--team-primary': palette.primary,
    '--team-secondary': palette.secondary,
  } as CSSProperties

  let content: ReactNode
  switch (page) {
    case 'overview':
      content = <Overview ctx={ctx} openTeam={(code) => change(code, plan.version, 'plan')} />
      break
    case 'players':
      content = <Players {...scout} />
      break
    case 'compare':
      content = <Compare {...scout} />
      break
    case 'discover':
      content = <Discover {...scout} />
      break
    case 'squad':
      content = <SquadPage key={key(plan)} ctx={ctx} />
      break
    case 'auction':
      content = (
        <Auction
          key={auctionKey}
          ctx={ctx}
          filter={department}
          selectFilter={setDepartment}
          lot={lot}
          choose={setLot}
          review={review}
          clearReview={() => setReview(undefined)}
          compare={comparison}
          setCompare={setComparison}
          math={math}
          scenarios={scenarios}
          busy={busy}
        />
      )
      break
    case 'eleven':
      content = (
        <>
          <Brief
            title="Smart Playing XI"
            ctx={ctx}
            actions={
              <button type="button" onClick={scenarios}>
                <Archive size={16} aria-hidden="true" />
                Scenarios
              </button>
            }
          />
          <Eleven
            key={key(plan)}
            ctx={ctx}
            members={members}
            plan={plan}
            work={work}
            update={update}
            profile={profile}
            strategy={strategy}
            onStrategy={setStrategy}
          />
        </>
      )
      break
    case 'plan':
      content = (
        <TeamPlan
          key={key(plan)}
          historyVersion={catalog.history.version}
          digest={catalog.versions.find((v) => v.version === plan.version)?.digest ?? ''}
          options={planFocus}
          setOptions={setPlanFocus}
          ctx={ctx}
          onBuzzUpdated={() => void load(plan, undefined, true)}
          compare={(ids) => {
            setComparison(ids)
            go('compare')
          }}
        />
      )
      break
    case 'data':
      content = (
        <Sources
          season={season}
          catalog={catalog}
          plan={plan}
          profile={profile}
          onImported={() => {
            refreshAI()
            void load(plan, undefined, true)
          }}
          onManagerLoaded={setManager}
        />
      )
      break
  }

  return (
    <>
      <a href="#main" className="skip">
        Skip to content
      </a>
      <aside className="sidebar">{navigation}</aside>
      <div className="body">
        <header className="topbar">
          <button type="button" aria-label="Open menu" className="mobile" onClick={() => setPopup('navigation')}>
            <Menu size={19} />
          </button>
          <div className="breadcrumb">
            <Trophy size={16} aria-hidden="true" />
            <b>IPL 2027</b>
            <span>/</span>
            {heading}
          </div>
          <AIStatusPill status={aiStatus} />
          <button
            type="button"
            className="searchbox"
            aria-keyshortcuts="Control+k Meta+k"
            onClick={() => setPopup('search')}
          >
            <Search size={16} aria-hidden="true" />
            <span>Search players</span> <kbd>Ctrl K</kbd>
          </button>
          <label className="team-select">
            <Badge code={plan.team} />
            <select
              value={plan.team}
              aria-label="Select franchise"
              onChange={(e) => change(e.target.value, plan.version)}
            >
              {season.teams.map((t) => (
                <option key={t.code} value={t.code}>
                  {t.name}
                </option>
              ))}
            </select>
          </label>
        </header>

        <main
          tabIndex={-1}
          ref={main}
          id="main"
          data-page={page}
          data-team={plan.team}
          style={mainStyle}
          aria-busy={busy || needsScout}
        >
          {busy && (
            <div className="pending" role="status">
              <PendingBall />
              <span>Updating…</span>
            </div>
          )}
          {!popup && warning}
          {!fixed && (
            <div className="filters row">
              {inScouting && evidenceTools}
              <button type="button" className="link" onClick={() => go('plan')}>
                <ClipboardList size={16} aria-hidden="true" />
                Team plan
              </button>
            </div>
          )}
          {inScouting && scouting.competition === 'ALL' && (
            <small className="sources-note">
              IPL · SMAT · Men’s T20I
              {hasStateT20 ? ' · State T20' : ''}
              {hasU19 ? ' · U-19' : ''}
              {hasVH ? ' · Vijay Hazare' : ''}
              {hasFC ? ' · First-Class' : ''}.{' '}
              {!hasU19 && !hasVH
                ? 'U-19 and Vijay Hazare data not imported. '
                : !hasU19
                  ? 'U-19 data not imported. '
                  : !hasVH
                    ? 'Vijay Hazare data not imported. '
                    : ''}
              Ratings use one competition per player.
            </small>
          )}
          {needsScout && inScouting ? <p role="status">Loading scouting records…</p> : content}
          <footer className="foot">
            Historical data from{' '}
            <a href="https://cricsheet.org/" target="_blank" rel="noreferrer">
              Cricsheet
            </a>{' '}
            under{' '}
            <a href="https://opendatacommons.org/licenses/by/1.0/" target="_blank" rel="noreferrer">
              ODC-By 1.0
            </a>{' '}
            · Independent classroom project
          </footer>
        </main>
      </div>

      {popup && (
        <Modal key={popup + selection} name={popup === 'profile' ? selected.name : popup} close={close}>
          {warning}
          {popup === 'navigation' && <div className="drawer">{navigation}</div>}
          {popup === 'profile' && (
            <>
              {needsScout && <p role="status">Updating scouting records…</p>}
              <PlayerProfile {...scout} />
              <small className="reference">
                Decision date {date(season.effective)} ·{' '}
                <a href={season.sources[selected.source]?.url} target="_blank" rel="noreferrer">
                  {season.sources[selected.source]?.title}
                </a>
              </small>
            </>
          )}
          {popup === 'math' && (
            <>
              <div className="math-heading">
                {plan.team} · {selected.competition} ·{' '}
                {scouting.window === 'recent'
                  ? '2024–26'
                  : scouting.window === '2024-25'
                    ? '2024–25'
                    : 'Career'}{' '}
                · {date(season.effective)}
              </div>
              <MathMode
                player={selected}
                model={scoutSeason.math[selected.pool]}
                team={work.after}
                xi={work.lineups[strategy]}
                basket={work.basket}
              />
            </>
          )}
          {popup === 'search' && (
            <SearchBox
              people={season.players}
              profile={profile}
              all={(text) => {
                setQuery(text)
                go('players')
              }}
            />
          )}
          {popup === 'scenarios' && (
            <>
              <h2>Saved scenarios</h2>
              <p>
                {plan.team} · {plan.bids.length} simulated purchases · {date(season.effective)}
              </p>
              <form
                className="row quick"
                onSubmit={(e) => {
                  e.preventDefault()
                  void save(String(new FormData(e.currentTarget).get('title')).trim())
                }}
              >
                <input
                  autoFocus
                  name="title"
                  aria-label="Scenario name"
                  placeholder="Scenario name"
                  maxLength={64}
                  required
                  pattern=".*\S.*"
                />
                <button type="submit" className="primary" disabled={busy}>
                  Save locally
                </button>
              </form>
              {saved && (
                <p role="status" className="row">
                  <Check size={16} />
                  Saved {saved}
                </p>
              )}
              {catalog.scenarios.map((s) => (
                <div key={s.id} className="ranked">
                  <div>
                    <strong>{s.title}</strong>
                    <small>
                      {s.team} · {stamp(s.saved)}
                    </small>
                  </div>
                  <button type="button" disabled={busy} onClick={() => restore(s.id)}>
                    Load
                  </button>
                </div>
              ))}
            </>
          )}
        </Modal>
      )}
    </>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
