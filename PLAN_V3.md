# CricIntel · Plan 3 for review

**Awaiting approval.** This proposal covers all ten franchises using the 15 December 2026 pre-auction data. It does not use auction results. The first priority is to answer a practical question for any team. If a player cannot play, which duties would the team lose and who could actually take them on?

## 1. Make auction recommendations specific to the player and team

Use the same method for CSK, DC, GT, KKR, LSG, MI, PBKS, RR, RCB and SRH. Player names and team codes identify records. They never add points or guarantee selection.

1. Start with the retained and traded squad. Select the XI from observed performances, positions, strength of opposition where supported, phase results, recent consistency and the chosen conditions. Keep match feasibility rules visible. Do not turn role counts into a demand for signings.
2. For each starter, identify the job from actual appearances and usage. For a pace all-rounder this may include late hitting, the ability to take wickets and run control in the overs they normally bowl.
3. Recompute the feasible XI without that player. Show the strongest in-house option, the jobs others would have to absorb and any overseas swap. If the bench already covers the duties well, say so. If the evidence is insufficient, show the uncertainty.
4. Search the full eligible pool for plausible replacements. Separate **direct cover** with support for the main duties, **partial cover** needing a named adjustment elsewhere and **needs review** when only historical or thin evidence exists. Keep a player in consideration for every compatible teammate. Do not force one global assignment onto every search.
5. Compare each candidate against the best feasible in-house response in the same conditions. Prioritize the improvement to the affected XI, role fit and reliability. Check the purse, reserve price, squad capacity and overseas limits. Do not invent an expected sale price. Rank a first backup, a second option or a replacement only when the evidence warrants it. If the user selects a reserve, identify that explicitly.
6. Show the named teammate, position, decisive batting and bowling figures, dates, sample, price, trade-off and alternative. Keep this assignment consistent from Team Plan and Squad Intelligence through Review bid. A backup search leaves the starter in place. A simulated absence changes the XI only in that scenario.

### Example to test the method

Romario Shepherd is a retained pace all-rounder with recent evidence of finishing. The current strict filter drops two shortlisted pace all-rounders before comparing their careers. Both should be explainable in the candidate review.

| Player | Evidence available in the project | Proposed assessment |
| --- | --- | --- |
| Keemo Paul | Three recent T20Is, eight wickets at 11.30 economy, one batting innings. The career archive contains 8 IPL and 24 T20I appearances. | Review his wicket-taking and lower-order history. Flag the cost of his overs and the thin recent finishing sample. |
| Ben Stokes | No appearances in the bundled 2024–26 window. The career archive contains 45 IPL and 41 T20I appearances, with a mean batting entry of 4.45. | Review the historical all-round role, the batting position difference and the lack of recent evidence. |

These examples are checks on the method. Neither player is promised a rank. Missing recent records in the three covered competitions cannot establish retirement or current fitness. The same review must work for openers, keepers, middle-order batters, finishers, pace and spin bowlers across all squads.

## 2. Show auction candidates only in scouting

The [reviewed edition](DATA.md) contains **296 shortlisted candidates**, 166 retained players, 16 traded players and 6 removed or withdrawn records. The reported 1,220 registrations do not include a complete named register in this project. In the default recent view, 11 of the 63 current Hidden Talent results belong to retained players. Of the 296 candidates, 199 have a recorded appearance in the window and 157 have a role rating.

- Use one shortlist rule for Player Intelligence, Compare Players, Hidden Talent, their search suggestions and comparable alternatives. Require a verified auction entry and no current team. Exclude retained, traded, withdrawn, removed and confirmed unavailable players. Exclude players already bought in the active simulation from further bidding.
- Distinguish retirement from all professional or relevant franchise cricket from international retirement alone. Exclude confirmed retirements effective by the cutoff. The current file has no dedicated retirement field. Keep unverified cases visibly provisional and never infer retirement from age, missing matches or a single national-team announcement.
- Keep all eligible prospects searchable. Rank Hidden Talent only when recorded performances support the case for an underrated pick. Show recent runs and strike rate, wickets and economy, phase performance, consistency and reserve value as relevant. Label small samples. Keep the full squad profiles accessible from team pages.
- Remove the Snapshot dropdown from working pages and retain a read-only cutoff in Data Sources. Preserve dated input versions and saved scenario provenance. Remove the redundant roster Status filter and column. Retain role, country, capped/uncapped and availability filters.

## 3. Keep evidence controls simple

Keep **All competitions** as the default, alongside IPL, Syed Mushtaq Ali Trophy (SMAT) and men's T20I. The source already provides All. Verify it appears consistently in every scouting view. Keep Career for the available archive, recent 2024–26 through the cutoff, and add a 2024–25 comparison window. Show coverage dates. Changing a scouting filter must leave the team XI unchanged.

Ranji Trophy and Vijay Hazare Trophy would need separately reviewed match data. They are different formats from SMAT. If included later, show their performances separately and validate their relevance before using them in a T20 prediction. No unreviewed collection is proposed.

## 4. Validate before claiming improvement

- Freeze the present scorer and a simple role-rating ranking as baselines. Test an offline statistical model only if the historical samples permit. Train on earlier matches, tune on later periods and leave the final period untouched for testing. Rebuild inputs as of each cutoff to avoid future information.
- Evaluate future role performance on held-out matches. Compare batting and bowling errors, results by role, coverage and sample sizes against both baselines. Keep the simpler method if the model fails to improve reliably. No Gemini or Groq key is needed for this work.
- Measure auction-target overlap separately. Save dated top-five and top-ten lists for each franchise before comparison. Use independently verified targets only for evaluation, never for training or ranking. Report hits and denominators, compare against the same eligible pool, and distinguish unknown bidding activity from a confirmed miss. Without those records, leave auction accuracy unreported.
- Verify both historical editions and every franchise. Rename players, remap IDs and rotate team labels with the same stats. The decisions must follow the records. Change a player's form or availability and verify the model responds. Test in-house cover, overseas restrictions, exhausted purses, no valid backup, no data and switching franchises mid-review.
- Run the README checks and inspect classroom and phone layouts. Verify that no retained or traded player appears in any auction-only scouting result, that the bid screen preserves the named assignment, and that the demonstration runs offline.

## Approval

The recommended first release is the all-team cover analysis, auction-only scouting and simpler evidence controls, with published baseline results. Adoption of a trained model depends on measured improvement. No external API, publication or live auction feed is part of this proposal.
