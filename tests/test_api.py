"""Offline contract tests against real 2027 inputs and a disposable SQLite database."""

import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace

import httpx
import pytest

from backend import app, assistant, history, store

EARLY = "2026-12-03"
REVISED = "2026-12-15"
LEGACY = "2026-12-16"
RCB = {"version": REVISED, "team": "RCB"}
pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
def anyio_backend():
    return "asyncio"


def _clear_app_caches():
    app._analyzed.cache_clear()
    app._careers.cache_clear()
    app._planning_assets.cache_clear()
    app._cached_team_report.cache_clear()


@pytest.fixture(autouse=True)
def isolated_database(monkeypatch):
    work = store.ROOT / ".local"
    work.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=work) as directory:
        tmp = Path(directory)
        monkeypatch.setattr(store, "DB", tmp / "test.sqlite")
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
        _clear_app_caches()
        store.initialize()
        yield
        _clear_app_caches()


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app.app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://localhost"
    ) as client:
        yield client


def player(snapshot, player_id):
    return next(p for p in snapshot["players"] if p["id"] == player_id)


def bid(player_id, amount):
    return {"id": player_id, "amount": amount}


def revision(version="test-version"):
    return {**store.load(REVISED), "version": version}


def test_reference_snapshots_reconcile():
    initial = store.load(EARLY)
    updated = store.load(REVISED)
    catalog = store.catalog()
    assert catalog["current"] == REVISED
    assert [row["version"] for row in catalog["versions"]] == [REVISED, EARLY]
    for snapshot, listed, purse, members, links in (
        (initial, 282, 29560, 184, 383),
        (updated, 296, 30530, 182, 399),
    ):
        assert len(snapshot["teams"]) == 10
        assert (
            sum(t["purse"] for t in snapshot["teams"])
            == snapshot["total_purse"]
            == purse
        )
        assert sum(t["size"] for t in snapshot["teams"]) == members
        assert sum(p["shortlisted"] is True for p in snapshot["players"]) == listed
        assert (
            len({p["cricsheet"] for p in snapshot["players"] if p["cricsheet"]})
            == links
        )
        assert all(
            s["date"] <= snapshot["effective"] for s in snapshot["sources"].values()
        )
        assert all(p["sold"] is None for p in snapshot["players"])
    assert player(initial, "A75")["status"] == "Shortlisted"
    assert player(updated, "A75")["status"] == "Removed"
    assert player(initial, "R86")["team"] == "LSG"
    assert player(updated, "R86")["status"] == "Withdrawn"
    assert player(updated, "R9")["team"] == "CSK"


def insert_legacy(db, version, effective, phase):
    # Test-only metadata, with no actual auction facts or later player records.
    payload = json.dumps({"version": version, "effective": effective, "phase": phase})
    db.execute(
        "INSERT INTO snapshots VALUES(?,?,?,?,?)",
        (version, effective, version, payload, store.now()),
    )
    db.execute("INSERT OR REPLACE INTO current VALUES(1,?)", (version,))
    store.log(db, "Published", version)
    saved = db.execute(
        "INSERT INTO scenarios(version,team,title,request,saved) VALUES(?,?,?,?,?)",
        (
            version,
            "MI",
            "Legacy plan",
            json.dumps({"version": version, "team": "MI"}),
            store.now(),
        ),
    )
    return saved.lastrowid


@pytest.mark.parametrize("previous,expected", [(LEGACY, REVISED), (EARLY, EARLY)])
def test_upgrade_keeps_old_bytes_and_respects_earlier_user_selection(
    monkeypatch, previous, expected
):
    first = store.load(EARLY)
    monkeypatch.setattr(store, "DB", store.DB.with_name("upgrade.sqlite"))
    store.migrate()
    store.publish([first])
    with store.connection() as db:
        insert_legacy(db, LEGACY, LEGACY, "Pre-auction")
        db.execute("DROP VIEW scouting_scenarios")
        db.execute("DROP VIEW scouting_snapshots")
        db.execute("PRAGMA user_version=1")
        original = db.execute(
            "SELECT payload FROM snapshots WHERE version=?", (LEGACY,)
        ).fetchone()[0]
        if previous == EARLY:
            db.execute("UPDATE current SET version=?", (EARLY,))
    store.initialize()
    catalog = store.catalog()
    assert catalog["current"] == expected
    assert {row["version"] for row in catalog["versions"]} == {EARLY, REVISED}
    assert catalog["scenarios"] == []
    with store.connection() as db:
        assert (
            db.execute(
                "SELECT payload FROM snapshots WHERE version=?", (LEGACY,)
            ).fetchone()[0]
            == original
        )
    assert player(store.load(REVISED), "R9")["team"] == "CSK"
    with pytest.raises(ValueError, match="not found"):
        store.rollback(LEGACY)


