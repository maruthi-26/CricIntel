"""CricIntel. Same-origin offline UI, read-only snapshots and replayable scenarios."""

import hashlib
import json
import os
from contextlib import asynccontextmanager
from functools import lru_cache
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import (
    analytics,
    assistant,
    evaluation,
    history,
    manager,
    market,
    needs,
    planner,
    store,
)
from . import optimization as opt
from .cover import assess_cover
from .forecast import assess
from .store import Id, Lakh, Record
from .targets import fits_squad
from .targets import targets as recommend

Competition = Literal["ALL", "IPL", "T20I", "SMAT", "STATE_T20", "U19", "VH", "FC"]
Window = Literal["recent", "career", "2024-25"]
Strategy = Literal["balanced", "batting", "bowling"]
ImportKind = Literal["news", "squad_changes", "u19", "vijay_hazare", "state_t20", "first_class", "matchups"]


class Evidence(Record):
    version: Id
    competition: Competition = "IPL"
    window: Window = "recent"


class Scouting(Evidence):
    cover_for: Id | None = None
    team: Id
    targets: dict[Id, Annotated[int, Field(strict=True, ge=0, le=25)]] = Field(
        default_factory=dict, max_length=8
    )
    absent: list[Id] = Field(default_factory=list, max_length=25)
    focus: (
        Literal[
            "opener",
            "top",
            "middle",
            "finisher",
            "keeper",
            "allrounder",
            "pace",
            "spin",
        ]
        | None
    ) = None


class Bid(Record):
    id: Id
    amount: Lakh


class Plan(Evidence):
    team: Id
    bids: list[Bid] = Field(default_factory=list, max_length=25)
    budget: int | None = Field(None, strict=True, ge=0, le=13000)
    targets: dict[Id, Annotated[int, Field(strict=True, ge=0, le=25)]] = Field(
        default_factory=dict, max_length=7
    )
    pitch: Literal["neutral", "spin", "pace", "flat"] = "neutral"
    strategy: Strategy = "balanced"
    tactical: dict[str, Id] = Field(default_factory=dict, max_length=11)
    locked: list[Id] = Field(default_factory=list, max_length=25)
    excluded: list[Id] = Field(default_factory=list, max_length=25)
    max_overseas: int = Field(4, strict=True, ge=0, le=8)
    min_batters: int = Field(5, strict=True, ge=1, le=11)
    min_bowlers: int = Field(5, strict=True, ge=1, le=11)
    allow_unknown: bool = Field(True, strict=True)
    reward_coverage: bool = Field(False, strict=True)


class PlanPreview(Plan):
    preview: Id | None = None


class Save(Record):
    title: str = Field(min_length=1, max_length=64)
    plan: Plan


class ManagerImportRequest(Record):
    kind: ImportKind
    version: Id
    rows: list[dict] = Field(min_length=1, max_length=2000)


class ManagerPackRequest(Record):
    kind: Literal["state_t20", "vijay_hazare", "u19", "first_class"]
    version: Id = store.BASELINE


class AssistantRequest(Record):
    plan: Plan
    topic: Literal["need", "rules", "news", "pitch"]
    subject: str | None = Field(None, max_length=140)


@asynccontextmanager
async def lifespan(_):
    store.initialize()
    yield


_ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]
if os.environ.get("VERCEL"):
    _ALLOWED_HOSTS.extend(["*.vercel.app", *(h for h in [os.environ.get("VERCEL_URL")] if h)])

app = FastAPI(
    title="CricIntel", version="1.0", lifespan=lifespan, docs_url=None, redoc_url=None
)
app.add_middleware(GZipMiddleware, minimum_size=1500, compresslevel=3)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=_ALLOWED_HOSTS)


@app.middleware("http")
async def limits(request: Request, call_next):
    if request.method == "POST":
        origin = request.headers.get("origin")
        proto = request.headers.get("x-forwarded-proto") or request.url.scheme
        if origin and origin != f"{proto}://{request.headers.get('host')}":
            return JSONResponse({"detail": "Local requests only"}, 403)
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            return JSONResponse({"detail": "Expected JSON"}, 415)
        max_bytes = 524288 if request.url.path == "/api/manager/import" else 32768
        max_digits = 6 if max_bytes > 32768 else 5
        size = request.headers.get("content-length", "")
        if (
            not size.isascii()
            or not size.isdigit()
            or len(size) > max_digits
            or int(size) > max_bytes
        ):
            return JSONResponse(
                {"detail": f"Expected a bounded request up to {max_bytes // 1024} KiB"},
                413,
            )
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'"
    )
    return response


