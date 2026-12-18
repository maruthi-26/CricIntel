"""CricIntel squad coverage and binary selection under explicit scenario constraints."""

from collections.abc import Iterable
from statistics import fmean

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from .analytics import Player, departments, specialist_departments

# Soft balance preferences can never make a valid XI infeasible.
BATTING_COVERAGE = {"opener": 2, "middle": 2, "finisher": 1}
COVERAGE_POINTS = 6

DEFAULT_TARGETS = {
    "top": 4,
    "middle": 4,
    "finisher": 2,
    "keeper": 2,
    "allrounder": 4,
    "pace": 5,
    "spin": 3,
}
STRATEGIES = {
    "balanced": {"batter": 0, "keeper": 0, "allrounder": 0, "bowler": 0},
    "batting": {"batter": 8, "keeper": 8, "allrounder": 4, "bowler": 0},
    "bowling": {"batter": 0, "keeper": 0, "allrounder": 4, "bowler": 8},
}
PHASES = {
    "top": "powerplay",
    "middle": "middle",
    "finisher": "death",
    "pace": "death",
    "spin": "middle",
}


def _validate_unique(players: list[Player]) -> None:
    if len({p["id"] for p in players}) != len(players):
        raise ValueError("Duplicate player ID")


def _limit(key: str, value: int) -> None:
    if type(value) is not int or value < 0:
        raise ValueError(f"{key} must be a nonnegative integer")


def _foreign(p: Player) -> bool:
    return p.get("overseas") is not False


def _available(p: Player, allow_unknown: bool = True) -> bool:
    status = p.get("availability")
    return status == "available" or (allow_unknown and status in (None, "unknown"))


def _skills(p: Player) -> list[str]:
    return p["departments"] if "departments" in p else departments(p)


def _phase_strength(p: Player, key: str) -> float | None:
    """Role rating with an optional observed phase-versus-own-window adjustment."""
    rating = p.get("rating")
    if rating is None or key not in PHASES:
        return rating
    stats = p.get("stats") or {}
    phase = (stats.get("phases") or {}).get(PHASES[key]) or {}
    if key in ("pace", "spin"):
        volume, metric, multiplier = "bowl_balls", "economy", -2.0
    else:
        volume, metric, multiplier = "balls", "strike_rate", 0.1
    if (
        (phase.get(volume) or 0) < 24
        or stats.get(metric) is None
        or phase.get(metric) is None
    ):
        return rating
    delta = multiplier * (phase[metric] - stats[metric])
    return min(100.0, max(0.0, rating + min(5.0, max(-5.0, delta))))


def squad(players: list[Player], targets: dict[str, int] | None = None) -> dict:
    """Report depth and performance separately. Do not impute missing evidence."""
    _validate_unique(players)
    requirements = {**DEFAULT_TARGETS, **(targets or {})}
    if requirements.keys() != DEFAULT_TARGETS.keys():
        raise ValueError("Unknown squad department")
    active = [p for p in players if _available(p)]
    if any("form" in p for p in players):
        for key, value in requirements.items():
            _limit(key, value)
        rows = []
        for key in requirements:
            eligible = [p for p in active if key in _skills(p)]
            scores = [
                p["form"]["score"] for p in eligible if p["form"]["score"] is not None
            ]
            rows.append(
                {
                    "key": key,
                    "ids": [p["id"] for p in eligible],
                    "count": len(eligible),
                    "rated": len(scores),
                    "strength": fmean(scores) if scores else None,
                    "phase": PHASES.get(key),
                }
            )
        measures = [
            p["form"]["score"] for p in active if p["form"]["score"] is not None
        ]
        rating = fmean(measures) if measures else None
        return {
            "score": rating,
            "quality": rating,
            "depth": None,
            "rated": len(measures),
            "count": len(players),
            "unavailable": len(players) - len(active),
            "overseas": sum(_foreign(p) for p in players),
            "unknown_origin": sum(p.get("overseas") is None for p in players),
            "departments": rows,
            "gaps": sorted(
                rows, key=lambda r: r["strength"] if r["strength"] is not None else -1
            )[:3],
        }
    rows = []
    for key, target in requirements.items():
        _limit(key, target)
        eligible = [p for p in active if key in _skills(p)]
        strengths = [
            value for p in eligible if (value := _phase_strength(p, key)) is not None
        ]
        rows.append(
            {
                "key": key,
                "count": len(eligible),
                "target": target,
                "gap": max(0, target - len(eligible)),
                "rated": len(strengths),
                "strength": fmean(strengths) if strengths else None,
                "phase": PHASES.get(key),
                "ids": [p["id"] for p in eligible],
            }
        )
    gaps = sorted(
        (r for r in rows if r["gap"]),
        key=lambda r: (-r["gap"] / r["target"], -r["gap"]),
    )
    total = sum(requirements.values())
    depth = 100 * (total - sum(g["gap"] for g in gaps)) / total if total else None
    ratings = [p["rating"] for p in active if p.get("rating") is not None]
    quality = fmean(ratings) if ratings else None
    score = (
        0.60 * quality + 0.40 * depth
        if depth is not None and quality is not None
        else quality
    )
    return {
        "score": score,
        "depth": depth,
        "quality": quality,
        "rated": len(ratings),
        "count": len(players),
        "unavailable": len(players) - len(active),
        "overseas": sum(_foreign(p) for p in players),
        "unknown_origin": sum(p.get("overseas") is None for p in players),
        "departments": rows,
        "gaps": gaps,
    }


