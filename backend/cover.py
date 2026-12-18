"""Evidence-based succession for a retained or simulated XI. No depth targets."""

from .analytics import cosine, specialist_departments
from .optimization import _points
from .optimization import xi as select_xi

BAT = ("opener", "top", "middle", "finisher")
DUTY = {
    "opener": "opener",
    "top": "top order",
    "middle": "middle order",
    "finisher": "finisher",
    "batter": "batting",
    "keeper": "wicketkeeping",
    "pace": "pace bowling",
    "spin": "spin bowling",
    "bowler": "bowling",
    "allrounder": "all-round duties",
}


def prepared(player):
    skills = specialist_departments(player)
    bat = next((key for key in BAT if key in skills), None)
    style = next((key for key in ("pace", "spin") if key in skills), None)
    key = style or bat or player["role"]
    desc = DUTY.get(key, "squad cover")
    if player["role"] == "allrounder":
        desc = (style + " " if style else "") + "all-rounder"
        if bat:
            desc += " · " + DUTY[bat]
    if player["role"] == "keeper":
        desc = "wicketkeeper" + (" · " + DUTY[bat] if bat else "")
    return dict(player, skills=skills, bat=bat, style_key=style, duty_key=key, job=desc)


def match(p, q):
    """Require the same core job. A batting overlap alone cannot replace bowling."""
    if p["role"] == "allrounder":
        if (
            q["role"] != "allrounder"
            or p["style_key"]
            and q["style_key"] != p["style_key"]
        ):
            return 0
        if p["bat"] and q["bat"] != p["bat"]:
            return 0
    elif p["role"] == "bowler":
        if q["role"] != "bowler" or p["style_key"] and q["style_key"] != p["style_key"]:
            return 0
    elif p["role"] == "keeper":
        if q["role"] != "keeper":
            return 0
        if p["bat"] and p["bat"] != q["bat"]:
            return 5
    elif p["bat"]:
        if p["bat"] != q["bat"]:
            return 0
    elif q["role"] != "batter":
        return 0
    return 10


def points(p):
    score = (p.get("form") or {}).get("score")
    return float(score) if score is not None else 0.0


def fallback(p, bench):
    options = [b for b in bench if b["id"] != p["id"] and match(p, b)]
    if options:
        deputy = max(options, key=lambda b: (match(p, b), points(b)))
        return deputy, match(p, deputy) == 10
    # Another all-rounder may cover the batting job alone. Never count that
    # as a like-for-like reserve or discount the need for bowling cover.
    if p["role"] == "allrounder" and p["bat"]:
        options = [
            b
            for b in bench
            if b["role"] == "allrounder"
            and b["id"] != p["id"]
            and (
                b["bat"] == p["bat"]
                or (
                    p["bat"] == "finisher"
                    and ((b.get("stats") or {}).get("position") or 0) > 5.5
                )
            )
        ]
        if options:
            return max(options, key=points), False
    return None, False


def comparison(candidate, starter):
    """Compare the job's phase across both players on the same dated window."""
    batting = candidate["bat"]
    bowling = not batting and candidate["style_key"]
    if not (bowling or batting):
        return ""
    key = {
        "opener": "powerplay",
        "top": "powerplay",
        "middle": "middle",
        "finisher": "death",
        "spin": "middle",
        "pace": "death",
    }[batting or bowling]
    field = "economy" if bowling else "strike_rate"
    values = []
    for player in (candidate, starter):
        phase = ((player.get("stats") or {}).get("phases") or {}).get(key, {})
        if (phase.get("bowl_balls" if bowling else "balls") or 0) < 24 or phase.get(
            field
        ) is None:
            return ""
        values.append(phase[field])
    delta = values[0] - values[1]
    if abs(delta) < 0.1:
        return f"Similar {key} {'economy' if bowling else 'scoring rate'} to {starter['name']}."
    if bowling:
        return f"Concedes {abs(delta):.2f} {'fewer' if delta < 0 else 'more'} runs per over than {starter['name']} in the {key} phase."
    return f"{key.capitalize()} strike rate is {abs(delta):.1f} points {'higher' if delta > 0 else 'lower'} than {starter['name']}’s."


