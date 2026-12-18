"""Dated Cricsheet aggregates. No dependency on roster, prices or simulations."""

import csv
import io
import json
from datetime import date
from functools import lru_cache
from pathlib import Path
from zipfile import ZipFile

import pandas as pd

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
    with ZipFile(ARCHIVE) as archive, archive.open(f"{competition}.csv") as stream:
        frame = pd.read_csv(
            stream, dtype={"player": str, "id": str}, keep_default_na=False
        )
    frame = frame[frame.date.between(start, cutoff)].sort_values(["date", "id"])
    if frame.empty:
        return {}
    group = frame.groupby("player", sort=False)
    # The importer stored one row per named participant per match. Zero position
    # denotes DNB. Keep it out of both batting order and innings dispersion.
    summed = group.sum(numeric_only=True).to_dict("index")
    batter = frame[frame.innings > 0].groupby("player", sort=False)
    openings = frame.position.isin([1, 2]).groupby(frame.player).sum().to_dict()
    observed = {
        "opener": frame.position.isin([1, 2]),
        "anchor": frame.position == 3,
        "middle": frame.position.between(3, 5),
        "finisher": frame.position.between(6, 8) & (frame.death_balls > 0),
        "batting": frame.innings > 0,
        "bowling": frame.bowl_balls > 0,
        **{phase + "_pace": frame[phase + "_bowl_balls"] > 0 for phase in PHASES},
    }
    role_counts, role_dates = {}, {}
    for role, used in observed.items():
        rows = frame[used].groupby("player", sort=False)
        role_counts[role] = rows.size().to_dict()
        role_dates[role] = rows.date.max().to_dict()
    heavy = frame[frame.bowl_balls >= 21].groupby("player", sort=False).size().to_dict()
    dispersion = batter.runs.std(ddof=0).where(batter.size() > 1).dropna().to_dict()
    first = group.date.first().to_dict()
    last = group.date.last().to_dict()
    ids = group.id.agg(list).to_dict()
    recent = {}
    for row in group.tail(5).itertuples(index=False):
        recent.setdefault(row.player, []).append(
            {
                "id": row.id,
                "date": row.date,
                "team": row.team,
                "runs": row.runs if row.innings else None,
                "balls": row.balls if row.innings else None,
                "wickets": row.wickets if row.spells else None,
                "conceded": row.conceded if row.spells else None,
                "bowl_balls": row.bowl_balls if row.spells else None,
            }
        )
    result = {}
    for uid, values in summed.items():
        result[uid] = dict(
            metrics({k: values[k] for k in COUNTS}),
            competition=competition,
            matches=len(ids[uid]),
            role_innings={k: values.get(uid, 0) for k, values in role_counts.items()},
            role_last={k: values[uid] for k, values in role_dates.items() if uid in values},
            heavy_spells=heavy.get(uid, 0),
            openings=int(openings.get(uid, 0)),
            match_ids=ids[uid],
            start=first[uid],
            end=last[uid],
            recent=recent[uid],
            position=values["position"] / values["innings"]
            if values["innings"]
            else None,
            consistency=dispersion.get(uid),
            stumpings=values["stumpings"],
            shortened=values["shortened"],
            changed_powerplay=values["changed_powerplay"],
            phases={
                phase: metrics({k: values[f"{phase}_{k}"] for k in COUNTS})
                for phase in PHASES
            },
        )
    return result
