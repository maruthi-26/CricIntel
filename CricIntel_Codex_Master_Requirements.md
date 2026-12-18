# CricIntel — IPL 2027
## Master product requirements and Codex implementation brief

**Product:** CricIntel — Cricket Scouting & Squad Intelligence Platform  
**Academic title:** Data-Driven Cricket Scouting and Squad Optimization Using Linear Algebra  
**Tagline:** The Intelligence Behind Every XI.  
**Subheadline:** AI-powered player scouting, auction strategy and squad intelligence.  
**Scope:** IPL 2027 only for squads and auction eligibility; historical cricket data for performance analysis.  
**Requirements revision:** 16 December 2026, India Standard Time. Discover the actual current auction/season state at implementation time; never assume that a dated announcement is still current.

**Read this entire file as the execution prompt and source of truth.** It is self-contained. No separate prompt, prior chat or older requirements document is needed. Start executing after inspecting the environment; do not stop at planning. The primary build target is a reliable local classroom application on Windows, using the currently selected Codex model. The model and reasoning mode are user choices, not application dependencies.

## 1. Mission and execution instructions

Act as a senior full-stack engineer, sports data engineer, numerical computing specialist, product designer and QA engineer. Build a complete, runnable, polished application, not a static mockup or merely a plan. The core user is an IPL franchise analyst who needs to identify squad gaps, discover suitable players, allocate an auction budget and select a balanced Playing XI. This is also a B.Tech linear algebra project: its mathematical methods must be genuinely implemented, explainable and testable.

Before changing anything, inspect the workspace, existing files, Git status, available tools, runtime and installed skills. Preserve existing work. If the project is empty, scaffold it. Write a brief implementation plan and then execute it without waiting for routine approval. Request approval only for genuinely necessary paid services, destructive changes, privileged access, or external actions requiring permission. Do not claim completion for features that have not been tested. Report actual blockers and distinguish implemented, tested, partial and unavailable functionality.

### Scope lock

Build six connected core modules: Player Intelligence, Player Comparison & Similarity, Hidden Talent Discovery, Squad Intelligence, Auction Intelligence and Smart Playing XI. Integrate performance clustering into player analytics and team strength into Squad Intelligence. Provide cross-cutting Mathematics Mode and a data provenance/quality view. Do not build match win probability, live scoreboards, fantasy contests, betting, physics simulation, virtual DRS, ball tracking, a 3D stadium, a generic chatbot or unnecessary authentication/multi-tenancy for the local classroom MVP. Do not introduce an LLM API as a substitute for mathematics.

## 2. Install reusable engineering and design skills at global user scope

**Mandatory preference: skills must be reusable across future Codex projects, not installed only inside CricIntel.** The user authorizes researching and preparing installation of appropriate reusable skills at their normal user scope, subject to the actual environment's permissions and trusted upstream instructions. This is not authorization to change administrator/system settings, force-install packages, enable arbitrary hooks, install paid services or bypass security controls. Application dependencies are separate and must remain project-scoped and locked.

### 2.1 Discover the correct environment and install location

- Identify the Codex client, operating system, actual home directory, whether the environment is local/persistent or remote/ephemeral, active configuration, existing skills and available skill installer. Read the currently installed instructions before using a skill.
- Official Codex skill documentation: https://developers.openai.com/codex/skills/ (may redirect to the current documentation). At the time of this brief, Codex documents user-scope skills under `$HOME/.agents/skills/` (Windows: `%USERPROFILE%\.agents\skills\` / PowerShell: `$HOME\.agents\skills\`), shared across repositories for that user. Reverify the supported location for the installed client; honor a documented custom path if one is configured. Do not guess based on legacy paths; inspect any existing `~/.codex/skills` rather than moving or deleting it.
- Use an official user-scope installer/plugin or install the complete reviewed skill payload (SKILL.md, referenced scripts, resources, data and licenses) into the supported user-level location. Verify path discovery and that skill names are unique. Prefer the built-in skill installer where appropriate, specifying user scope when supported.
- Do not place the reusable skills exclusively in CricIntel's `.agents/skills/`, `.codex/skills/`, repository root or another project-local directory. Do not vendor skill files into Git. Do not use machine-wide admin scope or elevated privileges when normal user scope is enough. Installing an npm CLI globally is not sufficient evidence that the *skill itself* was installed at user scope.
- If the active agent is remote or runs in a temporary sandbox, a home-directory install may disappear or be unavailable from the user's desktop and other workspaces. Verify persistence and explain scope honestly. Prefer an available account-level/persistent installation mechanism if the client supports one. If that is unavailable, provide exact reviewed Windows/local installation steps and continue building with the available skills/manual practices. Never claim to have installed anything on the user's actual laptop without evidence.

