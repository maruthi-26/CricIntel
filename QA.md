# CricIntel verification report

**17 December 2026 IST** · Windows x64 · Python 3.13.5 · Node 24.14.0 · npm 11.18.0 · Playwright 1.66.0 with its project-local Chromium headless shell. All tests ran inside CricIntel. PowerShell commands below use the project root. Only the approved API, browser and advisory checks needed local execution permissions beyond the sandbox. No application was published.

## Form and cover update on 17 December

- Passed all README checks with the production bundle. The Python suite passed **138 tests in 20.81 seconds**. Ruff, pip check, ESLint, TypeScript, the Vite build and the offline startup forecast passed. Vite reported the same third-party Lucide directive warnings. Dependencies are unchanged. The advisory scan records below belong to the earlier build.
- **10 Chromium workflows passed in 39.7 seconds** on port 8031. Thirteen axe checks returned no flagged violations for the tested rules. All ten teams produced a retained XI. The suite exercised 1920, 1440, 1164, 952, 768, 390 and 320 pixel layouts. Reviewed [the annotated profile](docs/ostwal.png), [the RCB XI](docs/rcb-selection.png), [named cover](docs/shepherd.png), [hidden talent](docs/talent.png) and [phone recommendations](docs/mobile-cover.png). Aligned the role labels and kept the score next to each player at the annotated width.
- Browser requests confirm that moving among all three competitions, All and career inside a profile causes zero workspace writes or recomputations. The lineup text remains identical. Tests check the named reserve evidence in the balanced XI, a simulated absence, a focused search without an absence and a comparison with the rating-only export.
- [Form tests](tests/test_form.py), [combined evidence tests](tests/test_all_evidence.py), [identity checks](tests/test_bios.py) and [cover tests](tests/test_cover.py) check the data boundary, denominators, identity changes, unknowns, player-specific comparisons, second backups and the five-spell limit. The solver matches independent enumeration on a constrained fixture. RCB selects Jitesh Sharma, Suyash Sharma and Romario Shepherd. The first direct cover for Shepherd is Shamar Springer. The interface also flags his recent bowling economy.
- The local production launch returned HTTP 200 on port 8027 and the expected lineup, No. 7 assignment, comparison and conditional cover. The application uses no auction outcome data. All covers IPL, SMAT and men's T20I. See [profile limitations](BIOS.md), [history](ALL_EVIDENCE.md) and [model assumptions](FORM.md).

## Archived verification before the form update

The results below describe the earlier role-target model. Its sample rankings, depth settings and timings have been superseded by the review above.

| Command | Observed result |
| --- | --- |
| `.\.venv\Scripts\python.exe -m pip check` | No broken requirements |
| `.\.venv\Scripts\ruff.exe check backend tests tests_server.py` | All checks passed |
| `.\.venv\Scripts\python.exe -m pytest -q --tb=short` | **116 passed in 11.70 s** |
| `npm run lint` | Passed |
| `npm run typecheck` | Passed |
| `npm run build` | TypeScript and production Vite build passed, 2,244 transformed modules |
| `.\Start.ps1 -CheckOnly` | Both dated editions listed, offline LSG opener forecast completed |
| `npm test -- --reporter=list` | **9 passed in 58.3 s** using one Chromium worker |
| `npm audit --audit-level=moderate` | No known vulnerabilities reported |
| `.\.venv\Scripts\python.exe -m backend.forecast --input data/yesterday.json --team LSG --focus opener` | Five names, led by Pathum Nissanka and Atharva Taide. The startup check also runs the command. |

The advisory scan used a separate project-local audit installation. The following command reported no known vulnerabilities. The audit used exact versions from the pinned dependency list with dependency resolution disabled. The lock does not pin wheel hashes. These are point-in-time checks of reported advisories.

```powershell
$env:PYTHONPATH = (Resolve-Path '.local/audit')
.\.venv\Scripts\python.exe -m pip_audit -r requirements.txt --no-deps --disable-pip --progress-spinner off
```

Vite issued non-fatal module directive warnings for Lucide's `use client` annotations. The app uses client rendering and the production icons and controls worked in Chromium. The test runner also printed a console color preference warning. The separate [offline design scan](SKILLS_SETUP.md) retained one stylistic warning about Inter. The application lint and accessibility results are independent of that style preference.

## What was verified

- [Import and API tests](tests/test_api.py) validate both reviewed editions, exact purse sums, immutable snapshots, reverse identity uniqueness, rollback, invalid timestamps, later-edition exclusion, eligibility, duplicate IDs, unsupported purchases, integer bids, slot limits and saved scenarios. Rejected decisions preserve the last accepted state. API tests run against disposable SQLite files.
- [Delivery tests](tests/test_history.py) exercise wides, no-balls, byes, leg byes, dismissals, non-striker run-outs, shortened innings, competition boundaries and archive integrity. Historical IPL finals, Virat Kohli's batting totals and an international final are compared with reference records. The dated sources and qualifications are in [HISTORY](HISTORY.md).
- [Data checks](tests/test_reviewed_data.py) reconcile 484 audit rows and the 399 approved identity mappings. They check source references, cap status unknowns, recent match coverage, every photograph's player and credit entry, local path, licensed source and file digest. The browser separately decodes all 98 portrait files.
- [Linear algebra](tests/test_analytics.py) covers null and constant inputs, small samples, rank and numerical null space, covariance eigendecomposition, SVD, energy, similarity, role separation and scoring. [Optimization](tests/test_optimization.py) compares binary selections with independent exhaustive enumeration across strategies, surfaces and budgets. Additional enumeration covers the optional batting coverage objective, both enabled and disabled. Locks and inadequate evidence cannot create coverage credit.
- [Team plans](tests/test_targets.py) check every retained XI and every eligible candidate against the team and budget. They check role-specific samples, unduplicated coverage bonuses, simulated absences, missing evidence, registration-only prospects and infeasible lineups. [Fresh inputs](tests/test_forecast.py) use the two reviewed files to verify changed coverage, the history horizon, isolated analysis, and rejection of identity changes and event fields. No later auction information was supplied to a model.