def test_batch_rolls_back_all_documents_when_external_id_is_reassigned():
    broken = revision("conflict")
    player(broken, "A4")["id"] = "new-ID-for-existing-player"
    before = store.catalog()
    with pytest.raises(ValueError, match="already belongs"):
        store.publish([revision("would-be-published"), broken])
    after = store.catalog()
    assert after["versions"] == before["versions"]
    assert after["current"] == before["current"]
    assert after["runs"][0]["result"] == "Failed"
    assert after["runs"][1:] == before["runs"]


def test_historical_versions_immutable_and_replayable():
    before = store.catalog()
    edited = store.load(REVISED)
    player(edited, "A4")["base"] += 10
    with pytest.raises(ValueError, match="Immutable"):
        store.publish([edited])
    assert store.catalog()["versions"] == before["versions"]
    store.rollback(EARLY)
    assert store.catalog()["current"] == EARLY
    store.initialize()
    assert store.catalog()["current"] == EARLY
    # Identical documents can be imported again without duplicating facts.
    store.publish(store.bundled())
    assert store.catalog()["current"] == REVISED
    assert store.catalog()["versions"] == before["versions"]
    with pytest.raises(ValueError, match="not found"):
        store.rollback("unknown")
    assert store.catalog()["current"] == REVISED


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"cricsheet": "ffffffff"}, "Unknown Cricsheet"),
        ({"name": "Reassigned identity"}, "Review identity"),
        ({"registration": False}, "shortlist"),
        ({"status": "Registered"}, "registration"),
        ({"status": "Removed"}, "shortlist"),
        ({"availability": "unavailable"}, "Unavailable"),
        ({"team": "MI"}, "membership"),
        ({"base": 75.5}, "integer"),
        ({"base": 0}, "greater"),
        ({"base": 7_500_000}, "less than"),
        ({"sold": 120}, "sold"),
        ({"status": "Sold"}, "status"),
        ({"status": "Unsold"}, "status"),
        ({"country": "England"}, "country"),
        ({"source": "no-citation"}, "citation"),
    ],
)
def test_invalid_player_record_does_not_activate(change, reason):
    doc = revision()
    player(doc, "A4").update(change)
    with pytest.raises(ValueError, match=reason):
        store.publish([doc])
    assert store.catalog()["current"] == REVISED


def test_duplicate_rows_invalid_totals_and_future_data():
    doc = revision()
    doc["players"].append(player(doc, "A4"))
    with pytest.raises(ValueError, match="Duplicate identity"):
        store.publish([doc])
    doc = revision()
    player(doc, "A4")["cricsheet"] = player(doc, "A1")["cricsheet"]
    with pytest.raises(ValueError, match="Duplicate identity"):
        store.publish([doc])
    doc = revision()
    doc["teams"][0]["size"] += 1
    with pytest.raises(ValueError, match="membership"):
        store.publish([doc])
    doc = revision()
    doc["sources"][doc["source"]]["date"] = "2027-01-01"
    with pytest.raises(ValueError, match="future source"):
        store.publish([doc])
    for update, reason in (
        ({"phase": "Complete"}, "phase"),
        ({"phase": "In progress"}, "phase"),
        ({"effective": LEGACY}, "cutoff"),
        ({"listed": 295}, "Shortlist count"),
        ({"total_purse": 31131}, "purse sum"),
        ({"effective": "2030-01-01"}, "timestamp"),
    ):
        with pytest.raises(ValueError, match=reason):
            store.publish([{**revision(), **update}])


def test_import_from_disk_rejects_ambiguous_and_oversize_documents():
    path = store.DB.with_suffix(".json")
    path.write_text(json.dumps({**revision(), "effective": LEGACY}), encoding="utf8")
    with pytest.raises(ValueError, match="cutoff"):
        store.import_file(path)
    for body in (b'{"version":"a","version":"b"}', b'{"version"', b"x" * 4_000_001):
        path.write_bytes(body)
        with pytest.raises(ValueError):
            store.import_file(path)
        assert store.catalog()["runs"][0]["result"] == "Failed"
        assert store.catalog()["current"] == REVISED
    doc = revision()
    path.write_text(json.dumps(doc), encoding="utf-8-sig")
    store.import_file(path)
    assert store.catalog()["current"] == doc["version"]
    assert store.load(doc["version"]) == doc


async def test_pre_auction_rankings_are_self_contained(client, monkeypatch):
    with monkeypatch.context() as isolated:
        isolated.setattr(store, "DATA", store.DB.parent)
        before = await client.get("/api/season", params={"version": REVISED})
        picks = await client.post("/api/targets", json=RCB)
        plan = await workspace(client)
        assert before.status_code == picks.status_code == 200
        eligible = {c["id"] for c in plan["candidates"]}
        assert picks.json()["suggestions"]
        assert {p["id"] for p in picks.json()["suggestions"]} <= eligible
    assert (await client.get("/api/review")).status_code == 404
    assert (await client.get("/api/shortlist/RCB")).status_code == 404
    assert (
        await client.get("/api/season", params={"version": REVISED})
    ).json() == before.json()
    assert store.catalog()["current"] == REVISED


