"""Optional Gemini assistant with strict DB-fact validation, caching, and local fallback."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import httpx
import httpx2
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, Field, ValidationError

from . import history, store

ENV_FILE = store.ROOT / "backend" / ".env"
RULES_FILE = store.DATA / "planning-rules.json"
ANALYST_REF_FILE = store.DATA / "analyst_reference.json"
SQUAD_CHANGES_FILE = store.DATA / "squad_changes.json"

DEFAULT_MODEL = "gemini-3.5-flash-lite"
FALLBACK_MODELS = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-2.5-flash-lite")
DEFAULT_CAP = 25
MAX_KEYS_PER_CALL = 3
TIMEOUT_MS = 15000
TOPICS = ("need", "rules", "news", "pitch")
BLOCKED_HOSTS = frozenset({"x.com", "twitter.com", "instagram.com", "t.co"})

OFFICIAL_IPL_DOCUMENTS_URL = "https://www.iplt20.com/documents"
OFFICIAL_IPL_AUCTION_URL = "https://www.iplt20.com/auction/2027"
CRICSHEET_URL = "https://cricsheet.org/downloads/"
RULES_DISCLAIMER = "AI-summarized, verify against official source"

_KEY_NAMES = (
    "GEMINI_API_KEY1",
    "GEMINI_API_KEY",
    "GEMINI_API_KEY2",
    "GEMINI_FALLBACK_API_KEY",
)
_PLAYER_ID_RE = re.compile(r"\b([AR]\d{1,4})\b")
_PURSE_RE = re.compile(
    r"(?:remaining\s+purse|purse|budget)\s*(?:is|of|:|=)?\s*₹?\s*(\d+(?:\.\d+)?)\s*(lakh|l|cr|crore)?",
    re.IGNORECASE,
)
_RESERVE_RE = re.compile(
    r"(?:reserve(?:\s+price)?|base\s+price)\s*(?:is|of|:|=)?\s*₹?\s*(\d+(?:\.\d+)?)\s*(lakh|l|cr|crore)?",
    re.IGNORECASE,
)
_SR_RE = re.compile(
    r"(?:strike\s+rate|sr)\s*(?:is|of|:|=)?\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_ECON_RE = re.compile(
    r"(?:economy(?:\s+rate)?|econ)\s*(?:is|of|:|=)?\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_AVG_RE = re.compile(
    r"(?:batting\s+average|average)\s*(?:is|of|:|=)?\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_SECRET_RE = re.compile(r"AIza[0-9A-Za-z_-]{10,}")
_QUERY_KEY_RE = re.compile(r"([?&](?:key|api_key)=)[^&\s'\"]+", re.IGNORECASE)
_BEARER_RE = re.compile(r"(Bearer\s+)[^\s'\"]+", re.IGNORECASE)


class SourceRef(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    url: str = Field(min_length=8, max_length=500)
    date: str = Field(min_length=4, max_length=32)


class CitedFact(BaseModel):
    metric: str = Field(min_length=1, max_length=64)
    value: float
    unit: str = ""
    player_id: str | None = None


class AssistantPayload(BaseModel):
    text: str = Field(min_length=10, max_length=2500)
    sources: list[SourceRef] = Field(default_factory=list)
    mentioned_players: list[str] = Field(default_factory=list)
    cited_facts: list[CitedFact] = Field(default_factory=list)
    purse_lakh: int | None = None
    reserve_lakh: int | None = None
    squad_size: int | None = None
    overseas_count: int | None = None


class NewsPayload(AssistantPayload):
    sentiment: Literal["positive", "mixed", "negative"] = "mixed"
    reported_teams: list[str] = Field(default_factory=list)


class TeamBuzzItem(BaseModel):
    player_id: str = Field(min_length=1, max_length=24)
    sentiment: Literal["positive", "mixed", "negative"] = "mixed"
    note: str = Field(min_length=6, max_length=220)
    reported_teams: list[str] = Field(default_factory=list)


class TeamBuzzPayload(BaseModel):
    summary: str = Field(min_length=6, max_length=800)
    items: list[TeamBuzzItem] = Field(default_factory=list)
    sources: list[SourceRef] = Field(default_factory=list)


def _parse_env_file(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        if name:
            values[name] = value
    return values


def _setting(name: str, default: str = "") -> str:
    if name in os.environ:
        return os.environ[name].strip()
    return _parse_env_file(ENV_FILE).get(name, default).strip()


_KEY_NAME_RE = re.compile(r"^GEMINI_API_KEY(\d+)?$")


def _keys() -> list[str]:
    env_file_vals = _parse_env_file(ENV_FILE)
    combined = {**env_file_vals, **{k: v for k, v in os.environ.items() if k.startswith("GEMINI_")}}
    numbered: list[tuple[int, str]] = []
    for k in combined:
        m = _KEY_NAME_RE.match(k)
        if m:
            numbered.append((int(m.group(1) or 0), k))
    # Deterministic priority order: GEMINI_API_KEY1, GEMINI_API_KEY, GEMINI_API_KEY2..KEY99, fallback.
    numbered.sort(key=lambda item: (0 if item[0] == 1 else (1 if item[0] == 0 else 2), item[0]))
    names = [k for _, k in numbered] + ["GEMINI_FALLBACK_API_KEY"]
    seen: set[str] = set()
    ordered: list[str] = []
    for name in names:
        raw = os.environ[name] if name in os.environ else env_file_vals.get(name, "")
        val = raw.strip()
        if val and val not in seen:
            seen.add(val)
            ordered.append(val)
    return ordered


def _select_keys(keys: list[str]) -> list[tuple[int, str]]:
    """Use at most MAX_KEYS_PER_CALL keys per call, spreading calls across healthy configured keys."""
    if len(keys) <= MAX_KEYS_PER_CALL:
        return [(idx + 1, k) for idx, k in enumerate(keys)]
    offset = _usage_stats()["today"] % len(keys)
    rotated = [(idx + 1, keys[idx]) for idx in range(offset, len(keys))] + [
        (idx + 1, keys[idx]) for idx in range(offset)
    ]
    return rotated[:MAX_KEYS_PER_CALL]


def _model() -> str:
    return _setting("GEMINI_MODEL", DEFAULT_MODEL) or DEFAULT_MODEL


def _daily_cap() -> int:
    raw = _setting("GEMINI_DAILY_CAP", str(DEFAULT_CAP))
    try:
        cap = int(raw)
    except ValueError:
        return DEFAULT_CAP
    return max(0, cap)


def _redact(text: str, keys: list[str] | None = None) -> str:
    cleaned = text
    for secret in keys or []:
        if secret:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    cleaned = _SECRET_RE.sub("[REDACTED]", cleaned)
    cleaned = _QUERY_KEY_RE.sub(r"\1[REDACTED]", cleaned)
    cleaned = _BEARER_RE.sub(r"\1[REDACTED]", cleaned)
    return cleaned


def _today_iso() -> str:
    return datetime.now(UTC).date().isoformat()


def _cache_key(
    *,
    topic: str,
    subject: str,
    version: str,
    roster_digest: str,
    cutoff: str,
    model: str,
) -> str:
    return store.make_ai_key(
        topic,
        subject=subject,
        version=version,
        roster_digest=roster_digest,
        cutoff=cutoff,
        model=model,
    )


def _cache_get(
    key: str,
    *,
    topic: str,
    subject: str,
    version: str,
    roster_digest: str,
    cutoff: str,
    model: str,
) -> dict[str, Any] | None:
    return store.get_ai_explanation(
        key=key,
        topic=topic,
        subject=subject,
        version=version,
        roster_digest=roster_digest,
        cutoff=cutoff,
        model=model,
    )


def _cache_put(
    key: str,
    *,
    topic: str,
    subject: str,
    version: str,
    roster_digest: str,
    cutoff: str,
    model: str,
    payload: dict[str, Any],
) -> None:
    store.save_ai_explanation(
        key=key,
        data=payload,
        topic=topic,
        subject=subject,
        version=version,
        roster_digest=roster_digest,
        cutoff=cutoff,
        model=model,
    )


def _log_usage(
    *,
    topic: str,
    subject: str,
    model: str,
    key_slot: int,
    success: bool,
    detail: str,
    cached: bool = False,
) -> None:
    safe_detail = None if success else _redact(detail, _keys())[:280]
    store.log_ai_usage(
        topic=topic,
        subject=subject,
        model=model,
        success=success,
        cached=cached,
        key_slot=key_slot,
        error=safe_detail,
    )


def _usage_stats() -> dict[str, Any]:
    raw = store.ai_usage_stats(_today_iso())
    return {
        "today": int(raw.get("today", 0)),
        "failures": int(raw.get("failures", 0)),
        "last_call": raw.get("last_call"),
    }


def status() -> dict[str, Any]:
    """Return runtime Gemini configuration and usage stats without exposing keys."""
    keys = _keys()
    cap = _daily_cap()
    usage = _usage_stats()
    ready = len(keys) > 0 and cap > 0 and usage["today"] < cap
    return {
        "keys": len(keys),
        "model": _model(),
        "last_call": usage["last_call"],
        "today": usage["today"],
        "failures": usage["failures"],
        "cap": cap,
        "mode": "ready" if ready else "local",
    }


def _load_rules() -> dict[str, Any]:
    return json.loads(RULES_FILE.read_text(encoding="utf-8"))


_API_ERRORS = (
    genai_errors.APIError,
    httpx.HTTPError,
    httpx2.HTTPError,
    TimeoutError,
    ConnectionError,
    OSError,
    RuntimeError,
    ValueError,
)
_PARSE_ERRORS = (
    json.JSONDecodeError,
    ValidationError,
    TypeError,
    ValueError,
    KeyError,
)
_STORE_ERRORS = (
    sqlite3.Error,
    json.JSONDecodeError,
    ValueError,
    KeyError,
    TypeError,
)


def _load_analyst_refs() -> list[dict[str, Any]]:
    if hasattr(store, "load_analyst_reference"):
        try:
            rows = store.load_analyst_reference()
            if rows:
                return rows
        except _STORE_ERRORS:
            return _read_json_file(ANALYST_REF_FILE, [])
    return _read_json_file(ANALYST_REF_FILE, [])


def _read_json_file(path: Path, default: Any) -> Any:
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def _load_squad_changes() -> list[dict[str, Any]]:
    if hasattr(store, "load_squad_changes"):
        try:
            rows = store.load_squad_changes()
            if rows:
                return rows
        except _STORE_ERRORS:
            return _read_json_file(SQUAD_CHANGES_FILE, [])
    return _read_json_file(SQUAD_CHANGES_FILE, [])


def _load_reviewed_news(cutoff: str | None = None) -> list[dict[str, Any]]:
    try:
        imports = store.list_reviewed_imports(kind="news", include_rows=True)
    except _STORE_ERRORS:
        return []
    rows: list[dict[str, Any]] = []
    for batch in imports:
        if cutoff and str(batch.get("cutoff") or "") > cutoff:
            continue
        for item in batch.get("rows") or []:
            if not isinstance(item, dict):
                continue
            item_date = str(item.get("date") or "")
            if cutoff and item_date and item_date > cutoff:
                continue
            rows.append(item)
    return rows


def _is_blocked_host(host: str | None) -> bool:
    if not host:
        return True
    clean = host.lower().rstrip(".").split(":")[0]
    if clean in {"localhost", "127.0.0.1"}:
        return True
    return any(clean == dom or clean.endswith("." + dom) for dom in BLOCKED_HOSTS)


def _parse_iso_date(raw: str) -> str | None:
    text = raw.strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _valid_source(raw: Any, cutoff: str) -> dict[str, str] | None:
    if isinstance(raw, BaseModel):
        raw = raw.model_dump()
    if not isinstance(raw, dict):
        return None
    url = str(raw.get("url") or "").strip()
    title = str(raw.get("title") or "").strip()
    date_str = str(raw.get("date") or "").strip()
    if not url or not title or any(ch.isspace() for ch in url):
        return None
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    host = parsed.hostname or ""
    if "." not in host or _is_blocked_host(host):
        return None
    iso = _parse_iso_date(date_str)
    if iso and iso > cutoff:
        return None
    return {
        "title": title[:160],
        "url": url,
        "date": iso or date_str[:32] or cutoff,
    }


def _filter_sources(sources: list[Any], cutoff: str) -> list[dict[str, str]]:
    seen: set[tuple[str, str]] = set()
    cleaned: list[dict[str, str]] = []
    for item in sources:
        valid = _valid_source(item, cutoff)
        if not valid:
            continue
        key = (valid["url"], valid["title"])
        if key not in seen:
            seen.add(key)
            cleaned.append(valid)
    return cleaned


def _compute_roster_digest(
    version_digest: str,
    team_code: str,
    plan_dict: dict[str, Any],
) -> str:
    payload = {
        "snapshot": version_digest,
        "team": team_code,
        "bids": sorted(
            (b.get("id"), b.get("amount")) for b in (plan_dict.get("bids") or [])
        ),
        "excluded": sorted(plan_dict.get("excluded") or []),
        "locked": sorted(plan_dict.get("locked") or []),
        "tactical": sorted(
            (str(k), str(v)) for k, v in (plan_dict.get("tactical") or {}).items()
        ),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def _normalize_plan(plan: Any) -> dict[str, Any]:
    if isinstance(plan, BaseModel):
        return plan.model_dump(mode="json")
    if isinstance(plan, dict):
        return dict(plan)
    raise ValueError("Invalid plan payload")


def _extract_player_numbers(player: dict[str, Any]) -> dict[str, list[float]]:
    """Collect all valid stored stats across windows and phases for contradiction checks."""
    buckets: dict[str, list[float]] = {
        "strike_rate": [],
        "economy": [],
        "average": [],
        "runs": [],
        "wickets": [],
        "matches": [],
        "innings": [],
    }
    for block_name in ("stats", "career_stats"):
        block = player.get(block_name)
        if not isinstance(block, dict):
            continue
        for key, target_list in buckets.items():
            val = block.get(key)
            if isinstance(val, (int, float)):
                target_list.append(float(val))
        phases = block.get("phases") or {}
        if isinstance(phases, dict):
            for ph in phases.values():
                if not isinstance(ph, dict):
                    continue
                for key in ("strike_rate", "economy", "average", "runs", "wickets"):
                    val = ph.get(key)
                    if isinstance(val, (int, float)):
                        buckets[key].append(float(val))
    return buckets


def _build_context(
    plan: Any,
    topic: str,
    subject: str | None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if topic not in TOPICS:
        raise ValueError(f"Unsupported topic {topic!r}")
    plan_dict = _normalize_plan(plan)
    version = str(plan_dict.get("version") or store.BASELINE)
    team_code = str(plan_dict.get("team") or "")

    snap = store.load(version)
    version_digest = store.digest(version)
    cutoff = snap["effective"]
    teams_by_code = {t["code"]: t for t in snap["teams"]}
    if team_code not in teams_by_code:
        raise ValueError("Choose a known franchise")
    team_meta = teams_by_code[team_code]

    ctx_in = context or {}
    players_list = ctx_in.get("players") or snap["players"]
    players_by_id = {p["id"]: p for p in players_list}
    players_by_name = {p["name"].casefold(): p for p in players_list}

    bids = plan_dict.get("bids") or []
    spent = sum(int(b["amount"]) for b in bids if isinstance(b.get("amount"), int))
    bought_ids = {b["id"] for b in bids if isinstance(b.get("id"), str)}
    bought_overseas = sum(
        1 for pid in bought_ids if (players_by_id.get(pid) or {}).get("overseas")
    )

    squad_members = [
        p for p in players_list if p.get("team") == team_code or p["id"] in bought_ids
    ]
    purse = max(0, int(team_meta["purse"]) - spent)
    squad_size = len(squad_members)
    overseas_count = int(team_meta["overseas"]) + bought_overseas

    report = ctx_in.get("report")
    roster_digest = (
        (report or {}).get("roster_digest")
        or ctx_in.get("roster_digest")
        or _compute_roster_digest(version_digest, team_code, plan_dict)
    )

    squad_changes = [
        row
        for row in _load_squad_changes()
        if str(row.get("effective") or cutoff) <= cutoff
    ]
    known_ids = set(players_by_id.keys())
    known_names = set(players_by_name.keys())
    for row in squad_changes:
        if row.get("player_id"):
            known_ids.add(str(row["player_id"]))
        if row.get("player_name"):
            known_names.add(str(row["player_name"]).casefold())

    subject_player: dict[str, Any] | None = None
    if topic == "news" and subject:
        subject_player = players_by_id.get(subject) or players_by_name.get(
            subject.casefold()
        )
        if subject_player is None:
            raise ValueError("Unknown player for news lookup")
        if subject_player.get("stats") is None and subject_player.get("cricsheet"):
            # Hydrate stats when called standalone without precomputed context.
            from .forecast import assess

            assessed = assess(
                [subject_player],
                cutoff,
                plan_dict.get("competition", "ALL"),
                plan_dict.get("window", "recent"),
            )["players"]
            if assessed:
                subject_player = assessed[0]
                careers = assess([subject_player], cutoff, "ALL", "career")["players"]
                if careers:
                    subject_player["career_stats"] = careers[0].get("stats")

    pitch = str(plan_dict.get("pitch") or "neutral")
    strategy = str(plan_dict.get("strategy") or "balanced")
    if topic == "rules":
        subject_key = subject or "ipl-2025-27"
    elif topic == "pitch":
        subject_key = f"{team_code}:{pitch}:{strategy}" + (
            f":{subject}" if subject else ""
        )
    elif topic == "need":
        subject_key = f"{team_code}:{subject}" if subject else team_code
    else:
        subject_key = subject or team_code

    manifest = history.manifest()
    official_sources: list[dict[str, str]] = []
    for src in snap["sources"].values():
        cleaned = _valid_source(src, cutoff)
        if cleaned:
            official_sources.append(cleaned)
    for src in manifest.get("sources") or []:
        url = str(src.get("url") or "")
        if url.startswith("http"):
            cleaned = _valid_source(
                {
                    "title": f"Cricsheet archive ({manifest['version']})",
                    "url": CRICSHEET_URL,
                    "date": manifest.get("cutoff") or cutoff,
                },
                cutoff,
            )
            if cleaned:
                official_sources.append(cleaned)
                break
    if not official_sources:
        official_sources.append(
            {
                "title": "IPL Official Documents",
                "url": OFFICIAL_IPL_DOCUMENTS_URL,
                "date": cutoff,
            }
        )
    official_sources = _filter_sources(official_sources, cutoff)

    return {
        "topic": topic,
        "subject": subject,
        "subject_key": subject_key,
        "version": version,
        "cutoff": cutoff,
        "roster_digest": roster_digest,
        "team_code": team_code,
        "team_name": team_meta["name"],
        "purse": purse,
        "squad_size": squad_size,
        "overseas_count": overseas_count,
        "open_slots": max(0, 25 - squad_size),
        "open_overseas": max(0, 8 - overseas_count),
        "pitch": pitch,
        "strategy": strategy,
        "rules_cfg": _load_rules(),
        "analyst_refs": _load_analyst_refs(),
        "team_analyst_ref": next(
            (r for r in _load_analyst_refs() if r.get("team") == team_code),
            None,
        ),
        "squad_changes": [r for r in squad_changes if r.get("team") == team_code],
        "squad_members": squad_members,
        "players_by_id": players_by_id,
        "known_ids": known_ids,
        "known_names": known_names,
        "subject_player": subject_player,
        "report": report,
        "reviewed_news": _load_reviewed_news(cutoff),
        "official_sources": official_sources,
        "manifest": manifest,
    }


def _to_lakh(amount_str: str, unit_str: str | None) -> float:
    val = float(amount_str)
    if unit_str and unit_str.lower().startswith("cr"):
        return val * 100.0
    return val


def _validate_payload(
    raw: dict[str, Any],
    ctx: dict[str, Any],
) -> dict[str, Any]:
    topic = ctx["topic"]
    cutoff = ctx["cutoff"]
    text = str(raw.get("text") or "").strip()
    if len(text) < 10:
        raise ValueError("Assistant returned empty explanation")

    sources = _filter_sources(list(raw.get("sources") or []), cutoff)
    if not sources:
        raise ValueError("Claim rejected: missing valid non-social HTTP(S) source URL")

    for name_or_id in raw.get("mentioned_players") or []:
        token = str(name_or_id).strip()
        if not token:
            continue
        if token not in ctx["known_ids"] and token.casefold() not in ctx["known_names"]:
            raise ValueError(f"Claim rejected: non-DB player identity {token!r}")

    for pid in _PLAYER_ID_RE.findall(text):
        if pid not in ctx["known_ids"]:
            raise ValueError(f"Claim rejected: non-DB player ID {pid}")

    if topic != "rules":
        purse_lakh = raw.get("purse_lakh")
        if purse_lakh is not None and int(purse_lakh) != ctx["purse"]:
            raise ValueError("Claim rejected: purse contradicts stored DB value")

        squad_size = raw.get("squad_size")
        if squad_size is not None and int(squad_size) != ctx["squad_size"]:
            raise ValueError("Claim rejected: squad size contradicts stored DB value")

        overseas_count = raw.get("overseas_count")
        if overseas_count is not None and int(overseas_count) != ctx["overseas_count"]:
            raise ValueError("Claim rejected: overseas count contradicts stored DB value")
    else:
        rules_cfg = ctx["rules_cfg"]
        squad_size = raw.get("squad_size")
        if squad_size is not None and not (
            rules_cfg["minimum_squad"] <= int(squad_size) <= rules_cfg["squad_limit"]
        ):
            raise ValueError("Claim rejected: rule squad size contradicts IPL bounds")
        overseas_count = raw.get("overseas_count")
        if overseas_count is not None and int(overseas_count) not in (
            rules_cfg["overseas_limit"],
            rules_cfg["xi_overseas"],
        ):
            raise ValueError("Claim rejected: rule overseas limit contradicts IPL bounds")

    subject_player = ctx.get("subject_player")
    reserve_lakh = raw.get("reserve_lakh")
    if (
        reserve_lakh is not None
        and subject_player is not None
        and subject_player.get("base") is not None
        and int(reserve_lakh) != int(subject_player["base"])
    ):
        raise ValueError("Claim rejected: reserve price contradicts stored DB value")

    subject_numbers = (
        _extract_player_numbers(subject_player) if subject_player else {}
    )
    for fact in raw.get("cited_facts") or []:
        fdict = fact.model_dump() if isinstance(fact, BaseModel) else dict(fact)
        pid = fdict.get("player_id")
        if pid and pid not in ctx["known_ids"]:
            raise ValueError(f"Claim rejected: non-DB player ID in cited_facts {pid}")
        metric = str(fdict.get("metric") or "").lower().replace(" ", "_")
        val = float(fdict["value"])
        if metric in ("purse", "purse_lakh") and abs(val - ctx["purse"]) > 1.0:
            raise ValueError("Claim rejected: cited purse contradicts DB")
        if (
            metric in ("reserve", "reserve_lakh", "base")
            and subject_player
            and subject_player.get("base") is not None
            and abs(val - float(subject_player["base"])) > 1.0
        ):
            raise ValueError("Claim rejected: cited reserve contradicts DB")
        if metric in subject_numbers:
            stored = subject_numbers[metric]
            tol = 1.5 if metric in ("strike_rate", "average") else (0.35 if metric == "economy" else 0.5)
            if not stored or all(abs(val - ref) > tol for ref in stored):
                raise ValueError(f"Claim rejected: cited {metric} contradicts DB")

    if topic in ("need", "pitch", "news"):
        for amt, unit in _PURSE_RE.findall(text):
            claimed = _to_lakh(amt, unit)
            if abs(claimed - ctx["purse"]) > 1.5:
                raise ValueError("Claim rejected: text purse contradicts DB")

    if subject_player and subject_player.get("base") is not None:
        base = float(subject_player["base"])
        for amt, unit in _RESERVE_RE.findall(text):
            claimed = _to_lakh(amt, unit)
            if abs(claimed - base) > 1.5:
                raise ValueError("Claim rejected: text reserve contradicts DB")

    if subject_player:
        for pattern, metric, tol in (
            (_SR_RE, "strike_rate", 1.5),
            (_ECON_RE, "economy", 0.35),
            (_AVG_RE, "average", 1.5),
        ):
            for match in pattern.findall(text):
                claimed = float(match)
                stored = subject_numbers.get(metric) or []
                if not stored or all(abs(claimed - ref) > tol for ref in stored):
                    raise ValueError(f"Claim rejected: text {metric} contradicts DB")

    if topic == "rules":
        rules_cfg = ctx["rules_cfg"]
        if re.search(r"\b(?:max(?:imum)?\s+)?([5-9]|1[0-9])\s+overseas\s+in\s+(?:playing\s+)?xi\b", text, re.IGNORECASE):
            raise ValueError("Claim rejected: overseas XI limit contradicts IPL rules")
        if re.search(rf"\b(?:max(?:imum)?\s+squad\s+(?:size|limit)\s+(?:of|is)\s+)((?!{rules_cfg['squad_limit']}\b)\d+)\b", text, re.IGNORECASE):
            raise ValueError("Claim rejected: squad limit contradicts IPL rules")

    out: dict[str, Any] = {
        "text": text,
        "sources": sources,
        "mode": "gemini",
        "updated": store.now(),
    }
    if topic == "rules":
        out["note"] = RULES_DISCLAIMER
    if topic == "news":
        sentiment = str(raw.get("sentiment") or "mixed").lower()
        if sentiment not in ("positive", "mixed", "negative"):
            raise ValueError("Claim rejected: invalid news sentiment")
        reported_teams: list[str] = []
        for code in raw.get("reported_teams") or []:
            norm = str(code).strip().upper()
            if norm not in store.CODES:
                raise ValueError(f"Claim rejected: unknown team code {code!r}")
            if norm not in reported_teams:
                reported_teams.append(norm)
        out["sentiment"] = sentiment
        out["reported_teams"] = reported_teams
    return out


def _prompt_for(ctx: dict[str, Any]) -> tuple[str, str, bool]:
    """Return (system_instruction, user_prompt, use_google_search)."""
    topic = ctx["topic"]
    cutoff = ctx["cutoff"]
    rules_cfg = ctx["rules_cfg"]
    common_guard = (
        f"You are CricIntel's cricket analyst assistant. Use facts only through {cutoff}. "
        "Never cite x.com, twitter.com, or instagram.com URLs. "
        "Every factual number (purse in integer lakh, reserve in integer lakh, squad counts, stats) "
        "must match the provided database facts exactly. Return valid JSON matching the schema."
    )

    if topic == "rules":
        sys_inst = common_guard + " Summarize IPL 2025-27 cycle auction and squad regulations concisely."
        prompt = json.dumps(
            {
                "task": "Summarize IPL 2025-27 squad, overseas, Impact Player, retention/RTM, and purse rules.",
                "cutoff": cutoff,
                "rules": {
                    "squad_size_min": rules_cfg["minimum_squad"],
                    "squad_size_max": rules_cfg["squad_limit"],
                    "squad_overseas_max": rules_cfg["overseas_limit"],
                    "xi_overseas_max": rules_cfg["xi_overseas"],
                    "impact_player": "Continues for IPL 2025-27 with ₹7.5L match fee per game",
                    "retentions_rtm": "Up to 6 retentions/RTM across the 2025-27 cycle",
                    "minimum_reserve_lakh": rules_cfg["minimum_reserve"],
                },
                "official_sources": ctx["official_sources"],
            },
            indent=2,
        )
        return sys_inst, prompt, True

    if topic == "pitch":
        pace_n = sum(
            1
            for p in ctx["squad_members"]
            if p.get("role") in ("bowler", "allrounder")
            and "pace" in (p.get("style") or p.get("department") or "").lower()
        )
        spin_n = sum(
            1
            for p in ctx["squad_members"]
            if p.get("role") in ("bowler", "allrounder")
            and any(k in (p.get("style") or p.get("department") or "").lower() for k in ("spin", "orthodox", "break", "wrist"))
        )
        sys_inst = (
            common_guard
            + " Provide qualitative pitch and tactical notes for the selected condition. "
            "Do NOT invent ground average scores not present in the DB payload."
        )
        prompt = json.dumps(
            {
                "task": f"Explain {ctx['pitch']} condition and {ctx['strategy']} strategy for {ctx['team_name']}.",
                "cutoff": cutoff,
                "team": ctx["team_code"],
                "purse_lakh": ctx["purse"],
                "squad_size": ctx["squad_size"],
                "overseas_count": ctx["overseas_count"],
                "pitch_setting": ctx["pitch"],
                "strategy": ctx["strategy"],
                "phase_overs": rules_cfg["phase_overs"],
                "squad_pace_options": pace_n,
                "squad_spin_options": spin_n,
                "official_sources": ctx["official_sources"],
            },
            indent=2,
        )
        return sys_inst, prompt, True

    if topic == "news":
        sp = ctx.get("subject_player")
        reviewed = [
            r
            for r in ctx["reviewed_news"]
            if sp and (r.get("player_id") == sp["id"] or r.get("player_name") == sp["name"])
        ]
        sys_inst = (
            common_guard
            + " Summarize pre-cutoff expert and news reports for the candidate. "
            "Set sentiment to positive, mixed, or negative, and reported_teams to IPL 3-letter codes only."
        )
        prompt = json.dumps(
            {
                "task": f"Summarize pre-auction ({cutoff}) expert and cricket news view.",
                "cutoff": cutoff,
                "team_context": ctx["team_code"],
                "purse_lakh": ctx["purse"],
                "player": {
                    "id": sp["id"],
                    "name": sp["name"],
                    "role": sp["role"],
                    "country": sp.get("country"),
                    "overseas": sp.get("overseas"),
                    "base_lakh": sp.get("base"),
                    "stats": {
                        k: (sp.get("stats") or {}).get(k)
                        for k in ("matches", "innings", "runs", "strike_rate", "wickets", "economy")
                    }
                    if sp and sp.get("stats")
                    else None,
                }
                if sp
                else None,
                "reviewed_news_rows": reviewed[:5],
                "official_sources": ctx["official_sources"],
            },
            indent=2,
        )
        return sys_inst, prompt, True

    # topic == "need": strictly grounded in computed team facts + AnalystReference style
    examples = []
    for ref in ctx["analyst_refs"][:3]:
        examples.append(
            {
                "weaknesses": ref.get("weaknesses"),
                "notes": ref.get("notes"),
                "sample_needs": [n.get("label") for n in (ref.get("needs") or [])[:2]],
            }
        )
    report = ctx.get("report") or {}
    needs = report.get("needs") or []
    matched_need = next(
        (n for n in needs if ctx["subject"] in (n.get("id"), n.get("role"))),
        needs[0] if needs else None,
    )
    recs = report.get("recommendations") or []
    if matched_need:
        cand_ids = set(matched_need.get("candidates") or [])
        matched_recs = [r for r in recs if r.get("id") in cand_ids or matched_need.get("id") in (r.get("needs") or [])]
    else:
        matched_recs = recs[:3]
    sys_inst = (
        common_guard
        + " Write a short, role-specific analyst explanation matching the crisp style of the reference examples, "
        "naming any lost or protected player from the facts. Use ONLY the provided DB facts and official citations."
    )
    prompt = json.dumps(
        {
            "style_examples": examples,
            "team": ctx["team_code"],
            "team_name": ctx["team_name"],
            "cutoff": cutoff,
            "purse_lakh": ctx["purse"],
            "squad_size": ctx["squad_size"],
            "open_slots": ctx["open_slots"],
            "open_overseas": ctx["open_overseas"],
            "overseas_count": ctx["overseas_count"],
            "need": matched_need,
            "squad_changes": ctx["squad_changes"],
            "recommendations": matched_recs[:3],
            "official_sources": ctx["official_sources"],
        },
        indent=2,
    )
    return sys_inst, prompt, False


def _local_explanation(
    ctx: dict[str, Any],
    *,
    fallback: bool = False,
    reason: str | None = None,
) -> dict[str, Any]:
    topic = ctx["topic"]
    cutoff = ctx["cutoff"]
    rules_cfg = ctx["rules_cfg"]
    mode = "local (fallback)" if fallback else "local"
    now_iso = store.now()
    sources = list(ctx["official_sources"])

    if topic == "rules":
        text = (
            f"IPL 2025–27 regulations allow a squad of {rules_cfg['minimum_squad']}–{rules_cfg['squad_limit']} "
            f"players with at most {rules_cfg['overseas_limit']} overseas members in the squad and "
            f"{rules_cfg['xi_overseas']} in the Playing XI. The Impact Player rule continues through 2025–27 "
            "(₹7.5L match fee per game) alongside up to 6 retentions/RTM across the cycle. All auction bids "
            f"must be integer lakh at or above the player's reserve (minimum ₹{rules_cfg['minimum_reserve']} lakh) "
            "without exceeding remaining franchise purse."
        )
        out = {
            "text": text,
            "sources": sources,
            "mode": mode,
            "updated": now_iso,
            "note": "Local rule summary from planning-rules.json and reviewed IPL documents.",
        }
        if reason:
            out["fallback_reason"] = reason
        return out

    if topic == "pitch":
        pace_n = sum(
            1
            for p in ctx["squad_members"]
            if p.get("role") in ("bowler", "allrounder")
            and "pace" in (p.get("style") or p.get("department") or "").lower()
        )
        spin_n = sum(
            1
            for p in ctx["squad_members"]
            if p.get("role") in ("bowler", "allrounder")
            and any(k in (p.get("style") or p.get("department") or "").lower() for k in ("spin", "orthodox", "break", "wrist"))
        )
        overs = rules_cfg["phase_overs"]
        pitch_desc = {
            "neutral": "Neutral surface keeps balanced role weights across pace and spin.",
            "spin": "Spin condition weights spin bowling options higher across middle overs.",
            "pace": "Pace condition weights pace bowling options higher across powerplay and death.",
            "flat": "Flat batting deck gives a slight weighting edge to specialist batting roles.",
        }.get(ctx["pitch"], f"Condition {ctx['pitch']} applied.")
        text = (
            f"{ctx['team_name']} ({ctx['team_code']}) is evaluated under '{ctx['pitch']}' conditions and "
            f"'{ctx['strategy']}' strategy through {cutoff}. {pitch_desc} "
            f"The 20-over allocation enforces {overs['powerplay']} powerplay, {overs['middle']} middle, and "
            f"{overs['death']} death overs (max {rules_cfg['max_overs']} overs per bowler); the current squad "
            f"has {pace_n} pace and {spin_n} spin bowling options. Ground-specific venue run averages are not "
            "bundled in the Cricsheet aggregate archive."
        )
        out = {"text": text, "sources": sources, "mode": mode, "updated": now_iso}
        if reason:
            out["fallback_reason"] = reason
        return out

    if topic == "news":
        sp = ctx.get("subject_player")
        reviewed = [
            r
            for r in ctx["reviewed_news"]
            if sp and (r.get("player_id") == sp["id"] or r.get("player_name") == sp["name"])
        ]
        if sp:
            reserve_txt = (
                f"₹{sp['base']} lakh reserve" if sp.get("base") else "unlisted reserve"
            )
            stats = sp.get("stats")
            stat_txt = (
                f" Archive record: {stats['matches']} matches, {stats.get('runs', 0)} runs"
                + (f" ({stats['strike_rate']:.1f} SR)" if stats.get("strike_rate") else "")
                + (f", {stats.get('wickets', 0)} wickets" if stats.get("wickets") else "")
                + (f" ({stats['economy']:.2f} econ)" if stats.get("economy") else "")
                + "."
                if stats
                else " No Cricsheet T20 appearances recorded in this window."
            )
            if reviewed:
                notes = " ".join(str(r.get("text") or "") for r in reviewed[:2]).strip()
                teams = sorted(
                    {
                        str(r["team"]).upper()
                        for r in reviewed
                        if r.get("team") and str(r["team"]).upper() in store.CODES
                    }
                )
                sentiments = {str(r.get("sentiment") or "mixed").lower() for r in reviewed}
                sentiment = next(iter(sentiments)) if len(sentiments) == 1 else "mixed"
                if sentiment not in ("positive", "mixed", "negative"):
                    sentiment = "mixed"
                reviewed_sources = _filter_sources(
                    [
                        {
                            "title": r.get("source") or "Reviewed news note",
                            "url": r.get("url") or "",
                            "date": r.get("date") or cutoff,
                        }
                        for r in reviewed
                    ],
                    cutoff,
                )
                if reviewed_sources:
                    sources = reviewed_sources + sources
                text = f"{sp['name']} ({sp['role']}, {reserve_txt}). {notes}{stat_txt}"
            else:
                teams = []
                sentiment = "mixed"
                text = (
                    f"{sp['name']} ({sp['role']}, {'overseas' if sp.get('overseas') else 'domestic'}, "
                    f"{reserve_txt}). No reviewed pre-cutoff external news rows imported.{stat_txt}"
                )
        else:
            teams = []
            sentiment = "mixed"
            text = f"No individual candidate selected for {ctx['team_name']} pre-cutoff news summary."
        out = {
            "text": text,
            "sources": sources,
            "mode": mode,
            "updated": now_iso,
            "sentiment": sentiment,
            "reported_teams": teams,
        }
        if reason:
            out["fallback_reason"] = reason
        return out

    # topic == "need"
    report = ctx.get("report") or {}
    needs = report.get("needs") or []
    matched = next(
        (n for n in needs if ctx["subject"] in (n.get("id"), n.get("role"))),
        needs[0] if needs else None,
    )
    recs = report.get("recommendations") or []
    if matched:
        cand_ids = set(matched.get("candidates") or [])
        top_recs = [
            r
            for r in recs
            if r.get("id") in cand_ids or matched.get("id") in (r.get("needs") or [])
        ][:3]
        protected_id = matched.get("player")
        protected_name = (
            (ctx["players_by_id"].get(protected_id) or {}).get("name")
            if protected_id
            else None
        )
        target_clause = f" for {protected_name}" if protected_name else ""
        rec_clause = (
            " Top fits: "
            + ", ".join(f"{r['name']} (₹{r['reserve']}L, {r['confidence']})" for r in top_recs)
            + "."
            if top_recs
            else " No eligible shortlisted candidate passes role evidence and walk-away checks."
        )
        text = (
            f"{ctx['team_code']} priority need ({matched.get('rule', 'role')}): "
            f"{matched.get('role', 'role')}{target_clause} — {matched.get('reason', '').rstrip('.')}. "
            f"Purse ₹{ctx['purse']}L across {ctx['open_slots']} open slots "
            f"({ctx['open_overseas']} overseas).{rec_clause}"
        )
    else:
        ref = ctx.get("team_analyst_ref") or {}
        weak = ref.get("weaknesses") or "Squad cover check"
        notes = ref.get("notes") or ""
        text = (
            f"{ctx['team_code']} ({ctx['team_name']}): {weak}. {notes} "
            f"Purse ₹{ctx['purse']}L, {ctx['open_slots']} open slots, {ctx['open_overseas']} overseas places."
        ).strip()
    out = {"text": text, "sources": sources, "mode": mode, "updated": now_iso}
    if reason:
        out["fallback_reason"] = reason
    return out


def _extract_grounding_sources(response: Any, cutoff: str) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    candidates = getattr(response, "candidates", None) or []
    for cand in candidates:
        gm = getattr(cand, "grounding_metadata", None)
        if not gm:
            continue
        chunks = getattr(gm, "grounding_chunks", None) or []
        for chunk in chunks:
            web = getattr(chunk, "web", None)
            if not web:
                continue
            uri = getattr(web, "uri", None)
            title = getattr(web, "title", None) or "Search source"
            if uri:
                found.append({"title": title, "url": uri, "date": cutoff})
    return _filter_sources(found, cutoff)


def _parse_response(response: Any) -> dict[str, Any]:
    parsed = getattr(response, "parsed", None)
    if parsed is not None:
        if isinstance(parsed, BaseModel):
            return parsed.model_dump()
        if isinstance(parsed, dict):
            return dict(parsed)
    text = getattr(response, "text", None)
    if not text or not isinstance(text, str):
        raise ValueError("Empty response text from model")
    data = json.loads(text)
    if not isinstance(data, dict):
        raise TypeError("Model JSON root must be an object")
    return data


def _generate_with_model_fallback(
    client: Any,
    *,
    primary_model: str,
    contents: str,
    config: types.GenerateContentConfig,
) -> tuple[Any, str]:
    """Call Gemini generate_content and recover only when an active model ID returns 404 NOT_FOUND."""
    candidates = [primary_model]
    for fb in FALLBACK_MODELS:
        if fb not in candidates:
            candidates.append(fb)
    for m_idx, candidate_model in enumerate(candidates):
        try:
            resp = client.models.generate_content(
                model=candidate_model,
                contents=contents,
                config=config,
            )
            return resp, candidate_model
        except _API_ERRORS as exc:
            msg = str(exc).lower()
            is_model_404 = ("404" in msg or "not_found" in msg or "not found" in msg) and m_idx < len(candidates) - 1
            if not is_model_404:
                raise
    raise RuntimeError("No candidate Gemini model succeeded")


def explain(
    plan: Any,
    topic: str,
    subject: str | None = None,
    *,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a cached, validated Gemini explanation or deterministic local explanation."""
    ctx = _build_context(plan, topic, subject, context=context)
    model = _model()
    cap = _daily_cap()
    key = _cache_key(
        topic=topic,
        subject=ctx["subject_key"],
        version=ctx["version"],
        roster_digest=ctx["roster_digest"],
        cutoff=ctx["cutoff"],
        model=model,
    )

    cached = _cache_get(
        key,
        topic=topic,
        subject=ctx["subject_key"],
        version=ctx["version"],
        roster_digest=ctx["roster_digest"],
        cutoff=ctx["cutoff"],
        model=model,
    )
    if cached is not None:
        return {**cached, "cached": True}

    keys = _keys()
    if not keys:
        return _local_explanation(ctx, fallback=False)

    if cap <= 0 or _usage_stats()["today"] >= cap:
        return _local_explanation(ctx, fallback=True, reason="Daily cap reached")

    sys_inst, prompt, use_search = _prompt_for(ctx)
    schema = NewsPayload if topic == "news" else AssistantPayload
    tools = [types.Tool(google_search=types.GoogleSearch())] if use_search else None
    config = types.GenerateContentConfig(
        system_instruction=sys_inst,
        temperature=0.2,
        max_output_tokens=360,
        response_mime_type="application/json",
        response_schema=schema,
        tools=tools,
    )

    last_error = ""
    for key_slot, api_key in _select_keys(keys):
        if _usage_stats()["today"] >= cap:
            return _local_explanation(ctx, fallback=True, reason="Daily cap reached")
        used_model = model
        try:
            client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(timeout=TIMEOUT_MS),
            )
            response, used_model = _generate_with_model_fallback(
                client,
                primary_model=model,
                contents=prompt,
                config=config,
            )
        except _API_ERRORS as exc:
            last_error = _redact(f"{type(exc).__name__}: {exc}", keys)
            _log_usage(
                topic=topic,
                subject=ctx["subject_key"],
                model=used_model,
                key_slot=key_slot,
                success=False,
                detail=last_error,
            )
            continue

        try:
            raw = _parse_response(response)
            grounding_sources = _extract_grounding_sources(response, ctx["cutoff"])
            if grounding_sources:
                raw["sources"] = list(raw.get("sources") or []) + grounding_sources
            validated = _validate_payload(raw, ctx)
        except _PARSE_ERRORS as exc:
            last_error = _redact(f"Validation/parse error: {exc}", keys)
            _log_usage(
                topic=topic,
                subject=ctx["subject_key"],
                model=used_model,
                key_slot=key_slot,
                success=False,
                detail=last_error,
            )
            return _local_explanation(ctx, fallback=True, reason=last_error)

        _log_usage(
            topic=topic,
            subject=ctx["subject_key"],
            model=used_model,
            key_slot=key_slot,
            success=True,
            detail="OK",
        )
        _cache_put(
            key,
            topic=topic,
            subject=ctx["subject_key"],
            version=ctx["version"],
            roster_digest=ctx["roster_digest"],
            cutoff=ctx["cutoff"],
            model=model,
            payload=validated,
        )
        return {**validated, "cached": False}

    return _local_explanation(
        ctx,
        fallback=True,
        reason=last_error or "Gemini request failed",
    )


