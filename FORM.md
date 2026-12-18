# Recent form and selection confidence

CricIntel computes a historical selection score from the dated records in the current evidence window. The team view uses the three T20 archives together. Individual scouting filters recompute a separate view for the selected competition and date range. The score is a planning heuristic. It has no calibrated interpretation as a probability of success, a prediction of a bid or a statement about availability.

The profile retains the original role rating and comparable-player model for one competition. In the combined view, [All evidence](ALL_EVIDENCE.md) explains the fixed order for choosing the model. Player names, franchise choices, prices and auction outcomes have no effect on the form calculation. Match evidence comes from [Cricsheet](https://cricsheet.org/), used under [ODC-By 1.0](https://opendatacommons.org/licenses/by/1.0/). See [history](HISTORY.md) for archive coverage, imported fields and data quality limits.

## Reading the evidence

The summary reports up to five latest recorded appearances in the selected window, with the source competitions. Rates use summed runs, deliveries, wickets and runs conceded. A player who did not bat or bowl has no observation for that discipline. A zero score or a wicketless spell is a real observation. Rates with no valid denominator remain unknown. For batters and keepers, a recent strike rate of at least 160 counts as fast scoring and below 120 as slow scoring. For bowlers, economy under 7.5 signals run control and at least 10 signals costly spells. Between those rates, at least 1.5 wickets per 24 legal deliveries signals wicket-taking. These descriptive labels require 30 deliveries. All-rounders get both sets of figures when available.

The phase summary uses the entire evidence window. Powerplay, middle and death refer to innings phases. No surface, venue or weather is inferred from these numbers. For example, a good middle-overs economy provides evidence of run control during those overs. It cannot establish whether the pitch was turning.

The trust label describes how much relevant evidence is available, independent of the direction of recent form.

| Label | Criteria, evaluated in order |
| --- | --- |
| Unproven | No complete role rating, including a sample below 30 relevant deliveries. The score stays null even when a short recent summary can be shown. |
| Dated | Latest match in the competition supporting the role rating is over 365 days old. |
| Established | At least 20 weighted appearances and a role sample of 90 or more. |
| Developing | At least six weighted appearances and a role sample of 60 or more. |
| Limited | Other complete samples. |

The role sample counts deliveries faced for batters and keepers, legal deliveries bowled for bowlers and the smaller of those two counts for all-rounders. A new batting appearance in another competition does not reset the age of an older all-round rating.

## Selection points

All coefficients, thresholds and reference rates below are explicit planning assumptions. They give IPL experience more weight, temper small samples and let recent matches influence an otherwise longer-term assessment. They were chosen for the classroom model and have not been fitted to auction results.

| Source | Signal weight L | Experience per match |
| --- | ---: | ---: |
| IPL | 1.0 | 1.0 |
| Men's T20I | 0.8 | 0.5 |
| SMAT | 0.6 | 0.25 |

Let **E** be the sum of weighted appearances and **D** the number of days since the latest match for the role model. **A** is the number of days since the latest appearance in any selected competition. All dates use the inclusive snapshot cutoff. Future records are rejected. Define **F(d) = 2^(−d / 730)**. The form score is the sum of the following components bounded to 0–100. The API returns components at full precision, including any correction at the bounds.

| Component | Contribution |
| --- | --- |
| Base | 42 points for a complete role profile |
| Role | 0.45 × (role rating − 50) × L of the rating source × F(D) |
| Experience | 20 × E^1.5 / (E^1.5 + 12^1.5) × F(D), with half credit at 12 weighted appearances |
| Recent | Adjusted performance in the latest five appearances, below |
| Phase | Phase adjustment × match-weighted mean L × F(A) |

### Recent adjustment

For batting, calculate **0.20 × (strike rate − 140) + 0.15 × (runs per batting innings − 20)**. For bowling, calculate **3 × (8.5 − economy) + 4 × (wickets per 24 legal deliveries − 1)**. Each signal is bounded to ±16 points.

Then multiply each signal by **Σ(b × L × 2^(−age in days / 365)) / (Σb + 36)**. Here **b** is the number of deliveries for that discipline in each appearance. The 36 extra units reduce the effect of brief outings. This weighting only changes the selection contribution. Displayed match totals always use the recorded observations.

### Phase adjustment

Batting needs at least three innings. Mean entry position up to 3.5 selects the powerplay, up to 5.5 the middle overs and later entry the death overs. Bowling uses the phase with the most legal deliveries, breaking ties in innings order. Each discipline needs at least 24 deliveries in its chosen phase.

| Phase | Batting SR reference | Bowling economy reference |
| --- | ---: | ---: |
| Powerplay | 140 | 8.5 |
| Middle | 135 | 8.0 |
| Death | 165 | 10.0 |

The batting adjustment is **(SR − reference) / 8**. Bowling uses **2 × (reference − economy)**. Bound each adjustment to ±5.

Both the recent and phase adjustments use a batter's batting, a keeper's batting or a bowler's bowling. For all-rounders the stronger measured discipline contributes 70% and the other 30% in each adjustment, so they can contribute primarily in one discipline. With only one measured discipline, apply half its adjustment. With neither, apply no adjustment. The underlying role rating still requires evidence of both disciplines for an all-rounder.

## Worked comparison on 15 December 2026

The combined 2024–26 window shows Jitesh Sharma scoring 173 runs at a strike rate of 211.0 in his latest five recorded SMAT matches. His 45 IPL appearances provide additional experience. Vicky Ostwal took seven wickets at 5.70 economy in his latest five SMAT appearances. Suyash Sharma collected eight at 6.32 with 28 IPL appearances in the window. The latter has a larger relevant sample even though Ostwal conceded fewer runs per over. Kanishk Chouhan's five SMAT appearances show a batting and bowling contribution, but the complete all-round sample threshold is unmet. His role score stays unknown.
