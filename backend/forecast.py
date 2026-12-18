"""Rank a reviewed local pre-auction file without modifying the classroom database."""

import argparse
import hashlib
import json
from pathlib import Path

from . import analytics, history, store
from .targets import DEFAULTS, targets


def assess(records, cutoff, competition, window, *, recent_from="2024-01-01", extra_t20=None):
    """The web workspace and offline forecasts share the same evidence and scoring."""
    from . import bios, form
    from .all_evidence import assess_all

    records = bios.enrich(records, cutoff)
    if competition == "ALL":
        result = assess_all(
            records, cutoff, window, recent_from=recent_from, extra_t20=extra_t20
        )
        result["players"] = form.enrich(result["players"], cutoff)
        return result
    if competition in ("STATE_T20", "U19", "VH", "FC"):
        from . import manager

        kind_map = {
            "STATE_T20": "state_t20",
            "U19": "u19",
            "VH": "vijay_hazare",
            "FC": "first_class",
        }
        stats = manager.imported_competition_stats(kind_map[competition], cutoff=cutoff)
        if not stats:
            raise ValueError(f"{competition} data not imported")
        players = [
            dict(
                p,
                eligible=p["status"] == "Shortlisted"
                and p["shortlisted"] is True
                and p["availability"] != "unavailable",
                stats=stats.get(p["id"])
                or (stats.get(p["cricsheet"]) if p.get("cricsheet") else None),
                competition=competition,
            )
            for p in records
        ]
        result = analytics.analyze(players, cutoff)
        if competition == "STATE_T20":
            result["players"] = form.enrich(result["players"], cutoff)
            return result
        enriched = []
        for p in result["players"]:
            st = p.get("stats")
            if st:
                sr = f" ({st['strike_rate']:.1f} SR)" if st.get("strike_rate") is not None else ""
                summary = f"{st['matches']} {competition} matches · {st['runs']} runs{sr}"
                reason = f"{st.get('season', '')} {competition} ({st.get('source', 'Reviewed import')}) · Separate format metrics".strip()
            else:
                summary = f"No {competition} record in reviewed imports"
                reason = "Separate format metrics"
            enriched.append(
                {
                    **p,
                    "form": {
                        "score": None,
                        "trust": "Separate format",
                        "summary": summary,
                        "reason": reason,
                        "phase": "",
                        "components": {},
                    },
                }
            )
        result["players"] = enriched
        return result
    stats = history.stats(competition, window, cutoff, recent_from=recent_from)
    players = [
        dict(
            p,
            eligible=p["status"] == "Shortlisted"
            and p["shortlisted"] is True
            and p["availability"] != "unavailable",
            stats=stats.get(p["cricsheet"]),
            competition=competition,
        )
        for p in records
    ]
    result = analytics.analyze(players, cutoff)
    result["players"] = form.enrich(result["players"], cutoff)
    return result


def check_links(snapshot: store.PreAuction):
    """Prevent accidental reuse of an established identity in a new file."""
    prior = {}
    ids = {}
    for reviewed in store.bundled():
        if reviewed["effective"] > snapshot.effective.isoformat():
            continue
        for p in reviewed["players"]:
            prior[p["id"]] = (p["name"], p.get("cricsheet"))
            if p.get("cricsheet"):
                ids[p["cricsheet"]] = p["id"]
    register = history.people()
    for player in snapshot.players:
        previous = prior.get(player.id)
        if previous and (
            previous[0] != player.name
            or previous[1]
            and previous[1] != player.cricsheet
        ):
            raise ValueError(f"Review identity change for {player.id}")
        if player.cricsheet:
            if player.cricsheet not in register:
                raise ValueError(f"Unknown Cricsheet ID for {player.id}")
            if ids.get(player.cricsheet, player.id) != player.id:
                raise ValueError(
                    f"Cricsheet ID already assigned to {ids[player.cricsheet]}"
                )


