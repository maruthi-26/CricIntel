"""Department priorities and alternatives from one analyzed, pre-auction snapshot.

This function has no data access. The caller supplies role ratings, comparable
vectors and match aggregates from the same competition and historical window.
See TARGETS.md for the cutoff, assumptions and interpretation of fit points.
"""

from . import analytics, optimization

DEFAULTS = {"opener": 3, **optimization.DEFAULT_TARGETS}
LABELS = {
    "opener": "Opener",
    "top": "Top order",
    "middle": "Middle order",
    "finisher": "Finisher",
    "keeper": "Wicketkeeper",
    "pace": "Pace",
    "spin": "Spin",
    "allrounder": "All-rounder",
}
PHASES = {"opener": "powerplay", **optimization.PHASES}


def _targets(overrides: dict | None) -> dict:
    result = {**DEFAULTS, **(overrides or {})}
    if result.keys() != DEFAULTS.keys():
        raise ValueError("Unknown target department")
    if any(type(n) is not int or not 0 <= n <= 25 for n in result.values()):
        raise ValueError("Each department target must be a whole number from 0 to 25")
    return result


def _covers(missing: dict, candidate: dict) -> bool:
    """Require a replacement for the missing primary skill, not incidental overlap."""
    role = missing["role"]
    if role == "keeper":
        return candidate["role"] == "keeper"
    if role in ("bowler", "allrounder"):
        if role == "allrounder" and candidate["role"] != "allrounder":
            return False
        if missing.get("department") in ("pace", "spin"):
            return missing["department"] in candidate["skills"]
        return role == candidate["role"]
    role_key = next(
        (k for k in missing["skills"] if k in ("opener", "top", "middle", "finisher")),
        None,
    )
    return role_key in candidate["skills"] if role_key else role == candidate["role"]


def _backup(missing: list[dict], candidate: dict) -> tuple[dict | None, float | None]:
    best = None
    similarity = None
    for player in missing:
        if not _covers(player, candidate):
            continue
        value = None
        if player.get("pool") and player["pool"] == candidate.get("pool"):
            value = analytics.cosine(player.get("vector"), candidate.get("vector"))
        if (
            best is None
            or value is not None
            and (similarity is None or value > similarity)
        ):
            best, similarity = player, value
    return best, similarity


def _phase(player: dict, skill: str | None) -> tuple[float, str]:
    """A bounded deviation from the player's own rate, in the relevant phase."""
    stats = player.get("stats") or {}
    label = PHASES.get(skill)
    phase = (stats.get("phases") or {}).get(label) or {}
    bowling = skill in ("pace", "spin")
    balls = phase.get("bowl_balls" if bowling else "balls") or 0
    key = "economy" if bowling else "strike_rate"
    rate, overall = phase.get(key), stats.get(key)
    if not label or balls < 24 or rate is None or overall is None:
        return 0.0, ""
    change = (-2.0 if bowling else 0.1) * (rate - overall)
    unit = "economy" if bowling else "SR"
    evidence = f"{label.capitalize()} {unit} {rate:.1f} over {balls} balls"
    return max(-5.0, min(5.0, change)), evidence


def _reason(player: dict, need: dict | None, backup: dict | None, phase: str) -> str:
    stats = player.get("stats") or {}
    facts = []
    if backup:
        facts.append(f"Cover for {backup['name']}")
    if need:
        key = need["key"]
        if need["gap"]:
            facts.append(f"{LABELS[key]} · {need['count']} of {need['target']} covered")
        else:
            facts.append(
                f"{LABELS[key]} depth · {need['count']} options for a target of {need['target']}"
            )
        if key == "opener":
            facts.append(f"Opened {stats['openings']} of {stats['innings']} innings")
    else:
        facts.append("Additional depth")
    if phase:
        facts.append(phase)
    if player.get("rating") is None:
        facts.append("Unrated (no measured role score)")
    elif not phase:
        facts.append(
            f"{player['rating']:.1f} rating · {player['confidence']} confidence"
        )
    if not player["eligible"]:
        facts.append("Scouting only")
    return " · ".join(facts)


def _suggestion(
    player: dict,
    departments: dict,
    gaps: list[dict],
    missing: list[dict],
    focus: str | None,
) -> dict:
    fills = [d for d in gaps if d["key"] in player["skills"]]
    # Top order and opener duties overlap. Credit just the biggest fractional deficit.
    first = fills[0] if fills else None
    coverage = 20 * first["gap"] / first["target"] if first else 0.0
    key = focus or (first["key"] if first else next(iter(player["skills"]), None))
    phase, explanation = _phase(player, key)
    backup, similarity = _backup(missing, player)
    rating = player.get("rating")
    base = player.get("base")
    components = {
        "performance": 0.60 * rating if rating is not None else 0.0,
        "coverage": coverage,
        "backup": 10.0 + 5 * max(0.0, similarity or 0.0) if backup else 0.0,
        "phase": phase,
    }
    return {
        "id": player["id"],
        "fit": sum(components.values()),
        "components": components,
        "skills": player["skills"],
        "fills": [d["key"] for d in fills],
        "reason": _reason(player, departments.get(key), backup, explanation),
        "backup_for": backup["id"] if backup else None,
        "similarity": similarity,
        "eligible": player["eligible"],
        "rated": rating is not None,
        "unmeasured": rating is None,
        "value": rating / base if base and rating is not None else None,
    }