@pytest.mark.parametrize(
    "day,phase",
    [(LEGACY, "Pre-auction"), (REVISED, "In progress"), (REVISED, "Complete")],
)
async def test_database_guards_cover_catalog_restore_and_compute_endpoints(
    client, day, phase
):
    version = "hidden"
    with store.connection() as db:
        scenario_id = insert_legacy(db, version, day, phase)
    store.initialize()
    result = (await client.get("/api/catalog")).json()
    assert result["current"] == REVISED
    assert all(s["version"] != version for s in result["versions"])
    assert all(run["detail"] != version for run in result["runs"])
    assert result["scenarios"] == []
    with pytest.raises(ValueError, match="not found"):
        store.load(version)
    assert (await client.get(f"/api/scenarios/{scenario_id}")).status_code == 422
    for path in ("season", "similar/A4"):
        assert (
            await client.get("/api/" + path, params={"version": version})
        ).status_code == 422
    bad_plan = {**RCB, "version": version}
    for path in ("workspace", "targets"):
        assert (await client.post("/api/" + path, json=bad_plan)).status_code == 422
    assert (
        await client.post(
            "/api/scenarios", json={"title": "Hidden plan", "plan": bad_plan}
        )
    ).status_code == 422


async def test_scope_checked_before_returning_cached_analysis(client):
    version = "cached"
    store.publish([revision(version)])
    assert (
        await client.get("/api/season", params={"version": version})
    ).status_code == 200
    with store.connection() as db:
        db.execute(
            "UPDATE snapshots SET effective=? WHERE version=?", (LEGACY, version)
        )
    assert (
        await client.get("/api/season", params={"version": version})
    ).status_code == 422


async def test_registry_only_players_can_be_scouted_without_bidding(client):
    doc = revision("registered")
    row = player(doc, "A4")
    row.update(status="Registered", shortlisted=False, registration=True, base=None)
    doc["listed"] -= 1
    store.publish([doc])
    params = {**RCB, "version": doc["version"]}
    candidates = await client.post("/api/targets", json=params)
    assert candidates.status_code == 200
    pick = next(p for p in candidates.json()["suggestions"] if p["id"] == "A4")
    assert not pick["eligible"] and pick["value"] is None
    assert all(
        p["id"] != "A4" for p in (await workspace(client, **params))["candidates"]
    )
    response = await client.post(
        "/api/workspace", json={**params, "bids": [bid("A4", 300)]}
    )
    assert response.status_code == 422 and "ineligible" in response.json()["detail"]


@pytest.mark.parametrize("team,focus", [("LSG", "opener"), ("RCB", "finisher")])
async def test_role_focus_and_hypothetical_absence(client, team, focus):
    params = {"version": REVISED, "team": team, "focus": focus}
    report = (await client.post("/api/targets", json=params)).json()
    assert report["suggestions"] and report["xi"]["feasible"]
    assert all(focus in p["skills"] for p in report["suggestions"])
    team_ids = {p["id"] for p in store.load(REVISED)["players"] if p["team"] == team}
    picks = report["xi"]["players"]
    assert len(picks) == 11 and all(p["id"] in team_ids for p in picks)
    missing = picks[0]["id"]
    absent = (
        await client.post(
            "/api/targets", json={**params, "absent": [missing], "focus": None}
        )
    ).json()
    assert absent["absent"] == [missing]
    assert all(p["id"] != missing for p in absent["xi"]["players"])
    assert any(p["backup_for"] == missing for p in absent["suggestions"])
    assert (await client.post("/api/targets", json=params)).json() == report


async def test_target_validation(client):
    for change in [
        {"team": "unknown"},
        {"absent": ["A4"]},
        {"absent": ["R153", "R153"]},
        {"targets": {"opener": -1}},
        {"targets": {"other": 2}},
        {"focus": "all"},
        {"cover_for": "A4"},
        {"bids": [bid("A4", 75)]},
    ]:
        response = await client.post("/api/targets", json={**RCB, **change})
        assert response.status_code == 422


async def workspace(client, **changes):
    response = await client.post("/api/workspace", json={**RCB, **changes})
    assert response.status_code == 200, response.text[:500]
    return response.json()