### 2.2 Skill discovery priorities

| Priority | Skill/capability | Purpose |
|---|---|---|
| Required when compatible | Impeccable | Design direction, critique, audit, polish, interaction refinement |
| Required when compatible | UI/UX Pro Max | Visual system, typography, color, charts, accessibility and component patterns |
| Evaluate | Frontend design / design systems | Distinctive interfaces and systematic reusable components |
| Evaluate | Browser automation / visual QA | Real rendered-page inspection, regression tests and device sizes |
| Evaluate | Accessibility | Keyboard, focus, contrast, semantics and reduced motion |
| Evaluate | Performance | Profiling, bundle/runtime optimization, data-intensive UI |
| Evaluate | Secure engineering / code review | Dependency and implementation review |
| Evaluate | Python numerical computing / data engineering | Correct calculations, data quality and reproducible pipelines |

Do not collect a large number of near-duplicate skills. Discover current high-quality alternatives and install only ones that add a clear capability, using free tools by default. Prefer existing built-in tools when sufficient.

Canonical upstream starting points:
- Impeccable: https://github.com/pbakaus/impeccable ; https://impeccable.style/docs/
- UI/UX Pro Max: https://github.com/nextlevelbuilder/ui-ux-pro-max-skill
- Codex skill discovery and user scope: https://developers.openai.com/codex/skills/

Upstream installation options to verify with the current pinned release documentation (examples, not blind shell commands):
- Impeccable documents a global-scope install choice. After reviewing the installer, release and package, use its supported Codex/global options (currently documented as `--providers=codex --scope=global`), or a supported complete manual user-scope installation. Automatic design hooks may require separate project-level approval; the global skill alone must work without a hook. Do not enable a hook automatically or modify existing hook approvals.
- UI/UX Pro Max documents global installation and Codex support. Prefer its documented Codex user-scope method if available; the documented universal global target is `uipro init --ai universal --global`, which writes to the standard user skills directory. Confirm the actual Codex-compatible assets and resolved install path. Follow upstream restrictions on agent-installed software; if a prerequisite or installer needs the human to perform setup, provide the exact reviewed instructions rather than circumventing them.
- For other skills, use the official supported Codex user-scope flow after inspection; do not assume all skill repositories share the same installer options.

### 2.3 Security, persistence and verification gate

1. Inspect canonical upstream source, maintainers, license, tagged release/commit, SKILL.md, references, executable scripts, package dependencies and hooks. Pin reviewed versions. Prefer instruction-only skills or a reviewed local copy where practical. Do not use untrusted mirrors, remote shell pipelines, blind npx execution, privileged setup, unreviewed hooks or unexpected telemetry.
2. Check if an acceptable version is already installed globally. Reuse it rather than reinstalling. Do not overwrite, remove, or automatically upgrade existing global skills or user configuration without authorization; document conflicts and alternatives.
3. Install only missing approved skills using the verified user-scope flow. If sandbox or network restrictions prevent installation, explicitly record the blocker and the manual remedy. Never circumvent those restrictions.
4. Record skill name, source URL, pinned version/commit, absolute user-scope location, install status, dependencies, verification date and how to invoke it in a project-local `SKILLS_SETUP.md` inventory (no secrets or copies of reusable skill payloads). Include all skill failures. Actual persistent/account scope must be distinguished from temporary executor scope.
5. Validate directory structure, references, skill discovery and one real task or invocation. If refresh is needed, instruct the user to restart/reload Codex. Check discoverability from a separate empty directory outside CricIntel where possible; otherwise mark cross-project verification pending. Do not say a skill is globally available just because its installer exited successfully.
6. Apply the selected skills while implementing CricIntel: establish a design system, inspect rendered pages, run critique/audit, refine and repeat. Document actual usage and outcomes. Skills are available for future relevant requests without requiring CricIntel, but should not be forced on unrelated tasks.

