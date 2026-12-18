# IPL 2027 data and coverage

## What the model can know

CricIntel uses a **15 December 2026, end of day IST** pre-auction decision point. It also includes the 3 December edition to reproduce an earlier decision. Both contain reviewed player records, purses, status and evidence references. The project does not use auction results, buyer identities, bidding logs or live feeds to compute or test recommendations.

The published [registration notice](https://www.iplt20.com/news/article/1-220-players-feature-on-auction-register-for-tata-ipl-2027-player-auction) gives 1,220 registrations. We could verify individual records in the two published shortlists. We have no complete named register for the rest. Across the two editions, 300 distinct named candidates appear, including four removed before the cutoff. No names were invented to reach the announced total. The December 15 edition has no registration-only prospects. A separately documented registration can be scouted without conferring bidding eligibility.

| Effective day | Source check in IST | Teams | Members | Active shortlist | Inactive | Open places | Open overseas | Purse |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [3 Dec 2026](data/early.json) | 16 Dec 2026 10:28:35 | 10 | 184 | 282 | 0 | 66 | 25 | ₹295.60 Cr |
| [15 Dec 2026](data/yesterday.json) | 16 Dec 2026 17:02:20 | 10 | 182 | 296 | 6 | 68 | 27 | ₹305.30 Cr |

Timestamps distinguish retrospective collection from effective dates. On the original workstation the 15 December edition was published to SQLite at 17:09:38 IST on 16 December. A fresh installation records its own publication time. The historical archive was published at 10:26:29 IST on 16 December after its last download at 10:21:46 IST. Its latest match ended 14 December. Later scorecard corrections may be present in a retrospective archive. This demonstration is a retrospective reconstruction.

## Source and license register

| Input | Provenance and status | Local use |
| --- | --- | --- |
| Starting squads | [IPL retentions and trades](https://www.iplt20.com/news/article/tata-ipl-2027-player-retentions-announced), 18 Nov and the registration notice, 25 Nov | Membership and purse baseline. Retained player roles and departments are analyst annotations. Overseas affiliation is documented in [HISTORY](HISTORY.md). |
| Original list | [IPL announcement](https://www.iplt20.com/news/article/tata-ipl-2027-player-auction-list-announced) and [3 Dec list](https://www.iplt20.com/cms/files/jot2qw8s50z1/1C2rzkzPKzoAooxX6DUxJ2/98f575a1549feb25c4834476e1cfd4cb/TATA_IPL_2027_Auction_List_3rd_December.pdf) | 282 shortlisted rows. The source row and set remain attached to each player record. |
| Revised list | [IPL 15 Dec list](https://www.iplt20.com/cms/files/jot2qw8s50z1/1C2rzkzPKzoAooxX6DUxJ2/315745fb3787fc1463c336b0e14e108b/TATA_IPL_2027_Auction_List_15th_December.pdf) | 296 active player records with positive reserves. 282 minus 4 removed plus 18 added. Four removed records keep their earlier citation for review. |
| Adjustments | [IPL Punjab and Gujarat trade](https://www.iplt20.com/news/article/pbks-gt-complete-player-trade-involving-suryansh-shedge-and-gurnoor-brar), 9 Dec and [Cricbuzz withdrawals and purse statement](https://www.cricbuzz.com/cricket-news/141290/pbks-purse-up-to-inr-246-cr-after-jansen-withdrawal-shedge-trade), 15 Dec | Official trade. The last purse reconciliation and withdrawals rely on a **secondary** report. The affected members remain searchable and unavailable. |
| Rules | [IPL 2025–27 regulations](https://www.iplt20.com/news/article/ipl-governing-council-announces-tata-ipl-player-regulations-2025-27) and squad/overseas places in the dated statements | Squad planning uses 25 total and eight overseas. A maximum of four overseas in the eleven is a configurable assumption. The optimizer covers starters only. No Impact Player optimization or actual team sheet is claimed. |
| Match history and identity | [Cricsheet](https://cricsheet.org/), [People Register](https://cricsheet.org/register/), [ODC-By 1.0](https://opendatacommons.org/licenses/by/1.0/) | Contains information from Cricsheet. [Archive](data/history.zip) includes notices, source digests and match keys. [Scoring, exclusions and refresh procedure](HISTORY.md). |
| Photographs | [98 individual Wikimedia Commons credits](PORTRAITS.md) with original file, photographer, rights statement, date and checksum | Authorized local thumbnails with source and license links in profiles. Initials for all other records. No official team logos or implied endorsement. |

The IPL and secondary references provide cited factual inputs for a local educational project. Keep the original documents and website material subject to their publishers' terms. No open license is assumed for those sources. See the [IPL terms](https://www.iplt20.com/terms-and-conditions) and [image terms](https://www.iplt20.com/image-use-terms). This project supplies normalized records and source references. It contains no automated collector for those websites. Review reuse rights before distributing any data or photographs externally.

## Reconciliation at the decision point

| Franchise | Players | Overseas | Open | Overseas open | Purse in lakh |
| --- | ---: | ---: | ---: | ---: | ---: |
| CSK | 19 | 6 | 6 | 2 | 2,805 |
| DC | 16 | 4 | 9 | 4 | 3,950 |
| GT | 22 | 6 | 3 | 2 | 905 |
| KKR | 17 | 5 | 8 | 3 | 4,165 |
| LSG | 17 | 4 | 8 | 4 | 5,085 |
| MI | 16 | 6 | 9 | 2 | 3,025 |
| PBKS | 18 | 5 | 7 | 3 | 2,460 |
| RR | 19 | 5 | 6 | 3 | 2,705 |
| RCB | 20 | 7 | 5 | 1 | 1,415 |
| SRH | 18 | 5 | 7 | 3 | 4,015 |
| **All** | **182** | **53** | **68** | **27** | **30,530** |

The revised statement changes Gujarat by +30 lakh, Lucknow by +340 lakh and Punjab by +600 lakh. The combined purse rises by 970 lakh. The roster has 166 retained and 16 traded members. The other six directory records are two withdrawals and four removals. The terms “open” and “overseas open” overlap. Do not add the columns.

Of 296 shortlisted players, 214 are Indian and 82 overseas. The group includes 84 capped, 210 uncapped and two with unclassified cap status. There are 57 batters, 29 keepers, 100 all-rounders and 110 bowlers. Missing cap, style, hand, injury or availability information remains unknown. No dates of recovery or player preferences were inferred. In particular, 482 directory records have unconfirmed availability. Turning off provisional selection can make an XI infeasible.

## Evidence and uncertainty

| Dec 15 group | Entries | Cricsheet IDs | Recent IPL | Recent SMAT | Recent T20I | Any recent | Licensed images |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Squad | 182 | 181 | 169 | 94 | 92 | 180 | 60 |
| Active shortlist | 296 | 212 | 73 | 128 | 61 | 199 | 38 |
| Entire directory, including inactive | 484 | 399 | 246 | 222 | 159 | 385 | 98 |

Recent means 1 January 2024 through the decision day. A player can appear in multiple columns. Coverage counts recorded participants, including those who did not bat. Of the entire directory, the respective recent role-rating counts are 196, 178 and 144. The three competitions have different standards and remain separate. A missing record can indicate an unmatched identity or incomplete competition coverage. A specialist search requires observed role evidence. A player with no recent IPL sample may appear with domestic or international evidence selected. Ratings and clustering are analytical estimates.

The [review table](data/history-links.csv) has 254 exact-name matches with context, 145 reviewed initials or variants with context, and 85 unresolved identities. All 399 assigned identifiers agree with [the ID ledger](data/identities.json) and the December 15 file. No runtime name matching is performed. Twelve reported appearance counts disagree with the career archive. [HISTORY](HISTORY.md) records the exceptions, coverage gaps and two quarantined matches. Of 484 records, 386 use initials.

## Integrity and traceability

Each roster's source index contains the source key, URL, title, date and quality. Player fields include a stable ID, source key and row reference. Name, assigned role and status are distinct from the derived statistics. Prices and purses are integer lakh. The UI stores each hypothetical purchase in a separate scenario, revalidates the complete sequence and preserves the selected roster version. The cache also keys on the normalized roster digest, archive version, competition, window and scoring version.

| Verified edition | SHA-256 of validated JSON stored by SQLite |
| --- | --- |
| 3 Dec | `44a1d8b9ec58728080d292a3970786fc909c9746a2bce1798445958f44957a4c` |
| 15 Dec | `b67929d3ba5f29025536a360a07d29827cf667f7fbbefd1c64db10d5d369f26b` |

The raw JSON files differ from their serialized database representation. The reviewed archive is `score-v1-eecc0bff972f013a`, with file SHA-256 `fb48826522c848907c530e93c6f11060cbca4601c215f90e623ded6e8de9e24d`. The source manifest is inside the ZIP. See [import instructions](README.md), [coverage tests](tests/test_reviewed_data.py), [ratings](MATH.md) and [team fit calculations](TARGETS.md). If a reviewed source changes, keep the old edition, publish a fresh version and review changed coverage before using it in class.