@app.exception_handler(ValueError)
async def invalid(request, exc):
    return JSONResponse({"detail": str(exc)}, 422)


@app.exception_handler(RuntimeError)
async def solver_error(request, exc):
    return JSONResponse({"detail": str(exc)}, 503)


def _import_state_digest() -> str:
    imports = store.list_reviewed_imports()
    summary = [(i["kind"], i["version"], i["digest"]) for i in imports]
    return hashlib.sha256(json.dumps(summary).encode("utf-8")).hexdigest()[:16]


@lru_cache(maxsize=12)
def _analyzed(
    version,
    snapshot_digest,
    competition,
    window,
    history_version,
    score_version,
    import_digest="",
):
    del import_digest
    snap = store.load(version)
    records = snap.pop("players")
    extra_t20 = (
        manager.imported_competition_stats("state_t20", cutoff=snap["effective"])
        if competition == "ALL"
        else None
    )
    result = assess(records, snap["effective"], competition, window, extra_t20=extra_t20)
    players = result["players"]
    careers = _careers(version, snapshot_digest, history_version, score_version, _import_state_digest())
    for player in players:
        player["career_stats"], player["career_rating"] = careers[player["id"]]
    for t in snap["teams"]:
        t["analysis"] = opt.squad([p for p in players if p["team"] == t["code"]])
    picks = analytics.talents(
        [
            p
            for p in players
            if p["eligible"] and not p["team"]
        ]
    )
    return dict(
        **snap,
        **result,
        talents=picks,
        targets={},
        scoring=score_version,
    )


@lru_cache(maxsize=3)
def _careers(version, snapshot_digest, history_version, score_version, import_digest=""):
    del import_digest
    snap = store.load(version)
    extra_t20 = manager.imported_competition_stats("state_t20", cutoff=snap["effective"])
    result = assess(snap["players"], snap["effective"], "ALL", "career", extra_t20=extra_t20)
    return {
        p["id"]: (
            {k: v for k, v in p["stats"].items() if k != "match_ids"}
            if p.get("stats")
            else None,
            p["rating"],
        )
        for p in result["players"]
    }


@lru_cache(maxsize=6)
def _planning_assets(
    db_path: str,
    version: str,
    snapshot_digest: str,
    import_digest: str,
    history_version: str,
    score_version: str,
    rules_version: str,
):
    """Precompute shared baselines and readiness per DB/snapshot/imports for fast TeamReport."""
    del db_path, history_version, score_version, rules_version
    season = _analyzed(
        version,
        snapshot_digest,
        "ALL",
        "recent",
        history.manifest()["version"],
        analytics.VERSION,
        import_digest,
    )
    cutoff = season["effective"]
    matchups = manager.imported_matchups(cutoff=cutoff)
    working = needs._inject_matchups(season["players"], matchups)
    baselines = planner.league_baselines(working, planner.RULES)
    shared_opts = {"cutoff": cutoff, "allow_unknown": True, "baselines": baselines}
    readiness = {
        p["id"]: planner.capabilities(p, shared_opts, config=planner.RULES, baselines=baselines)
        for p in working
        if p.get("team") or p.get("eligible")
    }
    return baselines, readiness, matchups


def analysis(q: Evidence):
    import_digest = _import_state_digest()
    return _analyzed(
        q.version,
        store.digest(q.version),
        q.competition,
        q.window,
        history.manifest()["version"],
        analytics.VERSION,
        import_digest,
    )


@app.get("/api/catalog")
def catalog() -> dict:
    cat = store.catalog()
    summary = manager.coverage_summary(cat["current"], persist=False)
    return {**cat, "available_competitions": summary["available_competitions"]}


@app.get("/api/season")
def season(q: Annotated[Evidence, Query()]):
    return JSONResponse(analysis(q))


@app.get("/api/similar/{player_id}")
def similar(player_id: Id, q: Annotated[Evidence, Query()]) -> list[dict]:
    players = analysis(q)["players"]
    if not any(p["id"] == player_id for p in players):
        raise HTTPException(status_code=404, detail="Player is outside this snapshot")
    return analytics.similar(players, player_id)