### Browser workflows

The [Playwright suite](tests/classroom.spec.ts) runs the production frontend with the real FastAPI service and an isolated test database on loopback. The failure tests intentionally simulate a refused response and an interrupted request.

1. RCB finisher cover and LSG opener depth, including a changed role target, export with baseline, two- and three-player comparison and bid review.
2. Squad gap to candidate comparison, rejected low and high bids, simulated purchase, save, undo, restore, new squad, all strategies, availability conflict, Math mode and reset.
3. Keyboard search, licensed profile photo, similarity, PCA zoom, evidence changes inside a profile, missing records, recent/career windows, competition isolation and preservation of the earlier snapshot.
4. Rejected workspace action, retained prior state and successful retry after an unavailable startup catalog.
5. Accessibility and responsive checks with narrow navigation, phone anchors and candidate-to-bid navigation.
6. Simulated missing portrait, initials fallback, last overseas place, blocked second overseas bid and undo.
7. All ten team plans, eleven retained starters each, absence persistence across views and isolation from the purchased sandbox squad.
8. Batting coverage switch, manual Virat Kohli to Devdutt Padikkal swap and reversal, pace preference, point breakdown, keyboard budget controls and recovery from zero budget.
9. Disallow non-local browser requests, reload, decode every authorized player image and inspect the LSG XI at phone width.

Axe found zero violations in **13 scanned states** using WCAG 2.0/2.1 A and AA tags. These comprise the nine main views, a populated comparison, a player profile, the mathematics dialog and a mobile team plan. The test checked the nine main views at 768, 390 and 320 pixels wide with no document-level horizontal overflow. Wide comparison and statistic tables have their own scrolling areas. Automated scans do not establish complete accessibility conformance. Other browser engines, a physical phone, assistive-technology sessions and real projector hardware were not tested.

### Rendered review and changes

- Inspected the [1920×1080 overview](docs/classroom.png), [1440×900 overview](docs/overview.png), [RCB backups](docs/rcb-cover.png), [LSG role analysis](docs/lsg-openers.png), [auction room](docs/auction.png), [squad comparison](docs/squad.png) and [XI builder](docs/xi.png). The original final role button wrapped alone. A compact grid keeps the role counts together. The comparison badge now fits the rail.
- Inspected [comparison](docs/comparison.png), [hidden talent](docs/talent.png), [profile](docs/player.png), [peer map](docs/pca.png) and [mathematics](docs/mathematics.png). Profiles can now switch evidence while open. Missing measures remain visible. The browser confirms that a portrait loads and that a missing thumbnail fails gracefully. Narrowing the map styling to the plotted SVG restored the zoom icons to their intended size. The test verifies the full chart viewport and icon spacing.
- Inspected the [phone overview](docs/mobile-Overview.png), [phone team plan](docs/mobile-Team.png), [phone XI](docs/mobile-xi.png) and [phone auction](docs/mobile-Auction.png) at 390×844. Added jump links for the long stacked plan and bid sections and tested their keyboard behavior. Corrected spoken names that omitted visible controls and removed an asynchronous checkbox reversal. An earlier induced network failure produced a Windows disconnect message. The final test waits for the prior request to complete before exercising startup failure.
- The initial individual-only objective selected just one of LSG's two observed openers. Added a six-point soft preference per covered batting place with separate reporting and a disable switch. The final retained XI starts Arshin Kulkarni and Aiden Markram, while the squad still needs a third opener for reserve coverage. These are modeling assumptions, with the calculation in [MATH](MATH.md). No franchise-specific rule or player-specific ranking adjustment was added.

## Timings

```powershell
.\.venv\Scripts\python.exe -m pytest -q -s tests/test_api.py::test_measured_cached_reads_and_optimization
```

An isolated ASGI run with cleared analytics and history caches measured 126.0 ms for the first season response. Across ten franchises, cached season responses took 27.4 ms median and 30.1 ms maximum. One reserve basket and three XI solves together took 33.8 ms median and 39.1 ms maximum per workspace response. These measurements include local request handling and serialization. They exclude network transit and painting.

A separate production smoke check started [Start.ps1](Start.ps1) on 127.0.0.1:8027, verified HTTP 200 and both catalog versions, blocked requests outside loopback, decoded 98 photos and navigated to LSG's opener plan and phone XI. The final fresh Chromium page reached the five recommended targets in 530 ms on this machine. This was one local run. There were no external requests or uncaught page errors in that check.

## Interpretation

These results verify the implementation against defined constraints and observed data. They cannot measure how often a franchise would pursue the suggested players. The [classroom comparison procedure](README.md#how-to-report-overlap-with-independently-verified-targets) keeps that assessment separate. Coverage limitations, estimated roles, unavailable names and source qualifications remain in [DATA](DATA.md).