def _solve(
    points: list[float], rows: list[tuple[list, float, float]]
) -> list[int] | None:
    """Binary maximization via HiGHS. Recheck all hard constraints as integers."""
    coefficients, lower, upper = zip(*rows)
    n = len(points)
    result = milp(
        -np.asarray(points, dtype=float),
        integrality=np.ones(n),
        bounds=Bounds(np.zeros(n), np.ones(n)),
        constraints=LinearConstraint(
            np.asarray(coefficients, dtype=float), lower, upper
        ),
        options={"time_limit": 5.0, "mip_rel_gap": 0.0},
    )
    if result.status == 2:
        return None
    if not result.success:
        raise RuntimeError(f"Optimal solution unavailable. {result.message}")
    selected = [i for i, x in enumerate(result.x) if x > 0.5]
    for row, lo, hi in rows:
        if not lo <= sum(row[i] for i in selected) <= hi:
            raise RuntimeError("Solver output failed integer verification")
    return selected


def _points(p: Player, strategy: str, pitch: str) -> tuple[float, str]:
    rating = p.get("rating")
    baseline = float(rating) if rating is not None else 0.0
    role = p.get("role")
    bonus = STRATEGIES[strategy].get(role, 0)
    favored = (pitch in ("pace", "spin") and pitch in _skills(p)) or (
        pitch == "flat" and role in ("keeper", "batter")
    )
    if "form" in p:
        score = p["form"]["score"]
        # The surface setting is hypothetical. Only credit observed phase performance.
        label = (
            "death" if pitch == "pace" else "middle" if pitch == "spin" else "powerplay"
        )
        phase = ((p.get("stats") or {}).get("phases") or {}).get(label) or {}
        bowling = pitch in ("pace", "spin")
        rate = phase.get("economy" if bowling else "strike_rate")
        n = phase.get("bowl_balls" if bowling else "balls") or 0
        surface = 0.0
        basis = ""
        if favored and n >= 24 and rate is not None:
            surface = max(0, min(6, (12 - rate) if bowling else (rate - 100) / 10))
            basis = f" ({label} {'economy' if bowling else 'SR'} {rate:.1f})"
        baseline = float(score) if score is not None else 0.0
        evidence = (
            f"{baseline:.1f} form" if score is not None else "Unmeasured form (0.0)"
        )
        return (
            baseline + bonus + surface,
            f"{evidence} + {bonus} strategy + {surface:.1f} pitch{basis}",
        )
    surface = 6 if favored else 0
    evidence = (
        f"{rating:.1f} rating" if rating is not None else "Unrated (0.0)"
    )
    return (
        baseline + bonus + surface,
        f"{evidence} + {bonus} strategy + {surface} pitch",
    )


def _batting_order(p: Player) -> tuple:
    pos = (p.get("stats") or {}).get("position")
    category = next(
        (key for key in _skills(p) if key in ("top", "middle", "finisher")), None
    )
    fallback = {"batter": 4, "keeper": 5, "allrounder": 7, "bowler": 10}.get(
        p.get("role"), 11
    )
    center = {"top": 2, "middle": 4.5, "finisher": 6.5}.get(category, fallback)
    return (p.get("role") == "bowler", pos if pos is not None else center, p["id"])


def _batting_duty(player: Player) -> str | None:
    """Credit one observed duty per player, giving opening precedence."""
    stats = player.get("stats") or {}
    if (stats.get("innings") or 0) < 3 or player.get("role") == "bowler":
        return None
    skills = specialist_departments(player)
    return next((key for key in BATTING_COVERAGE if key in skills), None)


