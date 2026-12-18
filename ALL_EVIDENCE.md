# All competitions

All uses the three T20 sources bundled in [history.zip](data/history.zip). They cover the IPL, men’s T20 internationals and the Syed Mushtaq Ali Trophy. There is no reviewed Vijay Hazare Trophy archive in this version. Missing matches and unresolved identities limit the totals. See [HISTORY.md](HISTORY.md) for dates, omissions, registry links, source digests and data provenance.

Contains information from [Cricsheet](https://cricsheet.org/) under the [Open Data Commons Attribution License 1.0](https://opendatacommons.org/licenses/by/1.0/).

## Reading a profile

The recent window starts on 1 January 2024 for the 2026 classroom editions. Career uses every available match up to the selected edition. Both windows include matches through the cutoff date. Every competition uses the same date range. New offline snapshots can pass a different start date.

In the 15 December 2026 edition, 385 of 484 tracked players have at least one linked appearance in the recent window. Among the 296 eligible shortlisted players, 199 have an appearance. A missing match history remains unknown. All uses the reviewed Cricsheet identifiers and never joins on a player name.

- **Recent form** shows the latest five recorded appearances, or fewer if necessary. Competition labels follow the individual matches. A player who did not bat or bowl has a blank for that discipline. Ties on date follow the archive’s match ID order.
- **Totals** add appearances, innings, runs, wickets and other counts across the three sources. Rates use the summed denominators. For example, strike rate is 100 times total runs divided by total balls faced. Each phase follows the same rule. No denominator means no rate.
- **Positions and consistency** use innings in which the player batted. The mean position weights each competition by innings. The population variance of runs includes variation both within competitions and between their means. Consistency requires two innings.
- **Role rating and comparison** use a single competition per player. A rated IPL profile takes priority, followed by a rated men’s T20I profile and then a rated SMAT profile. This explicit assumption keeps IPL evidence first and prevents selecting whichever rating happened to be highest. If none qualifies, the role rating remains unknown. A partial profile retains the largest available single-source sample with ties following the same priority.
- **Math mode** uses the full original model for each competition and role, including its original sample size, confidence, age of evidence, strengths, weaknesses and vectors. A player’s latest appearance in All may be more recent than the match used to date their role rating. Similarity compares players who share the same model. A single competition view can expose additional peers whose preferred model in All comes from another competition.

For example, Jitesh Sharma’s recent window includes 45 IPL, seven men’s T20I and 11 SMAT appearances. The latest five were in SMAT. He scored 10, 55, 57 and 51, then did not bat. The role rating uses his IPL sample. Opening position and phase totals reflect all three sources.

## Verification

Run `.\.venv\Scripts\python.exe -m pytest -q tests/test_all_evidence.py tests/test_history.py` from the project directory. The checks compare totals and dispersion with the original per-match rows, confirm the role models are unchanged, and cover earlier cutoffs, incomplete data and an invalid window.
