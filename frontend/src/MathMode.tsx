import { ChevronDown } from 'lucide-react'
import type { ReactNode } from 'react'
import type { Basket, Lineup, Model, Player, Squad } from './types'
import './math.css'

type Props = {
  player: Player
  model: Model | undefined
  team: Squad
  xi: Lineup
  basket: Basket
}

function num(value?: number | null, digits = 2) {
  if (value == null) return '—'
  if (value !== 0 && Math.abs(value) < 0.5 * 10 ** -digits) return value.toExponential(1)
  return value.toFixed(digits)
}

function percent(value?: number | null) {
  return value == null ? '—' : num(100 * value, 1) + '%'
}

function vector(items?: number[] | null) {
  return items?.length ? '[' + items.map((value) => num(value, 3)).join(', ') + ']' : '—'
}

function label(key: string) {
  const names: Record<string, string> = {
    opener: 'Openers',
    top: 'Top order',
    middle: 'Middle order',
    finisher: 'Finishers',
    keeper: 'Wicketkeepers',
    allrounder: 'All-rounders',
    pace: 'Pace',
    spin: 'Spin',
  }
  return names[key] ?? key
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <details>
      <summary>
        {title}
        <ChevronDown aria-hidden size={18} />
      </summary>
      <div className="math-copy">{children}</div>
    </details>
  )
}

