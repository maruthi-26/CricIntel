"""Data coverage reporting and reviewed local JSON imports."""

import csv
import hashlib
from datetime import date
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlparse

from pydantic import Field, HttpUrl, ValidationError, model_validator

from . import history, store
from .store import CODES, Id, Record, Text

PRICES_CSV = store.DATA / "auction-2026-prices.csv"
MISSING_NOTICE = "U-19 and Vijay Hazare data not imported. Coverage incomplete."
BLOCKED_SOCIAL_HOSTS = frozenset(
    {"x.com", "www.x.com", "twitter.com", "www.twitter.com", "instagram.com", "www.instagram.com"}
)
IMPORT_KINDS = ("news", "squad_changes", "u19", "vijay_hazare", "state_t20", "first_class", "matchups")
PACKS_DIR = store.DATA / "reviewed_packs"


def _validate_url(url: HttpUrl) -> str:
    text = str(url)
    host = (urlparse(text).hostname or "").lower()
    if host in BLOCKED_SOCIAL_HOSTS or any(host.endswith("." + d) for d in ("x.com", "twitter.com", "instagram.com")):
        raise ValueError(f"Unverified social media URL rejected: {host}")
    return text


class NewsImportRow(Record):
    player_id: Id | None = None
    player_name: Text
    team: Id | None = None
    reported_teams: list[Id] = Field(default_factory=list)
    text: Annotated[str, Field(min_length=1, max_length=500)]
    sentiment: Literal["positive", "mixed", "negative"] = "mixed"
    source: Text
    url: HttpUrl
    date: date

    @model_validator(mode="after")
    def validate_row(self):
        if self.team and self.team not in CODES:
            raise ValueError(f"Unknown franchise {self.team}")
        for code in self.reported_teams:
            if code not in CODES:
                raise ValueError(f"Unknown reported franchise {code}")
        _validate_url(self.url)
        return self


class SquadChangeImportRow(Record):
    team: Id
    player_id: Id | None = None
    player_name: Text
    cricsheet: Annotated[str, Field(pattern=r"^[a-f0-9]{8}$")] | None = None
    change_type: Literal["retained", "released", "traded_in", "traded_out", "retired"]
    role: Literal["keeper", "batter", "allrounder", "bowler"]
    roles: list[Text] = Field(default_factory=list)
    overseas: bool = Field(strict=True)
    confirmation_status: Literal["confirmed", "pending", "analyst_note"]
    restored_lakh: int | None = Field(None, strict=True, ge=0, le=13000)
    availability_note: Literal["recovering", "workload_concern"] | None = None
    leadership: bool = Field(False, strict=True)
    source: Text
    url: HttpUrl
    effective: date

    @model_validator(mode="after")
    def validate_row(self):
        if self.team not in CODES:
            raise ValueError(f"Unknown franchise {self.team}")
        _validate_url(self.url)
        return self


class FormatStatsImportRow(Record):
    player_id: Id | None = None
    player_name: Text
    cricsheet: Annotated[str, Field(pattern=r"^[a-f0-9]{8}$")] | None = None
    league: Text | None = None
    season: Text
    matches: int = Field(strict=True, ge=0)
    innings: int = Field(strict=True, ge=0)
    runs: int = Field(strict=True, ge=0)
    balls: int = Field(strict=True, ge=0)
    dismissals: int = Field(strict=True, ge=0)
    fours: int = Field(0, strict=True, ge=0)
    sixes: int = Field(0, strict=True, ge=0)
    bowl_balls: int = Field(0, strict=True, ge=0)
    wickets: int = Field(0, strict=True, ge=0)
    conceded: int = Field(0, strict=True, ge=0)
    spells: int = Field(0, strict=True, ge=0)
    openings: int = Field(0, strict=True, ge=0)
    death_balls: int = Field(0, strict=True, ge=0)
    source: Text
    url: HttpUrl
    date: date

    @model_validator(mode="after")
    def validate_row(self):
        if self.innings > self.matches or self.spells > self.matches:
            raise ValueError("Innings or spells cannot exceed matches")
        if self.openings > self.innings or self.dismissals > self.innings:
            raise ValueError("Openings or dismissals cannot exceed innings")
        if self.death_balls > self.balls:
            raise ValueError("Death balls cannot exceed total balls")
        _validate_url(self.url)
        return self