async def test_form_to_auction_to_lineups_and_saved_scenario(client):
    season = (await client.get("/api/season", params={"version": REVISED})).json()
    initial = await workspace(client)
    assert (
        initial["purse"] == 1415 and initial["slots"] == 5 and initial["overseas"] == 1
    )
    gap = initial["before"]["gaps"][0]
    target = next(
        player(season, offer["id"])
        for offer in initial["candidates"]
        if gap["key"] in offer["fills"] and offer["value"]
    )
    proposed = [bid(target["id"], target["base"] + 5)]
    revised = await workspace(client, bids=proposed, locked=[target["id"]])
    assert revised["before"] == initial["after"]
    assert revised["after"]["rated"] == initial["after"]["rated"] + 1
    assert revised["after"]["score"] != initial["after"]["score"]
    assert all(
        "target" not in d and "gap" not in d for d in revised["after"]["departments"]
    )
    assert revised["purse"] == initial["purse"] - proposed[0]["amount"]
    assert revised["slots"] == 4
    assert revised["overseas"] == 1 - target["overseas"]
    assert not any(x["id"] == target["id"] for x in revised["candidates"])
    assert set(revised["lineups"]) == {"balanced", "batting", "bowling"}
    for lineup in revised["lineups"].values():
        ids = {p["id"] for p in lineup["players"]}
        assert lineup["feasible"] and len(ids) == 11
        assert target["id"] in ids and ids <= set(revised["ids"])
        assert (
            lineup["overseas"] <= 4
            and lineup["keepers"] >= 1
            and lineup["bowlers"] >= 5
        )
    saved = await client.post(
        "/api/scenarios", json={"title": "RCB demo", "plan": {**RCB, "bids": proposed}}
    )
    assert saved.status_code == 200
    saved_id = saved.json()["id"]
    assert (await client.get("/api/catalog")).json()["scenarios"][0]["id"] == saved_id
    store.rollback(EARLY)
    restored = (await client.get(f"/api/scenarios/{saved_id}")).json()
    assert restored["bids"] == proposed and restored["version"] == REVISED
    assert (await workspace(client, **restored))["after"] == revised["after"]
    assert (await workspace(client, bids=[]))["after"] == initial["before"]
    assert (
        await client.get("/api/season", params={"version": REVISED})
    ).json() == season


async def test_backend_enforces_purse_slots_eligibility_and_integer_bids(client):
    for bids, reason in (
        ([bid("A1", 199)], "reserve"),
        ([bid("A4", 1416)], "1415 lakh"),
        ([bid("A4", 1300), bid("A9", 120)], "115 lakh"),
        ([bid("A4", 100)] * 2, "Already bought"),
        ([bid("A1", 200), bid("A2", 200)], "8 overseas"),
        ([bid("R1", 100)], "ineligible"),
        ([bid("A75", 200)], "ineligible"),
        ([bid("R115", 200)], "ineligible"),
        ([bid("R9", 200)], "ineligible"),
        ([bid("unknown", 200)], "ineligible"),
    ):
        res = await client.post("/api/workspace", json={**RCB, "bids": bids})
        assert res.status_code == 422 and reason in res.json()["detail"]
    domestic = [bid(p, 200) for p in ("A4", "A9", "A18", "A20")]
    full = await workspace(client, team="GT", bids=domestic[:3])
    assert full["slots"] == 0 and not full["basket"]["feasible"]
    res = await client.post(
        "/api/workspace", json={**RCB, "team": "GT", "bids": domestic}
    )
    assert res.status_code == 422 and "25 squad" in res.json()["detail"]
    for amount in (0, -1, 75.5, 75.0, True, "75", 7_500_000):
        res = await client.post(
            "/api/workspace", json={**RCB, "bids": [bid("A4", amount)]}
        )
        assert res.status_code == 422
    assert (await workspace(client, bids=[bid("A4", 1415)]))["purse"] == 0
    assert not (await workspace(client, budget=0))["basket"]["feasible"]
    saved = await client.post(
        "/api/scenarios",
        json={"title": "Invalid", "plan": {**RCB, "bids": [bid("A75", 200)]}},
    )
    assert saved.status_code == 422
    assert store.catalog()["scenarios"] == []


async def test_snapshot_cutoff_registration_and_missing_evidence(client):
    params = {"version": EARLY, "competition": "SMAT"}
    initial = (await client.get("/api/season", params=params)).json()
    later = (
        await client.get("/api/season", params={**params, "version": REVISED})
    ).json()
    early_dates = [p["stats"]["end"] for p in initial["players"] if p["stats"]]
    latest = [p["stats"]["end"] for p in later["players"] if p["stats"]]
    assert max(early_dates) <= EARLY < max(latest) <= REVISED
    assert player(initial, "A75")["eligible"] and not player(later, "A75")["eligible"]
    assert all(
        p["stats"] is None or p["stats"]["competition"] == "SMAT"
        for p in initial["players"]
    )
    newcomer = next(p for p in later["players"] if p["cricsheet"] is None)
    assert newcomer["stats"] is None and newcomer["rating"] is None
    assert (
        await client.get(
            "/api/similar/" + newcomer["id"], params=params | {"version": REVISED}
        )
    ).json() == []
    assert (await client.get("/api/similar/unknown", params=params)).status_code == 404
    selected = next(p for p in initial["players"] if p["vector"])
    peers = (await client.get("/api/similar/" + selected["id"], params=params)).json()
    assert peers and all(
        player(initial, p["id"])["pool"] == selected["pool"] for p in peers
    )
    assert [p["score"] for p in peers] == sorted(
        (p["score"] for p in peers), reverse=True
    )