def _sort_key(row: dict) -> tuple:
    return (
        row["backup_for"] is None,
        not row["fills"],
        not row["rated"],
        -row["fit"],
        row["id"],
    )


def fits_squad(
    player: dict, purse: int | None, slots: int, overseas_slots: int
) -> bool:
    """Check one signing against the current franchise, before any other additions."""
    price = player.get("base")
    return (
        slots > 0
        and (player.get("overseas") is False or overseas_slots > 0)
        and player.get("availability") != "unavailable"
        and (purse is None or price is None or (type(price) is int and price <= purse))
    )


def targets(
    players: list[dict],
    team: str,
    targets: dict[str, int] | None = None,
    absent: list[str] | None = None,
    focus: str | None = None,
    *,
    purse: int | None = None,
    cover_for: str | None = None,
) -> dict:
    """Assess retained depth and rank individually affordable alternatives.

    Absent players remain under contract. The availability change applies to
    this recommendation only. Registry-only alternatives are flagged separately.
    """
    requirements = _targets(targets)
    absent = sorted(absent or [])
    if focus is not None and focus not in requirements:
        raise ValueError("Unknown scouting focus")
    if purse is not None and (type(purse) is not int or purse < 0):
        raise ValueError("Purse must be a nonnegative whole number of lakh")
    if len({p["id"] for p in players}) != len(players):
        raise ValueError("Duplicate player ID")
    members = {
        p["id"]: {**p, "skills": analytics.specialist_departments(p)}
        for p in players
        if p.get("team") == team
        and p.get("status") in ("Retained", "Traded", "Replacement")
    }
    if not team or not members:
        raise ValueError("Choose a franchise with a retained squad")
    if len(set(absent)) != len(absent) or set(absent) - members.keys():
        raise ValueError("Choose distinct absent players from this franchise")
    missing = [
        p
        for p in members.values()
        if p["id"] in absent or p.get("availability") == "unavailable"
    ]
    missing_ids = {p["id"] for p in missing}
    active = [p for p in members.values() if p["id"] not in missing_ids]
    if cover_for is not None and cover_for not in members:
        raise ValueError("Select a retained player for cover")
    by_form = any("form" in p for p in members.values())
    departments = {}
    for key, target in requirements.items():
        ids = sorted(p["id"] for p in active if key in p["skills"])
        departments[key] = {"key": key, "ids": ids, "count": len(ids)}
        if not by_form:
            departments[key].update(target=target, gap=max(0, target - len(ids)))
    gaps = (
        []
        if by_form
        else sorted(
            (d for d in departments.values() if d["gap"]),
            key=lambda d: (-d["gap"] / d["target"], -d["gap"]),
        )
    )
    slots = 25 - len(members)
    overseas_slots = 8 - sum(p.get("overseas") is not False for p in members.values())
    suggestions = []
    for p in players:
        if (
            p.get("team")
            or not fits_squad(p, purse, slots, overseas_slots)
            or p.get("registration") is not True
        ):
            continue
        eligible = (
            p["status"] == "Shortlisted"
            and p.get("shortlisted") is True
            and p.get("eligible") is True
        )
        if not eligible and p["status"] != "Registered":
            continue
        if eligible and (type(p.get("base")) is not int or p["base"] <= 0):
            continue
        skills = analytics.specialist_departments(p)
        if focus and focus not in skills:
            continue
        candidate = {**p, "skills": skills, "eligible": eligible}
        suggestions.append(
            candidate
            if by_form
            else _suggestion(candidate, departments, gaps, missing, focus)
        )
    if by_form:
        from .cover import assess_cover

        xi = optimization.xi(list(members.values()), excluded=absent)
        picks, cover = assess_cover(
            list(members.values()), suggestions, xi, absent, focus, cover_for
        )
        return {
            "xi": xi,
            "departments": list(departments.values()),
            "gaps": [],
            "suggestions": picks,
            "cover": cover,
            "absent": absent,
            "focus": focus,
            "cover_for": cover_for,
        }
    return {
        "xi": optimization.xi(list(members.values()), excluded=absent),
        "departments": list(departments.values()),
        "gaps": gaps,
        "suggestions": sorted(suggestions, key=_sort_key),
        "absent": absent,
        "focus": focus,
    }