Create PROJECT.md or PRODUCT.md and DESIGN.md for this product's intent and visual system, and AGENTS.md for durable **project-specific** engineering and quality rules. Do not write IPL-specific rules into the user's global instruction files. Keep skills and rules distinct, and do not change the user's model, security, permissions or global configuration just to make an installer work.

## 3. Data contract — the most important requirement

### 3.1 Player universe and time

Use official IPL 2027 information for every franchise, retained/traded player, eligible auction candidate, sold/unsold player, withdrawal and officially announced replacement. Include registered-but-not-shortlisted players only when an authoritative individual-level list is available; never infer identities from a total count or treat all registrants as auction-eligible. Track separate registration, shortlist, auction outcome, squad membership and availability states. Actual match Playing XI (when announced) is distinct from an app-recommended XI. Maintain historical snapshots and their effective dates, rather than silently overwriting the pre-auction state with post-auction facts.

Discover the latest official IPL 2027 registration, shortlist, auction and retention notices before ingesting data. Earlier project discussions contained dated auction counts and dates; do not reuse them as verified facts. Reconcile the actual published individual records and official totals, and check whether the auction is upcoming, in progress or completed when the build runs. Record the effective date and provenance of every snapshot. Do not fabricate final squads when the official process is not complete. Do not fabricate final squads or 2027 match statistics before they exist. Historical IPL and T20 performances are allowed and required where available as evidence for 2027 scouting; label competition, seasons and date range separately. Default to a transparent recent historical window (e.g. last three completed seasons) with a configurable career view. No future data leakage into historical scenarios.

### 3.2 Source hierarchy

1. Official IPL/BCCI announcements and permitted data access for squad membership, trades, auction lists, reserve prices, sold prices, purse, squad slots, regulations and official availability. Candidate starting points (verify URLs, dates and contents; navigate from the official site if a link has moved):
   - https://www.iplt20.com/auction/2027
   - https://www.iplt20.com/auction/2027/to-be-auctioned
   - https://www.iplt20.com/news/article/tata-ipl-2027-player-auction-list-announced
   - https://www.iplt20.com/news/article/tata-ipl-2027-player-retentions-announced
   - https://www.iplt20.com/news/article/1-220-players-feature-on-auction-register-for-tata-ipl-2027-player-auction
   - https://www.iplt20.com/documents
2. Cricsheet match-level/ball-by-ball JSON, register and documented data license for historical performance: https://cricsheet.org/downloads/ ; https://cricsheet.org/register/ ; https://cricsheet.org/format/json/ ; https://cricsheet.org/matches/ . Keep attribution and license notices; check actual competition and date coverage.
3. Official national cricket boards, competition records or other permitted reputable datasets for domestic T20, international T20 and uncapped players. Use source-specific identifiers and attribution. Do not assume unrestricted reuse or scraping rights.
4. Authentic player portraits with verifiable usage rights (e.g. individually licensed images with attribution). Review https://www.iplt20.com/image-use-terms and https://www.iplt20.com/terms-and-conditions before reusing official assets. Do not bulk scrape protected images, hotlink without permission, use generated lookalikes, or attach a different person's image. Use an elegant initials fallback when no authorized image exists. Avoid unauthorized logos and imply no official endorsement.

Verify access and terms before writing automated collectors; do not bypass paywalls, access controls, rate limits or anti-bot restrictions. Provide permitted downloads, official file import and a reviewed manual CSV/JSON import path where automation is unavailable. Free/open data first; paid or restricted APIs are optional only after approval.

### 3.3 Accuracy, ingestion and synchronization

Target 100% provenance coverage for factual records, not an impossible guarantee of perfect upstream accuracy or instant updates. Each factual record/field or reproducible derived aggregate must link to source, source ID, effective/as-of date, retrieved-at timestamp, dataset/snapshot version and method of calculation where applicable. Store source artifacts/checksums where redistribution is allowed. Maintain a data coverage report for squads, auction list, identity matches, stats, portraits and unresolved conflicts. Distinguish official verified, secondary sourced, calculated, simulated, missing, stale and disputed data.