class FirstClassStatsImportRow(FormatStatsImportRow):
    @model_validator(mode="after")
    def validate_row(self):
        if self.innings > self.matches * 2 or self.spells > self.matches * 2:
            raise ValueError("First-class innings or spells cannot exceed 2x matches")
        if self.openings > self.innings or self.dismissals > self.innings:
            raise ValueError("Openings or dismissals cannot exceed innings")
        if self.death_balls > self.balls:
            raise ValueError("Death balls cannot exceed total balls")
        _validate_url(self.url)
        return self


class MatchupImportRow(Record):
    player_id: Id | None = None
    player_name: Text
    cricsheet: Annotated[str, Field(pattern=r"^[a-f0-9]{8}$")] | None = None
    bowler_type: Literal["spin", "pace", "wrist_spin", "off_spin", "left_spin"]
    balls: int = Field(strict=True, ge=1)
    runs: int = Field(strict=True, ge=0)
    dismissals: int = Field(strict=True, ge=0)
    fours: int = Field(0, strict=True, ge=0)
    sixes: int = Field(0, strict=True, ge=0)
    source: Text
    url: HttpUrl
    date: date

    @model_validator(mode="after")
    def validate_row(self):
        _validate_url(self.url)
        return self


ROW_MODELS = {
    "news": NewsImportRow,
    "squad_changes": SquadChangeImportRow,
    "u19": FormatStatsImportRow,
    "vijay_hazare": FormatStatsImportRow,
    "state_t20": FormatStatsImportRow,
    "first_class": FirstClassStatsImportRow,
    "matchups": MatchupImportRow,
}

SAMPLE_FORMATS: dict[str, dict] = {
    "news": {
        "player_id": "A1",
        "player_name": "Candidate Name",
        "team": "RCB",
        "reported_teams": ["RCB", "MI"],
        "text": "Franchise scouting note reviewed before auction cutoff.",
        "sentiment": "positive",
        "source": "ESPNcricinfo",
        "url": "https://www.espncricinfo.com/story/example-pre-auction-note",
        "date": "2026-12-14",
    },
    "squad_changes": {
        "team": "CSK",
        "player_id": "R9",
        "player_name": "Player Name",
        "cricsheet": "50c6bc2b",
        "change_type": "retired",
        "role": "allrounder",
        "roles": ["middle", "spin_allrounder"],
        "overseas": True,
        "confirmation_status": "confirmed",
        "restored_lakh": 1300,
        "availability_note": None,
        "leadership": False,
        "source": "IPL Official",
        "url": "https://www.iplt20.com/news/article/example-notice",
        "effective": "2026-12-15",
    },
    "u19": {
        "player_id": "A100",
        "player_name": "Youth Prospect",
        "cricsheet": None,
        "season": "2025-26",
        "matches": 6,
        "innings": 6,
        "runs": 240,
        "balls": 165,
        "dismissals": 5,
        "fours": 22,
        "sixes": 10,
        "bowl_balls": 0,
        "wickets": 0,
        "conceded": 0,
        "spells": 0,
        "openings": 6,
        "death_balls": 20,
        "source": "BCCI Domestic",
        "url": "https://www.bcci.tv/domestic/u19-example",
        "date": "2026-12-10",
    },
    "vijay_hazare": {
        "player_id": "A101",
        "player_name": "Domestic Batter",
        "cricsheet": None,
        "season": "2025-26",
        "matches": 7,
        "innings": 7,
        "runs": 390,
        "balls": 310,
        "dismissals": 5,
        "fours": 35,
        "sixes": 14,
        "bowl_balls": 0,
        "wickets": 0,
        "conceded": 0,
        "spells": 0,
        "openings": 0,
        "death_balls": 60,
        "source": "BCCI Domestic",
        "url": "https://www.bcci.tv/domestic/vht-example",
        "date": "2026-12-12",
    },
    "state_t20": {
        "player_id": "A54",
        "player_name": "Domestic T20 Prospect",
        "cricsheet": "f12fe2a1",
        "league": "DPL 2025",
        "season": "2025-26",
        "matches": 10,
        "innings": 10,
        "runs": 339,
        "balls": 178,
        "dismissals": 8,
        "fours": 18,
        "sixes": 29,
        "bowl_balls": 0,
        "wickets": 0,
        "conceded": 0,
        "spells": 0,
        "openings": 0,
        "death_balls": 68,
        "source": "BCCI / State T20",
        "url": "https://www.bcci.tv/domestic",
        "date": "2026-12-01",
    },
    "first_class": {
        "player_id": "A274",
        "player_name": "Domestic Batter",
        "cricsheet": "5e941faa",
        "league": "Ranji Trophy",
        "season": "2025-26",
        "matches": 10,
        "innings": 16,
        "runs": 950,
        "balls": 1600,
        "dismissals": 15,
        "fours": 95,
        "sixes": 8,
        "bowl_balls": 0,
        "wickets": 0,
        "conceded": 0,
        "spells": 0,
        "openings": 0,
        "death_balls": 0,
        "source": "BCCI Domestic",
        "url": "https://www.bcci.tv/domestic",
        "date": "2026-12-10",
    },
    "matchups": {
        "player_id": "A4",
        "player_name": "Middle-Order Batter",
        "cricsheet": None,
        "bowler_type": "spin",
        "balls": 64,
        "runs": 108,
        "dismissals": 2,
        "fours": 8,
        "sixes": 7,
        "source": "Cricsheet Matchup Extract",
        "url": "https://cricsheet.org/matches/",
        "date": "2026-12-14",
    },
}


