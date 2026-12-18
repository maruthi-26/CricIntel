# CricIntel recommended implementation plan

**Prepared for external model review on 17 December 2026.** This document is the requested implementation proposal. Application changes described here require implementation and verification. The demonstration uses information available through **15 December 2026** for IPL 2027. Apply the method to **CSK, DC, GT, KKR, LSG, MI, PBKS, RR, RCB and SRH**.

## 1. Intended result

Selecting a team should reveal a realistic batting order, the responsibilities that its available players can cover, any position still requiring an acquisition and a small set of relevant auction candidates. A lineup should expose a missing role rather than fill eleven places by maximizing individual points alone.

Assess overall cricket ability using career experience, recent performances, positions, phase execution, conditions and the strength of supporting evidence. Consider existing reserves before recommending purchases. Show the best supported candidates first, including uncapped prospects when their role evidence supports that position.

This plan incorporates the latest request and replaces the retained-only planning approach in [Plan 3](PLAN_V3.md). Keep the supplied [master requirements](CricIntel_Codex_Master_Requirements.md) intact. The projected auction lineup described below is an additional planning output. The valid current-squad XI continues to obey the master brief's membership and feasibility requirements.

## 2. Findings from the current project

The reviewed 15 December file contains 182 retained or traded squad members, 296 shortlisted auction candidates and six inactive records. These are local input facts, not a live auction feed. The available match archive covers IPL, men's T20I and Syed Mushtaq Ali Trophy. Reviewed U-19, Vijay Hazare and Ranji performance datasets are not bundled.

The existing optimizer selects eleven squad members under broad batting, bowling and overseas constraints, then sorts the batting order. Its default form path does not require an explicitly assigned opener at each opening position. Candidate matching can exclude a historically capable player when the recent window supplies too little evidence of the exact batting assignment. Several legacy scoring paths substitute 50 or 35 when performance is unknown. These behaviors need changes throughout scoring, optimization and explanations.

Earlier work on named cover is present in the source but has not completed its new endpoint, browser and all-team regression checks. Review that work before extending it. The latest checkpoint identifies it.

### SRH data correction and the requested example

The reviewed file lists Abhishek Sharma and Ishan Kishan as SRH squad members. In the bundled 2024–26 evidence, Abhishek opened in **111 of 115 innings**, and Ishan opened in **18 of 76 innings**. The current computed batting order puts Abhishek first and Ishan second. These figures come from the project archive and retain its coverage limitations.

Consequently, “SRH has no opener” cannot be an unconditional finding from this file. The implementation must determine whether the intended finding is **one dedicated opening position still needs stronger cover**, an absence in a scenario, or a tactical reassignment. It should identify exactly which position is unresolved.

The requested demonstration should work as follows.

1. Evaluate Abhishek and the other available squad members for their observed opening duties.
2. Evaluate Ishan as a possible opener using career and recent opening performances, powerplay outcomes and the effect on wicketkeeping and the rest of the batting order.
3. Preview moving Ishan into the opening position when that is the best supported solution. Label a tactical change explicitly.
4. Identify the position left unresolved after that move. Rank acquisitions for that position. If an additional dedicated opener produces a stronger feasible combination, compare that combination with the Ishan option.
5. Add the chosen auction candidate to a projected lineup and reorder the remaining players by their assigned duties.
6. Apply an actual squad change only through an explicit simulated purchase.

A newly added player must have verified auction eligibility. Ishan is an existing squad option in this edition and does not consume an acquisition slot or budget. SRH and the named players are acceptance examples. Team and player names must never control the algorithm.

## 3. Represent positions and vacancies explicitly

Retain two understandable views of the same team workspace.

| View | Intended behavior |
| --- | --- |
| Current squad XI | Uses available squad members. Shows eleven unique players when feasible and explains role weaknesses. An infeasible request shows the conflict. |
| Auction lineup plan | Shows eleven batting positions, including visible vacant positions and proposed acquisitions. Every proposed player remains identified as an auction target until bought in the simulation. |