async def test_inputs_availability_and_failures(client, monkeypatch):
    for patch in (
        {"team": "XXX"},
        {"version": "missing"},
        {"budget": -1},
        {"targets": {"wrong": 1}},
        {"competition": "unrecognized"},
        {"window": "tomorrow"},
        {"purse": 99999},
    ):
        res = await client.post("/api/workspace", json={**RCB, **patch})
        assert res.status_code == 422
    res = await client.post(
        "/api/workspace", json=RCB, headers={"Origin": "https://example.com"}
    )
    assert res.status_code == 403
    assert (await client.post("/api/workspace", content=b"{}")).status_code == 415
    assert (
        await client.post("/api/workspace", json={"huge": "x" * 33000})
    ).status_code == 413
    impossible = await workspace(client, allow_unknown=False)
    for xi in impossible["lineups"].values():
        assert not xi["feasible"] and "availability" in xi["reason"]
    missing = await client.get("/api/scenarios/999999")
    assert missing.status_code == 422 and "Unknown scenario" in missing.json()["detail"]

    def fail(*args, **kwargs):
        raise RuntimeError("No optimum available")

    monkeypatch.setattr(app.opt, "xi", fail)
    res = await client.post(
        "/api/scenarios", json={"title": "Solver failure", "plan": RCB}
    )
    assert res.status_code == 503 and "No optimum" in res.json()["detail"]
    assert store.catalog()["scenarios"] == []


async def test_measured_cached_reads_and_optimization(client):
    """Print wall-clock timings without imposing a machine-dependent CI deadline."""
    history._stats.cache_clear()
    start = perf_counter()
    response = await client.get("/api/season", params={"version": REVISED})
    assert response.status_code == 200
    print(f"\nFirst season response {(perf_counter() - start) * 1000:.1f} ms")
    reads, solves = [], []
    for team in sorted(store.CODES):
        start = perf_counter()
        response = await client.get("/api/season", params={"version": REVISED})
        assert response.status_code == 200
        reads.append((perf_counter() - start) * 1000)
        start = perf_counter()
        work = await workspace(client, team=team)
        solves.append((perf_counter() - start) * 1000)
        assert all(xi["feasible"] for xi in work["lineups"].values())
        assert work["basket"]["cost"] <= work["purse"]
    for task, times in (("Cached season", reads), ("Basket and three XIs", solves)):
        print(
            f"{task}, n={len(times)}: median {median(times):.1f} ms, max {max(times):.1f} ms"
        )


async def test_team_selection_independent_of_scouting_and_legacy_quotas(client):
    baseline = await workspace(client)
    lineup = baseline["lineups"]["balanced"]
    names = {p["name"] for p in lineup["players"]}
    assert {"Jitesh Sharma", "Suyash Sharma", "Romario Shepherd"} <= names
    assert names.isdisjoint({"Kanishk Chouhan", "Jordan Cox", "Vicky Ostwal"})
    assert lineup["coverage"] is None
    assert lineup["objective"] == pytest.approx(
        sum(p["points"] for p in lineup["players"])
    )
    for league in ("IPL", "SMAT", "T20I", "ALL"):
        other = await workspace(
            client,
            competition=league,
            window="career",
            targets={"keeper": 25, "spin": 0},
            reward_coverage=True,
        )
        assert other == baseline
    offered = [
        p["backup_for"] for p in baseline["basket"]["players"] if p["backup_for"]
    ]
    assert len(offered) == len(set(offered))


async def test_filtered_player_evidence_and_named_cover(client):
    season = (
        await client.get(
            "/api/season", params={"version": REVISED, "competition": "ALL"}
        )
    ).json()
    vicky = player(season, "R164")
    assert vicky["hand"] == "RHB" and "Orthodox" in vicky["style"]
    assert vicky["bio"]["role"] == "Bowler"
    jitesh = player(season, "R151")
    assert jitesh["stats"]["competitions"] == {"IPL": 45, "SMAT": 11, "T20I": 7}
    assert "173 runs" in jitesh["form"]["summary"]
    params = {**RCB, "cover_for": "R160"}
    result = (await client.post("/api/targets", json=params)).json()
    assert result["suggestions"]
    first = result["suggestions"][0]
    assert "strike rate" in first["tradeoff"]
    assert "expensive" in first["tradeoff"]
    assert "Kanishk Chouhan" in result["cover"][0]["fallback"]
    assert "pace overs" in result["cover"][0]["fallback"]
    assert any(p["id"] == "R160" for p in result["xi"]["players"])
    for r in result["suggestions"]:
        assert r["backup_for"] == "R160"
        assert {"pace", "allrounder", "finisher"} <= set(r["skills"])
        assert "Romario Shepherd" in r["assignment"] and "No. 7" in r["assignment"]
        assert r["fit"] == pytest.approx(sum(r["components"].values()))
        assert "of 3 covered" not in r["reason"]
    out = (
        await client.post("/api/targets", json={**params, "absent": ["R160"]})
    ).json()
    assert "Replacement for Romario Shepherd" in out["suggestions"][0]["assignment"]
    assert all(p["id"] != "R160" for p in out["xi"]["players"])
    assert (
        await client.post(
            "/api/targets", json={**params, "competition": "SMAT", "window": "career"}
        )
    ).json() == result


