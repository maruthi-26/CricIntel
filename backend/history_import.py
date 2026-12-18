"""Offline validation, scoring and atomic publication of licensed Cricsheet data."""

import argparse
import csv
import hashlib
import io
import json
import re
import shutil
import tempfile
import time
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import httpx

from .history import ARCHIVE, COUNTS, DATA, PHASES, parse_people

FILES = {"IPL": "ipl_json.zip", "SMAT": "sma_json.zip", "T20I": "t20s_male_json.zip"}
URLS = {
    **{name: f"https://cricsheet.org/downloads/{name}" for name in FILES.values()},
    **{
        name: f"https://cricsheet.org/register/{name}"
        for name in ("people.csv", "names.csv")
    },
}
RAW = DATA / "raw"
VERSION = "score-v1"
CREDIT = {"caught", "bowled", "caught and bowled", "lbw", "stumped", "hit wicket"}
OTHER_OUT = {
    "run out",
    "retired out",
    "obstructing the field",
    "hit the ball twice",
    "timed out",
}
NOT_OUT = {"retired hurt", "retired not out"}


class AmbiguousMatch(ValueError):
    """The source cannot assign all deliveries to a unique participant."""


def _empty():
    return {k: 0 for k in COUNTS}


def score_match(mid: str, match: dict) -> tuple[list[dict], dict]:
    """Aggregate regulation innings only. Return rows and auditable score totals."""
    info = match["info"]
    registry = info["registry"]["people"]
    teams = {p: team for team, players in info["players"].items() for p in players}
    if len(teams) != sum(map(len, info["players"].values())) or not teams:
        raise AmbiguousMatch(f"Duplicate or missing participants in {mid}")
    if len({registry[p] for p in teams}) != len(teams):
        raise AmbiguousMatch(f"Ambiguous player IDs in {mid}")
    rows = {p: {phase: _empty() for phase in PHASES} for p in teams}
    stumpings = Counter()
    positions = {}
    scores = []
    shortened = info["overs"] < 20 or info.get("outcome", {}).get("method") == "D/L"
    changed = False
    for innings in match["innings"]:
        if innings.get("super_over"):
            continue
        batting_team = innings["team"]
        total = sum(innings.get("penalty_runs", {}).values())
        outs = 0
        shortened |= innings.get("target", {}).get("overs", 20) < 20
        for powerplay in innings.get("powerplays", []):
            # A sixth over ending on e.g. 5.8 can simply include wides.
            changed |= powerplay["from"] != 0.1 or not (5.6 <= powerplay["to"] < 6)
        order = []
        for over in innings["overs"]:
            number = over["over"]
            if not 0 <= number < 20:
                raise ValueError(f"Unexpected T20 over {number} in {mid}")
            phase = PHASES[0 if number < 6 else 1 if number < 15 else 2]
            for ball in over["deliveries"]:
                striker, partner, bowler = (
                    ball["batter"],
                    ball["non_striker"],
                    ball["bowler"],
                )
                for player in (striker, partner):
                    if teams[player] != batting_team or teams[bowler] == batting_team:
                        raise ValueError(f"Invalid participants in {mid}")
                    rows[player][phase]["innings"] = 1
                    if player not in order:
                        order.append(player)
                        positions[player] = len(order)
                bat, bowl = rows[striker][phase], rows[bowler][phase]
                extras = ball.get("extras", {})
                wide, no_ball = extras.get("wides", 0), extras.get("noballs", 0)
                runs = ball["runs"]
                off_bat = runs["batter"]
                if (
                    runs["total"] != off_bat + runs["extras"]
                    or runs["extras"] != sum(extras.values())
                    or any(
                        type(n) is not int or n < 0 for n in (off_bat, *extras.values())
                    )
                ):
                    raise ValueError(f"Invalid run breakdown in {mid}")
                total += runs["total"]
                bat["balls"] += int(not wide)
                bat["runs"] += off_bat
                if not runs.get("non_boundary"):
                    bat["fours"] += int(off_bat == 4)
                    bat["sixes"] += int(off_bat == 6)
                bowl["spells"] = 1
                bowl["bowl_balls"] += int(not (wide or no_ball))
                bowl["conceded"] += off_bat + wide + no_ball
                for wicket in ball.get("wickets", []):
                    kind = wicket["kind"]
                    if kind in NOT_OUT:
                        continue
                    if kind not in CREDIT and kind not in OTHER_OUT:
                        raise ValueError(f"Review dismissal kind {kind!r} in {mid}")
                    outs += 1
                    rows[wicket["player_out"]][phase]["dismissals"] += 1
                    bowl["wickets"] += int(kind in CREDIT)
                    if kind == "stumped":
                        for fielder in wicket.get("fielders", []):
                            stumpings[fielder.get("name")] += 1
        scores.append({"team": batting_team, "runs": total, "outs": outs})

    day = date.fromisoformat(max(info["dates"])).isoformat()
    participants = []
    for player, phases in rows.items():
        counts = {k: sum(part[k] for part in phases.values()) for k in COUNTS}
        for binary in ("innings", "spells"):
            counts[binary] = int(bool(counts[binary]))
        participants.append(
            dict(
                player=registry[player],
                team=teams[player],
                id=mid,
                date=day,
                position=positions.get(player, 0),
                shortened=int(shortened),
                changed_powerplay=int(changed),
                stumpings=stumpings[player],
                **counts,
                **{
                    f"{p}_{k}": n for p, part in phases.items() for k, n in part.items()
                },
            )
        )
    audit = dict(
        date=day,
        season=str(info["season"]),
        scores=scores,
        **match["meta"],
        missing=info.get("missing", []),
        scheduled_overs=info["overs"],
        shortened=shortened,
        changed_powerplay=changed,
    )
    return participants, audit