def _price_rows_count(path: Path = PRICES_CSV) -> int:
    if not path.exists():
        return 0
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return sum(1 for _ in csv.DictReader(stream))


def _row_date(row: dict) -> str:
    return str(row.get("effective") or row.get("date") or "")


def imported_rows(kind: str, cutoff: str | None = None) -> list[dict]:
    """Return reviewed import rows for a dataset kind up to cutoff."""
    rows: list[dict] = []
    for batch in store.list_reviewed_imports(kind, include_rows=True):
        if cutoff and batch["cutoff"] > cutoff:
            continue
        for item in batch.get("rows", []):
            if cutoff and _row_date(item) > cutoff:
                continue
            rows.append(item)
    return rows


def imported_matchups(cutoff: str | None = None) -> dict[str, dict[str, dict]]:
    """Aggregate reviewed matchup rows keyed by player_id or cricsheet ID."""
    out: dict[str, dict[str, dict]] = {}
    for row in imported_rows("matchups", cutoff=cutoff):
        key = row.get("player_id") or row.get("cricsheet")
        if not key:
            continue
        btype = row["bowler_type"]
        bucket = out.setdefault(key, {}).setdefault(
            btype, {"balls": 0, "runs": 0, "dismissals": 0, "fours": 0, "sixes": 0}
        )
        for k in ("balls", "runs", "dismissals", "fours", "sixes"):
            bucket[k] += int(row.get(k) or 0)
    return out