async def test_workspace_report_plan_preview_tactical_and_2024_25(client):
    initial = await workspace(client)
    report = initial["report"]
    assert initial["cutoff"] == REVISED
    assert initial["roster_digest"] == report["roster_digest"]
    assert initial["scoring_version"] == report["scoring_version"]
    assert len(report["slots"]) == 11
    assert "bowling" in report and "needs" in report and "market" in report

    # Window 2024-25 limits stats to <= 2025-12-31
    s2425 = (
        await client.get(
            "/api/season",
            params={"version": REVISED, "competition": "IPL", "window": "2024-25"},
        )
    )
    assert s2425.status_code == 200
    ends = [p["stats"]["end"] for p in s2425.json()["players"] if p["stats"]]
    assert ends and max(ends) <= "2025-12-31"

    # Previewing an eligible target via POST /api/plan does not buy or spend purse
    target_id = report["recommendations"][0]["id"]
    preview_res = await client.post("/api/plan", json={**RCB, "preview": target_id})
    assert preview_res.status_code == 200, preview_res.text[:400]
    preview_report = preview_res.json()
    assert len(preview_report["slots"]) == 11
    assert preview_report["cutoff"] == REVISED

    # Tactical choice moves an existing squad member without purchasing or duplicating them
    squad_player = next(p for p in store.load(REVISED)["players"] if p["team"] == "RCB")
    tact_res = await client.post(
        "/api/plan", json={**RCB, "tactical": {"1": squad_player["id"]}}
    )
    assert tact_res.status_code == 200, tact_res.text[:400]
    tact_slots = tact_res.json()["slots"]
    assert tact_slots[0]["id"] == squad_player["id"]
    assert tact_slots[0]["status"] == "Tactical choice"
    assigned_ids = [s["id"] for s in tact_slots if s["id"]]
    assert len(assigned_ids) == len(set(assigned_ids))
    assert (await workspace(client))["purse"] == initial["purse"]

    # Ineligible preview target is rejected cleanly
    bad_preview = await client.post("/api/plan", json={**RCB, "preview": "A75"})
    assert bad_preview.status_code == 422


