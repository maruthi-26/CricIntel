"""Modeled rival demand, historical price bands, and MILP multi-target portfolio."""

import csv
import hashlib
import json
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from . import manager, needs, planner, store

PRICES_CSV = store.DATA / "auction-2026-prices.csv"
BLOCKED_SOCIAL_HOSTS = frozenset(
    {"x.com", "www.x.com", "twitter.com", "www.twitter.com", "instagram.com", "www.instagram.com"}
)
_MAX_RIVAL_CACHE = 256
_RIVAL_REPORT_CACHE: OrderedDict[tuple, set[str]] = OrderedDict()


def clear_cache() -> None:
    """Clear cached rival-team need sets and price cohort lookups."""
    _RIVAL_REPORT_CACHE.clear()
    _load_price_table.cache_clear()


def _is_clean_url(url: str) -> bool:
    if not url:
        return False
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or not host:
        return False
    return not (
        host in BLOCKED_SOCIAL_HOSTS
        or any(host.endswith("." + d) for d in ("x.com", "twitter.com", "instagram.com"))
    )


@lru_cache(maxsize=2)
def _load_price_table(path_str: str) -> dict[tuple[str, bool, bool], list[int]]:
    path = Path(path_str)
    cohorts: dict[tuple[str, bool, bool], list[int]] = {}
    if not path.exists():
        return cohorts
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            key = (
                row["role"].strip(),
                bool(int(row["overseas"])),
                bool(int(row["capped"])),
            )
            cohorts.setdefault(key, []).append(int(row["amount"]))
    return cohorts


def price_band(
    player: dict,
    *,
    rival_walk_aways: list[int] | None = None,
    prices_path: Path = PRICES_CSV,
) -> dict:
    """Compute historical 2026 clearance price range floored at reserve base."""
    base = int(player.get("base") or 0)
    capped = player.get("capped")
    role = player.get("role") or ""
    overseas = player.get("overseas") is not False

    if capped is None:
        return {
            "low": base,
            "high": None,
            "comparable_count": 0,
            "confidence": "low",
            "method": "Reserve only · unclassified cap status (< 3 historical comparables)",
        }

    cohorts = _load_price_table(str(prices_path))
    amounts = cohorts.get((role, overseas, bool(capped)), [])
    n = len(amounts)
    if n < 3:
        return {
            "low": base,
            "high": None,
            "comparable_count": n,
            "confidence": "low",
            "method": f"Reserve only · only {n} historical comparable(s) in cohort",
        }

    q25, q75 = np.percentile(np.asarray(amounts, dtype=float), [25, 75])
    hist_low = max(base, round(float(q25)))
    hist_high = max(hist_low, round(float(q75)))
    confidence = "medium" if n >= 8 else "low"

    eligible_rivals = sorted(
        (int(w) for w in (rival_walk_aways or []) if int(w) >= base),
        reverse=True,
    )
    if eligible_rivals:
        demand_n = len(eligible_rivals)
        second_wa = eligible_rivals[1] if demand_n >= 2 else eligible_rivals[0]
        low = max(
            base,
            min(
                second_wa,
                hist_low + round(0.10 * demand_n * (hist_high - hist_low + base)),
            ),
        )
        demand_high = round(
            hist_high * (1.0 + 0.15 * demand_n) + 0.5 * base * demand_n
        )
        high = max(low, min(second_wa, demand_high))
        method = (
            f"2026 cohort IQR ({n} comparables) adjusted for {demand_n} rival(s) "
            f"& ₹{second_wa}L 2nd-rival ceiling, floored at reserve"
        )
    else:
        low = hist_low
        high = hist_high
        method = f"2026 auction cohort IQR ({n} comparables), floored at reserve"

    return {
        "low": low,
        "high": high,
        "comparable_count": n,
        "confidence": confidence,
        "method": method,
    }


