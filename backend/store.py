"""Versioned 2027 imports. Only reviewed local files can write official data."""

import argparse
import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    ValidationError,
    model_validator,
)

from . import history

ROOT = Path(__file__).resolve().parents[1]
DB = (
    Path("/tmp/cricintel.sqlite")
    if os.environ.get("VERCEL")
    else ROOT / ".local" / "cricintel.sqlite"
)
DATA = ROOT / "data"
IST = timezone(timedelta(hours=5, minutes=30))
BASELINE = "2026-12-15"
CODES = {"CSK", "DC", "GT", "KKR", "LSG", "MI", "PBKS", "RR", "RCB", "SRH"}
Id = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,48}$")]
Lakh = Annotated[int, Field(strict=True, ge=1, le=13000)]
Text = Annotated[str, Field(min_length=1, max_length=140)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Citation(Record):
    title: Text
    url: HttpUrl
    date: date
    quality: Literal["Official", "Secondary", "Disputed", "Reviewed"]


class Player(Record):
    id: Id
    name: Text
    team: Id | None = None
    source: Id
    reference: Text
    status: Literal[
        "Retained",
        "Traded",
        "Shortlisted",
        "Removed",
        "Withdrawn",
        "Disputed",
        "Registered",
        "Replacement",
    ]
    role: Literal["keeper", "batter", "allrounder", "bowler"]
    overseas: bool = Field(strict=True)
    country: Text | None = None
    availability: Literal["available", "unknown", "unavailable"] = "unknown"
    hand: Text | None = None
    style: Text | None = None
    department: Literal["top", "middle", "finisher", "spin", "pace"] | None = None
    capped: bool | None = Field(None, strict=True)
    base: Lakh | None = None
    sold: None = None
    reported_ipl: int | None = Field(None, ge=0, strict=True)
    registration: bool | None = Field(None, strict=True)
    shortlisted: bool | None = Field(None, strict=True)
    cricsheet: Annotated[str, Field(pattern=r"^[a-f0-9]{8}$")] | None = None

    @model_validator(mode="after")
    def states(self):
        member = self.status in {"Retained", "Traded", "Replacement"}
        if member != bool(self.team) or self.team and self.team not in CODES:
            raise ValueError(f"{self.id} has incompatible membership")
        if self.shortlisted and (
            not self.registration or self.status in {"Retained", "Traded", "Removed"}
        ):
            raise ValueError(f"{self.id} has incompatible shortlist status")
        if self.status == "Shortlisted" and (
            not self.registration or not self.shortlisted or not self.base
        ):
            raise ValueError(
                f"{self.id} needs confirmed eligibility and reserve in lakh"
            )
        if self.status == "Registered" and (not self.registration or self.shortlisted):
            raise ValueError("Check registration and shortlist separately")
        if self.status == "Shortlisted" and self.availability == "unavailable":
            raise ValueError("Unavailable player cannot be an active lot")
        if self.status == "Withdrawn" and self.availability == "available":
            raise ValueError("Withdrawn player cannot be available")
        if self.country and (self.country.casefold() == "india") == self.overseas:
            raise ValueError("Check country against overseas flag")
        return self


class Team(Record):
    code: Id
    name: Text
    purse: int = Field(strict=True, ge=0, le=13000)
    size: int = Field(strict=True, ge=0, le=25)
    overseas: int = Field(strict=True, ge=0, le=8)


class PreAuction(Record):
    """Local decision inputs for the same ten franchises and planning rules."""

    version: Id
    effective: date
    retrieved_at: AwareDatetime
    source: Id
    phase: Literal["Pre-auction"]
    teams: list[Team] = Field(min_length=10, max_length=10)
    players: list[Player] = Field(min_length=1, max_length=2000)
    listed: int = Field(strict=True, ge=0)
    total_purse: int = Field(strict=True, ge=0)
    sources: dict[Id, Citation]

    @model_validator(mode="after")
    def validate_totals(self):
        if self.effective > self.retrieved_at.astimezone(
            IST
        ).date() or self.retrieved_at > datetime.now(UTC):
            raise ValueError("Invalid effective or retrieval timestamp")
        if self.source not in self.sources or any(
            s.date > self.effective for s in self.sources.values()
        ):
            raise ValueError("Missing source or future source in snapshot")
        if {t.code for t in self.teams} != CODES or sum(
            t.purse for t in self.teams
        ) != self.total_purse:
            raise ValueError("Franchise set or purse sum mismatch")
        for team in self.teams:
            members = [p for p in self.players if p.team == team.code]
            if (
                len(members) != team.size
                or sum(p.overseas for p in members) != team.overseas
            ):
                raise ValueError(
                    f"Reconcile {team.code} membership and overseas places"
                )
        seen = set()
        for p in self.players:
            if p.source not in self.sources:
                raise ValueError(f"Unknown citation {p.source}")
            for pair in [
                ("id", p.id),
                ("reference", p.source, p.reference),
                ("cricsheet", p.cricsheet),
            ]:
                if pair[-1] and pair in seen:
                    raise ValueError(f"Duplicate identity or source row {pair}")
                seen.add(pair)
        if self.listed != sum(p.shortlisted is True for p in self.players):
            raise ValueError("Shortlist count mismatch")
        return self


class Snapshot(PreAuction):
    """Only the dated IPL 2027 classroom editions can enter SQLite."""

    @model_validator(mode="after")
    def validate_cutoff(self):
        if self.effective.isoformat() > BASELINE:
            raise ValueError(f"Scouting cutoff is {BASELINE}")
        return self


class SquadChangeRecord(Record):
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
    effective: date

    @model_validator(mode="after")
    def check_fields(self):
        if self.team not in CODES:
            raise ValueError(f"Unknown franchise {self.team}")
        if self.effective.isoformat() > BASELINE:
            raise ValueError(f"Squad change {self.player_name} exceeds cutoff {BASELINE}")
        return self


class AnalystNeedRef(Record):
    label: Text
    rule: Text
    roles: list[Text] = Field(default_factory=list)
    origin: Text
    quantity: int = Field(strict=True, ge=1, le=25)
    player: Text | None = None
    conditional: Text | None = None


class AnalystReferenceRecord(Record):
    team: Id
    date: date
    purse: int = Field(strict=True, ge=0, le=13000)
    slots: list[int] = Field(min_length=2, max_length=2)
    overseas: list[int] = Field(min_length=2, max_length=2)
    core: str
    weaknesses: str
    notes: str
    needs: list[AnalystNeedRef] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_team(self):
        if self.team not in CODES:
            raise ValueError(f"Unknown franchise {self.team}")
        if self.date.isoformat() > BASELINE:
            raise ValueError(f"Analyst reference exceeds cutoff {BASELINE}")
        return self


@contextmanager
def connection():
    DB.parent.mkdir(exist_ok=True)
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def migrate():
    with connection() as db:
        if db.execute("PRAGMA user_version").fetchone()[0] == 0:
            db.executescript("""
            BEGIN;
            CREATE TABLE IF NOT EXISTS snapshots(version TEXT PRIMARY KEY, effective TEXT NOT NULL,
                digest TEXT UNIQUE NOT NULL, payload TEXT NOT NULL, published TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS current(id INTEGER PRIMARY KEY CHECK(id=1), version TEXT REFERENCES snapshots);
            CREATE TABLE IF NOT EXISTS sync_runs(id INTEGER PRIMARY KEY, at TEXT, result TEXT, detail TEXT);
            CREATE TABLE IF NOT EXISTS scenarios(id INTEGER PRIMARY KEY, version TEXT REFERENCES snapshots,
                team TEXT, title TEXT, request TEXT, saved TEXT);
            CREATE INDEX IF NOT EXISTS by_team ON scenarios(version,team);
            PRAGMA user_version=1;
            COMMIT;
            """)
        if db.execute("PRAGMA user_version").fetchone()[0] == 1:
            # Older workspaces can hold other editions. Preserve their bytes and
            # scope every read, including the identity index and saved scenarios.
            db.executescript(f"""
            BEGIN;
            CREATE VIEW IF NOT EXISTS scouting_snapshots AS
                SELECT * FROM snapshots
                WHERE effective <= '{BASELINE}'
                    AND effective = json_extract(payload,'$.effective')
                    AND version = json_extract(payload,'$.version')
                    AND json_extract(payload,'$.phase') = 'Pre-auction';
            CREATE VIEW IF NOT EXISTS scouting_scenarios AS
                SELECT c.* FROM scenarios c
                JOIN scouting_snapshots s ON s.version = c.version
                WHERE json_extract(c.request,'$.version') = c.version;
            PRAGMA user_version=2;
            COMMIT;
            """)
        if db.execute("PRAGMA user_version").fetchone()[0] == 2:
            db.executescript("""
            BEGIN;
            CREATE TABLE IF NOT EXISTS squad_changes(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                team TEXT NOT NULL,
                player_id TEXT,
                player_name TEXT NOT NULL,
                cricsheet TEXT,
                change_type TEXT NOT NULL,
                role TEXT,
                roles TEXT NOT NULL DEFAULT '[]',
                overseas INTEGER NOT NULL DEFAULT 0,
                confirmation_status TEXT NOT NULL,
                restored_lakh INTEGER,
                availability_note TEXT,
                leadership INTEGER NOT NULL DEFAULT 0,
                source TEXT NOT NULL,
                effective TEXT NOT NULL,
                source_kind TEXT NOT NULL DEFAULT 'bundled',
                digest TEXT NOT NULL DEFAULT '',
                payload TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS by_squad_change_team ON squad_changes(team, effective);
            CREATE TABLE IF NOT EXISTS analyst_reference(
                team TEXT PRIMARY KEY,
                effective TEXT NOT NULL,
                purse INTEGER NOT NULL,
                digest TEXT NOT NULL,
                payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS validation_results(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                version TEXT NOT NULL,
                team TEXT NOT NULL,
                roster_digest TEXT NOT NULL DEFAULT '',
                scoring_version TEXT NOT NULL DEFAULT '',
                hits INTEGER NOT NULL,
                total INTEGER NOT NULL,
                payload TEXT NOT NULL,
                computed_at TEXT NOT NULL,
                UNIQUE(version, team, roster_digest, scoring_version)
            );
            CREATE TABLE IF NOT EXISTS ai_explanations(
                cache_key TEXT PRIMARY KEY,
                topic TEXT NOT NULL,
                subject TEXT NOT NULL DEFAULT '',
                version TEXT NOT NULL DEFAULT '',
                roster_digest TEXT NOT NULL DEFAULT '',
                cutoff TEXT NOT NULL DEFAULT '',
                model TEXT NOT NULL DEFAULT '',
                mode TEXT NOT NULL DEFAULT 'local',
                text TEXT NOT NULL,
                sentiment TEXT,
                sources TEXT NOT NULL DEFAULT '[]',
                reported_teams TEXT NOT NULL DEFAULT '[]',
                payload TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS by_ai_lookup ON ai_explanations(topic, subject, version, roster_digest, cutoff, model);
            CREATE TABLE IF NOT EXISTS ai_usage_log(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                at TEXT NOT NULL,
                day TEXT NOT NULL,
                topic TEXT NOT NULL DEFAULT '',
                subject TEXT NOT NULL DEFAULT '',
                model TEXT NOT NULL DEFAULT '',
                key_slot INTEGER,
                success INTEGER NOT NULL,
                cached INTEGER NOT NULL DEFAULT 0,
                error TEXT
            );
            CREATE INDEX IF NOT EXISTS by_ai_day ON ai_usage_log(day, cached, success);
            CREATE TABLE IF NOT EXISTS data_coverage_reports(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                version TEXT NOT NULL,
                cutoff TEXT NOT NULL,
                digest TEXT NOT NULL,
                payload TEXT NOT NULL,
                generated_at TEXT NOT NULL,
                UNIQUE(version, cutoff, digest)
            );
            CREATE TABLE IF NOT EXISTS reviewed_imports(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL,
                version TEXT NOT NULL,
                cutoff TEXT NOT NULL,
                count INTEGER NOT NULL,
                digest TEXT NOT NULL,
                payload TEXT NOT NULL,
                imported_at TEXT NOT NULL,
                UNIQUE(kind, digest)
            );
            CREATE INDEX IF NOT EXISTS by_import_kind ON reviewed_imports(kind, imported_at);
            PRAGMA user_version=3;
            COMMIT;
            """)


def log(db, result, detail):
    db.execute(
        "INSERT INTO sync_runs(at,result,detail) VALUES(?,?,?)",
        (now(), result, detail[:300]),
    )


def ready(db):
    return db.execute(
        """SELECT 1 FROM current JOIN scouting_snapshots USING(version)
           WHERE EXISTS (SELECT 1 FROM scouting_snapshots WHERE version=?)""",
        (BASELINE,),
    ).fetchone()


def publish(documents: list[dict], activate=True, *, bootstrap=False):
    try:
        staged = [Snapshot.model_validate(d) for d in documents]
        if not staged:
            raise ValueError("No snapshots")
        register = history.people()
        with connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if bootstrap:
                # Re-check inside the write transaction so a concurrent import or
                # rollback cannot be overwritten by a stale startup decision.
                if ready(db):
                    return
                activate = not db.execute(
                    "SELECT 1 FROM current JOIN scouting_snapshots USING(version)"
                ).fetchone()
            identities = {}
            external_ids = {}
            for (payload,) in db.execute("SELECT payload FROM scouting_snapshots"):
                for p in json.loads(payload)["players"]:
                    if p["cricsheet"]:
                        external_ids[p["cricsheet"]] = p["id"]
                    if p["cricsheet"] or p["id"] not in identities:
                        identities[p["id"]] = (p["name"], p["cricsheet"])
            for snap in staged:
                body = snap.model_dump_json()
                sha = hashlib.sha256(body.encode()).hexdigest()
                existing = db.execute(
                    "SELECT digest,payload FROM snapshots WHERE version=?",
                    (snap.version,),
                ).fetchone()
                if existing:
                    # A later import may resolve IDs that were unknown in this version.
                    if existing["digest"] == sha or json.loads(
                        existing["payload"]
                    ) == json.loads(body):
                        continue
                    raise ValueError(
                        "Immutable snapshot. Choose a fresh version for corrections."
                    )
                for p in snap.players:
                    if p.cricsheet and p.cricsheet not in register:
                        raise ValueError(f"Unknown Cricsheet ID for {p.id}")
                    if (
                        p.cricsheet
                        and external_ids.setdefault(p.cricsheet, p.id) != p.id
                    ):
                        raise ValueError(
                            f"Cricsheet ID {p.cricsheet} already belongs to {external_ids[p.cricsheet]}"
                        )
                    old = identities.get(p.id)
                    if old and (old[0] != p.name or old[1] and p.cricsheet != old[1]):
                        raise ValueError(f"Review identity change for {p.id}")
                    identities[p.id] = (p.name, p.cricsheet)
                db.execute(
                    "INSERT INTO snapshots VALUES(?,?,?,?,?)",
                    (snap.version, snap.effective.isoformat(), sha, body, now()),
                )
                log(db, "Published", snap.version)
            if activate:
                db.execute(
                    "INSERT OR REPLACE INTO current VALUES(1,?)", (staged[-1].version,)
                )
    except (ValueError, sqlite3.Error) as exc:
        # Pydantic's full repr can include values submitted in a rejected file.
        detail = (
            exc.errors(include_input=False)[0]["msg"]
            if isinstance(exc, ValidationError)
            else str(exc)
        )
        with connection() as db:
            log(db, "Failed", detail)
        raise


def bundled():
    """The classroom baseline ends the day before the auction."""
    early = json.loads((DATA / "early.json").read_text("utf-8-sig"))
    baseline = json.loads((DATA / "yesterday.json").read_text("utf-8-sig"))
    if (
        early["version"] != "2026-12-03"
        or early["effective"] != early["version"]
        or baseline["version"] != BASELINE
        or baseline["effective"] != BASELINE
        or baseline["phase"] != "Pre-auction"
    ):
        raise ValueError("Expected the reviewed 15 December pre-auction snapshot")
    return [early, baseline]


def seed_reference_data():
    """Idempotently load reviewed squad_changes and analyst_reference into SQLite."""
    sc_path = DATA / "squad_changes.json"
    ar_path = DATA / "analyst_reference.json"
    sc_rows = None
    sc_digest = None
    if sc_path.exists():
        raw = sc_path.read_bytes()
        sc_digest = hashlib.sha256(raw).hexdigest()
        loaded = json.loads(raw.decode("utf-8-sig"))
        register = history.people()
        validated = []
        for item in loaded:
            rec = SquadChangeRecord.model_validate(item)
            if rec.cricsheet and rec.cricsheet not in register:
                raise ValueError(f"Unknown Cricsheet ID in squad_changes: {rec.cricsheet}")
            validated.append(rec.model_dump(mode="json"))
        sc_rows = validated

    ar_rows = None
    ar_digest = None
    if ar_path.exists():
        raw = ar_path.read_bytes()
        ar_digest = hashlib.sha256(raw).hexdigest()
        loaded = json.loads(raw.decode("utf-8-sig"))
        ar_rows = [AnalystReferenceRecord.model_validate(item).model_dump(mode="json") for item in loaded]

    if sc_rows is None and ar_rows is None:
        return

    with connection() as db:
        if sc_rows is not None:
            existing = db.execute(
                "SELECT DISTINCT digest FROM squad_changes WHERE source_kind='bundled'"
            ).fetchall()
            if [r[0] for r in existing] != [sc_digest]:
                db.execute("DELETE FROM squad_changes WHERE source_kind='bundled'")
                for row in sc_rows:
                    db.execute(
                        """INSERT INTO squad_changes(
                            team, player_id, player_name, cricsheet, change_type,
                            role, roles, overseas, confirmation_status, restored_lakh,
                            availability_note, leadership, source, effective,
                            source_kind, digest, payload
                        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (
                            row["team"],
                            row["player_id"],
                            row["player_name"],
                            row["cricsheet"],
                            row["change_type"],
                            row["role"],
                            json.dumps(row["roles"]),
                            int(row["overseas"]),
                            row["confirmation_status"],
                            row["restored_lakh"],
                            row["availability_note"],
                            int(row["leadership"]),
                            row["source"],
                            row["effective"],
                            "bundled",
                            sc_digest,
                            json.dumps(row),
                        ),
                    )
        if ar_rows is not None:
            existing_ar = db.execute(
                "SELECT DISTINCT digest FROM analyst_reference"
            ).fetchall()
            if [r[0] for r in existing_ar] != [ar_digest]:
                db.execute("DELETE FROM analyst_reference")
                for row in ar_rows:
                    db.execute(
                        "INSERT INTO analyst_reference(team, effective, purse, digest, payload) VALUES(?,?,?,?,?)",
                        (row["team"], row["date"], row["purse"], ar_digest, json.dumps(row)),
                    )


def load_squad_changes(
    team: str | None = None,
    *,
    cutoff: str | None = None,
    include_imports: bool = True,
) -> list[dict]:
    """Read reviewed squad changes (and any reviewed squad_changes imports) up to cutoff."""
    with connection() as db:
        count = db.execute("SELECT COUNT(*) FROM squad_changes").fetchone()[0]
    if count == 0 and (DATA / "squad_changes.json").exists():
        seed_reference_data()
    sql = "SELECT payload FROM squad_changes WHERE 1=1"
    params: list = []
    if team:
        sql += " AND team=?"
        params.append(team)
    if cutoff:
        sql += " AND effective<=?"
        params.append(cutoff)
    sql += " ORDER BY id ASC"
    with connection() as db:
        rows = [json.loads(r[0]) for r in db.execute(sql, params)]
        if include_imports:
            imp_sql = "SELECT payload FROM reviewed_imports WHERE kind='squad_changes'"
            imp_params: list = []
            if cutoff:
                imp_sql += " AND cutoff<=?"
                imp_params.append(cutoff)
            imp_sql += " ORDER BY id ASC"
            for (payload,) in db.execute(imp_sql, imp_params):
                for item in json.loads(payload):
                    if team and item.get("team") != team:
                        continue
                    eff = item.get("effective") or item.get("date") or ""
                    if cutoff and eff and eff > cutoff:
                        continue
                    rows.append(item)
    return rows


def load_analyst_reference(team: str | None = None) -> list[dict]:
    """Read reviewed analyst reference entries from SQLite."""
    with connection() as db:
        count = db.execute("SELECT COUNT(*) FROM analyst_reference").fetchone()[0]
    if count == 0 and (DATA / "analyst_reference.json").exists():
        seed_reference_data()
    with connection() as db:
        if team:
            rows = db.execute(
                "SELECT payload FROM analyst_reference WHERE team=?", (team,)
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT payload FROM analyst_reference ORDER BY team ASC"
            ).fetchall()
    return [json.loads(r[0]) for r in rows]


def save_validation_results(
    version: str,
    team: str,
    validation: dict,
    *,
    roster_digest: str = "",
    scoring_version: str = "",
) -> None:
    """Persist team gap validation comparison in SQLite."""
    hits = int(validation.get("hits", 0))
    total = int(validation.get("total", 0))
    with connection() as db:
        db.execute(
            """INSERT OR REPLACE INTO validation_results(
                version, team, roster_digest, scoring_version, hits, total, payload, computed_at
            ) VALUES(?,?,?,?,?,?,?,?)""",
            (
                version,
                team,
                roster_digest,
                scoring_version,
                hits,
                total,
                json.dumps(validation),
                now(),
            ),
        )


def load_validation_results(version: str, team: str | None = None) -> list[dict]:
    """Load persisted validation comparisons for a snapshot version."""
    with connection() as db:
        if team:
            rows = db.execute(
                "SELECT payload FROM validation_results WHERE version=? AND team=? ORDER BY id DESC",
                (version, team),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT payload FROM validation_results WHERE version=? ORDER BY team ASC, id DESC",
                (version,),
            ).fetchall()
    return [json.loads(r[0]) for r in rows]


def make_ai_key(
    topic: str,
    subject: str | None = None,
    version: str = "",
    roster_digest: str = "",
    cutoff: str = "",
    model: str = "",
) -> str:
    """Build deterministic cache key for AI explanations."""
    raw = json.dumps(
        [topic, subject or "", version, roster_digest, cutoff, model],
        separators=(",", ":"),
    )
    return hashlib.sha256(raw.encode()).hexdigest()


def get_ai_explanation(
    key: str | None = None,
    *,
    topic: str | None = None,
    subject: str | None = None,
    version: str = "",
    roster_digest: str = "",
    cutoff: str = "",
    model: str = "",
) -> dict | None:
    """Look up a cached AI explanation by explicit key or composite fields."""
    cache_key = key or make_ai_key(
        topic or "", subject, version, roster_digest, cutoff, model
    )
    with connection() as db:
        row = db.execute(
            "SELECT payload, created_at FROM ai_explanations WHERE cache_key=?",
            (cache_key,),
        ).fetchone()
    if not row:
        return None
    data = json.loads(row["payload"])
    data.setdefault("updated", row["created_at"])
    return data


def save_ai_explanation(
    key: str | None = None,
    data: dict | None = None,
    *,
    topic: str = "",
    subject: str | None = None,
    version: str = "",
    roster_digest: str = "",
    cutoff: str = "",
    model: str = "",
    mode: str = "gemini",
    text: str = "",
    sentiment: str | None = None,
    sources: list | None = None,
    reported_teams: list | None = None,
) -> str:
    """Persist an AI explanation in SQLite and return its cache key."""
    payload = dict(data or {})
    eff_topic = topic or payload.get("topic") or ""
    eff_subject = (subject if subject is not None else payload.get("subject")) or ""
    eff_version = version or payload.get("version") or ""
    eff_digest = roster_digest or payload.get("roster_digest") or ""
    eff_cutoff = cutoff or payload.get("cutoff") or ""
    eff_model = model or payload.get("model") or ""
    eff_mode = payload.get("mode") or mode
    eff_text = payload.get("text") or text
    eff_sentiment = payload.get("sentiment", sentiment)
    eff_sources = payload.get("sources") if payload.get("sources") is not None else (sources or [])
    eff_teams = (
        payload.get("reported_teams")
        if payload.get("reported_teams") is not None
        else (reported_teams or [])
    )
    ts = payload.get("updated") or now()
    payload.setdefault("text", eff_text)
    payload.setdefault("mode", eff_mode)
    payload.setdefault("sources", eff_sources)
    payload.setdefault("updated", ts)
    cache_key = key or make_ai_key(
        eff_topic, eff_subject, eff_version, eff_digest, eff_cutoff, eff_model
    )
    with connection() as db:
        db.execute(
            """INSERT OR REPLACE INTO ai_explanations(
                cache_key, topic, subject, version, roster_digest, cutoff,
                model, mode, text, sentiment, sources, reported_teams, payload, created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                cache_key,
                eff_topic,
                eff_subject,
                eff_version,
                eff_digest,
                eff_cutoff,
                eff_model,
                eff_mode,
                eff_text,
                eff_sentiment,
                json.dumps(eff_sources),
                json.dumps(eff_teams),
                json.dumps(payload),
                ts,
            ),
        )
    return cache_key


def log_ai_usage(
    topic: str = "",
    subject: str | None = None,
    model: str = "",
    *,
    success: bool = True,
    cached: bool = False,
    key_slot: int | None = None,
    error: str | None = None,
    at: str | None = None,
) -> None:
    """Record an AI call or cache hit without storing secrets."""
    ts = at or now()
    day = ts[:10]
    with connection() as db:
        db.execute(
            """INSERT INTO ai_usage_log(
                at, day, topic, subject, model, key_slot, success, cached, error
            ) VALUES(?,?,?,?,?,?,?,?,?)""",
            (
                ts,
                day,
                topic,
                subject or "",
                model,
                key_slot,
                int(bool(success)),
                int(bool(cached)),
                error[:300] if error else None,
            ),
        )


def ai_usage_stats(day: str | None = None) -> dict:
    """Return daily and cumulative AI call counts for status reporting."""
    target_day = day or now()[:10]
    with connection() as db:
        today_live = db.execute(
            "SELECT COUNT(*) FROM ai_usage_log WHERE day=? AND cached=0",
            (target_day,),
        ).fetchone()[0]
        today_fail = db.execute(
            "SELECT COUNT(*) FROM ai_usage_log WHERE day=? AND cached=0 AND success=0",
            (target_day,),
        ).fetchone()[0]
        cached_today = db.execute(
            "SELECT COUNT(*) FROM ai_usage_log WHERE day=? AND cached=1",
            (target_day,),
        ).fetchone()[0]
        total_calls = db.execute(
            "SELECT COUNT(*) FROM ai_usage_log WHERE cached=0"
        ).fetchone()[0]
        total_failures = db.execute(
            "SELECT COUNT(*) FROM ai_usage_log WHERE cached=0 AND success=0"
        ).fetchone()[0]
        last_row = db.execute(
            "SELECT at FROM ai_usage_log WHERE cached=0 ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return {
        "today": int(today_live),
        "failures": int(today_fail),
        "last_call": last_row[0] if last_row else None,
        "cached_today": int(cached_today),
        "total_calls": int(total_calls),
        "total_failures": int(total_failures),
    }


def save_reviewed_import(
    kind: str,
    version: str,
    cutoff: str,
    rows: list[dict],
    *,
    digest_hex: str | None = None,
) -> dict:
    """Atomically store a validated reviewed import batch."""
    body = json.dumps(rows, sort_keys=True)
    sha = digest_hex or hashlib.sha256(body.encode()).hexdigest()
    ts = now()
    with connection() as db:
        db.execute(
            """INSERT OR REPLACE INTO reviewed_imports(
                kind, version, cutoff, count, digest, payload, imported_at
            ) VALUES(?,?,?,?,?,?,?)""",
            (kind, version, cutoff, len(rows), sha, body, ts),
        )
    return {
        "kind": kind,
        "version": version,
        "cutoff": cutoff,
        "count": len(rows),
        "digest": sha,
        "at": ts,
    }


def list_reviewed_imports(
    kind: str | None = None,
    *,
    include_rows: bool = False,
) -> list[dict]:
    """List reviewed imports ordered newest first."""
    cols = "id, kind, version, cutoff, count, digest, imported_at"
    if include_rows:
        cols += ", payload"
    with connection() as db:
        if kind:
            rows = db.execute(
                f"SELECT {cols} FROM reviewed_imports WHERE kind=? ORDER BY id DESC",
                (kind,),
            ).fetchall()
        else:
            rows = db.execute(
                f"SELECT {cols} FROM reviewed_imports ORDER BY id DESC"
            ).fetchall()
    out = []
    for r in rows:
        item = {
            "id": r["id"],
            "kind": r["kind"],
            "version": r["version"],
            "cutoff": r["cutoff"],
            "count": r["count"],
            "digest": r["digest"],
            "at": r["imported_at"],
        }
        if include_rows:
            item["rows"] = json.loads(r["payload"])
        out.append(item)
    return out


def save_coverage_report(version: str, cutoff: str, report: dict) -> str:
    """Persist a data coverage report snapshot and return its SHA-256 digest."""
    body = json.dumps(report, sort_keys=True)
    sha = hashlib.sha256(body.encode()).hexdigest()
    with connection() as db:
        db.execute(
            """INSERT OR REPLACE INTO data_coverage_reports(
                version, cutoff, digest, payload, generated_at
            ) VALUES(?,?,?,?,?)""",
            (version, cutoff, sha, body, now()),
        )
    return sha


def get_coverage_report(version: str, cutoff: str | None = None) -> dict | None:
    """Read the latest persisted data coverage report for a version."""
    with connection() as db:
        if cutoff:
            row = db.execute(
                "SELECT payload FROM data_coverage_reports WHERE version=? AND cutoff=? ORDER BY id DESC LIMIT 1",
                (version, cutoff),
            ).fetchone()
        else:
            row = db.execute(
                "SELECT payload FROM data_coverage_reports WHERE version=? ORDER BY id DESC LIMIT 1",
                (version,),
            ).fetchone()
    return json.loads(row[0]) if row else None


def initialize():
    migrate()
    with connection() as db:
        already_ready = ready(db)
    if not already_ready:
        publish(bundled(), bootstrap=True)
    seed_reference_data()


def rollback(version):
    with connection() as db:
        if not db.execute(
            "SELECT 1 FROM scouting_snapshots WHERE version=?", (version,)
        ).fetchone():
            raise ValueError("Snapshot not found")
        db.execute("UPDATE current SET version=? WHERE id=1", (version,))
        log(db, "Selected", version)


def digest(version):
    """Authorize a snapshot before looking up its cached aggregates."""
    with connection() as db:
        row = db.execute(
            "SELECT digest FROM scouting_snapshots WHERE version=?", (version,)
        ).fetchone()
        if not row:
            raise ValueError("Unknown pre-auction snapshot")
        return row[0]


def load(version):
    with connection() as db:
        row = db.execute(
            "SELECT payload FROM scouting_snapshots WHERE version=?", (version,)
        ).fetchone()
        if not row:
            raise ValueError("Snapshot not found")
        return Snapshot.model_validate_json(row[0]).model_dump(mode="json")


def catalog():
    with connection() as db:
        # Keep selection, sync history and version list on one read snapshot.
        db.execute("BEGIN")
        versions = [
            dict(r)
            for r in db.execute(
                "SELECT version,effective,digest,published FROM scouting_snapshots ORDER BY effective DESC,published DESC"
            )
        ]
        runs = [
            dict(r)
            for r in db.execute(
                """SELECT * FROM sync_runs
                   WHERE result='Failed' OR detail IN (SELECT version FROM scouting_snapshots)
                   ORDER BY id DESC LIMIT 10"""
            )
        ]
        current = db.execute(
            "SELECT version FROM current JOIN scouting_snapshots USING(version)"
        ).fetchone()[0]
        saves = [
            dict(r)
            for r in db.execute(
                "SELECT id,version,team,title,saved FROM scouting_scenarios ORDER BY id DESC LIMIT 100"
            )
        ]
    return {
        "current": current,
        "versions": versions,
        "runs": runs,
        "scenarios": saves,
        "history": history.manifest(),
    }


def _unique_keys(pairs):
    document = {}
    for key, value in pairs:
        if key in document:
            raise ValueError(f"Duplicate JSON field {key!r}")
        document[key] = value
    return document


def read_document(path: Path):
    with path.open("rb") as stream:
        raw = stream.read(4_000_001)
    if len(raw) > 4_000_000:
        raise ValueError("File exceeds 4 MB")
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_keys)


def import_file(path: Path):
    """Validate and log even truncated uploads, invalid encoding and parse errors."""
    try:
        doc = read_document(path)
    except (ValueError, OSError, RecursionError) as exc:
        with connection() as db:
            log(db, "Failed", str(exc))
        raise
    publish([doc])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["import", "rollback", "list", "export"])
    parser.add_argument("argument", nargs="?", default="")
    args = parser.parse_args()
    initialize()
    if args.action == "import":
        import_file(Path(args.argument))
    elif args.action == "rollback":
        rollback(args.argument)
    elif args.action == "export":
        print(json.dumps(load(args.argument or catalog()["current"]), indent=2))
        return
    print(json.dumps(catalog()["versions"], indent=2))


if __name__ == "__main__":
    main()