Implement repeatable fetch/import -> stage -> validate -> resolve IDs -> compute -> publish flow. Use stable internal player IDs mapped to Cricsheet and official IDs, not names alone. Review ambiguous names manually; do not merge based solely on fuzzy similarity. Validate required fields, schemas, duplicates, team membership, auction eligibility and currency units. Reconcile official counts and purse arithmetic where sufficient information exists. Validate raw score totals and aggregate calculations against representative official scorecards. Preserve last known good snapshot on failure; maintain logs, rollback and atomic publication. Refresh on demand and via optional documented scheduler for permitted sources, with cache, timeout, backoff and retries. Show actual last successful sync and source cutoff, not a fake live indicator. No need for second-by-second updates. Provide an offline, dated, verified snapshot or local import workflow for classroom use, consistent with data licenses.

Missing numbers are null, not zero. A verified zero IPL appearances differs from unknown data. If newcomers have only domestic or international T20 statistics, show competition and sample size and avoid treating them as directly equivalent to IPL performances. Do not invent stats, player ratings, auction prices, registrations, images or injuries. Keep synthetic test fixtures out of production data and clearly label any intentional demo simulation.

## 4. Functional requirements

### F1 — Player Intelligence
- Search/filter all known IPL 2027 relevant players by name, franchise, role, country, cap/auction status, availability and data coverage; use pagination or virtualization.
- Profile: authentic photo or fallback, role, batting hand, bowling style, franchise/status, verified reserve/sold price where applicable, sample size and date range.
- Real batting metrics: innings, runs, balls, dismissals, average, strike rate, boundary rate and phase-wise splits when available. Real bowling metrics: balls, wickets, runs conceded, economy, average, strike rate and phase-wise splits. Use correct cricket scoring rules (legal deliveries, wides, no-balls, bowler-credit wickets, byes/leg-byes, undefined denominators). Phase convention: T20 overs 1–6, 7–15, 16–20; mark shortened games/actual powerplay differences and make method explicit.
- Show recent performance, trends, consistency, strengths and weaknesses. Label app-generated ratings with methodology and data confidence. Do not rate unsupported attributes.

### F2 — Player Comparison & Similarity
- Compare two or three players using common metrics, consistent date windows, competition filters and sample sizes. Show radar/bar charts and absolute values; do not hide normalization.
- Find statistically similar alternatives within role-compatible candidate pools. Use standardized feature vectors and cosine similarity; add SVD-based reduced-space similarity with clearly stated retained dimensions. Distinguish similarity from quality and win chance. Handle zero vectors, missing features, small samples and role mismatches.
- Show top comparable players, similarity score, contributing metrics and meaningful differences. Integrate optional PCA 2D scatter with zoom, filters, hover and click-through; only add 3D or clustering if performant and useful. If clustering is implemented, use a reproducible algorithm and interpret clusters without pretending they are official roles.

### F3 — Hidden Talent Discovery
- Identify promising uncapped, low-exposure or undervalued players using role-specific performance, evidence volume, recency, and price/value only when a valid price basis exists.
- Display why each player is shortlisted, confidence/sample size, competition level, relevant metrics and price basis. Apply minimum sample gates and/or transparent shrinkage toward role averages; don't penalize unknown data as if it were poor performance. Do not use popularity as a proxy for talent without a measurable definition.

### F4 — Squad Intelligence (central workflow)
- Select any of the ten official franchises and see its squad, purse, slots, confirmed roles, overseas count and source date.
- Compute role coverage and department strengths: top order, middle order, finishers, wicketkeeping, all-rounders, pace and spin; use phase-specific skills where available. Show evidence, weights and missing coverage; distinguish depth from starting XI quality.
- Identify role gaps relative to an editable, documented target squad/strategy. Prioritize requirements and link each gap directly to filtered auction candidates. Explain the reasons numerically; no generic AI-written conclusions unsupported by data.
- Update analysis for a simulation squad immediately after a simulated purchase/removal. Provide before/after comparison.