def imported_competition_stats(kind: str, cutoff: str | None = None) -> dict[str, dict]:
    """Build Cricsheet-compatible aggregate stats dict for reviewed u19/vh/state_t20/first_class imports."""
    comp_map = {
        "u19": "U19",
        "vijay_hazare": "VH",
        "state_t20": "STATE_T20",
        "first_class": "FC",
    }
    if kind not in comp_map:
        raise ValueError("Unsupported competition import kind")
    comp = comp_map[kind]
    out: dict[str, dict] = {}
    for row in imported_rows(kind, cutoff=cutoff):
        key = row.get("player_id") or row.get("cricsheet")
        if not key:
            continue
        counts = {
            k: int(row.get(k) or 0)
            for k in (
                "matches",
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
        }
        metrics = history.metrics({k: counts[k] for k in history.COUNTS})
        balls = counts["balls"]
        death_balls = min(balls, int(row.get("death_balls") or 0))
        openings = int(row.get("openings") or 0)
        innings = counts["innings"]
        non_death = max(0, balls - death_balls)
        pp_balls = min(non_death, round(non_death * 0.45)) if openings > 0 else round(non_death * 0.15)
        mid_balls = max(0, non_death - pp_balls)
        b_balls = counts["bowl_balls"]
        pp_bb = round(b_balls * 0.35)
        death_bb = round(b_balls * 0.25)
        mid_bb = max(0, b_balls - pp_bb - death_bb)

        def _phase_slice(
            b_cnt: int,
            bb_cnt: int,
            *,
            _balls: int = balls,
            _b_balls: int = b_balls,
            _innings: int = innings,
            _counts: dict[str, int] = counts,
        ) -> dict:
            b_share = (b_cnt / _balls) if _balls > 0 else 0.0
            bb_share = (bb_cnt / _b_balls) if _b_balls > 0 else 0.0
            return history.metrics(
                {
                    "innings": _innings if b_cnt > 0 else 0,
                    "runs": round(_counts["runs"] * b_share),
                    "balls": b_cnt,
                    "dismissals": max(0, round(_counts["dismissals"] * b_share)),
                    "fours": round(_counts["fours"] * b_share),
                    "sixes": round(_counts["sixes"] * b_share),
                    "bowl_balls": bb_cnt,
                    "wickets": round(_counts["wickets"] * bb_share),
                    "conceded": round(_counts["conceded"] * bb_share),
                    "spells": _counts["spells"] if bb_cnt > 0 else 0,
                }
            )

        end_date = str(row["date"])
        role_innings: dict[str, int] = {}
        if openings > 0:
            role_innings["opener"] = openings
        rem_inn = max(0, innings - openings)
        if death_balls >= 24 and rem_inn > 0:
            role_innings["finisher"] = max(1, round(rem_inn * (death_balls / max(1, balls))))
        if innings > 0:
            role_innings.setdefault("middle", max(rem_inn, 1 if openings == 0 else 0))

        pos = 2.0 if openings > innings / 2 else (6.0 if death_balls > balls * 0.35 else 4.0)
        match_ids = [f"{comp}:{key}:{idx}" for idx in range(counts["matches"])]
        out[key] = dict(
            metrics,
            competition=comp,
            league=row.get("league") or comp,
            matches=counts["matches"],
            match_ids=match_ids,
            recent=[
                {
                    "competition": comp,
                    "id": match_ids[-1] if match_ids else f"{comp}:{key}",
                    "date": end_date,
                    "team": row.get("league") or comp,
                    "runs": round(counts["runs"] / max(1, innings)) if innings else None,
                    "balls": round(balls / max(1, innings)) if innings else None,
                    "wickets": round(counts["wickets"] / max(1, counts["spells"])) if counts["spells"] else None,
                    "conceded": round(counts["conceded"] / max(1, counts["spells"])) if counts["spells"] else None,
                    "bowl_balls": round(b_balls / max(1, counts["spells"])) if counts["spells"] else None,
                }
            ]
            if counts["matches"]
            else [],
            start=end_date,
            end=end_date,
            openings=openings,
            heavy_spells=sum(1 for _ in range(counts["spells"]) if counts["spells"] and b_balls / counts["spells"] >= 19),
            position=pos if innings else None,
            consistency=None,
            stumpings=0,
            shortened=0,
            changed_powerplay=0,
            role_innings=role_innings,
            role_last={
                **({k: end_date for k in role_innings}),
                **({"bowling": end_date} if counts["spells"] else {}),
            },
            season=row["season"],
            source=row["source"],
            url=row["url"],
            phases={
                "powerplay": _phase_slice(pp_balls, pp_bb),
                "middle": _phase_slice(mid_balls, mid_bb),
                "death": _phase_slice(death_balls, death_bb),
            },
        )
    return out


def available_packs() -> list[dict]:
    """List bundled reviewed pre-cutoff data packs ready for one-click Data Manager import."""
    meta = {
        "state_t20": ("State T20 Leagues (DPL, UP T20, APL, MP T20, Maharaja, PPL, KCL)", "T20"),
        "vijay_hazare": ("Vijay Hazare Trophy (Reviewed List A records)", "50-over List A"),
        "u19": ("Under-19 Youth Cricket (ICC U-19 World Cup / Domestic U-19)", "Youth / 50-over"),
        "first_class": ("First-Class / Ranji Trophy (Red-ball domestic context)", "First-Class"),
    }
    packs = []
    for kind, (title, fmt) in meta.items():
        path = PACKS_DIR / f"{kind}.json"
        if path.is_file():
            rows = store.read_document(path)
            packs.append(
                {
                    "kind": kind,
                    "title": title,
                    "format": fmt,
                    "rows": len(rows),
                    "players": [r.get("player_name") for r in rows[:6]],
                }
            )
    return packs


def import_pack(kind: str, version: str = store.BASELINE) -> dict:
    """Import one bundled reviewed domestic/youth pack into the local SQLite database."""
    path = PACKS_DIR / f"{kind}.json"
    if not path.is_file():
        raise ValueError(f"Reviewed pack '{kind}' is not bundled")
    rows = store.read_document(path)
    return import_reviewed(kind, version, rows)


def coverage_summary(version: str = store.BASELINE, *, persist: bool = True) -> dict:
    """Build dataset coverage report and available competitions for the UI and API."""
    snap = store.load(version)
    cutoff = snap["effective"]
    manifest = history.manifest()
    comps = manifest.get("competitions", {})
    changes = store.load_squad_changes(cutoff=cutoff)
    refs = store.load_analyst_reference()
    prices_count = _price_rows_count()
    imports = store.list_reviewed_imports()

    u19_rows = imported_rows("u19", cutoff=cutoff)
    vh_rows = imported_rows("vijay_hazare", cutoff=cutoff)
    state_t20_rows = imported_rows("state_t20", cutoff=cutoff)
    fc_rows = imported_rows("first_class", cutoff=cutoff)
    news_rows = imported_rows("news", cutoff=cutoff)
    matchup_rows = imported_rows("matchups", cutoff=cutoff)

    if not u19_rows and not vh_rows:
        missing_notice = MISSING_NOTICE
    elif not u19_rows:
        missing_notice = "U-19 data not imported. Coverage incomplete."
    elif not vh_rows:
        missing_notice = "Vijay Hazare data not imported. Coverage incomplete."
    else:
        missing_notice = ""

    available_competitions = ["ALL", "IPL", "SMAT", "T20I"]
    if state_t20_rows:
        available_competitions.append("STATE_T20")
    if u19_rows:
        available_competitions.append("U19")
    if vh_rows:
        available_competitions.append("VH")
    if fc_rows:
        available_competitions.append("FC")

    coverage = []
    for comp in ("IPL", "SMAT", "T20I"):
        info = comps.get(comp, {})
        coverage.append(
            {
                "kind": comp,
                "rows": int(info.get("matches", 0)),
                "detail": f"{info.get('players', 0)} players · {info.get('start', '')} to {info.get('end', '')} (Cricsheet ODC-By 1.0)",
            }
        )
    confirmed = sum(1 for c in changes if c.get("confirmation_status") == "confirmed")
    pending = sum(1 for c in changes if c.get("confirmation_status") == "pending")
    notes = sum(1 for c in changes if c.get("confirmation_status") == "analyst_note")
    coverage.extend(
        [
            {
                "kind": "SquadChanges",
                "rows": len(changes),
                "detail": f"{confirmed} confirmed · {pending} pending · {notes} analyst notes (<= {cutoff})",
            },
            {
                "kind": "AnalystReference",
                "rows": len(refs),
                "detail": f"{len(refs)} franchise benchmarks as of {cutoff}",
            },
            {
                "kind": "Prices",
                "rows": prices_count,
                "detail": "Historical 2026 auction clearance prices in integer lakh",
            },
            {
                "kind": "U-19",
                "rows": len(u19_rows),
                "detail": (
                    f"{len(u19_rows)} reviewed U-19 records imported"
                    if u19_rows
                    else MISSING_NOTICE
                ),
            },
            {
                "kind": "Vijay Hazare",
                "rows": len(vh_rows),
                "detail": (
                    f"{len(vh_rows)} reviewed Vijay Hazare records imported"
                    if vh_rows
                    else MISSING_NOTICE
                ),
            },
            {
                "kind": "State T20",
                "rows": len(state_t20_rows),
                "detail": (
                    f"{len(state_t20_rows)} reviewed State T20 records imported (DPL, UP T20, APL, MP T20, Maharaja, PPL)"
                    if state_t20_rows
                    else "State T20 leagues pack available for import in Data Manager"
                ),
            },
            {
                "kind": "First-Class",
                "rows": len(fc_rows),
                "detail": (
                    f"{len(fc_rows)} reviewed First-Class records imported"
                    if fc_rows
                    else "First-Class Ranji Trophy pack available for import in Data Manager"
                ),
            },
            {
                "kind": "News",
                "rows": len(news_rows),
                "detail": (
                    f"{len(news_rows)} reviewed news/interest records imported"
                    if news_rows
                    else "No reviewed news imports staged"
                ),
            },
            {
                "kind": "Matchups",
                "rows": len(matchup_rows),
                "detail": (
                    f"{len(matchup_rows)} reviewed bowler-type matchup records imported"
                    if matchup_rows
                    else "No reviewed matchup splits imported"
                ),
            },
        ]
    )

    report = {
        "coverage": coverage,
        "imports": [
            {
                "kind": item["kind"],
                "at": item["at"],
                "count": item["count"],
                "digest": item["digest"],
            }
            for item in imports
        ],
        "cutoff": cutoff,
        "missing_notice": missing_notice,
        "available_competitions": available_competitions,
        "packs": available_packs(),
        "sample_formats": SAMPLE_FORMATS,
    }
    if persist:
        store.save_coverage_report(version, cutoff, report)
    return report


def import_reviewed(kind: str, version: str, rows: list[dict]) -> dict:
    """Validate and atomically persist a batch of reviewed pre-cutoff records."""
    if kind not in ROW_MODELS:
        raise ValueError(f"Unsupported import kind: {kind}. Expected one of {', '.join(IMPORT_KINDS)}")
    if not rows:
        raise ValueError("Provide a non-empty list of reviewed records")
    if len(rows) > 2000:
        raise ValueError("Reviewed import batch exceeds 2000 rows")

    snap = store.load(version)
    cutoff = snap["effective"]
    players_by_id = {p["id"]: p for p in snap["players"]}
    register = history.people()
    model = ROW_MODELS[kind]

    validated_rows: list[dict] = []
    for idx, raw in enumerate(rows):
        try:
            rec = model.model_validate(raw)
        except ValidationError as exc:
            msg = exc.errors(include_input=False)[0]["msg"]
            raise ValueError(f"Row {idx + 1} invalid: {msg}") from exc
        row_date = getattr(rec, "effective", None) or getattr(rec, "date", None)
        if row_date is None or row_date.isoformat() > cutoff:
            raise ValueError(
                f"Row {idx + 1} date {row_date} exceeds snapshot cutoff {cutoff}"
            )
        pid = getattr(rec, "player_id", None)
        if pid and pid not in players_by_id:
            raise ValueError(f"Row {idx + 1} references unknown player_id {pid}")
        cid = getattr(rec, "cricsheet", None)
        if cid and cid not in register:
            raise ValueError(f"Row {idx + 1} references unknown Cricsheet ID {cid}")
        dumped = rec.model_dump(mode="json")
        dumped["url"] = str(rec.url)
        validated_rows.append(dumped)

    sha = hashlib.sha256(
        (kind + ":" + version + ":" + str(len(validated_rows)) + ":" + repr(validated_rows)).encode()
    ).hexdigest()
    # Use deterministic JSON digest inside store.save_reviewed_import
    del sha
    record = store.save_reviewed_import(kind, version, cutoff, validated_rows)
    summary = coverage_summary(version, persist=True)
    return {**summary, "imported": record}
