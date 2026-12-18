# CricIntel

**The Intelligence Behind Every XI.**  
Data-Driven Cricket Scouting and Squad Optimization Using Linear Algebra

CricIntel is a local IPL 2027 classroom application. Select a franchise to see a recommended XI from its retained and traded squad, recent form, named backups and a shortlist of affordable targets. The default decision point is **15 December 2026**. Change to 3 December to replay the earlier position. All transactions in the auction room are hypothetical.

[Overview](docs/overview.png) · [LSG opener analysis](docs/lsg-openers.png) · [Shepherd cover](docs/shepherd.png) · [RCB absence](docs/rcb-cover.png) · [Player profile](docs/player.png) · [Smart XI](docs/xi.png) · [Phone layout](docs/mobile-Team.png)

## Run on this computer

From PowerShell in the CricIntel folder, use the existing project environment and production build.

```powershell
.\Start.ps1
```

Open [CricIntel on this computer](http://127.0.0.1:8027). Keep the server running during the demonstration. Press Ctrl+C in that terminal to stop it. An existing running instance can be used directly. If the port is occupied by another program, use `.\Start.ps1 -Port 8028` and open the address it prints. Run `.\Start.ps1 -Rebuild` after UI changes. Restart the server after changes to Python or the data files.

The classroom build runs offline. It serves the browser app, fonts, photographs, API and historical data on loopback. External reference links require internet access only when opened. No API key, Gemini call, paid account, cloud database or external publication is needed. In OneDrive, keep the project and installed dependencies available locally before disconnecting.

## First setup on another Windows installation

Use a local copy containing the reviewed data and licensed assets. Tested with PowerShell 7, Python 3.13.5 x64, Node 24.14.0 and npm 11.18.0. From the project directory, run the following once with network access for pinned packages. Python 3.13 must be available as `python` or via the Windows launcher `py -3.13`.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm ci --ignore-scripts
npm run build
.\Start.ps1 -CheckOnly
.\Start.ps1
```

The Python environment and npm modules stay in this project. The launcher builds a missing UI if dependencies are present. A normal launch does not download anything or refresh the evidence. The first launch creates `.local/cricintel.sqlite` and validates both reviewed editions. Keep that local database if saved scenarios matter. Raw acquisition caches, test artifacts and local work files are excluded from version control. Serve the built application through the launcher so its API and assets share the same origin.

## Classroom demonstration

1. Open **Data sources**. Identify the 15 December 2026 snapshot, 10 franchises, 182 squad members, 296 shortlisted candidates and six inactive records. The comparison uses only matches through that cutoff.
2. In **RCB → Team plan**, choose **Find cover for → Romario Shepherd**. The retained XI stays in place. Read the assignment, compare the death strike rates and check the bowling risk. The plan distinguishes the pace all-rounder role from Kanishk Chouhan’s emergency batting cover. Use **Simulate absence** to test an actual change to the XI, then restore the player. This makes no claim about injury or franchise intentions.
3. In **Playing XI**, inspect the recent form and point breakdown of Jitesh Sharma and Suyash Sharma. Open Vicky Ostwal from the reserves and check his listed role, hand, bowling style and linked profile. Switch between **All competitions**, IPL, SMAT and men’s T20I or change the career window. Close the profile to verify the XI stays fixed. Change the pitch, locks, availability or strategy to run a new selection. **Math mode** explains the underlying role model and solver.
4. Select **LSG → Team plan → Opener**. Check who opens, where a candidate would bat and how they perform in the powerplay. Use **Export top 10** to capture the list and its rating-only baseline. Add two candidates to **Compare**. Open a profile to inspect similar players and the peer map.
5. **Squad intelligence** lists the starters most exposed if a replacement is required. Inspect the current deputies, role means, trust and recent results. **Review cover** opens an auction candidate. Under **Auction room** try a bid above the purse, then an affordable whole-lakh bid at or above reserve. Verify the change in purse, open places and measured form. The slider budgets up to three possible purchases. Save a scenario, undo and reload.
6. In **Hidden talent**, use **All competitions** or SMAT and inspect recent scoring speed and bowling control. **Player intelligence** lets you filter by record status and player attributes. Ctrl+K opens player search. On a phone use the navigation menu and the direct jumps to the XI or targets.

Scouting filters stay separate from the team model. That model always uses available T20 records from January 2024 to the selected snapshot. Scenario buys affect the sandbox and XI builder. The retained plan stays independent. A hypothetical absence affects this plan only and frees no money or contract slot. Switching franchise or edition clears the focus and absences. Old scenario quota fields are accepted for compatibility and ignored by selection.

### How to report overlap with independently verified targets

Freeze the exports for the teams and roles being evaluated **before** consulting any separate record of franchise interest. The file includes the team, cutoff, roster hash, history and scoring versions, evidence window, named cover, absences, ranked shortlist and `baselineByRating`. The baseline sorts the same filtered pool by role rating, places missing ratings last and breaks ties by player ID. Do not change the settings after viewing the comparison.

- Choose a fixed K in advance. For example, use the top three when a role has only five candidates. Taking every available name cannot distinguish the two rankings. Report how many candidates the app could evaluate and any lists shorter than K.
- For a team and role, let **P** be the first K distinct recommendations and **T** be independently verified targets, with IDs resolved manually. Keep an incomplete interest list clearly marked. Purchases alone cannot establish all players a team pursued.
- Report the overlap count, the share of suggestions confirmed (`|P ∩ T| / |P|`) and the share of documented targets recovered (`|P ∩ T| / |T|`). Use “unavailable” for a zero denominator. Report out-of-pool targets separately and keep the definition of T consistent. Repeat with the baseline and aggregate across all declared teams and roles.
- Keep comparison evidence outside the application. An isolated match is a case study. A claim of higher accuracy requires the same verified evaluation across competing methods. This build includes no measured auction prediction accuracy.

## Evidence and maintenance

Read [data sources and coverage](DATA.md), [history and scorecard checks](HISTORY.md), [photograph licenses](PORTRAITS.md), [target logic](TARGETS.md) and [mathematical methods](MATH.md). The registration total of 1,220 has no complete individually verified roster here. The app scores available records from the three separately labeled competitions. Dashes represent unavailable or undefined observations. A role rating requires adequate evidence. Selection uses the [form model](FORM.md), [combined evidence](ALL_EVIDENCE.md) and a provisional 35 for unmeasured form. [Profile sources](BIOS.md) cover batting hand and listed role for all 484 records. 458 have a known bowling style. Reviewed player portraits cover 98 records, with initials elsewhere.

### Review or correct an edition

The classroom database only accepts reviewed, pre-auction IPL 2027 inputs through 15 December 2026. Close the app for maintenance. Inspect versions and export the current normalized structure as a working file.

```powershell
.\.venv\Scripts\python.exe -m backend.store list
.\.venv\Scripts\python.exe -m backend.store export 2026-12-15 | Set-Content -Encoding utf8 .local\review.json
```

In that working file, supply a fresh version ID and retrieval time, preserve stable IDs, add dated citations and row references for corrections, then reconcile the totals. Use integer lakh, a valid status and separate registration and shortlist flags. An unresolved Cricsheet link stays null. Registration alone allows scouting only. Keep the supplied original JSON files unchanged. Use only individually verified records. See the [validator](backend/store.py) for all required fields and limits.

```powershell
.\.venv\Scripts\python.exe -m backend.store import .local\review.json
.\.venv\Scripts\python.exe -m backend.store list
```

A successful import selects the new immutable version. Invalid input is rejected and logged. A failed batch cannot partially replace a roster. To restore the bundled selection, run the command below. Refresh the browser after restarting.

```powershell
.\.venv\Scripts\python.exe -m backend.store rollback 2026-12-15
```

[History maintenance](HISTORY.md) documents the optional allowlisted Cricsheet download, cached rebuild, rollback and scheduler. Keep the reviewed archive unchanged for a reproducible demonstration. Updating historical data can change retrospective corrections. Review changed coverage and re-run checks before using a refreshed archive. There is no scheduled or live data collection enabled by default.

### Reuse with fresh pre-auction data

The separate offline runner accepts a reviewed file with the same schema and returns a JSON report without publishing a classroom snapshot. The following example uses the real December 15 edition.

```powershell
.\.venv\Scripts\python.exe -m backend.forecast --input data\yesterday.json --team LSG --focus opener
```

For another pre-auction planning cycle, provide a new reviewed input file and appropriate dated history. The runner uses the input's effective date and, by default, the current and previous two calendar years through that date. Select `--competition SMAT` or `--competition T20I`, `--window career` or repeat `--absent PLAYER_ID` as needed. The runner rejects outcome fields and validates citations, purse, roster, duplicates, previously assigned identities and register IDs. Review every new identity and applicable rule before use. The assumptions remain the same ten franchises, roster limits, roles, purse bounds and XI rules. A change to the format requires an explicit rules review. The runner does not obtain new inputs or change the cutoff of the web demonstration.

## Architecture

| Layer | Responsibility |
| --- | --- |
| React, TypeScript and Vite in [src](src/) | Accessible views, local fonts and images, chart labels and equivalent tables, filters, comparisons and offline exports. Lucide icons, CSS and SVG keep the client self-contained. |
| [FastAPI](backend/app.py) | Same-origin API on loopback. GET catalog, season and similar players. POST targets, workspace and scenarios. GET scenarios by ID. Bounded JSON requests and Pydantic validation. |
| [SQLite](backend/store.py) | Atomic versioned snapshots, stable identity checks, migrations, imports, rollback and separate, validated scenario plans. |
| [History](backend/history.py) and [forecast](backend/forecast.py) | Dated Cricsheet evidence via pandas, selected by competition and window. Shared assessment for the app and offline decision files. |
| [Analytics](backend/analytics.py), [targets](backend/targets.py) and [optimization](backend/optimization.py) | NumPy feature scoring, clustering, cosine similarity, PCA, SVD and SciPy binary optimization. The rankings are explainable decision scores. No trained auction probability model is assumed. |

## Verification

When setting up the test browser on a fresh computer, install Playwright's pinned headless Chromium into this project once. The current workspace already contains it.

```powershell
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $PWD '.local\browsers'
.\node_modules\.bin\playwright.cmd install --only-shell chromium
```

Run the checks from the project root. The browser suite starts the production build on port 8031 with an isolated temporary database. It rewrites screenshots under `docs`. Leave that port free. The tests do not require the classroom server on 8027.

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

See [QA results](QA.md) for measured timings, advisory checks and limitations, [product](PRODUCT.md) and [design](DESIGN.md) for decisions, and [skills inventory](SKILLS_SETUP.md) for the two verified user-scope Codex skills. Neither skill is an application dependency.

Contains information from [Cricsheet](https://cricsheet.org/) made available under [ODC-By 1.0](https://opendatacommons.org/licenses/by/1.0/). This is an independent educational project.
