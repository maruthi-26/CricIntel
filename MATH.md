# The mathematics of CricIntel

The engine in [analytics.py](backend/analytics.py) and [optimization.py](backend/optimization.py) uses a transparent weighted baseline, version `role-z-v1+form-v1`. A point score expresses a preference relative to a peer pool. It has no interpretation as a probability, expected auction price or trained prediction. Display rounding happens after calculation.

## Evidence and ratings

Each role model uses one roster snapshot, competition and time window. [Combined evidence](ALL_EVIDENCE.md) aggregates descriptive performance while keeping competition-specific models separate. The historical pipeline cuts off matches before computing totals. The engine rejects evidence ending after a specified snapshot date and duplicate IDs. Each reference pool contains players in the selected universe who share a role and competition and have complete feature rows. A career view rebuilds the pools. A change of window, competition or player universe can change a player's relative score even if that player's raw totals stay fixed.

Players need 30 relevant balls, at least three complete rows in their pool and a nonconstant feature matrix. Missing or insufficient observations produce a null rating. A recorded zero wickets produces zero wickets per hundred balls. An undefined strike rate stays unknown. A keeper's rating describes batting only. An all-rounder needs evidence in both disciplines and uses the smaller ball count as the effective sample size. Confidence labels describe volume only, with low at 30–74 balls, medium at 75–179 and high at 180 or more.

| Role | Feature order | Weights |
| --- | --- | --- |
| Batter, keeper in separate pools | Batting strike rate, dismissals per 100 balls faced, boundary % | +0.65, −0.35, 0 |
| Bowler | Economy per six legal balls, wickets per 100 legal balls, share of legal balls in the powerplay (%) | −0.50, +0.50, 0 |
| All-rounder | Batting strike rate, dismissals per 100 balls faced, economy, wickets per 100 legal balls | +0.325, −0.175, −0.25, +0.25 |

The two zero weights keep boundary frequency and powerplay use available for *style* comparisons without rewarding a correlated scoring metric twice or treating deployment as quality. Powerplay here is the standard overs 1–6 analysis slice. Missing measurements are never imputed into the feature matrix.

For feature column j, compute its mean μⱼ and population standard deviation σⱼ over all reference rows. Use zᵢⱼ = (xᵢⱼ − μⱼ) / σⱼ. A constant observed column with σⱼ ≤ 10⁻¹² contributes zero to every standardized row. A signed weight tells whether more or less is preferable. A strength or weakness needs a nonzero weight and an absolute deviation ≥ 0.25 standard deviations.

For effective sample n the shrinkage factor is a = n/(n + 90). Each contribution is 20 a wⱼ clip(zᵢⱼ, −2.5, 2.5). The rating is 50 plus the sum of contributions. Clipping limits extreme observations. The absolute weights sum to one, keeping ratings in [0,100]. Shrinkage pulls small samples toward the neutral midpoint. The thresholds, prior and weights are analyst assumptions. They have no fitted outcome labels.

The engine usually takes the supplied role. Its fallback marks inferred roles explicitly. A recorded stumping supports wicketkeeper. Otherwise, when both disciplines meet the 30-ball gate and their ball-count ratio lies within [0.4, 2.5], it assigns all-rounder. With enough evidence in only one dominant discipline it uses that discipline. Sparse evidence leaves the role unknown. It never infers nationality, auction eligibility or pace versus spin from performance.

## Comparing and discovering players

- Cosine similarity is zᵢ·zⱼ divided by the product of the two norms. Each feature contributes its product divided by that same denominator. The output lies in [−1,1]. Missing vectors or norms ≤ 10⁻¹² have no defined similarity. Similarity describes direction, so equally directed peers may differ greatly in magnitude. Each reported raw difference is alternative minus focus.
- The second cosine uses SVD coordinates in the retained subspace. The same zero-vector guard applies there. Results sort by full-space similarity with player ID breaking ties.
- For at least nine measured peers with at least three distinct rows, deterministic three-means clustering starts at the row farthest from the origin, then repeatedly selects the row farthest from its nearest center. Inputs sort by stable ID. Nearest-center assignment and averaging run to absolute tolerance 10⁻¹² or 60 iterations. Empty centers hold their position. A label describes the largest absolute centroid deviation, or proximity to the mean within 0.2 standard deviations. These are descriptive groups with no official role significance.
- Discovery starts with a dated rating above 50. It requires confirmed uncapped status, 1–12 observed appearances in this window, or a verified positive reserve below the median for at least three priced peers in the same pool. Unknown status cannot trigger a criterion. Reserve value equals rating divided by reserve in lakh and requires both numbers. Discovery ranks by 50 + (rating − 50) × 2^(−days/730), with days from last appearance to snapshot cutoff, or the latest observed date if no cutoff was supplied. The two-year half-life discounts stale evidence. Low exposure refers to this dataset and window only.

## Linear algebra and syllabus