def cached_team_buzz(
    version: str, team: str, roster_digest: str, cutoff: str
) -> dict[str, dict[str, Any]]:
    """Read cached SQLite Market Buzz for (team, version, roster_digest, cutoff, model) with 0 API calls."""
    model = _model()
    key = _cache_key(
        topic="team_buzz",
        subject=team,
        version=version,
        roster_digest=roster_digest,
        cutoff=cutoff,
        model=model,
    )
    cached = _cache_get(
        key,
        topic="team_buzz",
        subject=team,
        version=version,
        roster_digest=roster_digest,
        cutoff=cutoff,
        model=model,
    )
    if not cached:
        return {}
    return dict(cached.get("items") or {})


def scout_team(
    plan: Any,
    report: dict[str, Any],
    players: list[dict[str, Any]],
) -> dict[str, Any]:
    """Run one cached, grounded Gemini scouting pass across a team's qualifying candidates."""
    plan_dict = plan.model_dump() if hasattr(plan, "model_dump") else dict(plan)
    version = str(plan_dict.get("version") or store.BASELINE)
    team = str(plan_dict.get("team") or "")
    cutoff = str(report.get("cutoff") or version)
    roster_digest = str(report.get("roster_digest") or "")
    model = _model()
    cap = _daily_cap()
    key = _cache_key(
        topic="team_buzz",
        subject=team,
        version=version,
        roster_digest=roster_digest,
        cutoff=cutoff,
        model=model,
    )
    cached = _cache_get(
        key,
        topic="team_buzz",
        subject=team,
        version=version,
        roster_digest=roster_digest,
        cutoff=cutoff,
        model=model,
    )
    if cached is not None:
        return {**cached, "cached": True}

    by_id = {p["id"]: p for p in players}
    pool_ids: list[str] = []
    for rec in report.get("recommendations") or []:
        if rec["id"] not in pool_ids:
            pool_ids.append(rec["id"])
    for need in report.get("needs") or []:
        for cid in need.get("candidates") or []:
            if cid not in pool_ids:
                pool_ids.append(cid)
    pool_ids = pool_ids[:8]

    def _local_buzz(fallback: bool, reason: str = "") -> dict[str, Any]:
        reviewed = _load_reviewed_news(cutoff)
        items: dict[str, dict[str, Any]] = {}
        sources: list[dict[str, str]] = []
        for cid in pool_ids:
            p = by_id.get(cid)
            if not p:
                continue
            rows = [r for r in reviewed if r.get("player_id") == cid]
            if rows:
                r = rows[-1]
                items[cid] = {
                    "sentiment": r.get("sentiment", "mixed"),
                    "note": r.get("text", ""),
                    "reported_teams": [t for t in (r.get("reported_teams") or []) if t in store.CODES],
                    "sources": [{"title": r.get("source", "Reviewed"), "url": r["url"], "date": str(r["date"])}],
                    "updated": cutoff,
                    "mode": "local (fallback)" if fallback else "local",
                }
                sources.extend(items[cid]["sources"])
        note = "AI assistant off · Local scouting summary only." if not fallback else f"Local fallback ({reason[:100]})."
        return {
            "topic": "team_buzz",
            "team": team,
            "summary": note,
            "items": items,
            "sources": _filter_sources(sources, cutoff),
            "mode": "local (fallback)" if fallback else "local",
            "updated": datetime.now(UTC).isoformat(timespec="seconds"),
            "model": model,
            "cached": False,
        }

    keys = _keys()
    if not keys or not pool_ids:
        return _local_buzz(fallback=False)
    if cap <= 0 or _usage_stats()["today"] >= cap:
        return _local_buzz(fallback=True, reason="Daily cap reached")

    brief_rows = []
    for cid in pool_ids:
        p = by_id.get(cid)
        if not p:
            continue
        st = p.get("stats") or {}
        brief_rows.append(
            f"{cid}|{p['name']}|{p.get('role')}|{'OS' if p.get('overseas') else 'IND'}|{p.get('base')}L|m={st.get('matches')}"
        )
    need_lines = [
        f"{n['role']}({n['origin']})"
        for n in (report.get("needs") or [])[:5]
    ]
    sys_inst = (
        "IPL scout analyst. Strict JSON TeamBuzzPayload. "
        f"ONLY use sources/facts <= {cutoff}. "
        "Keep summary <=20 words and each note <=14 words to minimize tokens. No x.com/twitter/instagram URLs."
    )
    prompt = f"{team} (cutoff {cutoff}) needs: {', '.join(need_lines)}. Pool:\n" + "\n".join(brief_rows)
    config = types.GenerateContentConfig(
        system_instruction=sys_inst,
        temperature=0.2,
        max_output_tokens=620,
        response_mime_type="application/json",
        response_schema=TeamBuzzPayload,
        tools=[types.Tool(google_search=types.GoogleSearch())],
    )
    valid_ids = set(pool_ids)
    last_error = ""
    for key_slot, api_key in _select_keys(keys):
        if _usage_stats()["today"] >= cap:
            return _local_buzz(fallback=True, reason="Daily cap reached")
        used_model = model
        try:
            client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=TIMEOUT_MS))
            response, used_model = _generate_with_model_fallback(
                client,
                primary_model=model,
                contents=prompt,
                config=config,
            )
        except _API_ERRORS as exc:
            last_error = _redact(f"{type(exc).__name__}: {exc}", keys)
            _log_usage(topic="team_buzz", subject=team, model=used_model, key_slot=key_slot, success=False, detail=last_error)
            continue
        try:
            raw = _parse_response(response)
            grounding = _extract_grounding_sources(response, cutoff)
            all_sources = _filter_sources(list(raw.get("sources") or []) + grounding, cutoff)
            if not all_sources:
                raise ValueError("Grounded team_buzz requires at least one valid pre-cutoff source URL")
            items_out: dict[str, dict[str, Any]] = {}
            now_iso = datetime.now(UTC).isoformat(timespec="seconds")
            for row in raw.get("items") or []:
                pid = str(row.get("player_id") or "")
                if pid not in valid_ids:
                    continue
                sent = row.get("sentiment") if row.get("sentiment") in ("positive", "mixed", "negative") else "mixed"
                teams_rep = [t for t in (row.get("reported_teams") or []) if t in store.CODES]
                items_out[pid] = {
                    "sentiment": sent,
                    "note": str(row.get("note") or "")[:220],
                    "reported_teams": teams_rep,
                    "sources": all_sources[:3],
                    "updated": now_iso,
                    "mode": "gemini",
                }
            payload = {
                "topic": "team_buzz",
                "team": team,
                "text": str(raw.get("summary") or "Grounded scouting check complete.")[:800],
                "summary": str(raw.get("summary") or "Grounded scouting check complete.")[:800],
                "items": items_out,
                "sources": all_sources[:6],
                "mode": "gemini",
                "updated": now_iso,
                "model": model,
            }
        except _PARSE_ERRORS as exc:
            last_error = _redact(f"Validation error: {exc}", keys)
            _log_usage(topic="team_buzz", subject=team, model=used_model, key_slot=key_slot, success=False, detail=last_error)
            return _local_buzz(fallback=True, reason=last_error)

        _log_usage(topic="team_buzz", subject=team, model=used_model, key_slot=key_slot, success=True, detail="OK")
        _cache_put(
            key,
            topic="team_buzz",
            subject=team,
            version=version,
            roster_digest=roster_digest,
            cutoff=cutoff,
            model=model,
            payload=payload,
        )
        return {**payload, "cached": False}

    return _local_buzz(fallback=True, reason=last_error or "Gemini request failed")