def _control(p):
    """Value economical overs, using only players with a measured bowling role."""
    if p["role"] not in ("allrounder", "bowler") or p["form"]["score"] is None:
        return 0.0
    recent = ((p.get("stats") or {}).get("recent") or [])[-5:]
    balls = sum(m.get("bowl_balls") or 0 for m in recent)
    if balls < 24 or p["form"]["trust"] == "Dated":
        return 0.0
    conceded = sum(m.get("conceded") or 0 for m in recent)
    # Four overs at a quarter point per run saved vs 9 rpo. Small samples shrink.
    return min(4.0, max(0.0, 9 - 6 * conceded / balls)) * balls / (balls + 36)


def _select_lineup(pool, details, rows, reward_coverage):
    """Extra binary variables credit distinct batting duties, capped by team need."""
    duties = [_batting_duty(p) for p in pool]
    if any("form" in p for p in pool):
        # Only 20 overs can benefit in a match. Each binary represents one four-over spell.
        bonus = [(i, value) for i, p in enumerate(pool) if (value := _control(p)) > 0]
        n = len(pool)
        rows = [(a + [0] * len(bonus), lo, hi) for a, lo, hi in rows]
        if bonus:
            rows.append(([0] * n + [1] * len(bonus), 0, 5))
            for j, (i, _) in enumerate(bonus):
                a = [0] * (n + len(bonus))
                a[i], a[n + j] = -1, 1
                rows.append((a, -1, 0))
        picks = _solve([d[0] for d in details] + [v for _, v in bonus], rows)
        if picks is None:
            return None
        for j, (i, value) in enumerate(bonus):
            if n + j in picks:
                pts, reason = details[i]
                details[i] = (pts + value, reason + f" + {value:.2f} run control")
        return [i for i in picks if i < n], duties, None
    units = (
        [
            role
            for role, target in BATTING_COVERAGE.items()
            for _ in range(min(target, duties.count(role)))
        ]
        if reward_coverage
        else []
    )
    if units:
        rows = [(a + [0] * len(units), lo, hi) for a, lo, hi in rows]
        for role in dict.fromkeys(units):
            covered = [-int(duty == role) for duty in duties]
            credits = [int(unit == role) for unit in units]
            rows.append((covered + credits, -11, 0))
    picks = _solve([d[0] for d in details] + [COVERAGE_POINTS] * len(units), rows)
    if picks is None:
        return None
    selected = [i for i in picks if i < len(pool)]
    filled = {
        role: min(target, sum(duties[i] == role for i in selected))
        for role, target in BATTING_COVERAGE.items()
    }
    earned = sum(filled.values()) if reward_coverage else 0
    if len(picks) - len(selected) != earned:
        raise RuntimeError("Invalid batting coverage allocation")
    return (
        selected,
        duties,
        {
            "targets": BATTING_COVERAGE,
            "filled": filled,
            "unit": COVERAGE_POINTS,
            "points": earned * COVERAGE_POINTS,
        },
    )