| Unit | Calculation and interpretation |
| --- | --- |
| M1 | The field is ℝ. Rows, weights and contribution vectors are in ℝᵈ. The final rating is a scalar. |
| M2 | For m measured players and d features, the standardized matrix Z has shape m × d. Pivoted QR identifies independent feature columns. The first r right singular vectors form an orthonormal basis for the row span. |
| M3 | Take the covariance block A on the first two independent feature indices. Report its determinant and educational inverse only when rank ≥ 2 and condition number < 10⁹. The operational optimizer and score use no explicit inverse. |
| M4 | Centering and scaling are affine. Projection in standardized coordinates is linear. Numerical rank r counts singular values above max(10⁻¹², max(m,d) × machine epsilon × largest singular value). Remaining right vectors span the null space. The checks are ZN ≈ 0 and r + nullity = d. |
| M5 | In the same 2 × 2 example, solve A x = (1, 0)ᵀ to express the first coordinate vector in A's columns. Compare pivoted Gauss–Jordan elimination with the LU-based NumPy solve. The classroom pivot guard is 10⁻¹² times the largest magnitude input entry. No training target is assumed. |
| M6 | Sample covariance C = ZᵀZ/(m−1). Symmetric eigendecomposition gives descending eigenvalues λ and orthonormal loadings Q. ZQ₂ is the two-dimensional plot when rank ≥ 2. A component explains λᵢ/Σλ of variance. The largest-magnitude loading is oriented positive. Equal eigenvalues allow multiple equally valid bases. |
| M7–8, partial | The educational block has characteristic polynomial t² − tr(A)t + det(A). Its roots equal the two eigenvalues. This demonstrates a small polynomial example only. |
| M9 | No reciprocal-equation claim. |
| M10 | Z = UΣVᵀ. Use k = min(2,r), retain ZVₖ and reconstruct ZVₖVₖᵀ. Explained energy is Σᵢ≤ₖ sᵢ² / Σᵢ sᵢ². Relative error is the residual Frobenius norm divided by ‖Z‖ꜰ. When r ≤ 2 no positive dimension is discarded. Rank zero has no energy ratio, coordinate chart or rating. |

## Squad decisions

The team model uses [recent form](FORM.md). Each active player with measured form contributes once to the squad mean. Role means use the eligible players for that job and can overlap. Missing observations stay unknown. Low means and missing measurements are prompts for review. No player-count deficit contributes to a score. [Named cover](TARGETS.md) measures the difference between a starter and a substitute.

### Playing XI

SciPy MILP with HiGHS chooses eleven unique players, at least one keeper, the configured minimum batting and bowling options, and the configured maximum overseas players. Defaults are five options for each discipline and up to four overseas. These are adjustable planning assumptions. Keepers count as batters and all-rounders can cover both disciplines. Unknown origin consumes an overseas place. Exclusions and availability determine eligibility. Locks must be retained. Proposed swaps are validated with all eleven positions locked.

Maximize the sum of selected form, strategy and pitch points plus economical bowling spells. Unmeasured form contributes a provisional 35 only in selection. Batting strategy adds 8 for batters and keepers and 4 for all-rounders. Bowling adds 8 for bowlers and 4 for all-rounders. Balanced has no role bonus.

Neutral adds no pitch preference. On a pace or spin pitch use 12 minus the observed death or middle economy respectively for the matching role. A flat pitch uses (powerplay strike rate − 100) ÷ 10 for batters and keepers. Require 24 relevant deliveries and bound the pitch adjustment to [0,6]. This is a scenario assumption. The archive measures phases and cannot establish a particular surface.

For each measured bowler or all-rounder with at least 24 recent legal deliveries and a non-dated profile, compute **min(4, max(0, 9 − recent economy)) × deliveries / (deliveries + 36)**. Each credit represents one four-over spell at a quarter point per run saved relative to 9 per over, discounted for the sample. One binary variable per positive contribution must be at most that player’s selection variable. The sum is at most five spells so that no more than 20 overs earn credit. Credits are included in the displayed player totals. Mean batting position determines order, with up to two observed openers first, role estimates for missing positions and specialist bowlers last.

### Reserve-price purchase plan

Use the [same team-specific fit](TARGETS.md) for individually eligible candidates. Maximize combined utility with up to three purchases, one per named incumbent, positive integer reserves, remaining overseas and roster limits and the scenario budget. An empty eligible pool or zero places yields an explanation. A simulated bid is validated separately.

Both solves request zero relative MILP gap, allow five seconds each, verify the selected integer rows, and return no unproven incumbent as optimal. Incompatible filters or locks are explained. Equally good lineups can exist.

## Verification

Run from the project root with the local environment installed.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_analytics.py tests/test_optimization.py tests/test_form.py tests/test_all_evidence.py tests/test_api.py
```

The tests check known spectra, reconstruction and energy, numerical null spaces, singular safeguards, similarity contributions and pool separation, scoring gates, discovery, missing observations, phase evidence, lock conflicts, manual swaps and budget restrictions. Independent enumeration checks the optimum for all strategy and pitch combinations and several reserve budgets on small synthetic fixtures. No fixture is available to the application.
