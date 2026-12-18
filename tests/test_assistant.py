"""Mocked tests for the optional Gemini assistant, safeguards, caching, and local fallback."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import httpx2
import pytest

from backend import assistant, store

REVISED = "2026-12-15"
RCB_PLAN = {
    "version": REVISED,
    "team": "RCB",
    "competition": "ALL",
    "window": "recent",
    "bids": [],
    "targets": {},
    "budget": None,
    "pitch": "neutral",
    "strategy": "balanced",
    "locked": [],
    "excluded": [],
    "max_overseas": 4,
    "min_batters": 5,
    "min_bowlers": 5,
    "allow_unknown": True,
    "reward_coverage": False,
}


@pytest.fixture(autouse=True)
def isolated_assistant(monkeypatch):
    work = store.ROOT / ".local"
    work.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=work) as directory:
        tmp = Path(directory)
        monkeypatch.setattr(store, "DB", tmp / "assistant_test.sqlite")
        monkeypatch.setattr(assistant, "ENV_FILE", tmp / "missing.env")
        for key in (
            "GEMINI_API_KEY",
            "GEMINI_API_KEY1",
            "GEMINI_API_KEY2",
            "GEMINI_FALLBACK_API_KEY",
            "GEMINI_MODEL",
            "GEMINI_DAILY_CAP",
        ):
            monkeypatch.delenv(key, raising=False)
        store.initialize()
        yield tmp


def _install_fake_genai(monkeypatch, responder):
    calls: list[dict] = []

    class FakeModels:
        def __init__(self, api_key: str, http_options):
            self.api_key = api_key
            self.http_options = http_options

        def generate_content(self, *, model: str, contents: str, config):
            calls.append(
                {
                    "api_key": self.api_key,
                    "timeout": getattr(self.http_options, "timeout", None),
                    "model": model,
                    "contents": contents,
                    "config": config,
                }
            )
            return responder(self.api_key, model, contents, config, len(calls))

    class FakeClient:
        def __init__(self, *, api_key: str, http_options=None):
            self.models = FakeModels(api_key, http_options)

    monkeypatch.setattr(assistant.genai, "Client", FakeClient)
    return calls


def _resp(payload: dict | str):
    text = payload if isinstance(payload, str) else json.dumps(payload)
    return SimpleNamespace(text=text, parsed=None, candidates=[])


def test_missing_keys_uses_local_mode_across_all_topics():
    st = assistant.status()
    assert st["keys"] == 0
    assert st["mode"] == "local"
    assert st["model"] == "gemini-3.5-flash-lite"
    assert st["cap"] == 25

    rules = assistant.explain(RCB_PLAN, "rules")
    assert rules["mode"] == "local"
    assert "18–25" in rules["text"] and "Impact Player" in rules["text"]
    assert "6 retentions/RTM" in rules["text"]
    assert rules["sources"] and all(s["url"].startswith("https://") for s in rules["sources"])

    pitch = assistant.explain(RCB_PLAN, "pitch")
    assert pitch["mode"] == "local"
    assert "6 powerplay, 9 middle, and 5 death overs" in pitch["text"]

    news = assistant.explain(RCB_PLAN, "news", subject="A4")
    assert news["mode"] == "local"
    assert news["sentiment"] in ("positive", "mixed", "negative")
    assert isinstance(news["reported_teams"], list)

    need_ctx = {
        "report": {
            "roster_digest": "digest-1",
            "needs": [
                {
                    "id": "need-pace",
                    "role": "pace",
                    "rule": "backup",
                    "reason": "Overseas fast-bowling cover behind Hazlewood",
                    "player": "R153",
                    "candidates": ["A1"],
                }
            ],
            "recommendations": [
                {
                    "id": "A1",
                    "name": "Candidate One",
                    "needs": ["need-pace"],
                    "reserve": 200,
                    "confidence": "Strong fit",
                }
            ],
        }
    }
    need = assistant.explain(RCB_PLAN, "need", subject="need-pace", context=need_ctx)
    assert need["mode"] == "local"
    assert "1415" in need["text"]
    assert need["sources"]


def test_structured_success_caching_and_rules_disclaimer(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY1", "AIzaFakePrimaryKey00001")
    calls = _install_fake_genai(
        monkeypatch,
        lambda *_: _resp(
            {
                "text": "IPL 2025-27 rules specify 18-25 squad players, max 8 overseas (4 in XI), Impact Player at ₹7.5L, and 6 retentions/RTM.",
                "sources": [
                    {
                        "title": "IPL Auction Regulations",
                        "url": "https://www.iplt20.com/documents",
                        "date": "2026-12-10",
                    }
                ],
                "mentioned_players": [],
                "cited_facts": [],
                "squad_size": 25,
                "overseas_count": 8,
            }
        ),
    )

    first = assistant.explain(RCB_PLAN, "rules")
    assert first["mode"] == "gemini"
    assert first["cached"] is False
    assert first["note"] == "AI-summarized, verify against official source"
    assert len(calls) == 1
    assert calls[0]["timeout"] == 15000
    assert calls[0]["config"].response_mime_type == "application/json"
    assert calls[0]["config"].tools is not None

    second = assistant.explain(RCB_PLAN, "rules")
    assert second["mode"] == "gemini"
    assert second["cached"] is True
    assert second["text"] == first["text"]
    assert len(calls) == 1  # Cache hit without another API call

    st = assistant.status()
    assert st["keys"] == 1
    assert st["mode"] == "ready"
    assert st["today"] == 1
    assert st["failures"] == 0


def test_need_topic_uses_no_search_tool_and_grounds_in_db(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY1", "AIzaFakePrimaryKey00002")
    calls = _install_fake_genai(
        monkeypatch,
        lambda *_: _resp(
            {
                "text": "RCB needs overseas pace backup behind Josh Hazlewood with ₹1415 lakh remaining.",
                "sources": [
                    {
                        "title": "IPL 2027 Retention List",
                        "url": "https://www.iplt20.com/auction/2027",
                        "date": "2026-12-15",
                    }
                ],
                "mentioned_players": ["R153"],
                "purse_lakh": 1415,
            }
        ),
    )
    res = assistant.explain(RCB_PLAN, "need", subject="pace")
    assert res["mode"] == "gemini"
    assert calls[0]["config"].tools is None


def test_key1_to_key2_sequential_fallback_on_429(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY1", "AIzaFakeKeyPrimary11111")
    monkeypatch.setenv("GEMINI_API_KEY2", "AIzaFakeKeyFallback22222")

    def responder(api_key, model, contents, config, call_n):
        if api_key == "AIzaFakeKeyPrimary11111":
            raise RuntimeError("429 RESOURCE_EXHAUSTED for AIzaFakeKeyPrimary11111")
        return _resp(
            {
                "text": "Pre-auction expert notes cite pace depth interest with ₹1415 lakh purse context.",
                "sources": [
                    {
                        "title": "ESPNcricinfo Preview",
                        "url": "https://www.espncricinfo.com/story/ipl-preview",
                        "date": "2026-12-12",
                    }
                ],
                "sentiment": "positive",
                "reported_teams": ["RCB", "CSK"],
                "mentioned_players": ["A4"],
            }
        )

    calls = _install_fake_genai(monkeypatch, responder)
    res = assistant.explain(RCB_PLAN, "news", subject="A4")
    assert [c["api_key"] for c in calls] == [
        "AIzaFakeKeyPrimary11111",
        "AIzaFakeKeyFallback22222",
    ]
    assert res["mode"] == "gemini"
    assert res["sentiment"] == "positive"
    assert res["reported_teams"] == ["RCB", "CSK"]

    st = assistant.status()
    assert st["keys"] == 2
    assert st["today"] == 2
    assert st["failures"] == 1


def test_timeout_and_bad_json_fall_back_to_local_mode(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaFakeOnlyKey33333")

    _install_fake_genai(
        monkeypatch,
        lambda *_: (_ for _ in ()).throw(httpx2.ReadTimeout("request timed out")),
    )
    timed_out = assistant.explain(RCB_PLAN, "pitch")
    assert timed_out["mode"] == "local (fallback)"
    assert "6 powerplay" in timed_out["text"]

    _install_fake_genai(monkeypatch, lambda *_: _resp("{not valid json"))
    bad_json = assistant.explain(RCB_PLAN, "rules")
    assert bad_json["mode"] == "local (fallback)"
    assert "18–25" in bad_json["text"]
    assert assistant.status()["failures"] == 2


def test_twitter_x_instagram_and_post_cutoff_url_filtering(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY1", "AIzaFakeKeyFilter44444")

    _install_fake_genai(
        monkeypatch,
        lambda *_: _resp(
            {
                "text": "Pre-auction scouting notes highlight middle-overs adaptability.",
                "sources": [
                    {"title": "X Post", "url": "https://x.com/cricket/status/1", "date": "2026-12-10"},
                    {"title": "Twitter Post", "url": "https://mobile.twitter.com/u/2", "date": "2026-12-10"},
                    {"title": "Instagram Reel", "url": "https://www.instagram.com/p/abc", "date": "2026-12-10"},
                    {"title": "Post-cutoff Article", "url": "https://www.espncricinfo.com/later", "date": "2026-12-20"},
                    {"title": "Valid Report", "url": "https://www.espncricinfo.com/valid", "date": "2026-12-14"},
                ],
                "sentiment": "mixed",
                "reported_teams": ["RCB"],
                "mentioned_players": ["A4"],
            }
        ),
    )
    filtered = assistant.explain(RCB_PLAN, "news", subject="A4")
    assert filtered["mode"] == "gemini"
    assert [s["url"] for s in filtered["sources"]] == ["https://www.espncricinfo.com/valid"]

    # If ONLY blocked/social URLs remain, reject claim and return Local Mode.
    _install_fake_genai(
        monkeypatch,
        lambda *_: _resp(
            {
                "text": "Rumor based purely on social media chatter.",
                "sources": [
                    {"title": "X Only", "url": "https://x.com/only/1", "date": "2026-12-10"},
                    {"title": "IG Only", "url": "https://instagram.com/p/1", "date": "2026-12-10"},
                ],
                "sentiment": "positive",
                "reported_teams": ["MI"],
                "mentioned_players": ["A1"],
            }
        ),
    )
    rejected = assistant.explain(RCB_PLAN, "news", subject="A1")
    assert rejected["mode"] == "local (fallback)"


@pytest.mark.parametrize(
    "bad_payload",
    [
        {
            "text": "RCB has remaining purse of ₹9999 lakh for auction targets.",
            "sources": [{"title": "Doc", "url": "https://www.iplt20.com/documents", "date": "2026-12-10"}],
        },
        {
            "text": "Candidate reserve price is ₹950 lakh ahead of the auction.",
            "sources": [{"title": "Doc", "url": "https://www.iplt20.com/documents", "date": "2026-12-10"}],
            "sentiment": "mixed",
            "reported_teams": [],
        },
        {
            "text": "Consider Phantom Player (A999) for the middle order.",
            "sources": [{"title": "Doc", "url": "https://www.iplt20.com/documents", "date": "2026-12-10"}],
            "mentioned_players": ["Phantom Player"],
            "sentiment": "positive",
            "reported_teams": [],
        },
        {
            "text": "Strong batting form with a strike rate of 299.5 across recent matches.",
            "sources": [{"title": "Doc", "url": "https://www.iplt20.com/documents", "date": "2026-12-10"}],
            "sentiment": "positive",
            "reported_teams": ["RCB"],
        },
        {
            "text": "Candidate linked to an invalid franchise code.",
            "sources": [{"title": "Doc", "url": "https://www.iplt20.com/documents", "date": "2026-12-10"}],
            "sentiment": "mixed",
            "reported_teams": ["XYZ"],
        },
        {
            "text": "Claim with insecure non-http link.",
            "sources": [{"title": "FTP", "url": "ftp://example.com/file", "date": "2026-12-10"}],
            "sentiment": "mixed",
            "reported_teams": [],
        },
    ],
)
def test_db_fact_contradictions_and_non_db_identities_rejected(monkeypatch, bad_payload):
    monkeypatch.setenv("GEMINI_API_KEY1", "AIzaFakeKeyValidate55555")
    _install_fake_genai(monkeypatch, lambda *_: _resp(bad_payload))
    res = assistant.explain(RCB_PLAN, "news", subject="A1")
    assert res["mode"] == "local (fallback)"


def test_daily_cap_enforced_and_secrets_never_exposed(monkeypatch):
    secret1 = "AIzaSecretOneDoNotLeak9991"
    secret2 = "AIzaSecretTwoDoNotLeak9992"
    monkeypatch.setenv("GEMINI_API_KEY1", secret1)
    monkeypatch.setenv("GEMINI_API_KEY2", secret2)
    monkeypatch.setenv("GEMINI_DAILY_CAP", "2")

    def responder(api_key, model, contents, config, call_n):
        if call_n == 1:
            raise RuntimeError(f"Auth failure for {api_key} ?key={secret1}")
        return _resp(
            {
                "text": "IPL 2025-27 cycle allows 18-25 squad players and max 4 overseas in XI.",
                "sources": [
                    {
                        "title": "IPL Docs",
                        "url": "https://www.iplt20.com/documents",
                        "date": "2026-12-10",
                    }
                ],
            }
        )

    calls = _install_fake_genai(monkeypatch, responder)
    first = assistant.explain(RCB_PLAN, "rules")
    assert first["mode"] == "gemini"
    assert len(calls) == 2

    st = assistant.status()
    assert st["today"] == 2
    assert st["cap"] == 2
    assert st["mode"] == "local"

    # Next uncached request must NOT call Gemini once cap is reached.
    second = assistant.explain(RCB_PLAN, "pitch")
    assert second["mode"] == "local (fallback)"
    assert len(calls) == 2

    # Ensure secrets are absent from status, responses, and SQLite tables.
    serialized = json.dumps({"status": st, "first": first, "second": second})
    assert secret1 not in serialized
    assert secret2 not in serialized
    with store.connection() as db:
        dump = "\n".join(
            str(row)
            for tbl in ("ai_usage_log", "ai_explanations")
            for row in db.execute(f"SELECT * FROM {tbl}").fetchall()
        )
    assert secret1 not in dump
    assert secret2 not in dump


def test_cache_key_isolates_roster_digest_and_model_and_filters_grounding(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY1", "AIzaFakeKeyGrounding6666")
    calls = _install_fake_genai(
        monkeypatch,
        lambda api_key, model, contents, config, n: SimpleNamespace(
            text=json.dumps(
                {
                    "text": f"Pitch note for {model} with 6 powerplay overs and valid sources.",
                    "sources": [
                        {
                            "title": "IPL Docs",
                            "url": "https://www.iplt20.com/documents",
                            "date": "2026-12-10",
                        }
                    ],
                }
            ),
            parsed=None,
            candidates=[
                SimpleNamespace(
                    grounding_metadata=SimpleNamespace(
                        grounding_chunks=[
                            SimpleNamespace(
                                web=SimpleNamespace(
                                    uri="https://x.com/blocked",
                                    title="Blocked X",
                                )
                            ),
                            SimpleNamespace(
                                web=SimpleNamespace(
                                    uri="https://www.espncricinfo.com/ground-notes",
                                    title="ESPN Ground",
                                )
                            ),
                        ]
                    )
                )
            ],
        ),
    )

    first = assistant.explain(RCB_PLAN, "pitch")
    assert first["cached"] is False
    urls = [s["url"] for s in first["sources"]]
    assert "https://www.espncricinfo.com/ground-notes" in urls
    assert all("x.com" not in u for u in urls)

    # Changing simulated bids alters roster_digest -> cache miss -> new Gemini call
    modified_plan = {**RCB_PLAN, "bids": [{"id": "A4", "amount": 200}]}
    second = assistant.explain(modified_plan, "pitch")
    assert second["cached"] is False
    assert len(calls) == 2

    # Changing GEMINI_MODEL alters model key -> cache miss
    monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-pro")
    third = assistant.explain(RCB_PLAN, "pitch")
    assert third["cached"] is False
    assert len(calls) == 3

    # Reserve contradiction and cited_facts contradiction both trigger local fallback
    _install_fake_genai(
        monkeypatch,
        lambda *_: _resp(
            {
                "text": "Candidate priced fairly.",
                "sources": [
                    {
                        "title": "Doc",
                        "url": "https://www.iplt20.com/documents",
                        "date": "2026-12-10",
                    }
                ],
                "reserve_lakh": 999,
                "sentiment": "mixed",
                "reported_teams": [],
            }
        ),
    )
    bad_reserve = assistant.explain(RCB_PLAN, "news", subject="A1")
    assert bad_reserve["mode"] == "local (fallback)"

    _install_fake_genai(
        monkeypatch,
        lambda *_: _resp(
            {
                "text": "Player review with cited stats.",
                "sources": [
                    {
                        "title": "Doc",
                        "url": "https://www.iplt20.com/documents",
                        "date": "2026-12-10",
                    }
                ],
                "cited_facts": [{"metric": "strike_rate", "value": 410.0, "player_id": "A1"}],
                "sentiment": "positive",
                "reported_teams": [],
            }
        ),
    )
    bad_stat = assistant.explain(RCB_PLAN, "news", subject="A1")
    assert bad_stat["mode"] == "local (fallback)"


def test_scout_team_batched_cache_and_fallback_keys(monkeypatch):
    from backend import app as backend_app

    monkeypatch.setenv("GEMINI_API_KEY1", "AIzaFakeTeamKeyPrimary1")
    monkeypatch.setenv("GEMINI_API_KEY2", "AIzaFakeTeamKeyBackup2")

    season, _, new, squad, _, purse, _ = backend_app._plan_inputs(backend_app.Plan(**RCB_PLAN))
    players = [new.get(p["id"], p) for p in season["players"]]
    report = backend_app._build_team_report(backend_app.Plan(**RCB_PLAN), season, new, squad, purse)
    target_id = report["recommendations"][0]["id"]

    # Primary key fails transiently -> fallback key2 succeeds once, then SQLite cache serves 2nd call.
    def responder(api_key, model, contents, config, call_num):
        if api_key == "AIzaFakeTeamKeyPrimary1":
            raise httpx2.ConnectError("transient failure")
        return _resp(
            {
                "summary": "Pre-auction scouting checks confirm targeted cover options.",
                "items": [
                    {
                        "player_id": target_id,
                        "sentiment": "positive",
                        "note": "Strong pre-cutoff domestic and league phase indicators.",
                        "reported_teams": ["RCB"],
                        "source_url": "https://www.espncricinfo.com/scouting/pre-cutoff",
                        "source_title": "ESPNcricinfo",
                        "source_date": "2026-12-10",
                    }
                ],
                "sources": [
                    {
                        "title": "ESPNcricinfo",
                        "url": "https://www.espncricinfo.com/scouting/pre-cutoff",
                        "date": "2026-12-10",
                    },
                    {
                        "title": "Blocked Social",
                        "url": "https://x.com/rumor/1",
                        "date": "2026-12-10",
                    },
                ],
            }
        )

    calls = _install_fake_genai(monkeypatch, responder)
    first = assistant.scout_team(RCB_PLAN, report, players)
    assert first["mode"] == "gemini"
    assert first["cached"] is False
    assert target_id in first["items"]
    assert first["items"][target_id]["sentiment"] == "positive"
    assert all("x.com" not in s["url"] for s in first["sources"])
    assert [c["api_key"] for c in calls] == ["AIzaFakeTeamKeyPrimary1", "AIzaFakeTeamKeyBackup2"]

    second = assistant.scout_team(RCB_PLAN, report, players)
    assert second["mode"] == "gemini"
    assert second["cached"] is True
    assert len(calls) == 2

    # Key-free local fallback works cleanly for another team without error and surfaces reviewed news if present.
    from backend import manager as mgr

    monkeypatch.delenv("GEMINI_API_KEY1")
    monkeypatch.delenv("GEMINI_API_KEY2")
    kkr_plan = {**RCB_PLAN, "team": "KKR"}
    k_season, _, k_new, k_squad, _, k_purse, _ = backend_app._plan_inputs(backend_app.Plan(**kkr_plan))
    k_players = [k_new.get(p["id"], p) for p in k_season["players"]]
    k_report = backend_app._build_team_report(backend_app.Plan(**kkr_plan), k_season, k_new, k_squad, k_purse)
    k_target = k_report["recommendations"][0]["id"]
    k_name = next(p["name"] for p in k_players if p["id"] == k_target)
    mgr.import_reviewed(
        "news",
        REVISED,
        [
            {
                "player_id": k_target,
                "player_name": k_name,
                "team": "KKR",
                "reported_teams": ["KKR"],
                "text": "Reviewed local scouting note prior to auction.",
                "sentiment": "positive",
                "source": "ESPNcricinfo",
                "url": "https://www.espncricinfo.com/kkr-note",
                "date": "2026-12-10",
            }
        ],
    )
    local_scout = assistant.scout_team(kkr_plan, k_report, k_players)
    assert local_scout["mode"] == "local"
    assert "Local scouting summary only" in local_scout["summary"]
    assert k_target in local_scout["items"]
    assert local_scout["items"][k_target]["sentiment"] == "positive"


def test_multikey_subset_rotation_limits_calls_per_request(monkeypatch):
    for i in range(1, 7):
        monkeypatch.setenv(f"GEMINI_API_KEY{i}", f"AIzaFakeMultiKey{i}0000")

    def always_fail(*_args):
        raise httpx2.ReadTimeout("timeout")

    calls = _install_fake_genai(monkeypatch, always_fail)
    res = assistant.explain(RCB_PLAN, "pitch")
    assert res["mode"] == "local (fallback)"
    # Must discover all 6 keys yet try at most MAX_KEYS_PER_CALL (3) per request.
    assert assistant.status()["keys"] == 6
    assert len(calls) == assistant.MAX_KEYS_PER_CALL
    assert len({c["api_key"] for c in calls}) == assistant.MAX_KEYS_PER_CALL
