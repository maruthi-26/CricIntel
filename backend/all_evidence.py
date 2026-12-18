"""Cross-competition match summaries with isolated competition/role models."""

import json
from functools import lru_cache
from math import sqrt
from zipfile import ZipFile

from . import analytics, history

# A fixed priority avoids choosing the best-looking rating after seeing results.
SOURCES = ("IPL", "T20I", "SMAT")


@lru_cache(maxsize=1)
def _dates(version: str) -> dict[str, str]:
    """Order only the match IDs already admitted by the dated history queries."""
    dates = {}
    with ZipFile(history.ARCHIVE) as archive:
        for competition in SOURCES:
            records = json.loads(archive.read(f"{competition}/matches.json"))
            if dates.keys() & records.keys():
                raise ValueError("Duplicate match ID across competition archives")
            dates.update({key: match["date"] for key, match in records.items()})
    return dates


def _totals(rows: list[dict]) -> dict:
    return history.metrics({k: sum(row[k] for row in rows) for k in history.COUNTS})


def _combine(rows: list[dict], dates: dict[str, str]) -> dict | None:
    if not rows:
        return None
    merged = _totals(rows)
    innings = merged["innings"]
    bat = [row for row in rows if row["innings"]]
    position = sum(r["position"] * r["innings"] for r in bat) / innings if bat else None
    consistency = None
    if innings > 1:
        # Total population variance includes the difference in competition means.
        mean = merged["runs"] / innings
        ss = sum(
            r["innings"]
            * ((r["consistency"] or 0) ** 2 + (r["runs"] / r["innings"] - mean) ** 2)
            for r in bat
        )
        consistency = sqrt(ss / innings)
    ids = [mid for r in rows for mid in r["match_ids"]]
    recent = [
        {**entry, "competition": r["competition"]}
        for r in rows
        for entry in r["recent"]
    ]
    return dict(
        merged,
        competition="ALL",
        competitions={r["competition"]: r["matches"] for r in rows},
        matches=len(ids),
        match_ids=sorted(ids, key=lambda mid: (dates.get(mid, r_end(rows)), mid)),
        recent=sorted(recent, key=lambda m: (m["date"], m["id"]))[-5:],
        start=min(r["start"] for r in rows),
        end=max(r["end"] for r in rows),
        openings=sum(r["openings"] for r in rows),
        heavy_spells=sum(r.get("heavy_spells", 0) for r in rows),
        role_innings={k: sum(r.get("role_innings", {}).get(k, 0) for r in rows)
                     for k in set().union(*(r.get("role_innings", {}) for r in rows))},
        role_last={k: max(r["role_last"][k] for r in rows if k in r.get("role_last", {}))
                   for k in set().union(*(r.get("role_last", {}) for r in rows))},
        stumpings=sum(r["stumpings"] for r in rows),
        shortened=sum(r["shortened"] for r in rows),
        changed_powerplay=sum(r["changed_powerplay"] for r in rows),
        position=position,
        consistency=consistency,
        phases={
            phase: _totals([r["phases"][phase] for r in rows])
            for phase in history.PHASES
        },
    )


def r_end(rows: list[dict]) -> str:
    return max((r.get("end") or "" for r in rows), default="")


def assess_all(
    records, cutoff, window, *, recent_from="2024-01-01", extra_t20: dict[str, dict] | None = None
):
    """Build the same role models as the three individual tabs over the full roster."""
    records = list(records)
    sources, reports = [], {}
    for competition in SOURCES:
        stats = history.stats(competition, window, cutoff, recent_from=recent_from)
        measured = analytics.analyze(
            [
                dict(
                    p,
                    eligible=p["status"] == "Shortlisted"
                    and p["shortlisted"] is True
                    and p["availability"] != "unavailable",
                    stats=stats.get(p["cricsheet"]),
                    competition=competition,
                )
                for p in records
            ],
            cutoff,
        )
        sources.append(measured["players"])
        reports.update(measured["math"])

    extra_profiles = None
    if extra_t20:
        extra_measured = analytics.analyze(
            [
                dict(
                    p,
                    eligible=p["status"] == "Shortlisted"
                    and p["shortlisted"] is True
                    and p["availability"] != "unavailable",
                    stats=extra_t20.get(p["id"])
                    or (extra_t20.get(p["cricsheet"]) if p.get("cricsheet") else None),
                    competition="STATE_T20",
                )
                for p in records
            ],
            cutoff,
        )
        extra_profiles = extra_measured["players"]
        reports.update(extra_measured["math"])

    dates = dict(_dates(history.manifest()["version"]))
    if extra_t20:
        for row in extra_t20.values():
            end_d = str(row.get("end") or "")
            for mid in row.get("match_ids") or ():
                dates[mid] = end_d

    players = []
    streams = [*sources, extra_profiles] if extra_profiles else sources
    for profiles in zip(*streams, strict=True):
        rows = [p["stats"] for p in profiles if p["stats"]]
        profile = next((p for p in profiles if p["rating"] is not None), None)
        if profile is None:
            # Keep one actual sample for incomplete profiles. Never pool small
            # samples to bypass the minimum required by the role model.
            profile = max(profiles, key=lambda p: (bool(p["stats"]), p["sample"] or 0))
        player = dict(
            profile,
            competition="ALL",
            model_competition=profile["competition"] if rows else None,
            stats=_combine(rows, dates),
        )
        player["departments"] = analytics.departments(player)
        players.append(player)
    return {"players": players, "math": reports}