def check_archive(archive: ZipFile):
    members = archive.infolist()
    if len(members) > 12000 or len(set(archive.namelist())) != len(members):
        raise ValueError("Duplicate or excessive match archive members")
    if sum(entry.file_size for entry in members) > 1_500_000_000:
        raise ValueError("Oversized match archive")
    for entry in members:
        if not re.fullmatch(
            r"[0-9]{1,12}\.json|(?:LICENSE|README)\.txt", entry.filename
        ):
            raise ValueError("Unexpected match archive member")
        if entry.file_size > 3_000_000 or entry.flag_bits & 1:
            raise ValueError("Oversized or encrypted archive member")


def _competition(source: Path, key: str, output: ZipFile, people: dict) -> dict:
    matches, players = {}, set()
    quarantine = {}
    lines = io.StringIO(newline="")
    writer = None
    with ZipFile(source) as archive:
        check_archive(archive)
        for notice in ("README.txt", "LICENSE.txt"):
            output.writestr(f"{key}/{notice}", archive.read(notice))
        for filename in sorted(archive.namelist()):
            if not filename.endswith(".json"):
                continue
            mid = filename[:-5]
            match = json.loads(archive.read(filename))
            info = match["info"]
            event = info.get("event", {}).get("name")
            if (
                match["meta"]["data_version"] != "1.3.0"
                or info["gender"] != "male"
                or info["match_type"] != "T20"
                or info["balls_per_over"] != 6
                or (key == "IPL" and event != "Indian Premier League")
                or (key == "SMAT" and event != "Syed Mushtaq Ali Trophy")
                or (key == "T20I" and info["team_type"] != "international")
            ):
                raise ValueError(
                    f"Unexpected source schema or competition: {key}/{mid}"
                )
            try:
                rows, audit = score_match(mid, match)
            except AmbiguousMatch as error:
                quarantine[mid] = str(error)
                continue
            if audit["date"] > date.today().isoformat():
                raise ValueError(f"Future match {mid}")
            matches[mid] = audit
            if writer is None:
                writer = csv.DictWriter(
                    lines, fieldnames=list(rows[0]), lineterminator="\n"
                )
                writer.writeheader()
            writer.writerows(rows)
            players.update(r["player"] for r in rows)
    if not matches or players.difference(people):
        raise ValueError(f"Missing matches or unknown register identifiers: {key}")
    output.writestr(f"{key}.csv", lines.getvalue())
    output.writestr(f"{key}/matches.json", json.dumps(matches, separators=(",", ":")))
    dates = [m["date"] for m in matches.values()]
    return {
        "players": len(players),
        "matches": len(matches),
        "start": min(dates),
        "end": max(dates),
        "quarantine": quarantine,
        "seasons": dict(sorted(Counter(m["season"] for m in matches.values()).items())),
        "shortened": sum(m["shortened"] for m in matches.values()),
        "overs_conflict": sum(m["scheduled_overs"] > 20 for m in matches.values()),
        "missing_metadata": sum(bool(m["missing"]) for m in matches.values()),
    }