def _reported_notes(
    player: dict,
    news_rows: list[dict],
    cached_ai_news: dict[str, dict],
) -> tuple[list[dict], list[dict]]:
    """Collect reviewed news imports and cached AI notes without live calls."""
    pid = player["id"]
    pname = (player.get("name") or "").lower()
    reported: list[dict] = []
    news: list[dict] = []

    for row in news_rows:
        if row.get("player_id") != pid and (row.get("player_name") or "").lower() != pname:
            continue
        url = str(row.get("url") or "")
        if not _is_clean_url(url):
            continue
        teams = row.get("reported_teams") or ([row["team"]] if row.get("team") else [])
        note = {
            "text": row["text"],
            "date": str(row["date"]),
            "url": url,
            "sentiment": row.get("sentiment"),
            "team": teams[0] if teams else None,
        }
        news.append(note)
        if teams:
            for t in teams:
                reported.append({**note, "team": t})

    cached = cached_ai_news.get(pid)
    if cached:
        sources = [s for s in (cached.get("sources") or []) if _is_clean_url(str(s.get("url") or ""))]
        if sources and cached.get("text"):
            src = sources[0]
            teams = cached.get("reported_teams") or []
            note = {
                "text": cached["text"],
                "date": str(src.get("date") or ""),
                "url": str(src["url"]),
                "sentiment": cached.get("sentiment"),
                "team": teams[0] if teams else None,
            }
            news.append(note)
            for t in teams:
                reported.append({**note, "team": t})

    return reported, news


def _load_cached_ai_news(cutoff: str) -> dict[str, dict]:
    """Read already-cached news notes from SQLite without touching external APIs."""
    out: dict[str, dict] = {}
    with store.connection() as db:
        rows = db.execute(
            """SELECT subject, payload FROM ai_explanations
               WHERE topic='news' AND cutoff<=?
               ORDER BY created_at DESC""",
            (cutoff,),
        ).fetchall()
    for r in rows:
        subj = r["subject"]
        if subj and subj not in out:
            out[subj] = json.loads(r["payload"])
    return out