@app.post("/api/targets")
def targets(q: Scouting):
    season = analysis(Evidence(version=q.version, competition="ALL"))
    team = next((t for t in season["teams"] if t["code"] == q.team), None)
    if not team:
        raise ValueError("Choose a known franchise")
    if set(q.targets) - (opt.DEFAULT_TARGETS.keys() | {"opener"}):
        raise ValueError("Unknown squad department")
    members = {p["id"] for p in season["players"] if p["team"] == q.team}
    if len(set(q.absent)) != len(q.absent) or not members.issuperset(q.absent):
        raise ValueError("Select distinct absent players from the retained squad")
    return JSONResponse(
        recommend(
            season["players"],
            q.team,
            q.targets,
            q.absent,
            q.focus,
            purse=team["purse"],
            cover_for=q.cover_for,
        )
    )


def replay(plan, season):
    team = next((t for t in season["teams"] if t["code"] == plan.team), None)
    if not team:
        raise ValueError("Choose a known franchise")
    people = {p["id"]: p for p in season["players"]}
    members = [p for p in people.values() if p["team"] == plan.team]
    spent = 0
    additions = {}
    for bid in plan.bids:
        p = people.get(bid.id)
        if not p or not p["eligible"] or p["team"]:
            raise ValueError("This player is ineligible for this snapshot")
        if bid.id in additions:
            raise ValueError("Already bought in this scenario")
        if not p["base"] or bid.amount < p["base"]:
            raise ValueError(f"Bid must meet the reserve of ₹{p['base']} lakh")
        if spent + bid.amount > team["purse"]:
            raise ValueError(f"Only ₹{team['purse'] - spent} lakh remains")
        if len(members) + len(additions) >= 25:
            raise ValueError("All 25 squad places are filled")
        if (
            p["overseas"]
            and team["overseas"] + sum(a["overseas"] for a in additions.values()) >= 8
        ):
            raise ValueError("All 8 overseas places are filled")
        additions[p["id"]] = {
            **p,
            "team": plan.team,
            "eligible": False,
            "status": "Simulation",
        }
        spent += bid.amount
    return team, members, additions, team["purse"] - spent


def _plan_inputs(plan: Plan):
    season = analysis(Evidence(version=plan.version, competition="ALL"))
    _, original, new, purse = replay(plan, season)
    squad = original + list(new.values())
    pool = [p for p in season["players"] if p["eligible"] and p["id"] not in new]
    rules = plan.model_dump(
        include={
            "locked",
            "excluded",
            "pitch",
            "min_batters",
            "min_bowlers",
            "max_overseas",
            "allow_unknown",
            "reward_coverage",
        }
    )
    return season, original, new, squad, pool, purse, rules


def _ai_news_digest(cutoff: str) -> str:
    with store.connection() as db:
        rows = db.execute(
            "SELECT cache_key, created_at FROM ai_explanations WHERE topic IN ('news', 'team_buzz') AND cutoff<=? ORDER BY cache_key",
            (cutoff,),
        ).fetchall()
    return hashlib.sha256(
        json.dumps([(r[0], r[1]) for r in rows]).encode("utf-8")
    ).hexdigest()[:16]