The default planning view should be the auction lineup plan when a starting role is unresolved. Both views use the same underlying roster, availability, role evidence and conditions.

Each position needs a batting assignment. Wicketkeeping and bowling duties attach to the selected players, including phase responsibilities and the allocation of enough bowling options. One player may bat, keep or bowl as appropriate, but occupies one batting position and cannot fill two opening positions.

An open position should show “Opener required” or the actual missing duty, the reason, the best in-house option, and a link to its short list. A position with insufficient evidence should explain that uncertainty. Never display a partial plan as a completed, valid XI.

A team with one opening position already covered needs one additional suitable opener. Do not create squad-wide quotas such as three openers or three keepers to manufacture auction demand. Starting positions, injury cover and bench development are separate planning needs.

## 4. Build a complete player capability assessment

Use separate career, recent-window and latest-appearance features. Career means the available archive through the cutoff, with its coverage stated. Missing recent records must not erase established historical abilities.

| Capability | Evidence to evaluate where available |
| --- | --- |
| Opening | Actual opening innings, powerplay scoring, dismissals, boundary rate and consistency |
| Middle order | Entry position, scoring against pace and spin, strike rotation and boundary production |
| Finishing | Late-innings usage, boundary and six rates, scoring and dismissal rates under relevant match situations |
| Pace or spin bowling | Legal deliveries, wickets, economy, dot balls, boundaries conceded and phase workload |
| All-round contribution | Supported batting and bowling duties, ability to perform both in one feasible XI |
| Reliability | Sample volume, age of evidence, repeatability and verified availability |
| Conditions | Recorded venue or phase performance with adequate samples, and clearly stated scenario preferences |

Use match situations only when the data supports a reproducible definition. Record missing fields as unknown. A player's reputation, age or a language-model statement cannot establish six-hitting, pressure performance or bowling quality.

For the Shepherd example, assess the combined batting and pace-bowling job. Review career evidence for Ben Stokes, Keemo Paul and every other eligible candidate, then compare the best feasible team arrangements. Explain a batting-position mismatch, bowling weakness, unavailable discipline or dated evidence in the result. The model must be able to conclude that a suggested name is less suitable.

Do not require every alternative to copy the incumbent perfectly. A candidate may cover the major duties while another teammate absorbs a remaining responsibility. Recompute that arrangement and show the adjustment.

## 5. Identify needs before ranking signings

For each team, use the following sequence.

1. Validate membership, eligibility, purse, availability, overseas places and the evidence cutoff.
2. Assign the strongest supported batting positions, wicketkeeper and bowling responsibilities to available squad members.
3. For each unresolved starting position, compare feasible in-house changes. Keep a vacancy visible when the squad cannot support the requested job.
4. For covered positions, simulate losing the starter and assess the next feasible XI. Recommend backup only when there is a meaningful loss or a documented tactical need.
5. Compare eligible auction candidates by how much they improve the best existing response.
6. Recalculate the entire arrangement for a combination of additions. Reject combinations that overspend, duplicate a player, exceed limits or leave another critical duty uncovered.

Use the same configurable method for all ten teams. Each team's roster, skills, conditions and money supply the differences. Keep reviewed competition rules separate from configurable tactical assumptions.

## 6. Replace the long recommendation list

The team workspace should present a focused purchasing decision.

**Proposed display defaults for review**

- Show at most **three suitable alternatives per selected vacancy or backup need**.
- Show at most **six unique recommended players across the team's priority needs**.
- Within these limits, highlight up to **two uncapped prospects** when their evidence justifies inclusion.
- Show fewer results when fewer players qualify. An empty recommendation can explain the missing evidence or financial constraint.

These numbers are product defaults proposed in this document. They are not observed auction facts or a statistical accuracy threshold. Keep them configurable in one place.

