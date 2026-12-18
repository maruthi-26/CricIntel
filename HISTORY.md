# CricIntel historical evidence

Contains information from [Cricsheet](https://cricsheet.org/) made available under the [Open Data Commons Attribution License 1.0](https://opendatacommons.org/licenses/by/1.0/). See [licensing](https://cricsheet.org/licensing/), the [People Register](https://cricsheet.org/register/), [JSON format](https://cricsheet.org/format/json/) and [download catalogue](https://cricsheet.org/downloads/). CricIntel derives its own aggregates and identity links. No endorsement is implied.

## Snapshot and coverage

`data/history.zip` is the portable classroom dataset. It preserves the three original README and LICENSE notices, people.csv and names.csv. Its manifest.json records source URLs, SHA-256 digests, UTC retrieval timestamps from the original downloads' file timestamps, per-season coverage and build version. The bundled version is `score-v1-eecc0bff972f013a`. The last download completed on 16 Dec 2026 at 04:51:46 UTC, with publication at 04:56:29 UTC. Each competition CSV has one participant row per match, keyed by Cricsheet ID and match ID. Each competition's matches.json indexes scores, season, revision, data version, flags and played-through date. The original delivery JSON corresponds to the match ID followed by .json in its source ZIP.

| Source | Date range | Accepted matches | Unique participants | 2024 onward |
| --- | --- | ---: | ---: | ---: |
| [IPL](https://cricsheet.org/downloads/ipl_json.zip) | 18 Apr 2008 – 31 May 2026 | 1,243 | 809 | 312 |
| [Syed Mushtaq Ali Trophy](https://cricsheet.org/downloads/sma_json.zip) | 2 Jan 2016 – 6 Dec 2026 | 827 | 1,785 | 662 |
| [Men's T20I](https://cricsheet.org/downloads/t20s_male_json.zip) | 17 Feb 2005 – 14 Dec 2026 | 3,678 | 4,859 | 3,034 |

All figures describe this archive. SMAT coverage is particularly incomplete (eight matches in 2024/25 and none in 2025/26). Cricsheet withheld 166 men's T20Is under its Afghanistan policy. Eleven T20I files flag 50 scheduled overs despite T20 classification and at most 20 observed overs. They retain their observations and a conflict count. Missing metadata affects 616 SMAT and 403 T20I matches, often umpire data and occasionally impact players or powerplay indicators. Missing appearance records remain unknown. Files 1130677 (SMAT, KV Sharma) and 1229824 (T20I, J Butler) put a single identifier on both teams. The entire matches were quarantined.

### Reviewed identity links

The reviewed roster references are embedded in [3 December](data/early.json) and [15 December](data/yesterday.json) under `sources`. On 16 Dec 2026, the review joined official roster IDs to the [register](https://cricsheet.org/register/) and actual match participants. The static decision table `data/identities.json` records reviewed mappings. The classroom runtime reads these links from each immutable edition. `data/history-links.csv` records each reviewed name, register identifier, match examples through 3 Dec 2026, appearance comparison and unresolved rows. Match references use date, team and source match ID. Review used full names and aliases, initials, franchise, national or state team, prior IPL appearances and role context where available. Some associations are analyst judgments, especially initials. Recheck when importing corrections. No runtime fuzzy joins occur.

| Snapshot | Linked | Recent IPL | Recent SMAT | Recent T20I | Any recent evidence |
| --- | ---: | ---: | ---: | ---: | ---: |
| 3 Dec | 383 / 466 | 241 | 218 | 149 | 369 |
| 15 Dec including removed records | 399 / 484 | 246 | 222 | 159 | 385 |
| 15 Dec shortlisted | 212 / 296 | 73 | 128 | 61 | 199 |

The 3 December retained and traded group has 183 links out of 184. The 15 December group has 181 links out of 182. Harnoor Pannu remains unresolved. R70 uses Kolkata's [Saurabh Dubey](https://www.iplt20.com/news/article/kkr-srh-pick-player-replacements-for-tata-ipl-2026), registered as SR Dubey, rather than the exact-name Uttar Pradesh record. R53 uses Gujarat's Rashid Khan. R102 uses Mumbai's RG Sharma. A237 uses Odisha's LM Yadav. A117, A149, A221 and A253 have conflicting same-name records and remain unresolved.

Independent checks of name variants used [Yashvardhan Dalal](https://thesportstak.com/cricket/players/yashvardhan-dalal-profile-122611), [Aman Bhadoriya](https://cricketarchive.com/Archive/Players/1593/1593552/1593552.html), [Dheeraj Kumar](https://leaguestats.online/cricket/players/m-dheeraj-kumar/), [Ankit Dabas](https://cricketarchive.com/Archive/Players/1754/1754918/1754918.html), [Irfan ul Haq](https://www.cricbuzz.com/profiles/21758/irfan-ul-haq), [Swastik Chikara's earlier listing](https://documents.iplt20.com/bcci/documents/1765284319912_TATA%20IPL%202026%20-%20Auction%20List%20-%209.12.25.pdf#page=7), [Aman Rao](https://www.cricbuzz.com/profiles/1465819/aman-rao) and [Jammu & Kashmir v Punjab](https://cricketdatabase.com/live/2026-11-22-jammu-kashmir-v-punjab) for A258 and A265. That secondary scorecard reports 34 conceded by VY Sharma. Cricsheet 1546741 records four leg byes at 6.6 and yields 30 conceded. We preserve the delivery data and flag this disagreement.

The auction list's IPL appearance field and the archive differ for 12 linked players with positive counts (A18, A22, A26, A34, A37, A44, A48, A128, A129, A188, A283, A297). Keep both definitions visible. A recorded zero in the official column is distinct from an empty archive column.

`data/origins.json` records the cricket affiliation of the 55 overseas players from the November retention list. It uses the latest international team represented through 18 Nov 2026 for 52 players, with reproducible T20I match IDs under origin_source. For R11, R53 and R109, the [ICC's confirmed 2026 squads](https://www.icc-cricket.com/tournaments/mens-t20-world-cup-2026/news/final-squads-for-icc-men-s-t20-world-cup-2026-confirmed) verify Afghanistan. Affiliation does not establish nationality, birthplace or availability.

## Scoring and checks

The classroom recent filter starts on 1 Jan 2024, covering the three latest completed IPL seasons. Career includes the available archive. Each competition is evaluated separately through the snapshot's effective day, inclusive. A multi-day game uses its last day. Data reconstructed later can contain retrospectively corrected scorecards. Recent form shows the five latest appearances by date then match identifier. A blank means the player did not bat or did not bowl. Consistency uses population standard deviation of runs across batting innings with at least two observations. Position averages first appearance at the crease, striker then partner for the opening pair. Match counts use the source's participant lists including named impact substitutions.

* Exclude Super Overs. Runs include runs off the bat. Balls faced exclude wides and include no-balls. Fours and sixes exclude non-boundaries. Batting average divides by dismissals, strike rate and boundary rate use 100 balls. Retired hurt and retired not out add no dismissal. Retired out and run-outs count against the dismissed player.
* Legal balls exclude wides and no-balls. Bowlers concede bat runs, wides and no-ball extras. Byes, leg byes and penalties stay outside conceded runs. Bowler credit covers bowled, caught, caught and bowled, lbw, stumped and hit wicket. Bowling average and strike rate divide conceded runs and legal balls respectively by wickets. Economy uses six legal balls per over. Zero denominators produce null. The spells count denotes matches or phases with bowling activity.
* Fixed phase bins use overs 1–6, 7–15 and 16–20 even in shortened games. Shortened flags use reduced target overs, scheduled length or D/L. Changed powerplays compare reported boundaries with a standard first six overs. Missing source flags may leave some changes undetected.

The tests reconcile team and participant totals with the [2025 IPL final scorecard](https://www.iplt20.com/matches/9d39ed1b-0cee-4eff-a018-e6f7e1e59a17/royal-challengers-bengaluru-vs-punjab-kings/scorecard), the [2026 final report](https://www.iplt20.com/news/article/tata-ipl-2026-final-rcb-v-gt-match-report), [Kohli's seasons](https://www.iplt20.com/players/3c2267a5-45fa-4fac-8a29-9b78947f5f6c/virat-kohli/stats?timeline=2024) and [2024 T20 World Cup final](https://www.icc-cricket.com/tournaments/t20cricketworldcup/news/live-india-and-south-africa-face-off-in-t20-world-cup-final). These are representative checks.

## Refresh on Windows

Run from CricIntel in PowerShell after installing the project dependencies. Close the application during maintenance and restart afterwards. The bundled archive needs no refresh for offline use.

```powershell
.\.venv\Scripts\python.exe -m backend.history_import fetch
.\.venv\Scripts\python.exe -m pytest -q tests/test_history.py
```

The fetch subcommand contacts only the five allowlisted Cricsheet URLs in the manifest. It uses a 60-second network timeout, up to three attempts on transport or server errors and exponential backoff. Cached mode accepts the original zip files and both register CSVs under `data/raw`. Preserve download timestamps for manual imports. Cached mode takes the file modification time as the retrieval proxy.

```powershell
.\.venv\Scripts\python.exe -m backend.history_import cached
```

The importer bounds reads, rejects unexpected paths without extracting members, validates teams, registry, format, delivery arithmetic and coverage, then publishes via same-volume replacement. Failures leave the active archive unchanged. Runs are recorded in `data/raw/history-sync.jsonl`. After a successful refresh, restore the prior local archive with the following command if checks fail.

```powershell
.\.venv\Scripts\python.exe -m backend.history_import rollback
```

Only when maintaining a separate working copy for new evidence, consider an optional weekly refresh. To configure it, set Windows Task Scheduler's program to the absolute path of `.venv\Scripts\python.exe`, its arguments to `-m backend.history_import fetch` and its working directory to this project. Use the current user without elevated privileges, avoid concurrent runs and inspect the log before class. No task is installed by CricIntel. This updates historical evidence only. Review roster links separately for any new IDs or source revisions.
