"""Selection evidence from dated T20 appearances, with explicit small-sample limits."""

from datetime import date

from .analytics import MIN_BALLS

# Planning assumptions, independent of player identity and auction events. See FORM.md.
LEVEL = {
    "IPL": 1.0,
    "T20I": 0.8,
    "SMAT": 0.6,
    "STATE_T20": 0.52,
    "VH": 0.45,
    "U19": 0.4,
    "FC": 0.35,
}
EXPOSURE = {
    "IPL": 1.0,
    "T20I": 0.5,
    "SMAT": 0.25,
    "STATE_T20": 0.2,
    "VH": 0.15,
    "U19": 0.12,
    "FC": 0.1,
}
PHASE_SR = {"powerplay": 140, "middle": 135, "death": 165}
PHASE_ECON = {"powerplay": 8.5, "middle": 8, "death": 10}


def _limit(x, bound):
    return max(-bound, min(bound, x))


def _combine(signals, role):
    if role == "allrounder":
        # The stronger observed discipline can be the primary assignment.
        # With only one observed discipline, grant only half the adjustment.
        if len(signals) == 2:
            return 0.7 * max(signals) + 0.3 * min(signals)
        return sum(signals) / 2
    return sum(signals)


def _recent(rows, role, competition, cutoff):
    """Summarize real appearances. An unused discipline has no observed rate."""
    details, signals = [], []
    reading = ""
    for bowling in (False, True):
        if role != "allrounder" and bowling != (role == "bowler"):
            continue
        fields = ("bowl_balls", "wickets", "conceded") if bowling else ("balls", "runs")
        used = [r for r in rows if all(r.get(k) is not None for k in fields)]
        if not used:
            continue
        volume, *totals = [sum(r[k] for r in used) for k in fields]
        if bowling:
            wickets, cost = totals
            details.append(f"{wickets} {'wicket' if wickets == 1 else 'wickets'}")
            if not volume:
                continue
            economy = 6 * cost / volume
            details[-1] += f" at {economy:.2f} econ"
            signal = 3 * (8.5 - economy) + 4 * (24 * wickets / volume - 1)
            if volume >= MIN_BALLS:
                if economy < 7.5:
                    reading = "Restricting runs"
                elif economy >= 10:
                    reading = "Costly spells"
                elif 24 * wickets / volume >= 1.5:
                    reading = "Taking wickets"
        else:
            runs = totals[0]
            details.append(f"{runs} {'run' if runs == 1 else 'runs'}")
            if not volume:
                continue
            strike = 100 * runs / volume
            details[-1] += f" at {strike:.1f} SR"
            signal = 0.2 * (strike - 140) + 0.15 * (runs / len(used) - 20)
            if volume >= MIN_BALLS:
                if strike >= 160:
                    reading = "Fast scoring"
                elif strike < 120:
                    reading = "Slow scoring"
        # Age and competition discount the signal, never the displayed totals.
        weight = sum(
            r[fields[0]]
            * LEVEL.get(r.get("competition", competition), 0.5)
            * 2 ** (-(cutoff - date.fromisoformat(r["date"])).days / 365)
            for r in used
        )
        signals.append(_limit(signal, 16) * weight / (volume + 36))
    if reading and role != "allrounder":
        details.insert(0, reading)
    label = " · ".join(details) or "No recent role contribution recorded"
    if rows:
        sources = "/".join(
            dict.fromkeys(r.get("competition", competition) for r in rows)
        )
        label += (
            f" · Last {len(rows)} {sources} {'match' if len(rows) == 1 else 'matches'}"
        )
    return label, _combine(signals, role)