async def test_manager_coverage_and_reviewed_imports_unlock_competitions(client):
    mgr = await client.get("/api/manager", params={"version": REVISED})
    assert mgr.status_code == 200
    data = mgr.json()
    assert data["cutoff"] == REVISED
    assert data["available_competitions"] == ["ALL", "IPL", "SMAT", "T20I"]
    assert "not imported" in data["missing_notice"]

    # Unimported competitions return 422 cleanly
    assert (
        await client.get(
            "/api/season", params={"version": REVISED, "competition": "U19"}
        )
    ).status_code == 422

    # Post-cutoff and social-media imports must be rejected
    bad_date = await client.post(
        "/api/manager/import",
        json={
            "kind": "news",
            "version": REVISED,
            "rows": [
                {
                    "player_id": "A4",
                    "player_name": "Test Player",
                    "team": "RCB",
                    "reported_teams": ["RCB"],
                    "text": "Post-cutoff note.",
                    "sentiment": "positive",
                    "source": "ESPNcricinfo",
                    "url": "https://www.espncricinfo.com/story/post-cutoff",
                    "date": "2026-12-16",
                }
            ],
        },
    )
    assert bad_date.status_code == 422

    bad_social = await client.post(
        "/api/manager/import",
        json={
            "kind": "news",
            "version": REVISED,
            "rows": [
                {
                    "player_id": "A4",
                    "player_name": "Test Player",
                    "team": "RCB",
                    "reported_teams": ["RCB"],
                    "text": "Unverified tweet.",
                    "sentiment": "mixed",
                    "source": "Social",
                    "url": "https://x.com/example/status/1",
                    "date": "2026-12-14",
                }
            ],
        },
    )
    assert bad_social.status_code == 422

    # Valid U-19, Vijay Hazare, matchups, and news imports unlock features atomically
    a4 = player(store.load(REVISED), "A4")
    u19_res = await client.post(
        "/api/manager/import",
        json={
            "kind": "u19",
            "version": REVISED,
            "rows": [
                {
                    "player_id": a4["id"],
                    "player_name": a4["name"],
                    "cricsheet": a4["cricsheet"],
                    "season": "2025-26",
                    "matches": 5,
                    "innings": 5,
                    "runs": 210,
                    "balls": 140,
                    "dismissals": 4,
                    "fours": 18,
                    "sixes": 9,
                    "bowl_balls": 0,
                    "wickets": 0,
                    "conceded": 0,
                    "spells": 0,
                    "openings": 5,
                    "death_balls": 15,
                    "source": "BCCI Domestic",
                    "url": "https://www.bcci.tv/domestic/u19-test",
                    "date": "2026-12-10",
                }
            ],
        },
    )
    assert u19_res.status_code == 200
    assert "U19" in u19_res.json()["available_competitions"]

    vh_res = await client.post(
        "/api/manager/import",
        json={
            "kind": "vijay_hazare",
            "version": REVISED,
            "rows": [
                {
                    "player_id": a4["id"],
                    "player_name": a4["name"],
                    "cricsheet": a4["cricsheet"],
                    "season": "2025-26",
                    "matches": 6,
                    "innings": 6,
                    "runs": 320,
                    "balls": 250,
                    "dismissals": 4,
                    "fours": 28,
                    "sixes": 12,
                    "bowl_balls": 0,
                    "wickets": 0,
                    "conceded": 0,
                    "spells": 0,
                    "openings": 0,
                    "death_balls": 45,
                    "source": "BCCI Domestic",
                    "url": "https://www.bcci.tv/domestic/vh-test",
                    "date": "2026-12-12",
                }
            ],
        },
    )
    assert vh_res.status_code == 200
    assert "VH" in vh_res.json()["available_competitions"]

    cat = (await client.get("/api/catalog")).json()
    assert {"U19", "VH"} <= set(cat["available_competitions"])

    u19_season = await client.get(
        "/api/season", params={"version": REVISED, "competition": "U19"}
    )
    assert u19_season.status_code == 200
    assert player(u19_season.json(), "A4")["stats"]["runs"] == 210

    vh_season = await client.get(
        "/api/season", params={"version": REVISED, "competition": "VH"}
    )
    assert vh_season.status_code == 200
    assert player(vh_season.json(), "A4")["stats"]["runs"] == 320

    matchup_res = await client.post(
        "/api/manager/import",
        json={
            "kind": "matchups",
            "version": REVISED,
            "rows": [
                {
                    "player_id": a4["id"],
                    "player_name": a4["name"],
                    "cricsheet": a4["cricsheet"],
                    "bowler_type": "spin",
                    "balls": 48,
                    "runs": 82,
                    "dismissals": 1,
                    "fours": 6,
                    "sixes": 5,
                    "source": "Cricsheet Extract",
                    "url": "https://cricsheet.org/matches/",
                    "date": "2026-12-14",
                }
            ],
        },
    )
    assert matchup_res.status_code == 200

    news_res = await client.post(
        "/api/manager/import",
        json={
            "kind": "news",
            "version": REVISED,
            "rows": [
                {
                    "player_id": a4["id"],
                    "player_name": a4["name"],
                    "team": "RCB",
                    "reported_teams": ["RCB", "MI"],
                    "text": "Pre-auction scouting interest logged.",
                    "sentiment": "positive",
                    "source": "ESPNcricinfo",
                    "url": "https://www.espncricinfo.com/story/scouting-interest",
                    "date": "2026-12-14",
                }
            ],
        },
    )
    assert news_res.status_code == 200


async def test_assistant_endpoints_mocked_and_secret_free(client, monkeypatch):
    # Without keys, status is local and assistant returns deterministic local explanations
    st0 = (await client.get("/api/assistant/status")).json()
    assert st0["keys"] == 0 and st0["mode"] == "local"

    local_rules = await client.post(
        "/api/assistant", json={"plan": RCB, "topic": "rules"}
    )
    assert local_rules.status_code == 200
    assert local_rules.json()["mode"] == "local"
    assert "18–25" in local_rules.json()["text"]

    # With mocked Gemini key, valid JSON passes and bad facts fall back safely without leaking key
    secret = "AIzaTestApiSecretDoNotExpose7777"
    monkeypatch.setenv("GEMINI_API_KEY1", secret)

    class FakeModels:
        def __init__(self, payload: dict):
            self.payload = payload

        def generate_content(self, **kwargs):
            return SimpleNamespace(text=json.dumps(self.payload), parsed=None, candidates=[])

    class FakeClient:
        def __init__(self, *, api_key: str, http_options=None):
            self.models = FakeModels(
                {
                    "text": "IPL 2025-27 cycle specifies 18-25 squad players, max 4 overseas in XI, and Impact Player.",
                    "sources": [
                        {
                            "title": "IPL Docs",
                            "url": "https://www.iplt20.com/documents",
                            "date": "2026-12-10",
                        }
                    ],
                }
            )

    monkeypatch.setattr(assistant.genai, "Client", FakeClient)
    st1 = (await client.get("/api/assistant/status")).json()
    assert st1["keys"] == 1 and st1["mode"] == "ready"
    assert secret not in json.dumps(st1)

    ai_rules = await client.post(
        "/api/assistant", json={"plan": RCB, "topic": "rules"}
    )
    assert ai_rules.status_code == 200
    body = ai_rules.json()
    assert body["mode"] == "gemini"
    assert body["note"] == "AI-summarized, verify against official source"
    assert secret not in json.dumps(body)

    # Contradictory purse claim triggers DB-fact rejection -> local fallback without leaking secret
    class BadPurseClient:
        def __init__(self, *, api_key: str, http_options=None):
            self.models = FakeModels(
                {
                    "text": f"RCB has purse of ₹9999 lakh (key={secret}).",
                    "sources": [
                        {
                            "title": "IPL Docs",
                            "url": "https://www.iplt20.com/documents",
                            "date": "2026-12-10",
                        }
                    ],
                }
            )

    monkeypatch.setattr(assistant.genai, "Client", BadPurseClient)
    fb = await client.post(
        "/api/assistant", json={"plan": RCB, "topic": "need", "subject": "pace"}
    )
    assert fb.status_code == 200
    fb_body = fb.json()
    assert fb_body["mode"] == "local (fallback)"
    assert secret not in json.dumps(fb_body)
    assert "AIza" not in json.dumps(fb_body)
    with store.connection() as db:
        rows = db.execute("SELECT error FROM ai_usage_log").fetchall()
        assert all(secret not in str(r[0]) for r in rows)


