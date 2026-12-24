"""Dated Cricsheet aggregates. No dependency on roster, prices or simulations."""

import csv
import io
import json
from collections import defaultdict
from datetime import date
from functools import lru_cache
from pathlib import Path
from zipfile import ZipFile

import numpy as np

DATA = Path(__file__).resolve().parents[1] / "data"
ARCHIVE = DATA / "history.zip"
PHASES = ("powerplay", "middle", "death")
COUNTS = (
    "innings",
    "runs",
    "balls",
    "dismissals",
    "fours",
    "sixes",
    "bowl_balls",
    "wickets",
    "conceded",
    "spells",
)


def manifest() -> dict:
    """Source SHA256 hashes, counts, date coverage and transformation version."""
    with ZipFile(ARCHIVE) as archive:
        return json.loads(archive.read("manifest.json"))


def parse_people(people_csv: bytes, names_csv: bytes) -> dict:
    """Keep variant names for review. Never use name as an identity key."""
    rows = {}
    for record in csv.DictReader(io.StringIO(people_csv.decode("utf-8-sig"))):
        uid = record.pop("identifier")
        if not uid or uid in rows or not record["name"] or not record["unique_name"]:
            raise ValueError(f"Duplicate or incomplete register record: {uid}")
        rows[uid] = {k: v for k, v in record.items() if v}
        rows[uid]["aliases"] = []
    for alias in csv.DictReader(io.StringIO(names_csv.decode("utf-8-sig"))):
        rows[alias["identifier"]]["aliases"].append(alias["name"])
    return rows


def people() -> dict:
    return _people(manifest()["version"])


@lru_cache(maxsize=1)
def _people(version: str) -> dict:
    with ZipFile(ARCHIVE) as archive:
        return parse_people(archive.read("people.csv"), archive.read("names.csv"))


def metrics(counts: dict) -> dict:
    """Per 100 balls for strike/boundary rates. Six balls per bowling over."""
    runs, balls = counts["runs"], counts["balls"]
    cost, wickets, legal = counts["conceded"], counts["wickets"], counts["bowl_balls"]
    return dict(
        counts,
        average=runs / counts["dismissals"] if counts["dismissals"] else None,
        strike_rate=100 * runs / balls if balls else None,
        boundary_rate=100 * (counts["fours"] + counts["sixes"]) / balls
        if balls
        else None,
        economy=6 * cost / legal if legal else None,
        bowl_average=cost / wickets if wickets else None,
        bowl_strike_rate=legal / wickets if wickets else None,
    )


def stats(
    competition="IPL", window="recent", cutoff=None, *, recent_from="2024-01-01"
) -> dict:
    """Read-only map indexed by Cricsheet ID. Cutoff is an inclusive ISO date."""
    meta = manifest()
    if competition not in meta["competitions"] or window not in ("recent", "career", "2024-25"):
        raise ValueError("Unknown competition or evidence window")
    end = date.fromisoformat(str(cutoff or meta["cutoff"]))
    start = (
        date.fromisoformat(recent_from).isoformat()
        if window == "recent"
        else "0001-01-01"
    )
    if window == "2024-25":
        start, end = "2024-01-01", min(end, date(2025, 12, 31))
    return _stats(meta["version"], competition, start, end.isoformat())


@lru_cache(maxsize=12)
def _stats(version: str, competition: str, start: str, cutoff: str) -> dict:
    int_keys = (
        "position",
        "shortened",
        "changed_powerplay",
        "stumpings",
        *COUNTS,
        *(f"{phase}_{k}" for phase in PHASES for k in COUNTS),
    )
    rows = []
    with ZipFile(ARCHIVE) as archive, archive.open(f"{competition}.csv") as stream:
        reader = csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8"))
        for raw in reader:
            d = raw["date"]
            if start <= d <= cutoff:
                row = {
                    "player": raw["player"],
                    "team": raw["team"],
                    "id": raw["id"],
                    "date": d,
                }
                for k in int_keys:
                    row[k] = int(raw[k])
                rows.append(row)
    if not rows:
        return {}
    rows.sort(key=lambda r: (r["date"], r["id"]))

    by_player: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_player[r["player"]].append(r)

    result = {}
    for uid, p_rows in by_player.items():
        values = {k: sum(r[k] for r in p_rows) for k in int_keys}
        bat_runs = [r["runs"] for r in p_rows if r["innings"] > 0]
        role_counts: dict[str, int] = {}
        role_dates: dict[str, str] = {}
        checks = {
            "opener": lambda r: r["position"] in (1, 2),
            "anchor": lambda r: r["position"] == 3,
            "middle": lambda r: 3 <= r["position"] <= 5,
            "finisher": lambda r: 6 <= r["position"] <= 8 and r["death_balls"] > 0,
            "batting": lambda r: r["innings"] > 0,
            "bowling": lambda r: r["bowl_balls"] > 0,
            **{
                f"{phase}_pace": (lambda r, p=phase: r[f"{p}_bowl_balls"] > 0)
                for phase in PHASES
            },
        }
        for role, pred in checks.items():
            matched = [r["date"] for r in p_rows if pred(r)]
            if matched:
                role_counts[role] = len(matched)
                role_dates[role] = max(matched)
        heavy_count = sum(1 for r in p_rows if r["bowl_balls"] >= 21)
        openings_count = sum(1 for r in p_rows if r["position"] in (1, 2))
        recent_rows = [
            {
                "id": r["id"],
                "date": r["date"],
                "team": r["team"],
                "runs": r["runs"] if r["innings"] else None,
                "balls": r["balls"] if r["innings"] else None,
                "wickets": r["wickets"] if r["spells"] else None,
                "conceded": r["conceded"] if r["spells"] else None,
                "bowl_balls": r["bowl_balls"] if r["spells"] else None,
            }
            for r in p_rows[-5:]
        ]
        result[uid] = dict(
            metrics({k: values[k] for k in COUNTS}),
            competition=competition,
            matches=len(p_rows),
            role_innings={k: role_counts.get(k, 0) for k in checks},
            role_last=role_dates,
            heavy_spells=heavy_count,
            openings=openings_count,
            match_ids=[r["id"] for r in p_rows],
            start=p_rows[0]["date"],
            end=p_rows[-1]["date"],
            recent=recent_rows,
            position=values["position"] / values["innings"]
            if values["innings"]
            else None,
            consistency=float(np.std(bat_runs, ddof=0)) if len(bat_runs) > 1 else None,
            stumpings=values["stumpings"],
            shortened=values["shortened"],
            changed_powerplay=values["changed_powerplay"],
            phases={
                phase: metrics({k: values[f"{phase}_{k}"] for k in COUNTS})
                for phase in PHASES
            },
        )
    return result