def xi(
    players: list[Player],
    strategy: str = "balanced",
    pitch: str = "neutral",
    locked: Iterable[str] = (),
    excluded: Iterable[str] = (),
    max_overseas: int = 4,
    min_bowlers: int = 5,
    allow_unknown: bool = True,
    min_batters: int = 5,
    reward_coverage: bool = True,
) -> dict:
    """Optimize exactly 11 IDs. Lock a full proposed XI to validate a manual swap."""
    _validate_unique(players)
    _limit("max_overseas", max_overseas)
    _limit("min_bowlers", min_bowlers)
    _limit("min_batters", min_batters)
    if strategy not in STRATEGIES or pitch not in ("neutral", "pace", "spin", "flat"):
        raise ValueError("Unsupported strategy or pitch")
    has_form = any("form" in p for p in players)
    if has_form:
        reward_coverage = False
    locked, excluded = set(locked), set(excluded)
    constraints = {
        "size": 11,
        "min_keepers": 1,
        "min_bowlers": min_bowlers,
        "min_batters": min_batters,
        "max_overseas": max_overseas,
        "strategy": strategy,
        "pitch": pitch,
        "allow_unknown": allow_unknown,
        "locked": sorted(locked),
        "excluded": sorted(excluded),
        "reward_coverage": reward_coverage,
        "role_bonuses": STRATEGIES[strategy],
        "pitch_bonus": 6,
    }

    def impossible(reason: str) -> dict:
        return {
            "feasible": False,
            "reason": reason,
            "objective": None,
            "players": [],
            "coverage": None,
            "constraints": constraints,
            "overseas": None,
            "bowlers": None,
            "batters": None,
            "keepers": None,
            "strengths": [],
            "weaknesses": [],
        }

    if (locked | excluded) - {p["id"] for p in players}:
        return impossible("A locked or excluded player is outside this squad.")
    if locked & excluded:
        return impossible("A player cannot be both locked and excluded.")
    if len(locked) > 11:
        return impossible(f"Only 11 places for {len(locked)} locks.")
    pool = sorted(
        (
            p
            for p in players
            if p["id"] not in excluded and _available(p, allow_unknown)
        ),
        key=lambda p: p["id"],
    )
    if locked - {p["id"] for p in pool}:
        return impossible("A locked player fails the availability filter.")
    if len(pool) < 11:
        return impossible(
            f"Only {len(pool)} eligible after exclusions and availability. Need 11."
        )
    forced = [p["id"] in locked for p in pool]
    foreign = [_foreign(p) for p in pool]
    keepers = [p.get("role") == "keeper" for p in pool]
    bowlers = [p.get("role") in ("bowler", "allrounder") for p in pool]
    batters = [p.get("role") in ("batter", "keeper", "allrounder") for p in pool]
    free = 11 - len(locked)
    forced_foreign = sum(f and o for f, o in zip(forced, foreign))
    if forced_foreign > max_overseas:
        return impossible(
            f"{forced_foreign} overseas players locked. Limit is {max_overseas}."
        )
    if len(pool) - sum(foreign) + max_overseas < 11:
        return impossible(
            f"Only {len(pool) - sum(foreign)} domestic options. Need {11 - max_overseas}."
        )
    for flag, minimum, name in (
        (keepers, 1, "wicketkeepers"),
        (bowlers, min_bowlers, "bowling options"),
        (batters, min_batters, "batting options"),
    ):
        filled = sum(locked_flag and role for locked_flag, role in zip(forced, flag))
        domestic = sum(
            role and not f and not o for role, f, o in zip(flag, forced, foreign)
        )
        possible = min(
            filled + free, sum(flag), filled + domestic + max_overseas - forced_foreign
        )
        if possible < minimum:
            return impossible(
                f"At most {possible} {name} with these locks, filters and overseas limit. Need {minimum}."
            )
    details = [_points(p, strategy, pitch) for p in pool]
    rows = [
        ([1] * len(pool), 11, 11),
        (keepers, 1, 11),
        (bowlers, min_bowlers, 11),
        (batters, min_batters, 11),
        (foreign, 0, max_overseas),
        (forced, len(locked), len(locked)),
    ]
    result = _select_lineup(pool, details, rows, reward_coverage)
    if result is None:
        return impossible(
            f"Cannot fit a keeper, {min_batters} batting and {min_bowlers} bowling options with {free} free places "
            f"and {max_overseas - forced_foreign} overseas places left."
        )
    selected, duties, coverage = result
    order = sorted(selected, key=lambda j: _batting_order(pool[j]))
    openers = [j for j in order if duties[j] == "opener"][:2]
    lineup = []
    for pos, i in enumerate(openers + [j for j in order if j not in openers], start=1):
        points, evidence = details[i]
        reason = ("Locked · " if forced[i] else "") + evidence
        lineup.append(
            {
                **pool[i],
                "position": pos,
                "duty": duties[i],
                "points": points,
                "rationale": reason,
            }
        )
    n_bowlers = sum(bowlers[i] for i in selected)
    n_keepers = sum(keepers[i] for i in selected)
    n_batting = sum(batters[i] for i in selected)
    strengths = [
        f"{n_bowlers} bowling options",
        f"{n_batting} batting options",
        f"{n_keepers} keeper(s)",
    ]
    weaknesses = []
    if n_batting < 6:
        weaknesses.append("Fewer than six batting options")
    for key in ("pace", "spin"):
        if not any(key in _skills(p) for p in lineup):
            weaknesses.append(f"No confirmed {key} option")
    missing = sum(
        (p["form"]["score"] if has_form else p.get("rating")) is None for p in lineup
    )
    if missing and has_form:
        weaknesses.append(f"{missing} selections without measured form")
    elif missing:
        weaknesses.append(
            "1 unrated pick without measured evidence"
            if missing == 1
            else f"{missing} unrated picks without measured evidence"
        )
    unknown = sum(p.get("availability") != "available" for p in lineup)
    if unknown:
        weaknesses.append(
            "1 pick has unconfirmed availability"
            if unknown == 1
            else f"{unknown} picks have unconfirmed availability"
        )
    return {
        "feasible": True,
        "reason": "",
        "objective": sum(p["points"] for p in lineup)
        + (coverage["points"] if coverage else 0),
        "coverage": coverage,
        "players": lineup,
        "constraints": constraints,
        "overseas": sum(foreign[i] for i in selected),
        "bowlers": n_bowlers,
        "batters": n_batting,
        "keepers": n_keepers,
        "strengths": strengths,
        "weaknesses": weaknesses,
    }