def _build_portfolio(
    recommendations: list[dict],
    needs_list: list[dict],
    players_by_id: dict[str, dict],
    purse: int,
    squad_size: int,
    open_slots: int,
    open_overseas: int,
    config: dict,
) -> dict:
    """Solve a multi-target binary MILP keeping reserve for minimum squad size."""
    min_squad = int(config["minimum_squad"])
    min_reserve_unit = int(config["minimum_reserve"])
    base_min_reserve = min_reserve_unit * max(0, min_squad - squad_size - 1)

    if not recommendations or open_slots <= 0 or purse <= 0:
        return {
            "players": [],
            "total": 0,
            "remaining": purse,
            "minimum_reserve": min_reserve_unit * max(0, min_squad - squad_size),
        }

    # Filter candidates individually feasible against purse & overseas limit.
    items = []
    for rec in recommendations:
        p = players_by_id.get(rec["id"])
        if not p:
            continue
        is_os = p.get("overseas") is not False
        if is_os and open_overseas <= 0:
            continue
        amt = int(rec["reserve"])
        if amt <= 0 or amt > purse:
            continue
        items.append((rec, p, amt, is_os))

    if not items:
        return {
            "players": [],
            "total": 0,
            "remaining": purse,
            "minimum_reserve": base_min_reserve,
        }

    need_map = {n["id"]: n for n in needs_list}
    need_priority_bonus = {
        n["id"]: max(1.0, 20.0 - 5.0 * int(n["priority"])) for n in needs_list
    }

    # Decision variables:
    # 0 .. m-1: pick item i (binary)
    # m .. m+k-1: assign item i to a specific need (binary)
    # last var r: slack for remaining minimum_squad places needed (>= 0)
    assign_pairs: list[tuple[int, str, float]] = []
    for idx, (rec, _, _, _) in enumerate(items):
        for nid in rec["needs"]:
            if nid in need_map:
                weight = float(rec["score"]) + need_priority_bonus[nid]
                assign_pairs.append((idx, nid, weight))

    m = len(items)
    k = len(assign_pairs)
    if k == 0:
        return {
            "players": [],
            "total": 0,
            "remaining": purse,
            "minimum_reserve": base_min_reserve,
        }

    r_idx = m + k
    n_vars = r_idx + 1
    costs = np.zeros(n_vars, dtype=float)
    # Tiny score on pick variables prefers picking more needed depth on ties, minus slight cost tie-break.
    for idx, (rec, _, amt, _) in enumerate(items):
        costs[idx] = 0.001 * amt - 0.01
    for p_idx, (_, _, weight) in enumerate(assign_pairs):
        costs[m + p_idx] = -weight
    costs[r_idx] = 0.0

    integrality = np.ones(n_vars, dtype=int)
    upper = np.ones(n_vars, dtype=float)
    upper[r_idx] = float(max(0, min_squad - squad_size))
    bounds = Bounds(np.zeros(n_vars), upper)

    rows_list: list[dict[int, float]] = []
    lows: list[float] = []
    highs: list[float] = []

    def add_con(coeffs: dict[int, float], lo: float, hi: float) -> None:
        rows_list.append(coeffs)
        lows.append(lo)
        highs.append(hi)

    # 1. Budget + remaining minimum reserve <= purse
    budget_row = {idx: float(amt) for idx, (_, _, amt, _) in enumerate(items)}
    budget_row[r_idx] = float(min_reserve_unit)
    add_con(budget_row, 0.0, float(purse))

    # 2. r + sum(x_i) >= min_squad - squad_size
    deficit = max(0, min_squad - squad_size)
    if deficit > 0:
        min_sq_row = {idx: 1.0 for idx in range(m)}
        min_sq_row[r_idx] = 1.0
        add_con(min_sq_row, float(deficit), float(open_slots + deficit))

    # 3. Total picks <= open_slots
    add_con({idx: 1.0 for idx in range(m)}, 0.0, float(open_slots))

    # 4. Overseas picks <= open_overseas
    os_row = {idx: 1.0 for idx, (_, _, _, is_os) in enumerate(items) if is_os}
    if os_row:
        add_con(os_row, 0.0, float(open_overseas))

    # 5. Each picked item maps to at most one primary need (and 0 if not picked)
    for idx in range(m):
        pair_indices = [m + p_idx for p_idx, (i_idx, _, _) in enumerate(assign_pairs) if i_idx == idx]
        row = {p_col: 1.0 for p_col in pair_indices}
        row[idx] = -1.0
        add_con(row, -1.0, 0.0)
        # If picked, at least one need is assigned so we never pay dead budget.
        add_con({idx: 1.0, **{p_col: -1.0 for p_col in pair_indices}}, -1.0, 0.0)

    # 6. Each need fulfilled up to its quantity
    for nid, n_obj in need_map.items():
        cols = [m + p_idx for p_idx, (_, pair_nid, _) in enumerate(assign_pairs) if pair_nid == nid]
        if cols:
            add_con({col: 1.0 for col in cols}, 0.0, float(max(1, int(n_obj["quantity"]))))

    tuples = [(i, j, v) for i, row in enumerate(rows_list) for j, v in row.items()]
    r_coo, c_coo, v_coo = zip(*tuples)
    matrix = coo_matrix((v_coo, (r_coo, c_coo)), shape=(len(rows_list), n_vars)).tocsr()

    solution = milp(
        costs,
        integrality=integrality,
        bounds=bounds,
        constraints=LinearConstraint(matrix, lows, highs),
        options={"mip_rel_gap": 0.0},
    )
    if not solution.success:
        return {
            "players": [],
            "total": 0,
            "remaining": purse,
            "minimum_reserve": base_min_reserve,
        }

    x = np.rint(solution.x).astype(int)
    picked: list[dict] = []
    for p_idx, (i_idx, nid, _) in enumerate(assign_pairs):
        if x[m + p_idx] == 1:
            rec, _, amt, _ = items[i_idx]
            picked.append({"id": rec["id"], "amount": amt, "need": nid})

    total = sum(row["amount"] for row in picked)
    final_squad_size = squad_size + len(picked)
    post_min_reserve = min_reserve_unit * max(0, min_squad - final_squad_size)
    return {
        "players": picked,
        "total": total,
        "remaining": purse - total,
        "minimum_reserve": post_min_reserve,
    }


