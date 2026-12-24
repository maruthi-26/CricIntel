# CricIntel

**The Intelligence Behind Every XI.**  
*Data-Driven Cricket Scouting, Auction Strategy, and Squad Optimization Using Linear Algebra*

CricIntel is a local, offline-capable **IPL 2027 pre-auction decision-support platform** built with **FastAPI, SQLite, NumPy/SciPy/pandas, and React + TypeScript**. It analyzes all 10 IPL franchises at the **15 December 2026** pre-auction decision point (with replay support for **3 December 2026**) using verified Cricsheet match history—never post-cutoff auction outcomes.

[Overview](docs/overview.png) · [LSG opener analysis](docs/lsg-openers.png) · [Shepherd cover](docs/shepherd.png) · [RCB absence](docs/rcb-cover.png) · [Player profile](docs/player.png) · [Smart XI](docs/xi.png) · [Phone layout](docs/mobile-Team.png)

---

## Problem Statement

Preparing for an IPL mega/mini-auction requires franchise analysts to solve several coupled problems under strict rules:
1. **Noisy, multi-league player samples:** Shortlisted players come from IPL, T20Is, SMAT, and global T20 leagues with vastly different sample sizes, phases, and competition standards. Treating missing data as zero or pooling raw averages misranks players.
2. **Squad structural blind spots:** Retaining 16–22 players leaves hidden single points of failure (SPOFs), phase bowling gaps (Powerplay/Middle/Death), handedness imbalances, and overseas-cap bottlenecks.
3. **Budget & slot feasibility:** Ranking targets by raw rating ignores remaining purse, minimum-squad reserve requirements (`₹30 L/slot`), overseas slot limits, and whether a player actually improves the team's Best XI.
4. **Explainability:** Black-box predictions without sample sizes, confidence gates, or mathematical transparency cannot be audited in an auction room or academic review.

---

## How CricIntel Solves It

1. **Immutable Pre-Auction Snapshots & Identity Resolution:**
   - Stores versioned, SHA-256-verified snapshots ([3 Dec](data/early.json) and [15 Dec](data/yesterday.json)) in SQLite (`backend/store.py`) with zero fuzzy name-matching (`399/484` verified Cricsheet links in `data/history-links.csv`, `199` reviewed bio profiles in `data/bios.json`, `98` licensed portraits in `PORTRAITS.md`).
2. **Phase-Split Context-Ridge & Empirical-Bayes Scoring:**
   - `backend/evaluation.py` fits a recency-weighted (`600d` half-life), phase-split (`powerplay`, `middle`, `death`) sparse Ridge runs-above-par model (`context-ridge-v2`) across **11,244 pre-cutoff T20 matches** (`data/history.zip` + `data/extra_t20.zip`), validated chronologically (`<= 2024-12-31` predicting `2025–26`) against Empirical-Bayes baselines on both pooled and IPL-only splits.
   - `backend/planner.py` enforces Starter Readiness Gates (`Ready`, `Backup`, `Development`, `Unavailable`) and competition-weighted shrinkage.
3. **8-Rule Needs Engine & Market Modeling:**
   - `backend/needs.py` and `backend/market.py` detect lost roles, SPOF starter backups (including non-XI overseas spearheads), and composition gaps across all 10 franchises, then rank eligible targets using capability fit, `xi_runs_gain`, 9-rival modeled demand, 2026 comparable IQR price bands, and `₹30 L/slot` walk-away limits.
4. **Constrained MILP Optimization (`scipy.optimize.milp`):**
   - Solves 11-player Playing XI selection (`6` PP / `9` Mid / `5` Death overs, `>= 1` keeper, `<= 4` overseas, pitch/strategy modes, manual locks/swaps) and multi-target auction purchase portfolios.
5. **Interactive Linear Algebra (Math Mode) & Optional AI:**
   - `backend/analytics.py` exposes live M1–M10 linear algebra artifacts (z-score standardization, pivoted QR, rank/nullity, covariance eigendecomposition, PCA 2D scatter, SVD reduction, cosine similarity, 3-means clustering).
   - `backend/assistant.py` provides optional Gemini Flash-Lite scouting with DB-fact validation and full offline fallback (`Local mode`).

---

## Key Features

