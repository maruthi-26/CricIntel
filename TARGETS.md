# Retained XI and auction targets

## Inputs

The default demonstration uses the 15 December 2026 IPL 2027 pre-auction snapshot. It contains 182 retained or traded players, 296 shortlisted candidates, and six inactive records. Every team has its own squad, purse and remaining places. The 1,220 registration total does not establish identities for the unlisted players. The current file has no independently verified registration-only names. A future reviewed import can add individually identified registrants with status `Registered`. Those prospects are marked **Scouting only**. A hypothetical bid requires a current shortlist entry and a verified positive reserve in whole lakh.

## Team decisions

The web team model always uses [All competitions](ALL_EVIDENCE.md) over the recent window, including the 3 December snapshot’s earlier cutoff. The latest five dated appearances, match phases, role form, sample strength and experience inform selection. A profile filter never changes a team. Scouting and peer comparisons have their own competition and date range. See [form calculations](FORM.md) and [XI optimization](MATH.md).

The retained plan uses balanced selection without simulated purchases. It accepts separate hypothetical absences. **Find cover for** leaves a starter in the XI. **Simulate absence** excludes the player, preserving the original position for the replacement explanation. The sandbox replays purchases and applies locks, exclusions, pitch and eligibility rules. An unavailable player keeps their contract. Reserve prices and budgets are integer lakh.

## How to interpret a target

[Cover matching](backend/cover.py) compares each candidate with the selected XI. The named player filter also supports a reserve. A match requires the function being replaced. A keeper must still be able to keep. Bowlers match pace or spin. All-rounders match the bowling family and measured batting assignment. An opener has started at least three innings and at least half of their innings. Mean entry up to 3.5 indicates top order, up to 5.5 middle order, and later entry with at least 24 death deliveries indicates finishing. Explicit role tags can supply the broad department.

- **Replacement** covers a player who is absent in the scenario.
- **First backup** is an alternative ahead of the best measured compatible reserve, or one without an established deputy. Each recommendation is a separate alternative. The reserve-price solver can select only one player per named teammate.
- **Second backup** covers a player whose direct reserve has at least the candidate's form score. The named deputy is shown separately. **Cover for reserve** is an explicit search for a bench player.
- An emergency lower-order option may require another bowler to take the overs. A missing role rating stays unmeasured. Candidates without a compatible assignment remain additional options in general searches. Named searches show compatible assignments only.

## Ranking

1. Use 70% of the candidate’s form score. A missing score contributes 70% of a provisional 35. A hypothetical pitch adds its measured bonus in the sandbox.
2. Add 10 for matching the job or 5 for keeping with a change of batting assignment. Add up to 3 times positive cosine similarity when both original role models share a pool.
3. Estimate the drop as the positive difference in form between the incumbent and the best direct deputy. A missing or unusable deputy takes a provisional 35. Add 55% of the drop capped at 18. When a rated all-rounder has both a measured batting assignment and a bowling family with no measured direct reserve, add 45% of the drop capped at 10. A simulated absence adds 12.
4. After 24 phase deliveries, use one tenth of the batting strike-rate difference against 140 in the powerplay, 135 in the middle or 165 at the death. For bowling-only jobs use twice the saving against economy 8 for spin in the middle or 10 for pace at the death. Cap the contribution at ±5. A further overseas change costs 6. Phase comparisons use the same period and require the minimum sample from both players.
5. When several jobs match one candidate, prioritize a simulated absence and then the highest role and risk contribution after any overseas penalty. Rank replacements first and sort by descending total and then stable ID. A role focus filters the observed skills. Individual eligibility still requires the roster, overseas and purse checks. The optimizer checks the entire basket separately.

These are stated planning assumptions. The score does not predict actual injury, auction intent or sale price. Use the [classroom protocol](README.md) for an independent comparison with documented interests. The forecast CLI accepts a separate explicit historical experiment and defaults to the same combined model.