### F5 — Auction Intelligence (hero feature)
- Separate read-only official auction history from a clearly labeled hypothetical sandbox. Select a dated pre-auction or other legitimate snapshot; after the auction, historical replay must not change actual results or use future stats in a pre-auction recommendation.
- Show remaining purse, squad/overseas slots, missing roles, eligible candidate list and player status, base price and actual sold price where known. Sold/retained/withdrawn/ineligible players cannot be purchased in an incompatible scenario.
- Recommend best role fit, best value and budget alternatives; explain tradeoffs. Support budget sliders, role priorities, compare candidates, a user-entered hypothetical bid, simulated buy, undo/reset and save local scenarios. Never call a simulated bid a predicted or official price. Show whether an estimate is an assumption, user input or verified historical price.
- Enforce purse and slot constraints on backend; use integer rupees or lakh units with exact conversion. Prevent duplicates and invalid purchases. Show infeasible scenarios clearly. Recalculate remaining gaps, squad score and XI after transaction. Provide optimal multi-player purchase suggestions if feasible with the same constraints, not merely highest scores regardless of budget.

### F6 — Smart Playing XI
- Build XI only from the selected official or simulated squad, with explicit player availability and condition filters. Provide balanced, batting-focused and bowling-focused strategies, pitch preference and locked/excluded players.
- Use constrained optimization to choose exactly 11 distinct players, ensure wicketkeeper and sufficient bowling options, enforce overseas limits and any verified season-specific rules. Keep official rules separate from user-defined balance constraints. Verify 2027 squad size, overseas, impact player and other relevant regulations from official documents; do not silently carry forward prior-season rules. If a rule is unconfirmed, label assumptions and make configurable. Impact Player optimization is optional and must not distract from a valid XI.
- Rank feasible lineups by a documented objective, show positional/role assignments, strengths, weaknesses, per-player selection rationale and comparison across strategies. Allow manual swaps with immediate validation and recalculation. If no feasible XI exists, explain which constraints conflict; never silently relax hard rules.

## 5. Mathematical engine and academic requirements

Implement core mathematics in Python/NumPy with documented functions, shapes, numerical tolerances and unit tests. Use pandas for data processing, SciPy for robust optimization/solvers, and scikit-learn only where useful as a reference or for supplementary clustering. Avoid needless reimplementation of production-grade numerical libraries; show small custom educational algorithms alongside robust implementations when appropriate.

| Syllabus | Actual implementation |
|---|---|
| M1 Fields/scalars/vectors | Real-valued player vectors, scalar ratings, explicit real-number field context |
| M2 Vector spaces/basis/dimension | Feature matrix, linear combinations, independent features, SVD/QR-based basis and dimension of feature span |
| M3 Matrices/determinants/inverses | Matrix operations; small determinant and inverse examples using real feature-derived matrices where nonsingular; avoid explicit inverse for production solves |
| M4 Transformations/rank/nullity | Scaling/centering (affine preprocessing), PCA projection (linear), rank, numerical null space and rank-nullity checks |
| M5 Linear systems | Optional clearly defined least-squares role-score calibration using actual labeled targets if available; otherwise show a real-feature-derived educational system and Gaussian/Gauss-Jordan/LU methods; Jacobi/Gauss-Seidel examples only with justified convergence checks. Do not invent training labels |
| M6 Eigenvalues/eigenvectors | Symmetric covariance eigendecomposition, principal components, explained variance and interpretation |
| M7–9 Theory of equations | Partial coverage via small characteristic-polynomial/root demonstrations for M7/M8 if useful; reciprocal equations are not inherently needed. Do not claim full coverage or fabricate applications |
| M10 SVD | Reduced-rank player representation, singular values, explained energy and reconstruction error; compare similarity before/after reduction |

Optimization extends beyond the syllabus: formulate binary decisions x_i in {0,1}, maximize a transparent weighted score subject to budget, role, squad, eligibility and overseas constraints. Use a documented integer optimizer (e.g. scipy.optimize.milp) or an appropriately verified equivalent. Recompute weights for team strategy, avoid double-counting correlated metrics, and use sensible role-specific normalization. A deterministic weighted baseline is acceptable; do not market heuristic scores as calibrated probabilities or machine-learning predictions. Use reproducible data splits only if a learned model is actually trained.