- **Overview:** 10-franchise pre-auction Context-Ridge runs-above-par rankings and top shortlisted auction impact prospects.
- **Team Plan & Needs:** Franchise gap report, named starter cover (`Find cover for`), hypothetical `Simulate absence`, tailored target shortlist (up to 10 per team), and CSV/JSON export with rating-only baseline.
- **Playing XI & Lineup Plan:** Interactive cricket field diagram, Balanced/Batting/Bowling strategies, pitch selector, manual player swaps/locks, and 20-over phase bowling allocation.
- **Auction Room & Squad Intelligence:** Live hypothetical bid sandbox (`Simulate buy`, undo/reset, local scenario save/load), purse & slot enforcement, and market price bands.
- **Player Intelligence, Compare & Hidden Talent:** Search (`Ctrl+K`), filter, 2–3 player comparison, cosine/SVD similarity, PCA peer map, and uncapped/low-exposure discovery.
- **Data Sources & Math Mode:** Coverage audits, 1-click reviewed domestic/youth pack imports (`state_t20`, `vijay_hazare`, `u19`, `first_class`), and contextual linear algebra breakdowns.

---

## Quick Start (Windows)

```powershell
.\Start.ps1
```

Open **http://127.0.0.1:8027** in your browser (`.\Start.ps1 -Port 8028` for another port, `.\Start.ps1 -Rebuild` after UI edits).

### First-Time Setup
Tested with **Python 3.13.5**, **Node 24.14.0**, and **npm 11.18.0**:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm ci --ignore-scripts
npm run build
.\Start.ps1 -CheckOnly
.\Start.ps1
```

### Offline CLI Forecast Runner
```powershell
.\.venv\Scripts\python.exe -m backend.forecast --input data\yesterday.json --team LSG --focus opener
```

---

## Architecture

| Layer | Location | Responsibility |
| --- | --- | --- |
| **Frontend** | `frontend/src/`, `frontend/public/` | React 19 + TypeScript + Vite SPA (9 views, accessible controls, local fonts/portraits & cricket backgrounds) |
| **API & Serverless** | `backend/app.py`, `api/index.py`, `vercel.json` | FastAPI same-origin server + Vercel Python entrypoint (`/api/*`) with security headers |
| **Storage** | `backend/store.py`, `backend/manager.py` | SQLite (`user_version=3`, `/tmp/cricintel.sqlite` on Vercel), immutable snapshot validation, scenarios |
| **Scoring & ML** | `backend/planner.py`, `backend/evaluation.py`, `backend/form.py` | Readiness gates, EB shrinkage, phase-split Context-Ridge, chronological backtesting |
| **Needs & Market** | `backend/needs.py`, `backend/market.py`, `backend/cover.py` | 8-rule gap engine, rival demand, price bands, Best-XI runs gain |
| **Math & MILP** | `backend/analytics.py`, `backend/optimization.py`, `backend/targets.py` | Linear algebra (QR, SVD, PCA, cosine, 3-means) and HiGHS MILP solvers |
| **Data & Docs** | `data/`, `PRODUCTION_PLAN.md` | Verified JSON/ZIP/CSV archives, consolidated rules/math/QA/portrait attributions |

### Where Data & AI Keys Come From
- **Match History & Stats:** [Cricsheet](https://cricsheet.org/) (`ODC-By 1.0`, `11,244` pre-cutoff T20 games in `data/history.zip` and `data/extra_t20.zip`, refreshable via `python -m backend.history_import fetch`).
- **Squads & Auction Lists:** Official IPL 2027 pre-auction retention/auction PDFs & announcements (`data/early.json`, `data/yesterday.json`, `data/bios.json`, `data/history-links.csv`).
- **Gemini AI Reports:** Configured via `GEMINI_API_KEY1`, `GEMINI_API_KEY2`, and `GEMINI_MODEL` in `backend/.env` locally or in **Vercel → Settings → Environment Variables** (`backend/assistant.py`).

---

## Verification

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\ruff.exe check --no-cache api backend tests tests_server.py
.\.venv\Scripts\python.exe -B -m pytest -p no:cacheprovider -q --tb=short
npm run lint
npm run typecheck
npm run build
.\Start.ps1 -CheckOnly
$env:PLAYWRIGHT_BROWSERS_PATH = Join-Path $PWD '.local\browsers'
npm test -- --reporter=list
```

For detailed rules, checkpoint history, mathematical formulas, data provenance, QA methodology, and portrait attributions, see [PRODUCTION_PLAN.md](PRODUCTION_PLAN.md).

---

*Contains information from [Cricsheet](https://cricsheet.org/) made available under [ODC-By 1.0](https://opendatacommons.org/licenses/by/1.0/). Independent educational project.*