Filter for eligibility, usable role evidence, availability and individual affordability before ranking or limiting results. Select the best candidates for each need, preserve coverage of distinct needs, and deduplicate the combined team list. A candidate suitable for two needs should retain both explanations. Sort by the improvement to the relevant role and feasible XI, with reliability and cost trade-offs visible.

A broader eligible-player catalogue remains in Player Intelligence for deliberate research. Team Plan, Squad Intelligence and the recommended auction section should not expand into 30–40 loosely relevant suggestions.

Show each recommendation with the following information.

| Field | Meaning |
| --- | --- |
| Priority and intended use | Starting acquisition, named first backup, secondary cover or development prospect |
| Position and duties | Where the player bats and which keeping or bowling responsibilities they cover |
| Reason for selection | Relevant career and recent figures, consistency and the advantage over in-house options |
| Evidence strength | Competitions, dates, sample and important missing observations |
| Team adjustment | Who moves, which overseas change is required and any duties needing reassignment |
| Reserve and constraints | Verified reserve in integer lakh and the current affordability and place checks |
| Main risk | The most important limitation affecting this recommendation |

Use “Strong fit” or a supported confidence description in the interface. Reserve an accuracy percentage for a measured evaluation with a stated denominator.

## 7. Remove unsupported default points

Remove automatic 50-point and 35-point substitutions for missing performance from the production recommendation path. Inspect player scoring, cover matching, purchase combinations and XI objectives so an old fallback cannot affect a new result indirectly. Removing the text alone is insufficient.

A missing role rating remains unknown. Seek usable career evidence or the relevant supported discipline. When evidence remains insufficient, show the prospect as requiring review and leave them outside the confident recommendation set. Do not turn unknown performance into an average-quality IPL player.

Use explicit role features and team improvement as the ranking basis. Any statistical pooling for sparse observations must use an estimated reference distribution, documented uncertainty and independent validation. It cannot silently award a newcomer a default quality score. Preserve the linear algebra, similarity and optimization demonstrations in Mathematics Mode and update their formulas to match the implemented calculations.

## 8. Add uncapped and youth evidence carefully

Make U-19 and Vijay Hazare scouting part of the data work required for this feature. Use permitted official scorecards or reviewed datasets and preserve source identifiers, dates, samples and licenses. Import match-level evidence where available. Otherwise retain the limits of the aggregate source.

Verify each prospect's identity, capped status, relevant retirement status and auction entry independently. A good domestic player can enter the recommended auction list only when the edition contains a verified eligible entry. Additional registered players need an authoritative individual record and must meet the auction-entry rules.

Calculate performance features by competition and format. T20, U-19 matches, Vijay Hazare and Ranji evidence have different contexts. Preserve them separately and validate any transfer to an IPL role. High domestic totals alone cannot establish finishing or death-bowling ability.

Promote a youth or uncapped player above an established candidate when their role suitability, demonstrated execution and expected team contribution support that decision. Smaller samples should be visible. High potential requires observed indicators and validated interpretation. Age and uncapped status alone do not establish potential or accuracy.

If a reviewed dataset cannot be obtained, the application should state that coverage gap and continue using available evidence. The delivery report must identify that part as incomplete. No player, match or score should be invented to populate the prospect section.

## 9. Align all scouting pages and controls

- Restrict default Player Intelligence, Compare Players, Hidden Talent and their related candidate searches to eligible auction prospects outside current franchise squads. Retained and traded player profiles remain accessible from team pages and through explicit incumbent-to-candidate comparisons.
- Exclude withdrawn, removed, confirmed ineligible and relevant confirmed retired players. International retirement alone does not establish retirement from franchise cricket. Preserve unknown availability and retirement observations.
- Show the same ordered recommendations and named needs across Squad Intelligence, Team Plan and auction bid review. Keep the assignment when changing pages.
- Remove the Snapshot selector and redundant roster Status controls from normal workflows. Show the read-only decision date in Data Sources, with version information preserved for exports and scenarios.
- Keep All competitions, IPL, SMAT and men's T20I filters and the career and recent views. Add a 2024–25 comparison window with explicit dates. Introduce U-19 and Vijay Hazare filters only after their reviewed imports are usable. Additional formats must retain their own metrics.
- Changing scouting evidence must leave the team strategy unchanged. A clearly selected planning condition or tactical adjustment may recalculate the projected XI.