Mathematics Mode is contextual across modules, not an unrelated calculator. Show actual selected data, feature order, normalization, weights, vectors/matrices, sample sizes, intermediate results, score contributions, SVD/PCA shapes and optimizer objectives/constraints where relevant. Provide expandable explanations in plain language. Keep formulas consistent with code and display rounded values only at presentation time. Explain limitations and syllabus mapping honestly.

## 6. Visual design and interaction

Create an original CricIntel brand identity with the approved headline “The Intelligence Behind Every XI.” and supporting subheadline “AI-powered player scouting, auction strategy and squad intelligence.” Use the headline and subheadline in appropriate landing/overview and brand contexts without repeating them throughout the dashboard. Use CricIntel consistently in the application title, navigation, logo/wordmark, readme and package identity, unless an existing repository needs a safe migration. The user has approved the brand name and tagline; they are not a claim of trademark/domain clearance. Design a premium sports analytics product with a light, editorial, Apple-inspired aesthetic. Use restrained Liquid Glass for navigation/overlays and tactile soft controls; data tables and charts should remain high-contrast on solid surfaces. Avoid generic AI dashboard layouts, gratuitous gradients, excessive rounded cards, neon, excessive blur or animation. Choose a coherent typography system, spacing scale, accessible colors and reusable component tokens. Use cricket-inspired visual cues and subtle franchise accent colors without unauthorized branding. Use authentic, correctly licensed player photography wherever available, with graceful placeholders.

Create a coherent set of views: season overview, player explorer/profile, compare/scout, squad workspace, auction room, Playing XI builder and data/Math Mode surfaces. Design the hero auction room around a clear franchise brief, remaining purse, priority gaps, candidate list, selected-player evidence and a live before/after sandbox squad panel. Render the XI as an interactive cricket field or batting-order/role layout with accessible equivalent list. Use meaningful line, bar, radar, heatmap and PCA scatter visualizations, rather than decorative charts. All charts must use actual computed data with units, labels, tooltips and sensible missing-data states.

Include functional search, filters, sorting, empty/loading/error states, keyboard navigation, visible focus, color contrast, reduced motion, accessible names and non-color indicators. Prioritize desktop classroom presentation (1440x900 and 1920x1080), responsive tablet/mobile layouts and no horizontal overflow outside deliberate tables. Use fast image loading, optimized thumbnails, lazy loading and animations that do not obstruct interaction. Provide a coherent demo path with real data, not fake dashboard numbers.

## 7. Recommended architecture

Use a modular monorepo or preserve an existing suitable architecture. Defaults: React + TypeScript + Vite, Tailwind CSS, accessible primitives, Lucide icons, Motion where useful, one suitable chart library; Python + FastAPI + Pydantic, NumPy, pandas, SciPy, SQLite with migrations; optional scikit-learn. Select supported stable versions after verifying compatibility; pin dependencies with lockfiles. No paid services required by default. Avoid microservices, heavy 3D libraries and unnecessary framework churn. Support Windows local development with documented PowerShell commands and one-command or simple startup. Use Git safely; don't push or publish without request.

Suggested backend modules: source adapters/importers, identity mapping, validation, persistence, statistics, feature engineering, scoring, similarity/PCA/SVD, squad analysis, optimization, simulation and provenance. Suggested entities: players, external_ids, franchises, seasons, snapshots, squad_memberships, auction_registrations, auction_entries, auction_events, matches/deliveries or licensed source references, player_stats, feature_versions, assets, simulation_squads, simulation_events, data_sources, sync_runs and data_issues. Separate raw/staged/verified/derived/simulation records. Use unique keys, indexes, foreign keys and atomic transactions. Make data version and scoring configuration part of cache keys. Expose typed API endpoints for teams, players, compare/similarity, scouting, squad analysis, auction candidates/scenarios, XI optimization and data health. Validate inputs server-side and return actionable errors. Never expose secrets to frontend or source control; use .env.example, safe CORS, parameterized database queries, bounded uploads and safe archive parsing. Avoid arbitrary remote URL fetching from untrusted inputs.

## 8. Build sequence and acceptance gates