def assessment(c):
    recent = (c.get("stats") or {}).get("recent", [])
    if c["role"] == "allrounder":
        balls = sum(m.get("bowl_balls") or 0 for m in recent)
        runs = sum(m.get("conceded") or 0 for m in recent)
        if balls >= 24 and 6 * runs / balls >= 10:
            return "Recent bowling has been expensive."
    return ""


def assess_cover(
    members, candidates, xi, absent, focus=None, cover_for=None, pitch="neutral"
):
    squad = [prepared(p) for p in members]
    excluded = set(absent) | {
        p["id"] for p in squad if p.get("availability") == "unavailable"
    }
    order = {p["id"]: p["position"] for p in xi["players"]}
    if excluded:
        original = select_xi(squad)
        order.update(
            {p["id"]: p["position"] for p in original["players"] if p["id"] in excluded}
        )
    bench = [p for p in squad if p["id"] not in order and p["id"] not in excluded]
    jobs = []
    for p in squad:
        pid = p["id"]
        if cover_for and pid != cover_for:
            continue
        if not cover_for and order and pid not in order and pid not in excluded:
            continue
        position = order.get(pid)
        out = pid in excluded
        deputy, exact = fallback(p, bench)
        reserve = None
        if deputy and exact and deputy["form"]["score"] is not None:
            reserve = points(deputy)
        if deputy:
            name = deputy["name"]
            if not exact and p["role"] == "allrounder":
                n = (deputy.get("stats") or {}).get("matches")
                sample = f" ({n} matches)" if n else ""
                note = (
                    f"If no signing is made, {name}{sample} is emergency batting cover."
                )
                if deputy["style_key"] != p["style_key"]:
                    note += f" Reassign the {p['style_key'] or 'bowling'} overs."
            elif not exact:
                note = f"{name} can keep but usually bats elsewhere."
            else:
                note = f"In-house option · {name} · {deputy['form']['trust'].lower()}."
            if (
                deputy["overseas"]
                and not p["overseas"]
                and (xi["overseas"] or 0) >= xi["constraints"]["max_overseas"]
            ):
                note += " Needs an overseas swap."
                reserve = None
        else:
            note = "No direct reserve identified in this squad."
        # An established starter with no tested deputy carries the largest drop-off.
        loss = max(0.0, points(p) - (reserve if reserve is not None else 0.0))
        # If batting and bowling would both need reassigning, estimate the
        # drop to a partial deputy across both disciplines, not just one.
        dual = (
            p["role"] == "allrounder"
            and p["bat"]
            and p["style_key"]
            and p.get("rating") is not None
        )
        need = min(18, loss * 0.55) + (12 if out else 0)
        if dual and reserve is None:
            need += min(10, loss * 0.45)
        place = f"No. {position}" if position else ("absent" if out else "reserve")
        jobs.append(
            {
                "id": pid,
                "name": p["name"],
                "place": place,
                "job": p["job"],
                "fallback": note,
                "deputy": deputy["id"] if deputy else None,
                "priority": need,
                "player": p,
                "reserve": reserve,
                "out": out,
            }
        )
    jobs.sort(key=lambda j: (not j["out"], -j["priority"], j["id"]))
    rows = []
    for player in candidates:
        c = prepared(player)
        possible = []
        for j in jobs:
            p = j["player"]
            if focus and focus not in p["skills"]:
                continue
            affinity = match(p, c)
            if not affinity:
                continue
            similarity = (
                cosine(p.get("vector"), c.get("vector"))
                if p.get("pool") and p["pool"] == c.get("pool")
                else None
            )
            shared = affinity + 3 * max(0, similarity or 0)
            swap = bool(
                c["overseas"]
                and not p["overseas"]
                and (xi["overseas"] or 0) >= xi["constraints"]["max_overseas"]
            )
            possible.append((j, shared, similarity, swap))
        if cover_for and not possible:
            continue
        base, _ = _points(c, "balanced", pitch)
        assignment = f"Additional {DUTY.get(focus, c['job'])} option"
        fit = {
            "form": 0.7 * points(c),
            "pitch": base - points(c),
            "role": 0.0,
            "risk": 0.0,
        }
        reason = c["form"]["summary"]
        phase = c["form"].get("phase")
        # Reward demonstrated execution of the assignment being covered.
        if c["bat"]:
            key = {
                "opener": "powerplay",
                "top": "powerplay",
                "middle": "middle",
                "finisher": "death",
            }[c["bat"]]
            stats = ((c.get("stats") or {}).get("phases") or {}).get(key, {})
            if (stats.get("balls") or 0) >= 24 and stats.get("strike_rate") is not None:
                baseline = {"powerplay": 140, "middle": 135, "death": 165}[key]
                fit["execution"] = max(
                    -5, min(5, (stats["strike_rate"] - baseline) * 0.1)
                )
        elif c["style_key"]:
            key = "middle" if c["style_key"] == "spin" else "death"
            stats = ((c.get("stats") or {}).get("phases") or {}).get(key, {})
            if (stats.get("bowl_balls") or 0) >= 24 and stats.get(
                "economy"
            ) is not None:
                fit["execution"] = max(
                    -5, min(5, 2 * ((8 if key == "middle" else 10) - stats["economy"]))
                )
        if phase:
            reason += f" · {phase}"
        if focus == "opener" and c.get("stats"):
            reason = (
                f"Opened {c['stats']['openings']} of {c['stats']['innings']} innings. "
                + reason
            )
        tradeoff = ""
        fallback_note = ""
        name_id = similarity = None
        replacing = False
        if possible:
            j, shared, similarity, swap = max(
                possible,
                key=lambda x: (x[0]["out"], x[0]["priority"] + x[1] - 6 * x[3]),
            )
            name_id = j["id"]
            replacing = j["out"]
            if replacing:
                duty = "Replacement"
            elif j["place"] == "reserve":
                duty = "Cover for reserve"
            elif j["reserve"] is not None and j["reserve"] >= points(c):
                duty = "Second backup"
            else:
                duty = "First backup"
            if c["form"]["score"] is None and not replacing:
                duty = "Provisional cover"
            assignment = f"{duty}{' ' if duty == 'Cover for reserve' else ' for '}{j['name']} · {j['place']} · {c['job']}"
            fit.update(role=shared, risk=j["priority"])
            if swap:
                fit["overseas"] = -6
                reason += " · Requires another overseas change in the XI"
            if shared < 10:
                reason += " · Covers the gloves with a change to the batting order"
            tradeoff = comparison(c, j["player"])
            fallback_note = j["fallback"]
        else:
            reason += " · No direct match in the selected XI."
        if c["form"]["score"] is None:
            reason += " Provisional assessment only."
        tradeoff = " ".join(filter(None, (tradeoff, assessment(c))))
        rows.append(
            {
                "tradeoff": tradeoff,
                "fallback": fallback_note,
                "id": c["id"],
                "fit": sum(fit.values()),
                "components": fit,
                "reason": reason,
                "assignment": assignment,
                "skills": c["skills"],
                "fills": c["skills"],
                "backup_for": name_id,
                "similarity": similarity,
                "eligible": c["eligible"],
                "rated": c.get("rating") is not None,
                "unmeasured": c["form"]["score"] is None,
                "replacing": replacing,
                "value": c["rating"] / c["base"]
                if c.get("base") and c.get("rating") is not None
                else None,
            }
        )
    rows.sort(key=lambda r: (not r["replacing"], -r["fit"], r["id"]))
    return rows, [
        {k: v for k, v in j.items() if k not in ("player", "reserve")} for j in jobs
    ]