function Grid({ caption, headings, rows }: { caption: string; headings: string[]; rows: ReactNode[][] }) {
  return (
    <div className="math-scroll" role="region" aria-label={caption} tabIndex={0}>
      <table aria-label={caption}>
        <thead>
          <tr>
            {headings.map((h) => (
              <th key={h} scope="col">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map(([heading, ...values], i) => (
            <tr key={i}>
              <th scope="row">{heading}</th>
              {values.map((value, j) => (
                <td key={j}>{value}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Matrix({ title, matrix, rowNames }: { title: string; matrix: number[][]; rowNames?: string[] }) {
  if (!matrix[0]?.length) return null
  return (
    <figure className="math-matrix">
      <figcaption>
        {title} · {matrix.length} × {matrix[0].length}
      </figcaption>
      <div className="math-array">
        {matrix.map((row, i) => (
          <div key={i}>
            {rowNames && <span>{rowNames[i]}</span>}
            <code>{vector(row)}</code>
          </div>
        ))}
      </div>
    </figure>
  )
}

function Scoring({ player: p, model: m }: Pick<Props, 'player' | 'model'>) {
  const sample =
    p.role === 'allrounder'
      ? 'balls in the smaller discipline'
      : p.role === 'bowler'
        ? 'balls bowled'
        : 'balls faced'
  return (
    <>
      <div className="math-result">
        <div>
          <h3>{p.name}</h3>
          <p>
            {p.pool} · {p.sample == null ? 'Sample unavailable' : p.sample + ' ' + sample}
          </p>
        </div>
        <div>
          <strong>{p.rating == null ? 'Unrated' : num(p.rating)}</strong>
          <p>Role rating</p>
        </div>
      </div>
      {p.rating != null && m ? (
        <>
          <p className="pretty-copy">
            Each row shows how a measured feature moves the standardized rating from the peer mean (50 on the
            0–100 Z-score scale). Unmeasured players remain unrated; no 50 or 35 fallback is assigned. The
            reference group has {m.shape[0]} players with complete evidence.
          </p>
          <Grid
            caption="Rating contributions"
            headings={['Feature', 'Player', 'Mean', 'SD', 'z', 'Weight', 'Points']}
            rows={m.features.map((feature, i) => [
              feature,
              num(p.raw?.[i]),
              num(m.mean[i]),
              num(m.scale[i]),
              num(p.vector?.[i]),
              num(m.weights[i], 3),
              <b>{num(p.contributions?.[i])}</b>,
            ])}
          />
          <p className="math-equation">
            50 + ({p.contributions?.map((v) => num(v)).join(' + ')}) ≈ {num(p.rating)}
          </p>
        </>
      ) : (
        <p className="pretty-copy">
          Unrated. Complete features, at least 30 balls per required discipline and a varying comparison group
          of at least three measured peers are required. Missing observations remain unknown (never imputed
          with 35 or 50 defaults).
        </p>
      )}
      <Section title="Role ratings and empirical-Bayes shrinkage">
        <p className="pretty-copy">
          The features form a real vector in{' '}
          {m ? 'ℝ with ' + m.features.length + ' coordinates' : 'a role-specific space'}. Subtract the peer
          mean and divide by the population standard deviation to obtain z. Constant columns become zero. A
          negative weight rewards lower values (such as bowling economy or batting dismissals).
        </p>
        <p className="pretty-copy">
          In scouting peer ratings, small samples shrink toward the peer mean using{' '}
          <code>n ÷ (n + 90)</code>
          {p.shrinkage != null && (
            <b>
              {' '}
              = {p.sample} ÷ ({p.sample} + 90) ≈ {num(p.shrinkage, 3)}
            </b>
          )}
          . In role-capability planning, observed rates weight competitions by level (IPL 1.0, T20I 0.85,
          SMAT 0.65), apply empirical-Bayes shrinkage toward each role-specific league baseline computed
          dynamically from measured players (<code>eff_balls = balls × comp_weight</code>, never a fixed 50 or
          35 placeholder), and add a bounded log-volume term. Zero observed evidence stays unrated (
          <code>score: None</code>).
        </p>
        <p className="math-equation">Peer rating points = 20 × shrinkage × weight × clip(z, −2.5, 2.5)</p>
        <p className="pretty-copy">
          Hidden Talent considers rated eligible prospects above their role-specific peer baseline who are
          uncapped, have up to 12 matches in the window, or hold a reserve price below their peer median.
          Every 730 days since the last match halves the advantage above baseline.
        </p>
        {p.rating != null && p.age_days != null && p.rating > 50 && (
          <p className="math-equation">
            Recency adjustment = 50 + ({num(p.rating)} − 50) × 2<sup>−{p.age_days}/730</sup> ≈{' '}
            {num(50 + (p.rating - 50) * 2 ** (-p.age_days / 730))}
          </p>
        )}
        <p className="pretty-copy">
          Value divides the role rating by a verified reserve in integer ₹ lakh. It measures points per lakh
          at reserve rather than predicting final sale price.
        </p>
      </Section>
    </>
  )
}

function PeerMath({ player, model: m }: { player: Player; model: Model }) {
  const [rows, features] = m.shape
  const system = m.system
  return (
    <>
      <Section title="Player vectors, similarity and SVD">
        <p>Read coordinates in this order. {m.features.join(' · ')}.</p>
        <p className="math-equation">
          Standardized vector z = {vector(player.vector)}
          <br />
          Reduced vector zVₖ = {vector(player.reduced)}
        </p>
        <p className="pretty-copy">
          Cosine similarity divides the dot product by the product of the two vector lengths. Values near 1
          indicate similar direction. The result is undefined for zero vectors. Compare both full and reduced
          scores in Player comparison.
        </p>
        <Matrix title="First standardized rows by player ID" matrix={m.preview} rowNames={m.preview_ids} />
        <p className="pretty-copy">
          For Z = UΣVᵀ the singular values are {vector(m.singular_values)}. Retaining {m.dimensions}{' '}
          directions takes the matrix from {rows} × {features} to {rows} × {m.dimensions}.
        </p>
        <p className="math-equation">
          Retained squared singular values = {percent(m.energy)} of total
          <br />
          Relative reconstruction error = {num(m.error, 4)}
        </p>
        <p>Error measures the size of Z − ZVₖVₖᵀ relative to Z using the Frobenius norm.</p>
        {player.cluster && (
          <p className="pretty-copy">
            Three-means clustering groups standardized rows by distance. Farthest-first initialization and
            stable player IDs make groups repeatable. This player belongs to <b>{player.cluster}</b>.
          </p>
        )}
      </Section>
      <Section title="Rank, null space and principal components">
        <p className="pretty-copy">
          Centering and scaling are affine. Projecting a standardized row onto component axes is linear.
          Pivoted QR identifies independent columns in Z.
        </p>
        <p className="math-equation">
          Rank {m.rank} + nullity {m.nullity} = {features} features
          <br />
          Rank tolerance = {m.rank_tolerance.toExponential(2)}
        </p>
        {m.independent.length > 0 && (
          <p>Independent columns include {m.independent.map((i) => m.features[i]).join(', ')}.</p>
        )}
        <Matrix title="Row-space basis in columns" matrix={m.basis} />
        {m.nullity ? (
          <Matrix title="Null-space basis N with ZN ≈ 0" matrix={m.null_space} />
        ) : (
          <p>Only the zero vector maps to zero under Z.</p>
        )}
        <Matrix title={'Covariance C = ZᵀZ / ' + (rows - 1)} matrix={m.covariance} />
        <Matrix title="Component directions in columns" matrix={m.eigenvectors} />
        <p className="pretty-copy">
          Eigenvalues {vector(m.eigenvalues)}. Each eigenvalue as a share of their sum gives the variance
          explained by that component.
        </p>
        {m.explained.length > 0 && (
          <p className="math-equation">
            {m.explained.map((v, i) => 'PC' + (i + 1) + ' ' + percent(v)).join(' · ')}
            <br />
            Selected player on PC1 and PC2 = {vector(player.pca)}
          </p>
        )}
      </Section>
      <Section title="A two-variable linear system">
        {system ? (
          <>
            <p className="pretty-copy">
              Take two independent features from the covariance matrix. Here we use{' '}
              {system.indices.map((i) => m.features[i]).join(' and ')}. Which combination of these columns
              yields the vector {vector(system.rhs)}?
            </p>
            <Matrix title="Covariance block A" matrix={system.matrix} />
            <p>The determinant is {num(system.determinant, 5)}. This block has an inverse.</p>
            <Matrix title="Educational inverse" matrix={system.inverse} />
            <p className="math-equation">
              Ax = b<br />
              Gauss–Jordan x = {vector(system.solution)}
              <br />
              LU solve x = {vector(system.lu_solution)}
            </p>
            <p className="pretty-copy">
              The two solutions show how pivoted elimination agrees with the numerical solver. These
              coefficients solve a classroom example only.
            </p>
            <p className="pretty-copy">
              The characteristic polynomial has coefficients {vector(system.polynomial)} in descending powers.
              Its roots {vector(system.roots)} are the eigenvalues of this block.
            </p>
          </>
        ) : (
          <p>
            A stable inverse needs two independent features and a well-conditioned covariance block. This
            group does not meet both conditions.
          </p>
        )}
      </Section>
    </>
  )
}

function Decisions({ team, xi, basket }: Pick<Props, 'team' | 'xi' | 'basket'>) {
  const rules = xi.constraints
  const plan = basket.constraints
  return (
    <>
      <Section title="Squad form and experience">
        <p className="pretty-copy">
          Team analysis uses available T20 matches since 2024 through the decision date, independent of
          scouting filters. Missing scores are never filled with 50 or 35 priors and are omitted from means.
        </p>
        <Grid
          caption="Mean form by role"
          headings={['Role', 'Measured players', 'Form']}
          rows={team.departments.map((d) => [label(d.key), d.rated, num(d.strength)])}
        />
        <p className="math-equation">
          Mean form of {team.rated} measured players = {num(team.score)}
        </p>
      </Section>
      <Section title="Auction spend, walk-away and portfolio MILP">
        <p className="pretty-copy">
          Each eligible purchase is a binary decision variable xᵢ ∈ &#123;0, 1&#125;. The solver chooses up to{' '}
          {Math.min(plan.limit, plan.slots)} additions, respecting at most {plan.overseas_slots} overseas
          slots and a ₹{plan.budget} lakh ceiling after reserving minimum ₹30 L per remaining mandatory squad
          seat.
        </p>
        <p className="pretty-copy">
          Unmeasured candidates receive 0 performance credit (no 35 or 50 fallback) and stay outside confident
          recommendations. Role suitability, shrunk empirical-Bayes capability, incumbent replacement loss,
          and overseas constraints determine objective weights.
        </p>
        {basket.feasible ? (
          <>
            <Grid
              caption="Suggested reserve purchases"
              headings={['Player', 'First fit', 'Reserve ₹ L', 'Fills']}
              rows={basket.players.map((p) => [p.name, num(p.fit), p.base, p.assignment])}
            />
            <p className="math-equation">
              Maximum combined utility = {num(basket.objective)}
              <br />
              Cost = ₹{basket.cost} lakh
            </p>
          </>
        ) : (
          <p>
            <b>{basket.reason}</b>
          </p>
        )}
      </Section>
      <Section title="Playing XI &amp; flexible 20-over bowling MILP">
        <p className="pretty-copy">
          Both the Smart XI and the 11-slot Lineup Plan solve mixed-integer linear programs via SciPy MILP
          (HiGHS). Each player has binary assignment xᵢ,ₚ ∈ &#123;0, 1&#125;, while the Lineup Plan
          simultaneously allocates integer phase overs yᵢ,ₚₕ ∈ &#123;0..4&#125; across Powerplay (6 overs),
          Middle (9 overs), and Death (5 overs), totaling 20 overs.
        </p>
        <p className="math-equation">
          Players = {rules.size} · Keepers ≥ {rules.min_keepers} · Batting options ≥ {rules.min_batters}
          <br />
          Bowling options ≥ {rules.min_bowlers} · Overseas ≤ {rules.max_overseas} · Bowling overs = 6 + 9 + 5
          <br />
          Locked {rules.locked.length} · Excluded {rules.excluded.length} · Unknown availability{' '}
          {rules.allow_unknown ? 'allowed' : 'excluded'}
        </p>
        <p className="pretty-copy">
          Specialists bowl up to 4 overs; non-heavy all-rounders cap at 3 overs unless holding ≥3 heavy spells;
          batters and keepers are blocked from death overs and batting vacancies stay visibly Vacant rather
          than filled by unqualified players. The {rules.strategy} strategy adds{' '}
          {Object.entries(rules.role_bonuses)
            .map(([k, v]) => k + ' +' + v)
            .join(', ')}
          . The {rules.pitch} pitch{' '}
          {rules.pitch === 'neutral'
            ? 'adds no bonus'
            : 'adds up to ' + rules.pitch_bonus + ' for observed phase performance'}
          . Unmeasured players contribute 0 prior points (no 35 or 50 fallback).
        </p>
        {xi.feasible ? (
          <>
            <Grid
              caption="Selected player utility"
              headings={['Player', 'Calculation', 'Points']}
              rows={xi.players.map((p) => [p.name, p.rationale, num(p.points)])}
            />
            <p className="math-equation">Individual total = {num(xi.objective)} points</p>
          </>
        ) : (
          <p>
            <b>{xi.reason}</b>
          </p>
        )}
      </Section>
    </>
  )
}

export default function MathMode({ player, model, team, xi, basket }: Props) {
  return (
    <section className="math-mode" aria-labelledby="math-title">
      <h2 id="math-title">Mathematics Mode</h2>
      <Scoring player={player} model={model} />
      {model && <PeerMath player={player} model={model} />}
      <Decisions team={team} xi={xi} basket={basket} />
      <p className="math-note">
        CricIntel uses analyst-defined weights and empirical-Bayes shrinkage with zero missing-data fallbacks.
        Figures are rounded at display time; the HiGHS MILP solver uses full double precision.
      </p>
    </section>
  )
}
