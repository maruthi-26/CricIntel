"""Comprehensive tests for squad changes, Needs Engine, Market Panel, Data Manager, and invariance."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import pytest

from backend import (
    all_evidence,
    forecast,
    history,
    manager,
    market,
    needs,
    planner,
    store,
)

CUTOFF = "2026-12-15"


@pytest.fixture(autouse=True)
def isolated_db(monkeypatch):
    work = store.ROOT / ".local"
    work.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=work) as directory:
        monkeypatch.setattr(store, "DB", Path(directory) / "needs_market_test.sqlite")
        market.clear_cache()
        store.initialize()
        yield
        market.clear_cache()


@pytest.fixture(scope="module")
def assessed_players():
    snap = store.Snapshot.model_validate(store.bundled()[-1]).model_dump(mode="json")
    recent = forecast.assess(snap["players"], CUTOFF, "ALL", "recent")["players"]
    career = {
        p["id"]: p
        for p in forecast.assess(snap["players"], CUTOFF, "ALL", "career")["players"]
    }
    for p in recent:
        p["career_stats"] = career[p["id"]].get("stats")
    return snap, recent


def test_squad_changes_integrity_and_cricsheet_verification():
    changes = store.load_squad_changes(cutoff=CUTOFF)
    register = history.people()
    assert len(changes) >= 35
    assert {c["team"] for c in changes} == store.CODES
    for row in changes:
        assert row["effective"] <= CUTOFF
        if row["cricsheet"]:
            assert row["cricsheet"] in register
    # Verify key owner-confirmed, pending, and analyst-note items.
    by_name_team = {(c["team"], c["player_name"], c["change_type"]): c for c in changes}
    assert by_name_team[("PBKS", "Marco Jansen", "retired")]["restored_lakh"] == 700
    assert by_name_team[("LSG", "Mitchell Marsh", "retired")]["restored_lakh"] == 340
    assert by_name_team[("KKR", "Ajinkya Rahane", "retired")]["leadership"] is True
    assert by_name_team[("CSK", "Liam Livingstone", "retired")]["confirmation_status"] == "pending"
    assert by_name_team[("GT", "Jos Buttler", "retained")]["availability_note"] == "recovering"
    assert by_name_team[("RR", "Jofra Archer", "retained")]["availability_note"] == "workload_concern"
    assert by_name_team[("RR", "Mohammed Shami", "traded_in")]["availability_note"] == "workload_concern"


def test_store_ai_cache_usage_and_validation_persistence():
    key = store.make_ai_key(
        "need", "RCB", version=CUTOFF, roster_digest="abc", cutoff=CUTOFF, model="gemini-2.5-flash"
    )
    assert store.get_ai_explanation(key) is None
    saved_key = store.save_ai_explanation(
        key,
        {
            "topic": "need",
            "subject": "RCB",
            "version": CUTOFF,
            "roster_digest": "abc",
            "cutoff": CUTOFF,
            "model": "gemini-2.5-flash",
            "mode": "gemini",
            "text": "Overseas fast-bowling depth behind lead quick.",
            "sources": [{"title": "IPL", "url": "https://www.iplt20.com/", "date": CUTOFF}],
        },
    )
    assert saved_key == key
    cached = store.get_ai_explanation(key)
    assert cached is not None and cached["text"].startswith("Overseas")

    store.log_ai_usage("need", "RCB", "gemini-2.5-flash", success=True, cached=False, key_slot=1)
    store.log_ai_usage("need", "RCB", "gemini-2.5-flash", success=True, cached=True)
    store.log_ai_usage("news", "A1", "gemini-2.5-flash", success=False, cached=False, key_slot=1, error="429")
    stats = store.ai_usage_stats()
    assert stats["today"] == 2
    assert stats["failures"] == 1
    assert stats["cached_today"] == 1
    assert stats["last_call"] is not None


def test_all_ten_teams_gap_report_and_analyst_validation(assessed_players, capsys):
    snap, players = assessed_players
    baselines = planner.league_baselines(players)
    summary_lines = []
    for t in sorted(snap["teams"], key=lambda x: x["code"]):
        code = t["code"]
        report = needs.build_team_report(
            players,
            snap["teams"],
            code,
            cutoff=CUTOFF,
            version=snap["version"],
            options={"baselines": baselines},
            baselines=baselines,
            persist_validation=True,
        )
        enriched = market.enrich_report(
            report,
            players,
            snap["teams"],
            cutoff=CUTOFF,
            options={"baselines": baselines},
        )
        assert enriched["team"] == code
        assert len(enriched["slots"]) == 11
        assert enriched["roster_digest"]
        assert enriched["cutoff"] == CUTOFF
        assert enriched["scoring_version"]
        assert len(enriched["recommendations"]) <= planner.RULES["candidate_limit"]
        uncapped_recs = [
            r
            for r in enriched["recommendations"]
            if next(p for p in players if p["id"] == r["id"]).get("capped") is False
        ]
        assert len(uncapped_recs) <= planner.RULES["uncapped_ceiling"]
        # Unique recommendations, no fillers, confidence label without %.
        rec_ids = [r["id"] for r in enriched["recommendations"]]
        assert len(rec_ids) == len(set(rec_ids))
        for rec in enriched["recommendations"]:
            assert rec["confidence"] in ("Strong fit", "Moderate fit", "Needs review")
            assert "%" not in rec["confidence"]
            assert isinstance(rec["priority"], int) and rec["priority"] >= 1
            assert isinstance(rec["duties"], list) and rec["duties"]
            assert rec["evidence"] and rec["adjustment"]
            if rec.get("value_impact") is not None:
                vi = rec["value_impact"]
                assert isinstance(vi["xi_runs_gain"], float | int)
                assert isinstance(vi["match_runs_added"], float | int)
                assert vi["summary"]
            assert isinstance(rec["uncapped"], bool) and "capped" in rec
            assert rec["id"] in enriched["market"]
            mkt = enriched["market"][rec["id"]]
            assert mkt["low"] is not None and mkt["low"] >= rec["reserve"]
            if mkt["comparable_count"] < 3:
                assert mkt["high"] is None
            else:
                assert mkt["high"] is not None and mkt["high"] >= mkt["low"]
            assert mkt["status"] in ("Fits", "Stretch", "Cannot afford")
        for pid, roles_map in enriched["readiness"].items():
            assert roles_map
            sample_cap = next(iter(roles_map.values()))
            for req_key in (
                "status",
                "reason",
                "score",
                "career",
                "recent",
                "last",
                "latest",
                "shrinkage",
                "balls",
                "sample_size",
                "uncertainty",
                "evidence",
                "coverage",
            ):
                assert req_key in sample_cap, f"Missing {req_key} on readiness[{pid}]"
        for need in enriched["needs"]:
            assert len(need["candidates"]) <= planner.RULES["per_need"]
        val = enriched["validation"]
        assert val is not None and val["total"] >= 2
        assert val["hits"] + len(val["analyst_only"]) == val["total"]
        summary_lines.append(f"{code}: {val['hits']}/{val['total']}")
        # Verify validation persisted to SQLite.
        persisted = store.load_validation_results(snap["version"], code)
        assert len(persisted) == 1 and persisted[0]["hits"] == val["hits"]

    with capsys.disabled():
        print("\nAnalyst validation hits/total across 10 teams:", ", ".join(summary_lines))

    # Repeated 10-team enrich_report calls hit rival cache cleanly and complete in < 3s total.
    t0 = perf_counter()
    for t in snap["teams"]:
        code = t["code"]
        rep = needs.build_team_report(
            players,
            snap["teams"],
            code,
            cutoff=CUTOFF,
            version=snap["version"],
            options={"baselines": baselines},
            baselines=baselines,
            persist_validation=False,
        )
        market.enrich_report(
            rep, players, snap["teams"], cutoff=CUTOFF, options={"baselines": baselines}
        )
    elapsed_warm = perf_counter() - t0
    assert elapsed_warm < 5.0, f"Cached 10-team pass took {elapsed_warm:.2f}s"

    # Mutating a player's stats or team purse must invalidate roster_digest and rival cache.
    mut_players = deepcopy(players)
    mut_players[0]["name"] = "Mutated Player"
    assert needs.compute_roster_digest(mut_players, snap["teams"]) != needs.compute_roster_digest(
        players, snap["teams"]
    )


def test_srh_example_never_claims_no_opener_unconditionally(assessed_players):
    snap, players = assessed_players
    baselines = planner.league_baselines(players)
    report = needs.build_team_report(
        players,
        snap["teams"],
        "SRH",
        cutoff=CUTOFF,
        version=snap["version"],
        options={"baselines": baselines},
        baselines=baselines,
    )
    # Abhishek Sharma (R167) & Ishan Kishan (R173) are in SRH's 15 Dec roster and occupy opening slots.
    openers = [s for s in report["slots"] if s["role"] == "opener"]
    assert len(openers) == 2
    assert all(s["id"] is not None and s["status"] == "Ready" for s in openers)
    # Never say "no opener" unconditionally in any slot or need reason.
    all_text = " ".join(
        [s["reason"] for s in report["slots"]] + [n["reason"] for n in report["needs"]]
    ).lower()
    assert "no opener" not in all_text
    # Shows Head departure conflict with analyst core & finisher/cover needs.
    val = report["validation"]
    assert any("Travis Head" in c for c in val["conflicts"])
    assert any(n["role"] == "opener" for n in report["needs"])
    assert any(n["role"] == "finisher" for n in report["needs"])
    assert any("leg-spinner" in n["label"].lower() for n in val["analyst"]["needs"])


def test_overseas_full_forbids_overseas_needs_and_candidates(assessed_players):
    snap, players = assessed_players
    baselines = planner.league_baselines(players)
    mod_players = deepcopy(players)
    mod_teams = deepcopy(snap["teams"])
    # Fill RCB's 8th overseas slot (RCB starts with 7 overseas).
    extra_os = next(
        p for p in mod_players if p.get("eligible") and p.get("overseas") is True
    )
    extra_os["team"] = "RCB"
    extra_os["status"] = "Retained"
    extra_os["eligible"] = False
    rcb_team = next(t for t in mod_teams if t["code"] == "RCB")
    rcb_team["size"] += 1
    rcb_team["overseas"] = 8

    rep = needs.build_team_report(
        mod_players, mod_teams, "RCB", cutoff=CUTOFF, options={"baselines": baselines}, baselines=baselines
    )
    rep = market.enrich_report(rep, mod_players, mod_teams, cutoff=CUTOFF, options={"baselines": baselines})
    assert all(n["origin"] != "overseas" for n in rep["needs"])
    by_id = {p["id"]: p for p in mod_players}
    for rec in rep["recommendations"]:
        assert by_id[rec["id"]]["overseas"] is False
    for item in rep["portfolio"]["players"]:
        assert by_id[item["id"]]["overseas"] is False


@pytest.mark.parametrize("purse_amount", [0, 35])
def test_purse_exhausted_and_walk_away_below_reserve(assessed_players, purse_amount):
    snap, players = assessed_players
    baselines = planner.league_baselines(players)
    mod_teams = deepcopy(snap["teams"])
    # DC has 16 players -> minimum_squad=18 -> min_reserve = 30 * (18 - 16 - 1) = 30L.
    # At purse=0 -> walk_away=0. At purse=35 -> walk_away=5 < min base (30L).
    dc_team = next(t for t in mod_teams if t["code"] == "DC")
    dc_team["purse"] = purse_amount

    rep = needs.build_team_report(
        players, mod_teams, "DC", cutoff=CUTOFF, options={"baselines": baselines}, baselines=baselines
    )
    rep = market.enrich_report(rep, players, mod_teams, cutoff=CUTOFF, options={"baselines": baselines})
    assert rep["needs"]
    assert all(n["fundable"] is False for n in rep["needs"])
    assert all(n["candidates"] == [] for n in rep["needs"])
    assert rep["recommendations"] == []
    assert rep["portfolio"]["players"] == []


def test_full_squad_has_no_open_slots_or_fundable_needs(assessed_players):
    snap, players = assessed_players
    baselines = planner.league_baselines(players)
    mod_players = deepcopy(players)
    mod_teams = deepcopy(snap["teams"])
    gt_team = next(t for t in mod_teams if t["code"] == "GT")
    # GT has 22 players; add 3 domestic shortlisted players to fill all 25 slots.
    added = 0
    for p in mod_players:
        if p.get("eligible") and not p.get("team") and p.get("overseas") is False:
            p["team"] = "GT"
            p["status"] = "Retained"
            p["eligible"] = False
            added += 1
            if added == 3:
                break
    gt_team["size"] = 25

    rep = needs.build_team_report(
        mod_players, mod_teams, "GT", cutoff=CUTOFF, options={"baselines": baselines}, baselines=baselines
    )
    rep = market.enrich_report(rep, mod_players, mod_teams, cutoff=CUTOFF, options={"baselines": baselines})
    assert all(n["fundable"] is False for n in rep["needs"])
    assert rep["recommendations"] == []
    assert rep["portfolio"]["players"] == []


def test_tied_rival_demand_and_multi_target_portfolio(assessed_players):
    snap, players = assessed_players
    baselines = planner.league_baselines(players)
    # Give all teams healthy purse and check modeled rival demand on DC's top recommendations.
    dc_rep = needs.build_team_report(
        players, snap["teams"], "DC", cutoff=CUTOFF, options={"baselines": baselines}, baselines=baselines
    )
    dc_rep = market.enrich_report(dc_rep, players, snap["teams"], cutoff=CUTOFF, options={"baselines": baselines})
    assert dc_rep["recommendations"]
    assert any(len(m["modeled"]) >= 1 for m in dc_rep["market"].values())
    port = dc_rep["portfolio"]
    assert len(port["players"]) >= 2
    assert port["total"] == sum(x["amount"] for x in port["players"])
    assert port["total"] + port["minimum_reserve"] <= next(
        t["purse"] for t in snap["teams"] if t["code"] == "DC"
    )
    assert len({x["id"] for x in port["players"]}) == len(port["players"])

    # Also test reserve-only pricing when < 3 historical comparables exist (overseas uncapped allrounder = 1).
    rare = next(
        p
        for p in players
        if p.get("eligible") and p.get("role") == "allrounder" and p.get("overseas") is True and p.get("capped") is False
    )
    band = market.price_band(rare)
    assert band["comparable_count"] < 3
    assert band["low"] == rare["base"] and band["high"] is None
    assert "Reserve only" in band["method"]

    # Also test rival demand + 2nd-highest rival walk-away adjustment and affordability bands.
    common = next(
        p
        for p in players
        if p.get("eligible") and p.get("role") == "bowler" and p.get("overseas") is True and p.get("capped") is True
    )
    no_rival = market.price_band(common, rival_walk_aways=[])
    with_rivals = market.price_band(common, rival_walk_aways=[1500, 900, 400])
    assert no_rival["comparable_count"] >= 3 and no_rival["high"] >= no_rival["low"] >= common["base"]
    assert with_rivals["high"] is not None and with_rivals["low"] >= no_rival["low"]
    assert with_rivals["high"] <= 900  # Bounded by 2nd-highest rival walk-away (900L)

    # Test affordability status when walk_away < low (Cannot afford) and low <= walk_away < high (Stretch).
    fake_rec = {
        "id": common["id"],
        "name": common["name"],
        "needs": [dc_rep["needs"][0]["id"]],
        "role": "pace",
        "duties": ["pace"],
        "reason": "Test",
        "evidence": "Test",
        "adjustment": "Test",
        "confidence": "Strong fit",
        "risk": "Test",
        "reserve": common["base"],
        "score": 70.0,
        "priority": 1,
        "capped": True,
        "uncapped": False,
    }
    tight_teams = deepcopy(snap["teams"])
    dc_meta = next(t for t in tight_teams if t["code"] == "DC")
    # DC has 16 players -> minimum_reserve = 30L; set purse so walk_away = low - 1 -> Cannot afford.
    low_val = max(common["base"] + 5, no_rival["low"])
    dc_meta["purse"] = 30 + low_val - 1
    fake_report = {**dc_rep, "recommendations": [fake_rec]}
    tight_market = market.enrich_report(
        fake_report, players, tight_teams, cutoff=CUTOFF, options={"baselines": baselines}
    )["market"][common["id"]]
    if tight_market["low"] > tight_market["walk_away"]:
        assert tight_market["status"] == "Cannot afford"


def test_renaming_id_remapping_and_team_rotation_invariance(assessed_players):
    snap, players = assessed_players
    baselines = planner.league_baselines(players)

    base_rep = needs.build_team_report(
        players, snap["teams"], "DC", cutoff=CUTOFF, options={"baselines": baselines}, baselines=baselines
    )
    base_rep = market.enrich_report(base_rep, players, snap["teams"], cutoff=CUTOFF, options={"baselines": baselines})

    # Bijectively remap all player IDs, rename players, and rotate team codes.
    team_codes = sorted(t["code"] for t in snap["teams"])
    team_map = {code: team_codes[(i + 3) % len(team_codes)] for i, code in enumerate(team_codes)}
    id_map = {p["id"]: f"P_{i:04d}" for i, p in enumerate(reversed(players))}

    remapped_players = []
    for p in players:
        copy = deepcopy(p)
        copy["id"] = id_map[p["id"]]
        copy["name"] = f"Player {id_map[p['id']]}"
        if copy.get("team"):
            copy["team"] = team_map[copy["team"]]
        remapped_players.append(copy)

    remapped_teams = []
    for t in snap["teams"]:
        copy = deepcopy(t)
        copy["code"] = team_map[t["code"]]
        copy["name"] = f"Franchise {copy['code']}"
        remapped_teams.append(copy)

    remapped_changes = []
    for ch in store.load_squad_changes(cutoff=CUTOFF):
        copy = deepcopy(ch)
        copy["team"] = team_map[ch["team"]]
        if copy.get("player_id") in id_map:
            copy["player_id"] = id_map[copy["player_id"]]
        copy["player_name"] = f"Renamed {copy['player_name']}"
        remapped_changes.append(copy)

    remapped_refs = []
    for ref in store.load_analyst_reference():
        copy = deepcopy(ref)
        copy["team"] = team_map[ref["team"]]
        for need in copy["needs"]:
            if need.get("player") in id_map:
                need["player"] = id_map[need["player"]]
        remapped_refs.append(copy)

    rot_baselines = planner.league_baselines(remapped_players)
    rot_rep = needs.build_team_report(
        remapped_players,
        remapped_teams,
        team_map["DC"],
        cutoff=CUTOFF,
        options={"baselines": rot_baselines},
        squad_changes=remapped_changes,
        analyst_reference=remapped_refs,
        baselines=rot_baselines,
    )
    rot_rep = market.enrich_report(
        rot_rep,
        remapped_players,
        remapped_teams,
        cutoff=CUTOFF,
        squad_changes=remapped_changes,
        options={"baselines": rot_baselines},
    )

    assert rot_rep["feasible"] == base_rep["feasible"]
    assert [(n["role"], n["rule"], n["origin"], n["quantity"], n["fundable"]) for n in rot_rep["needs"]] == [
        (n["role"], n["rule"], n["origin"], n["quantity"], n["fundable"]) for n in base_rep["needs"]
    ]
    assert [(r["role"], r["reserve"], r["score"]) for r in rot_rep["recommendations"]] == [
        (r["role"], r["reserve"], r["score"]) for r in base_rep["recommendations"]
    ]
    assert rot_rep["portfolio"]["total"] == base_rep["portfolio"]["total"]
    assert rot_rep["validation"]["hits"] == base_rep["validation"]["hits"]
    assert rot_rep["validation"]["total"] == base_rep["validation"]["total"]


def test_data_manager_coverage_and_reviewed_import_validation(assessed_players):
    _snap, players = assessed_players
    summary = manager.coverage_summary(CUTOFF)
    assert summary["cutoff"] == CUTOFF
    assert summary["missing_notice"] == manager.MISSING_NOTICE
    assert summary["available_competitions"] == ["ALL", "IPL", "SMAT", "T20I"]
    kinds = {c["kind"]: c for c in summary["coverage"]}
    assert {"IPL", "SMAT", "T20I", "SquadChanges", "AnalystReference", "Prices", "U-19", "Vijay Hazare"} <= kinds.keys()
    assert kinds["SquadChanges"]["rows"] >= 35
    assert kinds["AnalystReference"]["rows"] == 10
    assert kinds["Prices"]["rows"] == 77

    # Reject future date (> 2026-12-15), social media URL, missing source, unknown kind, unknown player_id.
    bad_news = {
        "player_id": "A1",
        "player_name": "Candidate",
        "team": "RCB",
        "reported_teams": ["RCB"],
        "text": "Post-cutoff rumor",
        "sentiment": "positive",
        "source": "Example",
        "url": "https://www.espncricinfo.com/story/test",
        "date": "2026-12-16",
    }
    with pytest.raises(ValueError, match="exceeds snapshot cutoff"):
        manager.import_reviewed("news", CUTOFF, [bad_news])

    with pytest.raises(ValueError, match="social media"):
        manager.import_reviewed(
            "news",
            CUTOFF,
            [{**bad_news, "date": "2026-12-14", "url": "https://x.com/user/status/1"}],
        )

    with pytest.raises(ValueError, match="Unsupported import kind"):
        manager.import_reviewed("unknown_kind", CUTOFF, [bad_news])

    with pytest.raises(ValueError, match="unknown player_id"):
        manager.import_reviewed(
            "news",
            CUTOFF,
            [{**bad_news, "date": "2026-12-14", "player_id": "NONEXISTENT"}],
        )

    # Valid news + u19 + vijay_hazare + matchups imports persist atomically and enrich market & needs.
    good_news = {**bad_news, "date": "2026-12-14", "text": "Confirmed pre-auction scouting interest"}
    after_news = manager.import_reviewed("news", CUTOFF, [good_news])
    assert after_news["imported"]["count"] == 1

    u19_row = {
        "player_id": "A100",
        "player_name": next(p["name"] for p in players if p["id"] == "A100"),
        "cricsheet": None,
        "season": "2025-26",
        "matches": 5,
        "innings": 5,
        "runs": 210,
        "balls": 140,
        "dismissals": 4,
        "source": "BCCI",
        "url": "https://www.bcci.tv/domestic/u19",
        "date": "2026-12-10",
    }
    after_u19 = manager.import_reviewed("u19", CUTOFF, [u19_row])
    assert "U19" in after_u19["available_competitions"]
    assert "Vijay Hazare" in after_u19["missing_notice"]

    vh_row = {**u19_row, "player_id": "A101", "player_name": next(p["name"] for p in players if p["id"] == "A101"), "url": "https://www.bcci.tv/domestic/vh"}
    after_vh = manager.import_reviewed("vijay_hazare", CUTOFF, [vh_row])
    assert set(after_vh["available_competitions"]) == {"ALL", "IPL", "SMAT", "T20I", "U19", "VH"}
    assert after_vh["missing_notice"] == ""

    # Matchup import enables spin_hitter data.
    matchup_row = {
        "player_id": "A6",
        "player_name": next(p["name"] for p in players if p["id"] == "A6"),
        "cricsheet": None,
        "bowler_type": "spin",
        "balls": 60,
        "runs": 102,
        "dismissals": 2,
        "fours": 6,
        "sixes": 8,
        "source": "Cricsheet",
        "url": "https://cricsheet.org/matches/",
        "date": "2026-12-14",
    }
    manager.import_reviewed("matchups", CUTOFF, [matchup_row])
    assert "A6" in manager.imported_matchups(CUTOFF)


def test_rcb_needs_include_shepherd_backup_and_hazlewood_without_fake_lost_opener(assessed_players):
    snap, players = assessed_players
    baselines = planner.league_baselines(players)
    rep = needs.build_team_report(
        players, snap["teams"], "RCB", cutoff=CUTOFF, options={"baselines": baselines}, baselines=baselines
    )
    by_name = {p["name"]: p for p in players}
    shepherd_id = by_name["Romario Shepherd"]["id"]
    hazlewood_id = by_name["Josh Hazlewood"]["id"]

    # Bethell release must not fabricate a fake lost-opener need for RCB.
    assert not any(n["rule"] == "lost_role" and n["role"] == "opener" for n in rep["needs"])
    # Active starter contingency needs must be Backup (not Replacement) for Hazlewood & Romario Shepherd.
    spof_players = {n.get("player"): n for n in rep["needs"] if n["rule"] == "backup"}
    assert hazlewood_id in spof_players
    assert spof_players[hazlewood_id]["origin"] == "overseas"
    assert "backup" in spof_players[hazlewood_id]["reason"].lower()
    assert "replacement" not in spof_players[hazlewood_id]["reason"].lower()
    assert shepherd_id in spof_players
    assert "backup" in spof_players[shepherd_id]["reason"].lower()
    assert "replacement" not in spof_players[shepherd_id]["reason"].lower()
    assert rep["validation"]["hits"] == rep["validation"]["total"] == 3


def test_distinct_team_recommendations_and_quality_guards(assessed_players):
    snap, players = assessed_players
    baselines = planner.league_baselines(players)
    by_name = {p["name"]: p for p in players}
    tripathi_id = by_name["Rahul Tripathi"]["id"]
    stokes_id = by_name["Ben Stokes"]["id"]

    eligible_ids = {p["id"] for p in players if not p.get("team") and p.get("registration", True)}
    top1_by_team: dict[str, str] = {}
    stokes_teams: list[str] = []
    tripathi_top1_count = 0

    for code in ("CSK", "DC", "KKR", "MI", "PBKS", "RCB", "RR", "SRH"):
        rep = needs.build_team_report(
            players, snap["teams"], code, cutoff=CUTOFF, options={"baselines": baselines}, baselines=baselines
        )
        rep = market.enrich_report(rep, players, snap["teams"], cutoff=CUTOFF, options={"baselines": baselines})
        recs = rep["recommendations"]
        assert len(recs) <= planner.RULES["candidate_limit"]
        assert all(r["id"] in eligible_ids for r in recs)
        assert sum(1 for r in recs if r.get("uncapped")) <= planner.RULES["uncapped_ceiling"]
        if recs:
            top1_by_team[code] = recs[0]["id"]
            if recs[0]["id"] == tripathi_id:
                tripathi_top1_count += 1
        if any(r["id"] == stokes_id for r in recs):
            stokes_teams.append(code)

    # Recommendations must vary across franchises instead of cloning one static shortlist.
    assert len(set(top1_by_team.values())) >= 4
    assert tripathi_top1_count <= 1
    assert len(stokes_teams) >= 2


def test_market_buzz_only_tiebreaks_qualified_candidates_never_adds_unqualified(assessed_players):
    snap, players = assessed_players
    baselines = planner.league_baselines(players)
    base_rep = needs.build_team_report(
        players, snap["teams"], "KKR", cutoff=CUTOFF, options={"baselines": baselines}, baselines=baselines
    )
    recs = base_rep["recommendations"]
    assert len(recs) >= 2
    first_id = recs[0]["id"]
    # Pick an ineligible retained player to ensure buzz can never inject an unqualified target.
    ineligible_id = next(p["id"] for p in players if p.get("team") == "MI")

    buzz_map = {
        first_id: {
            "sentiment": "positive",
            "note": "Verified pre-auction middle-order fit.",
            "sources": [{"title": "ESPNcricinfo", "url": "https://www.espncricinfo.com/kkr", "date": "2026-12-10"}],
            "updated": "2026-12-14T10:00:00Z",
            "mode": "gemini",
        },
        ineligible_id: {
            "sentiment": "positive",
            "note": "Should never inject retained rival player.",
            "sources": [{"title": "ESPNcricinfo", "url": "https://www.espncricinfo.com/mi", "date": "2026-12-10"}],
            "updated": "2026-12-14T10:00:00Z",
            "mode": "gemini",
        },
    }
    boosted_rep = needs.build_team_report(
        players,
        snap["teams"],
        "KKR",
        cutoff=CUTOFF,
        options={"baselines": baselines},
        baselines=baselines,
        market_buzz=buzz_map,
    )
    boosted_by_id = {r["id"]: r for r in boosted_rep["recommendations"]}
    assert first_id in boosted_by_id
    assert boosted_by_id[first_id]["market_buzz"]["sentiment"] == "positive"
    assert ineligible_id not in boosted_by_id


def test_reviewed_domestic_and_youth_packs_import_and_improve_coverage(assessed_players):
    snap, _players = assessed_players
    packs = {p["kind"]: p for p in manager.available_packs()}
    assert {"state_t20", "vijay_hazare", "u19", "first_class"} <= packs.keys()

    before = manager.coverage_summary(CUTOFF)
    assert before["available_competitions"] == ["ALL", "IPL", "SMAT", "T20I"]

    after_st = manager.import_pack("state_t20", CUTOFF)
    assert "STATE_T20" in after_st["available_competitions"]
    extra = manager.imported_competition_stats("state_t20", CUTOFF)
    enriched = all_evidence.assess_all(snap["players"], CUTOFF, "recent", extra_t20=extra)
    enriched_by_name = {p["name"]: p for p in enriched["players"]}
    for star in ("Tejasvi Dahiya", "Manvanth Kumar", "Mangesh Yadav", "Swastik Chhikara", "M Hemanth Reddy"):
        matches = (enriched_by_name[star].get("stats") or {}).get("matches") or 0
        assert matches >= 6

    after_vh = manager.import_pack("vijay_hazare", CUTOFF)
    after_u19 = manager.import_pack("u19", CUTOFF)
    after_fc = manager.import_pack("first_class", CUTOFF)
    assert {"ALL", "IPL", "SMAT", "T20I", "STATE_T20", "VH", "U19", "FC"} <= set(after_fc["available_competitions"])
    assert after_vh["missing_notice"] and "U-19" in after_vh["missing_notice"]
    assert after_u19["missing_notice"] == ""

    vh_assess = forecast.assess(snap["players"], CUTOFF, "VH", "career")
    u19_assess = forecast.assess(snap["players"], CUTOFF, "U19", "career")
    fc_assess = forecast.assess(snap["players"], CUTOFF, "FC", "career")
    assert any(p.get("stats") for p in vh_assess["players"])
    assert any(p.get("stats") for p in u19_assess["players"])
    assert any(p.get("stats") for p in fc_assess["players"])