Keep the existing visual language, licensed player photographs, accessible controls, loading states and phone layouts. An open slot should be immediately understandable without opening Mathematics Mode.

## 10. Statistical prediction and optional AI

Start by measuring the existing scorer and a simple evidence-based role ranking on the same historical tasks. These are evaluation references, not default points assigned to a player.

Where sufficient data exists, train a role-specific model to estimate future batting or bowling contribution. Use chronological training, validation and held-out testing. Rebuild features as of each historical decision date, keep repeated player observations out of leaking folds, and assess competition transfer before using youth or one-day performance to predict IPL suitability.

Select a learned model only after it shows a reproducible improvement over the references. Document the target, units, error, coverage and limitations. If data cannot support training or calibration, deliver the transparent role and lineup analysis and report that limit.

A Gemini or Groq integration can assist with source-supported descriptions of player capabilities and tactical explanations. If enabled, implement a backend adapter using the provider's currently verified documentation, a server-side key, approved evidence sources and the same historical cutoff. Validate structured outputs against the stored facts. A model may propose a role for review, while factual membership, performance values, budgets and eligibility come from validated records.

Store successful explanations with their source references and model version for offline reuse. Use deterministic local explanations when the service is unavailable. An API key enables model access. It does not supply a complete licensed cricket database, train a role predictor or establish prediction accuracy.

## 11. Implementation map

Preserve the existing React, FastAPI, NumPy, SciPy and SQLite architecture. Extend focused modules instead of replacing the application.

| Area | Planned change |
| --- | --- |
| Data and imports | Add reviewed retirement, prospect and additional-format evidence with stable IDs, format labels, dates and coverage reports |
| `backend/forecast.py`, `backend/form.py`, `backend/all_evidence.py` | Build compatible career, recent and role features without losing source context |
| `backend/optimization.py` | Add explicit assignment of batting positions and projected vacancies, reordering and feasible acquisition combinations |
| `backend/cover.py`, `backend/targets.py` | Compare in-house responses and compatible signings, remove default quality points and return concise rankings |
| `backend/app.py` and typed responses | Provide a shared team plan containing current XI, projected slots, needs, concise recommendations, assignment changes and evidence |
| `src/Eleven.tsx` | Render existing players, open positions, candidate previews and the reordered projected XI |
| `src/Squad.tsx`, `src/TeamPlan.tsx`, `src/Auction.tsx` | Use the shared needs and ordered recommendations, preserving context through bid review |
| `src/Scout.tsx`, `src/main.tsx`, types and domain | Apply auction-candidate scope, simplify controls and handle the expanded evidence contract |
| Documentation and Mathematics Mode | Explain actual objectives, constraints, evidence coverage and validated prediction methods |

Each projected position should return its number, duty, existing player or proposed candidate, vacancy state, rationale and supporting evidence. Each recommendation should return its target position or named teammate, required adjustments, eligibility checks and evidence strength. Include roster digest, scoring version and evidence cutoff in cache keys and exports. This is a proposed response contract, subject to consistency review during implementation.

## 12. Delivery sequence and acceptance