def build(raw: Path, destination: Path) -> dict:
    sources = []
    for name, url in URLS.items():
        path = raw / name
        if path.stat().st_size > 40_000_000:
            raise ValueError(f"Source exceeds size limit: {name}")
        sources.append(
            {
                "url": url,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "retrieved_at": datetime.fromtimestamp(
                    path.stat().st_mtime, UTC
                ).isoformat(),
            }
        )
    version = (
        VERSION
        + "-"
        + hashlib.sha256("".join(s["sha256"] for s in sources).encode()).hexdigest()[
            :16
        ]
    )
    with ZipFile(destination, "w", compression=ZIP_DEFLATED) as output:
        people = parse_people(
            (raw / "people.csv").read_bytes(), (raw / "names.csv").read_bytes()
        )
        for name in ("people.csv", "names.csv"):
            output.write(raw / name, name)
        comps = {
            key: _competition(raw / file, key, output, people)
            for key, file in FILES.items()
        }
        meta = {
            "version": version,
            "people": len(people),
            "sources": sources,
            "competitions": comps,
            "retrieved_at": max(s["retrieved_at"] for s in sources),
            "published_at": datetime.now(UTC).isoformat(),
            "cutoff": max(comp["end"] for comp in comps.values()),
            "attribution": "Contains information from Cricsheet (https://cricsheet.org/) under ODC-By 1.0.",
            "license": "https://opendatacommons.org/licenses/by/1.0/",
        }
        output.writestr("manifest.json", json.dumps(meta, indent=2))
    return meta


def fetch(name: str, destination: Path) -> None:
    for attempt in range(3):
        try:
            with httpx.stream(
                "GET", URLS[name], timeout=60, follow_redirects=False
            ) as response:
                response.raise_for_status()
                with destination.open("wb") as stream:
                    for chunk in response.iter_bytes(65536):
                        if stream.tell() + len(chunk) > 40_000_000:
                            raise ValueError("Source exceeds size limit")
                        stream.write(chunk)
            return
        except httpx.HTTPError as error:
            if attempt == 2 or (
                isinstance(error, httpx.HTTPStatusError)
                and error.response.status_code < 500
            ):
                raise
            time.sleep(2**attempt)


def publish(mode: str) -> dict:
    RAW.mkdir(parents=True, exist_ok=True)
    backup = RAW / "history.previous.zip"
    with tempfile.TemporaryDirectory(dir=RAW) as work:
        staging = Path(work)
        next_archive = staging / "history.zip"
        if mode == "rollback":
            shutil.copyfile(backup, next_archive)
            with ZipFile(next_archive) as previous:
                meta = json.loads(previous.read("manifest.json"))
        else:
            if mode == "fetch":
                for name in URLS:
                    fetch(name, staging / name)
            meta = build(staging if mode == "fetch" else RAW, next_archive)
            if ARCHIVE.exists():
                with ZipFile(ARCHIVE) as previous:
                    old = json.loads(previous.read("manifest.json"))
                    for key, comp in meta["competitions"].items():
                        prior = old["competitions"][key]
                        if (
                            comp["matches"] < prior["matches"]
                            or comp["end"] < prior["end"]
                        ):
                            raise ValueError(
                                f"Coverage regression ({key}). Review source manually."
                            )
        with ZipFile(next_archive) as check:
            if check.testzip():
                raise ValueError("Snapshot integrity check failed")
        if mode == "fetch":
            for name in URLS:
                (staging / name).replace(RAW / name)
        if ARCHIVE.exists() and mode != "rollback":
            shutil.copyfile(ARCHIVE, staging / "previous.zip")
            (staging / "previous.zip").replace(backup)
        next_archive.replace(ARCHIVE)
    return meta


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("fetch", "cached", "rollback"))
    mode = parser.parse_args().mode
    record = {"mode": mode, "at": datetime.now(UTC).isoformat()}
    try:
        result = publish(mode)
        record["version"] = result["version"]
        print(json.dumps(result, indent=2))
    except Exception as error:
        record["error"] = str(error)
        raise
    finally:
        with (RAW / "history-sync.jsonl").open("a", encoding="utf-8") as log:
            print(json.dumps(record), file=log)


if __name__ == "__main__":
    main()