def enrich_report(
    report: dict,
    players: list[dict],
    teams: list[dict],
    *,
    cutoff: str,
    squad_changes: list[dict] | None = None,
    config: dict | None = None,
    options: dict | None = None,
    prices_path: Path = PRICES_CSV,
    matchups: dict | None = None,
    news_rows: list[dict] | None = None,
    cached_ai_news: dict[str, dict] | None = None,
    readiness: dict[str, dict] | None = None,
) -> dict:
    """Attach modeled rival demand, reported interest, price ranges, and MILP portfolio."""
    cfg = config or planner.RULES
    opts = dict(options or {})
    opts.setdefault("cutoff", cutoff)
    opts.setdefault("allow_unknown", True)

    team_code = report["team"]
    team_info = next((t for t in teams if t["code"] == team_code), None)
    if not team_info:
        raise ValueError(f"Unknown franchise {team_code}")

    squad = [p for p in players if p.get("team") == team_code]
    players_by_id = {p["id"]: p for p in players}
    purse = int(team_info["purse"])
    squad_size = len(squad)
    open_slots = max(0, int(cfg["squad_limit"]) - squad_size)
    open_overseas = max(
        0,
        int(cfg["overseas_limit"]) - sum(1 for p in squad if p.get("overseas") is not False),
    )
    minimum_reserve = int(cfg["minimum_reserve"]) * max(
        0, int(cfg["minimum_squad"]) - squad_size - 1
    )
    walk_away = max(0, purse - minimum_reserve)

    all_changes = (
        squad_changes
        if squad_changes is not None
        else store.load_squad_changes(cutoff=cutoff)
    )
    eff_matchups = matchups if matchups is not None else manager.imported_matchups(cutoff=cutoff)
    working_players = needs._inject_matchups(players, eff_matchups)
    baselines = opts.get("baselines") or planner.league_baselines(working_players, cfg)
    shared_opts = {"cutoff": cutoff, "allow_unknown": opts["allow_unknown"], "baselines": baselines}

    roster_digest = needs.compute_roster_digest(players, teams)
    scoring_version = str(report.get("scoring_version") or cfg.get("version") or "")
    changes_digest = hashlib.sha256(
        json.dumps(all_changes, sort_keys=True).encode("utf-8")
    ).hexdigest()[:16]
    matchups_digest = hashlib.sha256(
        json.dumps(eff_matchups, sort_keys=True).encode("utf-8")
    ).hexdigest()[:16]
    options_digest = hashlib.sha256(
        json.dumps(
            {"allow_unknown": opts["allow_unknown"], "cfg": cfg},
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()[:16]

    shared_readiness = readiness
    rival_targets: dict[str, set[str]] = {}
    rival_walk_away: dict[str, int] = {}
    for other in sorted(teams, key=lambda t: t["code"]):
        other_code = other["code"]
        if other_code == team_code:
            continue
        other_sq_size = sum(1 for p in players if p.get("team") == other_code)
        other_min_res = int(cfg["minimum_reserve"]) * max(
            0, int(cfg["minimum_squad"]) - other_sq_size - 1
        )
        rival_walk_away[other_code] = max(0, int(other["purse"]) - other_min_res)

        cache_key = (
            other_code,
            roster_digest,
            cutoff,
            scoring_version,
            changes_digest,
            matchups_digest,
            options_digest,
        )
        cached_wanted = _RIVAL_REPORT_CACHE.get(cache_key)
        if cached_wanted is not None:
            _RIVAL_REPORT_CACHE.move_to_end(cache_key)
            rival_targets[other_code] = cached_wanted
            continue

        if shared_readiness is None:
            shared_readiness = {
                p["id"]: planner.capabilities(p, shared_opts, config=cfg, baselines=baselines)
                for p in working_players
                if p.get("team") or p.get("eligible")
            }
        other_report = needs.build_team_report(
            players,
            teams,
            other_code,
            cutoff=cutoff,
            options=shared_opts,
            squad_changes=all_changes,
            analyst_reference=[],
            config=cfg,
            baselines=baselines,
            readiness=shared_readiness,
            matchups=eff_matchups,
            persist_validation=False,
        )
        wanted = {r["id"] for r in other_report["recommendations"]}
        for n in other_report["needs"]:
            wanted.update(n.get("candidates") or [])
        _RIVAL_REPORT_CACHE[cache_key] = wanted
        if len(_RIVAL_REPORT_CACHE) > _MAX_RIVAL_CACHE:
            _RIVAL_REPORT_CACHE.popitem(last=False)
        rival_targets[other_code] = wanted

    eff_news_rows = news_rows if news_rows is not None else manager.imported_rows("news", cutoff=cutoff)
    eff_cached_ai = cached_ai_news if cached_ai_news is not None else _load_cached_ai_news(cutoff)

    recs = report.get("recommendations") or []
    rec_ids = [r["id"] for r in recs]

    market: dict[str, dict] = {}
    # First compute rival demand, price band, and affordability for every recommended candidate.
    pre_status: dict[str, str] = {}
    pre_band: dict[str, dict] = {}
    pre_modeled: dict[str, list[str]] = {}
    for rec in recs:
        cid = rec["id"]
        cand = players_by_id.get(cid)
        if not cand:
            continue
        modeled = [
            other_code
            for other_code, ids in sorted(rival_targets.items())
            if cid in ids
        ]
        rival_was = [rival_walk_away[c] for c in modeled]
        band = price_band(cand, rival_walk_aways=rival_was, prices_path=prices_path)
        base = int(cand.get("base") or rec["reserve"] or 0)
        is_os = cand.get("overseas") is not False
        if open_slots <= 0 or (is_os and open_overseas <= 0) or base > walk_away:
            status = "Cannot afford"
        elif band["high"] is not None and band["low"] is not None:
            if walk_away < band["low"]:
                status = "Cannot afford"
            elif walk_away < band["high"]:
                status = "Stretch"
            else:
                status = "Fits"
        else:
            status = "Fits"
        pre_status[cid] = status
        pre_band[cid] = band
        pre_modeled[cid] = modeled

    for rec in recs:
        cid = rec["id"]
        cand = players_by_id.get(cid)
        if not cand:
            continue
        band = pre_band[cid]
        modeled = pre_modeled[cid]
        reported, news = _reported_notes(cand, eff_news_rows, eff_cached_ai)
        rec_needs = set(rec.get("needs") or [])
        # Alternative candidates sharing at least one need and individually affordable.
        alternatives = [
            other_rec["id"]
            for other_rec in recs
            if other_rec["id"] != cid
            and pre_status.get(other_rec["id"]) != "Cannot afford"
            and (rec_needs & set(other_rec.get("needs") or []))
        ][:3]

        market[cid] = {
            "modeled": modeled,
            "reported": reported,
            "news": news,
            "low": band["low"],
            "high": band["high"],
            "walk_away": walk_away,
            "minimum_reserve": minimum_reserve,
            "comparable_count": band["comparable_count"],
            "status": pre_status[cid],
            "method": band["method"],
            "next": alternatives,
        }

    # Ensure deterministic key order on market aligned with rec_ids.
    ordered_market = {cid: market[cid] for cid in rec_ids if cid in market}

    portfolio = _build_portfolio(
        recs,
        report.get("needs") or [],
        players_by_id,
        purse,
        squad_size,
        open_slots,
        open_overseas,
        cfg,
    )

    return {
        **report,
        "market": ordered_market,
        "portfolio": portfolio,
    }