1. **Review existing work and freeze reference outputs.** Inspect CHECKPOINT, both reviewed editions and unfinished cover navigation. Record outputs for all ten teams before changing ratings or constraints.
2. **Implement positions and vacancies.** Add current and projected lineup contracts, role assignments and safe candidate previews. Demonstrate the SRH opening decision with Ishan and explain every downstream position change.
3. **Implement complete capability analysis.** Combine supported career and recent role evidence, evaluate in-house alternatives, and remove unsupported default points.
4. **Implement concise recommendations and prospects.** Apply suitability and feasibility checks, per-need limits, deduplication, reviewed domestic imports and the required scouting scope.
5. **Connect the pages.** Use one shared plan across Squad Intelligence, Team Plan, Smart XI and auction bid review. Keep simulated purchases reversible and exact in integer lakh.
6. **Validate and refine.** Run the tests below, inspect classroom and phone layouts, and publish the local QA and coverage reports. Deliver the usable local application with precise remaining limitations.

The following acceptance cases are required.

- A squad with one supported opener and one unresolved opening position shows exactly one opening vacancy. A bowler cannot fill it merely to reach eleven names.
- Moving an existing player to open neither purchases that player nor duplicates them. The affected position is reassessed and the batting order is regenerated.
- The SRH example uses the reviewed Abhishek and Ishan evidence. A simulated absence or tactical change is identified. “No opener available” appears only when the scenario supports that statement.
- Candidate previews respect eligibility and do not alter official membership or spend the purse. A simulated purchase recalculates the squad, vacancies, money and positions.
- All ten franchises pass the same suite. Renaming players, remapping IDs or rotating team labels with equivalent records preserves decisions apart from documented tie ordering. Changed capability or availability changes the relevant result.
- No unknown player gains 35 or 50 quality points from a fallback. Missing recent evidence can still lead to a supported career assessment.
- A well-supported uncapped prospect can lead a role shortlist. A thin or unsupported youth profile cannot gain confidence from age or a default score.
- Recommendations obey the three-per-need and six-per-team defaults, show no duplicate players, remain specific to actual needs and can correctly return fewer or zero candidates.
- Retained or traded players do not appear as purchasable scouting results. Keeper, bowling and overseas feasibility remain valid after every reorder, preview, purchase, undo and reset.
- Purse exhaustion, a full squad, unknown reserve, unavailable candidate, absent keeper, incomplete history, conflicting locks, new data import and a failed optional AI request produce clear results.
- A saved scenario restores its exact roster and feature versions. Evidence filters do not unexpectedly change a team XI or carry another team's shortlist into the current view.
- Desktop layouts at 1440×900 and 1920×1080 and phone layout at 390 pixels work with keyboard access, visible focus and no unintended overflow. Check the role-vacancy and candidate-review states visually.

Run the documented checks after application implementation.

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\ruff.exe check backend tests tests_server.py
.\.venv\Scripts\python.exe -m pytest -q --tb=short
npm run lint
npm run typecheck
npm run build
.\Start.ps1 -CheckOnly
npm test -- --reporter=list
```

Report executed results, performance observations, dataset availability and remaining gaps. For this document-only delivery, validation consists of checking the cited project inputs, document contents and links. Application implementation and browser verification are subsequent work.

## 13. How to report prediction quality

Evaluate future role performance separately from matching a franchise's auction targets. Use appropriate batting and bowling error measures on held-out historical periods. For recommendation relevance, compare saved top-three lists per need and top-six lists per team against an independently reviewed set of relevant targets. Show hits, denominators, uncovered needs and the same-pool reference ranking.

Document purchases, known bidding targets and analyst suitability judgments as different observations. A purchase list is incomplete evidence of everyone a team considered. Auction decisions must stay outside the features and training used to recreate this pre-auction recommendation.

“Most accurate” is the intended measured outcome. Until such evaluation exists, report evidence strength and suitability. No fixed accuracy percentage or perfect set of future purchases is promised.

## 14. Review questions for the evaluating model

Please assess whether this plan resolves the user's missing-position and shortlist-quality concerns, whether the SRH data correction is handled correctly, and whether the proposed position assignment prevents filling an XI with unsuitable players. Review the ranking basis, career and recent evidence, domestic format transfer, shortlist limits, API role and test coverage. Identify any unsupported cricket assumption or proposed complexity that does not help a franchise make a better auction decision.