@lru_cache(maxsize=32)
def _cached_team_report(
    db_path: str,
    version: str,
    snap_digest: str,
    import_digest: str,
    ai_news_digest: str,
    history_ver: str,
    score_ver: str,
    rules_ver: str,
    team_code: str,
    bids_key: tuple[tuple[str, int], ...],
    pitch: str,
    strategy: str,
    tactical_key: tuple[tuple[str, str], ...],
    locked_key: tuple[str, ...],
    excluded_key: tuple[str, ...],
    max_overseas: int,
    allow_unknown: bool,
    preview: str | None,
) -> dict:
    del db_path, ai_news_digest, history_ver, score_ver, rules_ver
    season = _analyzed(
        version,
        snap_digest,
        "ALL",
        "recent",
        history.manifest()["version"],
        analytics.VERSION,
        import_digest,
    )
    baselines, shared_readiness, matchups = _planning_assets(
        str(store.DB),
        version,
        snap_digest,
        import_digest,
        history.manifest()["version"],
        analytics.VERSION,
        planner.RULES["version"],
    )
    people = {p["id"]: p for p in season["players"]}
    team_meta = next(t for t in season["teams"] if t["code"] == team_code)
    spent = sum(amt for _, amt in bids_key)
    new = {
        pid: {**people[pid], "team": team_code, "eligible": False, "status": "Simulation"}
        for pid, _ in bids_key
    }
    sim_players = [new.get(p["id"], p) for p in season["players"]]
    squad = [p for p in sim_players if p["team"] == team_code]
    purse = team_meta["purse"] - spent
    sim_overseas = sum(1 for p in squad if p.get("overseas") is not False)
    sim_teams = [
        {**t, "purse": purse, "size": len(squad), "overseas": sim_overseas}
        if t["code"] == team_code
        else t
        for t in season["teams"]
    ]
    eff_preview = None if (preview and preview in new) else preview
    tactical_dict = dict(tactical_key)
    plan_options = {
        "cutoff": season["effective"],
        "pitch": pitch,
        "strategy": strategy,
        "tactical": tactical_dict,
        "locked": list(locked_key),
        "excluded": list(excluded_key),
        "max_overseas": max_overseas,
        "allow_unknown": allow_unknown,
        "preview": eff_preview,
    }
    report_digest = needs.compute_roster_digest(sim_players, sim_teams)
    if excluded_key or locked_key or tactical_key or eff_preview:
        extra = json.dumps(
            {
                "base": report_digest,
                "excluded": list(excluded_key),
                "locked": list(locked_key),
                "tactical": list(tactical_key),
                "preview": eff_preview,
            },
            sort_keys=True,
        )
        report_digest = hashlib.sha256(extra.encode("utf-8")).hexdigest()[:16]

    cutoff = season["effective"]
    changes = store.load_squad_changes(cutoff=cutoff)
    refs = store.load_analyst_reference(team_code)
    ai_buzz = assistant.cached_team_buzz(version, team_code, report_digest, cutoff)
    player_values = evaluation.context_player_values(cutoff)
    base_report = needs.build_team_report(
        sim_players,
        sim_teams,
        team_code,
        cutoff=cutoff,
        version=version,
        roster_digest=report_digest,
        scoring_version=analytics.VERSION,
        options=plan_options,
        squad_changes=changes,
        analyst_reference=refs,
        baselines=baselines,
        readiness=shared_readiness if (allow_unknown and not bids_key) else None,
        matchups=matchups,
        market_buzz=ai_buzz,
        player_values=player_values,
        persist_validation=False,
    )
    return market.enrich_report(
        base_report,
        sim_players,
        sim_teams,
        cutoff=cutoff,
        squad_changes=changes,
        options=plan_options,
        matchups=matchups,
        readiness=shared_readiness if allow_unknown else None,
    )


def _build_team_report(
    plan: Plan,
    season: dict,
    new: dict,
    squad: list[dict],
    purse: int,
    *,
    preview: Id | None = None,
) -> dict:
    del new, squad, purse
    cutoff = season["effective"]
    return _cached_team_report(
        str(store.DB),
        plan.version,
        store.digest(plan.version),
        _import_state_digest(),
        _ai_news_digest(cutoff),
        history.manifest()["version"],
        analytics.VERSION,
        planner.RULES["version"],
        plan.team,
        tuple((b.id, b.amount) for b in plan.bids),
        plan.pitch,
        plan.strategy,
        tuple(sorted((str(k), str(v)) for k, v in plan.tactical.items())),
        tuple(sorted(plan.locked)),
        tuple(sorted(plan.excluded)),
        plan.max_overseas,
        plan.allow_unknown,
        preview,
    )


def evaluate(plan: Plan):
    season, original, new, squad, pool, purse, rules = _plan_inputs(plan)
    before = opt.squad(original, plan.targets)
    after = opt.squad(squad, plan.targets)
    slots = 25 - len(squad)
    overseas = 8 - after["overseas"]
    budget = purse if plan.budget is None else min(purse, plan.budget)
    lineups = {
        strategy: opt.xi(squad, strategy, **rules) for strategy in opt.STRATEGIES
    }
    candidates, cover = assess_cover(
        squad, pool, lineups["balanced"], plan.excluded, pitch=plan.pitch
    )
    ranked = {r["id"]: r for r in candidates}
    package = opt.purchases(
        squad,
        [{**p, **ranked[p["id"]]} for p in pool],
        budget,
        slots,
        overseas,
        plan.targets,
    )
    report = _build_team_report(plan, season, new, squad, purse)
    return {
        "report": report,
        "roster_digest": report["roster_digest"],
        "cutoff": report["cutoff"],
        "scoring_version": report["scoring_version"],
        "cover": cover,
        "team": plan.team,
        "before": before,
        "after": after,
        "purse": purse,
        "slots": slots,
        "overseas": overseas,
        "budget": budget,
        "basket": package,
        "lineups": lineups,
        "candidates": candidates,
        "ids": [p["id"] for p in squad],
    }