def _phase(stats, role):
    """Use the batting entry band and most-used bowling phase from the same window."""
    phases = stats.get("phases") or {}
    position = stats.get("position")
    details, signals = [], []
    if role != "bowler" and position and (stats.get("innings") or 0) >= 3:
        key = (
            "powerplay" if position <= 3.5 else "middle" if position <= 5.5 else "death"
        )
        phase = phases.get(key) or {}
        sr = phase.get("strike_rate")
        if (phase.get("balls") or 0) >= 24 and sr is not None:
            details.append(f"{key.capitalize()} SR {sr:.1f}")
            signals.append(_limit((sr - PHASE_SR[key]) / 8, 5))
    if role in ("bowler", "allrounder") and phases:
        key = max(phases, key=lambda k: phases[k].get("bowl_balls") or 0)
        phase = phases[key]
        economy = phase.get("economy")
        if (phase.get("bowl_balls") or 0) >= 24 and economy is not None:
            details.append(f"{key.capitalize()} economy {economy:.2f}")
            signals.append(_limit(2 * (PHASE_ECON[key] - economy), 5))
    return " · ".join(details), _combine(signals, role)


def _assess(player, cutoff):
    stats = player.get("stats") or {}
    role = player.get("role")
    result = {
        "score": None,
        "trust": "Unproven",
        "summary": "No match record in this window",
        "reason": "Review before selection",
        "phase": "",
        "components": {},
    }
    if not stats.get("end"):
        return result
    end = date.fromisoformat(stats["end"])
    rows = sorted(stats.get("recent", []), key=lambda r: (r["date"], r["id"]))
    if end > cutoff or any(date.fromisoformat(r["date"]) > end for r in rows):
        raise ValueError("Form extends beyond the selected evidence")
    if not stats.get("matches"):
        return result
    competition = stats["competition"]
    counts = stats.get("competitions") or {competition: stats["matches"]}
    matches = sum(counts.values())
    exposure = sum(EXPOSURE.get(c, 0.2) * n for c, n in counts.items())
    model = player.get("model_competition") or competition
    level = sum(LEVEL.get(c, 0.5) * n for c, n in counts.items()) / matches
    days = (cutoff - end).days
    summary, recent = _recent(rows[-5:], role, competition, cutoff)
    phase, phase_points = _phase(stats, role)
    evidence = " · ".join(f"{n} {c}" for c, n in counts.items() if n)
    reason = f"{evidence} · Last recorded {end.strftime('%d %b %Y')}"
    result.update(summary=summary, phase=phase, reason=reason)
    rating = player.get("rating")
    if rating is None or (player.get("sample") or 0) < MIN_BALLS:
        result["reason"] += " · Insufficient role evidence"
        return result
    freshness = 2 ** (-days / 730)
    # A player can have fresh appearances in another competition while their
    # last complete role profile is older (e.g. an all-rounder no longer bowling).
    model_age = player.get("age_days")
    if model_age is None:
        model_age = days
    if model_age < days:
        raise ValueError("Role model extends beyond the selected evidence")
    profile_freshness = 2 ** (-model_age / 730)
    components = {
        "base": 42.0,
        "role": 0.45 * (rating - 50) * LEVEL.get(model, 0.5) * profile_freshness,
        "experience": 20
        * exposure**1.5
        / (exposure**1.5 + 12**1.5)
        * profile_freshness,
        "recent": recent,
        "phase": phase_points * level * freshness,
    }
    if model_age > 365:
        trust = "Dated"
        result["reason"] += f" · {model} role profile {model_age} days old"
    elif exposure >= 20 and player["sample"] >= 90:
        trust = "Established"
    elif exposure >= 6 and player["sample"] >= 60:
        trust = "Developing"
    else:
        trust = "Limited"
    score = sum(components.values())
    if not 0 <= score <= 100:
        components["bound"] = max(0.0, min(100.0, score)) - score
    result.update(components=components, trust=trust, score=sum(components.values()))
    return result


def enrich(players, cutoff):
    """Return new dictionaries without altering the role model or snapshot records."""
    day = date.fromisoformat(cutoff)
    return [{**p, "form": _assess(p, day)} for p in players]