1. Inspect workspace, discover/verify globally reusable skills using Section 2, research current sources/rules, create project docs and architecture; start implementation. Do not let a blocked skill install prevent remaining implementation.
2. Build verified data ingestion and coverage report; establish actual import success or accurately report unavailable sources. Test duplicate/ambiguous identity handling, currency and scoring edge cases.
3. Implement mathematical core and Player Intelligence; then comparison/similarity and talent discovery.
4. Build Squad Intelligence, auction sandbox and Playing XI optimizer end-to-end. Do not prioritize fancy UI over correct data/constraints.
5. Finish design, responsive layouts, accessibility, Mathematics Mode, offline snapshot/import workflow and data provenance.
6. Run unit/integration/browser tests, visual critique and performance checks. Fix reproducible defects. Deliver final documentation and a classroom demo script.

Acceptance criteria:
- All six core modules work on real imported data, or gaps are explicitly labeled with no fabricated substitutes. Every official fact is traceable; coverage metrics disclose what could not be collected. All ten franchise records are present if verified source is available.
- Official and simulated state never contaminate each other. Sandbox buy/undo/reset respects exact budget and eligibility and updates squad insights and XI. Valid XI contains exactly eleven unique eligible players; impossible configurations show specific explanations.
- Numerical tests include known matrices, rank/nullity, eigen/SVD reconstruction, similarity symmetry/zero vectors, missing data, and optimizer comparison to brute force on small fixtures. Stats tests cover cricket-specific scoring edge cases and reconcile representative player totals against trustworthy scorecards.
- End-to-end tests cover team -> gaps -> candidate comparison -> simulated buy -> revised squad -> three XI strategies -> Math Mode; cover invalid budgets/overseas limits, missing stats/photos, stale data, API failures and mobile layout. Run lint, typecheck, frontend production build, backend tests and browser tests where available. Use screenshots and accessibility audit results to verify the real interface. Report exact executed commands and outcomes; never invent test results.
- Aim for responsive UI and fast cached analytics: measure on actual environment, target subsecond typical cached reads and a few seconds for optimization; report observed timings and limitations rather than promising unmeasured SLAs.
- Keep dependencies minimal, check security vulnerabilities, review source licenses and avoid secrets. Do not delete important existing files or rewrite working modules unnecessarily. Provide reproducible setup, source refresh/import and offline demo instructions.

## 9. Final deliverables

Working source code and runnable application; README with setup, architecture, Windows startup, source import/refresh and demo instructions; PRODUCT.md, DESIGN.md, AGENTS.md, SKILLS_SETUP.md (global user-scope inventory and verification); data source/license registry and data quality/coverage report; mathematical methodology and syllabus mapping; optimizer/scoring assumptions; tests and test report; screenshots of key pages if browser tools permit; and a concise final implementation report listing completed features, actual data cutoff, player/franchise/auction coverage, missing/blocked sources, decisions, actual globally installed/reused skills and their scope/persistence/verification status, measured test results and next steps. Do not claim deployment unless deployed and verified.

Classroom demonstration: select a real franchise -> expose a role gap -> compare suitable eligible players -> make a clearly simulated purchase within budget -> show before/after squad balance -> generate balanced/batting/bowling XI -> reveal actual mathematical calculations. Keep the story focused on scouting and team strategy, not match prediction.

**Definition of success:** a polished, credible, explainable cricket decision-support tool that uses verified data where available, clearly identifies uncertainty and demonstrates real linear algebra and optimization. Build the simplest architecture that meets the requirements; do not add unrequested features.

## 10. Start now — execution directive

Read Sections 1–9 fully. Begin with the environment and repository inspection, then the user-scope skills discovery and the official IPL 2027 data audit. Use a concise progress checklist and execute the build iteratively. Work through the core data and math pipeline first, then the connected application and visual quality passes. If the current session cannot finish everything, leave tested increments, reproducible commands and an explicit list of remaining work in the repository so another Codex session can continue from this same file without the chat history.

In the final report separate: (1) user-global skills successfully verified, reused, blocked or pending cross-project verification; (2) project dependencies and changes; (3) actual source coverage and last successful data sync; (4) functionality and mathematical methods tested; (5) limitations. The user wants this file to be sufficient on its own. Do not request a separate master prompt or repeat routine setup questions.