async def test_manager_packs_and_assistant_scout_team_endpoints(client, monkeypatch):
    packs_res = await client.get("/api/manager/packs")
    assert packs_res.status_code == 200
    pack_kinds = {p["kind"] for p in packs_res.json()}
    assert {"state_t20", "vijay_hazare", "u19", "first_class"} <= pack_kinds

    bad_pack = await client.post(
        "/api/manager/import-pack", json={"kind": "invalid_pack", "version": REVISED}
    )
    assert bad_pack.status_code == 422

    imp_st = await client.post(
        "/api/manager/import-pack", json={"kind": "state_t20", "version": REVISED}
    )
    assert imp_st.status_code == 200
    assert "STATE_T20" in imp_st.json()["available_competitions"]

    secret = "AIzaTestApiSecretScoutDoNotExpose99"
    monkeypatch.setenv("GEMINI_API_KEY1", secret)
    ws_before = await workspace(client)
    first_rec_id = ws_before["report"]["recommendations"][0]["id"]

    class FakeModels:
        def generate_content(self, **kwargs):
            return SimpleNamespace(
                text=json.dumps(
                    {
                        "summary": "Pre-auction scouting checks note domestic momentum.",
                        "items": [
                            {
                                "player_id": first_rec_id,
                                "sentiment": "positive",
                                "note": "Verified domestic white-ball strike-rate surge before cutoff.",
                                "reported_teams": ["RCB"],
                                "source_url": "https://www.bcci.tv/domestic/smat",
                                "source_title": "BCCI",
                                "source_date": "2026-12-12",
                            }
                        ],
                        "sources": [
                            {
                                "title": "BCCI",
                                "url": "https://www.bcci.tv/domestic/smat",
                                "date": "2026-12-12",
                            }
                        ],
                    }
                ),
                parsed=None,
                candidates=[],
            )

    class FakeClient:
        def __init__(self, *, api_key: str, http_options=None):
            self.models = FakeModels()

    monkeypatch.setattr(assistant.genai, "Client", FakeClient)

    scout_res = await client.post("/api/assistant/scout-team", json=RCB)
    assert scout_res.status_code == 200
    scout_body = scout_res.json()
    assert scout_body["mode"] == "gemini"
    assert first_rec_id in scout_body["items"]
    assert secret not in json.dumps(scout_body)

    ws_after = await workspace(client)
    rec_after = next(
        r for r in ws_after["report"]["recommendations"] if r["id"] == first_rec_id
    )
    assert rec_after.get("market_buzz", {}).get("sentiment") == "positive"
    assert secret not in json.dumps(ws_after)


async def test_prediction_strength_endpoint_pre_auction_only(client):
    res = await client.get("/api/prediction/strength", params={"version": REVISED})
    assert res.status_code == 200
    assert res.headers.get("x-frame-options") == "DENY"
    assert res.headers.get("referrer-policy") == "no-referrer"
    assert res.headers.get("x-content-type-options") == "nosniff"
    body = res.json()
    assert body["cutoff"] == REVISED
    assert len(body["teams"]) == 10
    assert body["top_prospects"]
    assert body["validation"]["bowling_beats_baseline"] is True
    ws = await workspace(client)
    measured_recs = [r for r in ws["report"]["recommendations"] if r.get("value_impact")]
    assert measured_recs
    assert measured_recs[0]["value_impact"]["summary"]
    bad = await client.get("/api/prediction/strength", params={"version": LEGACY})
    assert bad.status_code in (400, 404, 422)