def candidate_fit(player: Player, gaps: list[dict]) -> dict:
    """First-pick utility. Unmeasured players contribute zero performance, never a price ratio."""
    relevant = [g for g in gaps if g["gap"] > 0 and g["key"] in _skills(player)]
    bonus = sum(10 * g["gap"] / g["target"] for g in relevant)
    rating, base = player.get("rating"), player.get("base")
    perf = 0.70 * rating if rating is not None else 0.0
    return {
        **player,
        "fit": perf + bonus,
        "fills": [g["key"] for g in relevant],
        "rated": rating is not None,
        "unmeasured": rating is None,
        "value": rating / base if base and base > 0 and rating is not None else None,
    }


def purchases(
    squad_players: list[Player],
    candidates: list[Player],
    budget: int,
    slots: int,
    overseas_slots: int,
    targets: dict[str, int] | None = None,
    limit: int = 3,
) -> dict:
    """Reserve-price basket with a diminishing bonus for each uncovered department.

    Binary auxiliary variables cannot claim more gap units than qualifying picks.
    """
    for key, val in (
        ("budget", budget),
        ("slots", slots),
        ("overseas_slots", overseas_slots),
        ("limit", limit),
    ):
        _limit(key, val)
    _validate_unique(candidates)
    by_form = any("form" in p for p in squad_players)
    gaps = [] if by_form else squad(squad_players, targets)["gaps"]
    occupied = {p["id"] for p in squad_players}
    pool = sorted(
        (
            (p if by_form else candidate_fit(p, gaps))
            for p in candidates
            if p.get("eligible") is True
            and p["id"] not in occupied
            and _available(p)
            and type(p.get("base")) is int
            and 0 < p["base"] <= budget
            and (overseas_slots > 0 or not _foreign(p))
        ),
        key=lambda p: p["id"],
    )
    n = len(pool)
    cap = min(slots, limit, n)
    constraints = {
        "budget": budget,
        "slots": slots,
        "overseas_slots": overseas_slots,
        "limit": limit,
        "price_basis": "reserve (lakh)",
        "rating_weight": 0.7,
        "gaps": {g["key"]: [g["gap"], g["target"]] for g in gaps},
    }
    if by_form:
        constraints.update(rating_weight=0.7)
    if not cap:
        reason = (
            "No open squad places."
            if not slots or not limit
            else (
                "No eligible new player fits the budget and overseas places at a known reserve."
            )
        )
        return {
            "feasible": False,
            "reason": reason,
            "objective": None,
            "cost": 0,
            "players": [],
            "constraints": constraints,
        }
    bonus_units = [(g, j) for g in gaps for j in range(min(g["gap"], cap))]
    bonuses = [10 * (g["gap"] - j) / g["target"] for g, j in bonus_units]
    points = [
        0.70 * (p["rating"] if p.get("rating") is not None else 0.0) for p in pool
    ] + bonuses
    padding = [0] * len(bonuses)
    rows = [
        ([p["base"] for p in pool] + padding, 0, budget),
        ([1] * n + padding, 1, cap),
        ([_foreign(p) for p in pool] + padding, 0, overseas_slots),
    ]
    if by_form:
        points = [p["fit"] for p in pool]
        # Two signings to cover one player cannot both be the first deputy.
        for key in sorted({p.get("backup_for") for p in pool if p.get("backup_for")}):
            rows.append(([int(p.get("backup_for") == key) for p in pool], 0, 1))
    for gap in gaps:
        claimed = [int(g["key"] == gap["key"]) for g, _ in bonus_units]
        covered = [-int(gap["key"] in p["fills"]) for p in pool]
        rows.append((covered + claimed, -cap, 0))
    selected = _solve(points, rows)
    if selected is None:
        raise RuntimeError("Reserve-price optimization unexpectedly infeasible")
    basket = sorted((pool[i] for i in selected if i < n), key=lambda p: -p["fit"])
    return {
        "feasible": True,
        "reason": "",
        "objective": sum(points[i] for i in selected),
        "players": basket,
        "constraints": constraints,
        "cost": sum(p["base"] for p in basket),
    }