@app.post("/api/workspace")
def workspace(plan: Plan):
    return JSONResponse(evaluate(plan))


@app.post("/api/plan")
def plan_preview(body: PlanPreview):
    season, _, new, squad, _, purse, _ = _plan_inputs(body)
    report = _build_team_report(body, season, new, squad, purse, preview=body.preview)
    return JSONResponse(report)


@app.post("/api/workspace/cover")
def workspace_cover(plan: Plan, cover_for: Id):
    """Rank every compatible option for one player, including shared alternatives."""
    _, _, _, squad, pool, purse, rules = _plan_inputs(plan)
    if not any(p["id"] == cover_for for p in squad):
        raise ValueError("Select a player in this franchise's current squad")
    slots = 25 - len(squad)
    overseas = 8 - sum(p.get("overseas") is not False for p in squad)
    choices = [
        p
        for p in pool
        if fits_squad(p, purse, slots, overseas)
        and type(p.get("base")) is int
        and p["base"] > 0
    ]
    lineup = opt.xi(squad, "balanced", **rules)
    rows, _ = assess_cover(
        squad, choices, lineup, plan.excluded, cover_for=cover_for, pitch=plan.pitch
    )
    return JSONResponse(rows)


@app.get("/api/manager")
def get_manager(version: Id = store.BASELINE):
    return JSONResponse(manager.coverage_summary(version, persist=False))


@app.post("/api/manager/import")
def import_manager(body: ManagerImportRequest):
    result = manager.import_reviewed(body.kind, body.version, body.rows)
    _analyzed.cache_clear()
    _careers.cache_clear()
    _planning_assets.cache_clear()
    _cached_team_report.cache_clear()
    return JSONResponse(result)


@app.get("/api/manager/packs")
def get_manager_packs():
    return JSONResponse(manager.available_packs())


@app.post("/api/manager/import-pack")
def import_manager_pack(body: ManagerPackRequest):
    result = manager.import_pack(body.kind, body.version)
    _analyzed.cache_clear()
    _careers.cache_clear()
    _planning_assets.cache_clear()
    _cached_team_report.cache_clear()
    return JSONResponse(result)


@app.get("/api/assistant/status")
def assistant_status():
    return JSONResponse(assistant.status())


@app.get("/api/prediction/strength")
def prediction_strength(version: Id = store.BASELINE):
    return JSONResponse(evaluation.pre_auction_ridge_report(version))


@app.post("/api/assistant/scout-team")
def assistant_scout_team(plan: Plan):
    season, _, new, squad, _, purse, _ = _plan_inputs(plan)
    players = [new.get(p["id"], p) for p in season["players"]]
    report = _build_team_report(plan, season, new, squad, purse)
    result = assistant.scout_team(plan, report, players)
    _cached_team_report.cache_clear()
    return JSONResponse(result)


@app.post("/api/assistant")
def assistant_explain(body: AssistantRequest):
    season, _, new, squad, _, purse, _ = _plan_inputs(body.plan)
    players = [new.get(p["id"], p) for p in season["players"]]
    ctx: dict = {"players": players}
    if body.topic == "need":
        report = _build_team_report(body.plan, season, new, squad, purse)
        ctx["report"] = report
        ctx["roster_digest"] = report["roster_digest"]
    return JSONResponse(
        assistant.explain(body.plan, body.topic, body.subject, context=ctx)
    )


@app.post("/api/scenarios")
def save(item: Save) -> dict:
    plan = item.plan
    evaluate(plan)
    with store.connection() as db:
        cursor = db.execute(
            "INSERT INTO scenarios(version,team,title,request,saved) VALUES(?,?,?,?,?)",
            (plan.version, plan.team, item.title, plan.model_dump_json(), store.now()),
        )
        return {"id": cursor.lastrowid}


@app.get("/api/scenarios/{scenario_id}")
def restore(scenario_id: int) -> Plan:
    with store.connection() as db:
        row = db.execute(
            "SELECT request FROM scouting_scenarios WHERE id=?", (scenario_id,)
        ).fetchone()
        if not row:
            raise ValueError("Unknown scenario")
        return Plan.model_validate_json(row[0])


if (store.ROOT / "dist").exists():
    app.mount(
        "/", StaticFiles(directory=store.ROOT / "dist", html=True), name="CricIntel"
    )