def _read_local_json(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    return json.loads(path.read_text(encoding="utf-8-sig"))


def forecast(
    path: Path, team: str, focus=None, competition="ALL", window="recent", absent=None
):
    from . import market, needs

    snapshot = store.PreAuction.model_validate(store.read_document(path))
    check_links(snapshot)
    franchise = next((t for t in snapshot.teams if t.code == team), None)
    if not franchise:
        raise ValueError("Choose one of the ten franchises")
    cutoff = snapshot.effective.isoformat()
    start = (
        "2024-01-01"
        if window == "2024-25"
        else (f"{snapshot.effective.year - 2:04d}-01-01" if window == "recent" else None)
    )
    recent_from = start or f"{snapshot.effective.year - 2:04d}-01-01"
    snap_dict = snapshot.model_dump(mode="json")
    players = assess(
        snap_dict["players"],
        cutoff,
        competition,
        window,
        recent_from=recent_from,
    )["players"]
    plan = targets(players, team, absent=absent, focus=focus, purse=franchise.purse)
    by_id = {p["id"]: p for p in players}

    # Build Team Gap Report offline using reviewed JSON files without opening SQLite.
    recent_players = (
        players
        if (competition == "ALL" and window == "recent")
        else assess(
            snap_dict["players"],
            cutoff,
            "ALL",
            "recent",
            recent_from=f"{snapshot.effective.year - 2:04d}-01-01",
        )["players"]
    )
    career_players = (
        players
        if (competition == "ALL" and window == "career")
        else assess(
            snap_dict["players"],
            cutoff,
            "ALL",
            "career",
            recent_from=recent_from,
        )["players"]
    )
    career_by_id = {p["id"]: p.get("stats") for p in career_players}
    report_players = [
        {**p, "career_stats": career_by_id.get(p["id"])}
        for p in recent_players
    ]
    sc_rows = [
        r
        for r in _read_local_json(store.DATA / "squad_changes.json")
        if str(r.get("effective") or "") <= cutoff
    ]
    ar_rows = [
        r
        for r in _read_local_json(store.DATA / "analyst_reference.json")
        if str(r.get("date") or "") <= cutoff
    ]
    teams_dicts = snap_dict["teams"]
    team_report = needs.build_team_report(
        report_players,
        teams_dicts,
        team,
        cutoff=cutoff,
        version=snapshot.version,
        scoring_version=analytics.VERSION,
        options={"excluded": absent or []},
        squad_changes=sc_rows,
        analyst_reference=ar_rows,
        matchups={},
        persist_validation=False,
    )
    team_report = market.enrich_report(
        team_report,
        report_players,
        teams_dicts,
        cutoff=cutoff,
        squad_changes=sc_rows,
        matchups={},
        news_rows=[],
        cached_ai_news={},
    )
    squad_by_id = {p["id"]: p["name"] for p in report_players if p.get("team") == team}
    readiness_summary = [
        {
            "id": pid,
            "name": squad_by_id[pid],
            "ready": sorted(
                role
                for role, cap in caps.items()
                if cap["status"] == "Ready"
            ),
            "backup": sorted(
                role
                for role, cap in caps.items()
                if cap["status"] == "Backup"
            ),
        }
        for pid, caps in sorted(team_report["readiness"].items())
        if pid in squad_by_id
    ]

    manifest = history.manifest()
    if competition == "ALL":
        archive_through = max(d["end"] for d in manifest["competitions"].values())
    elif competition in manifest["competitions"]:
        archive_through = manifest["competitions"][competition]["end"]
    else:
        archive_through = max(
            ((p.get("stats") or {}).get("end") or cutoff for p in players),
            default=cutoff,
        )
    xi = plan["xi"]
    return {
        "edition": snapshot.version,
        "snapshotSHA256": hashlib.sha256(
            snapshot.model_dump_json().encode()
        ).hexdigest(),
        "cutoff": cutoff,
        "team": franchise.name,
        "teamCode": team,
        "purseLakh": franchise.purse,
        "focus": focus or "all",
        "absent": plan["absent"],
        "competition": competition,
        "window": window,
        "start": start,
        "archiveThrough": archive_through,
        "historyVersion": manifest["version"],
        "attribution": manifest["attribution"],
        "license": manifest["license"],
        "scoring": analytics.VERSION,
        "assumptions": "25 squad places, 8 overseas. Balanced XI with up to 4 overseas, at least 1 keeper and 5 options per discipline. Unknown availability is provisional.",
        "positions": plan["departments"],
        "feasible": xi["feasible"],
        "xiCoverage": xi["coverage"],
        "xiObjective": xi["objective"],
        "reason": xi["reason"],
        "xi": [
            {k: p[k] for k in ("id", "name", "position", "duty", "points")}
            for p in xi["players"]
        ],
        "shortlist": [
            dict(
                row,
                rank=i,
                name=by_id[row["id"]]["name"],
                reserveLakh=by_id[row["id"]]["base"],
                confidence=by_id[row["id"]]["confidence"],
                matches=(by_id[row["id"]]["stats"] or {}).get("matches"),
            )
            for i, row in enumerate(plan["suggestions"][:10], 1)
        ],
        "readinessSummary": readiness_summary,
        "teamReport": {
            "slots": team_report["slots"],
            "feasible": team_report["feasible"],
            "conflicts": team_report["conflicts"],
            "bowling": team_report["bowling"],
            "needs": team_report["needs"],
            "recommendations": team_report["recommendations"],
            "validation": team_report.get("validation"),
            "market": team_report.get("market"),
            "portfolio": team_report.get("portfolio"),
            "roster_digest": team_report.get("roster_digest"),
            "cutoff": team_report.get("cutoff"),
            "scoring_version": team_report.get("scoring_version"),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--team", choices=sorted(store.CODES), required=True)
    parser.add_argument("--focus", choices=list(DEFAULTS))
    parser.add_argument(
        "--competition",
        choices=("ALL", "IPL", "SMAT", "T20I", "U19", "VH"),
        default="ALL",
    )
    parser.add_argument(
        "--window", choices=("recent", "career", "2024-25"), default="recent"
    )
    parser.add_argument("--absent", action="append", metavar="PLAYER_ID")
    args = parser.parse_args()
    try:
        result = forecast(
            args.input,
            args.team,
            args.focus,
            args.competition,
            args.window,
            args.absent,
        )
    except (OSError, ValueError, RecursionError) as e:
        parser.error(str(e))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
