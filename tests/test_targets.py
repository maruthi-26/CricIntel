"""The retained XI and scouting ranks must use only evidence at the chosen cutoff."""

import json

import pytest

from backend import analytics, history
from backend.store import DATA
from backend.targets import targets


@pytest.fixture(scope="module")
def baseline():
    return json.loads((DATA / "yesterday.json").read_text("utf-8"))


def analyze(snap, competition):
    games = history.stats(competition, "recent", snap["effective"])
    return analytics.analyze(
        [
            dict(
                p,
                competition=competition,
                stats=games.get(p.get("cricsheet")),
                eligible=p["status"] == "Shortlisted",
            )
            for p in snap["players"]
        ],
        snap["effective"],
    )["players"]


@pytest.fixture(scope="module")
def players(baseline):
    return analyze(baseline, "IPL")


def by_key(departments, key):
    return next(d for d in departments if d["key"] == key)


def test_all_teams_retained_only_and_individually_affordable(baseline, players):
    assert baseline["effective"] == "2026-12-15"
    assert len(baseline["teams"]) == 10
    by_id = {p["id"]: p for p in players}
    before = json.dumps(players)
    lists = set()
    for team in baseline["teams"]:
        result = targets(players, team["code"], purse=team["purse"])
        json.dumps(result, allow_nan=False)
        xi = result["xi"]
        assert xi["feasible"] and len({p["id"] for p in xi["players"]}) == 11
        assert xi["keepers"] >= 1 and xi["overseas"] <= 4 and xi["bowlers"] >= 5
        assert all(
            p["team"] == team["code"] and p["status"] in ("Retained", "Traded")
            for p in xi["players"]
        )
        assert len(result["suggestions"]) == 296
        assert len({row["id"] for row in result["suggestions"]}) == 296
        lists.add(tuple(row["id"] for row in result["suggestions"][:5]))
        for row in result["suggestions"]:
            p = by_id[row["id"]]
            assert (
                p.get("team") is None
                and p["registration"]
                and p["shortlisted"]
                and row["eligible"]
            )
            assert p["base"] <= team["purse"]
            assert row["fit"] == pytest.approx(sum(row["components"].values()))
            assert row["backup_for"] is None
            assert row["similarity"] is None
            if p["rating"] is None:
                assert row["value"] is None and row["components"]["performance"] == 0.0 and row["unmeasured"] is True
            else:
                assert row["value"] == pytest.approx(p["rating"] / p["base"])
    assert len(lists) > 1
    assert json.dumps(players) == before


def test_openers_have_observed_starts_and_no_double_credit(players):
    result = targets(players, "LSG", focus="opener")
    depth = by_key(result["departments"], "opener")
    assert (depth["count"], depth["target"], depth["gap"]) == (2, 3, 1)
    assert result["suggestions"]
    for row in result["suggestions"]:
        stats = next(p["stats"] for p in players if p["id"] == row["id"])
        assert stats["openings"] >= 3 and stats["openings"] * 2 >= stats["innings"]
        assert "Opened" in row["reason"]
        assert row["components"]["coverage"] == pytest.approx(20 / 3)
    # An opener need can overlap top-order depth. The larger deficit gets credit.
    edited = targets(players, "LSG", {"top": 8}, focus="opener")
    assert any(
        set(x["fills"]) == {"top", "opener"}
        and x["components"]["coverage"] == 20 * 5 / 8
        for x in edited["suggestions"]
    )


def test_finishers_have_death_evidence_even_without_a_gap(players):
    result = targets(players, "RCB", focus="finisher")
    assert result["suggestions"]
    assert by_key(result["departments"], "finisher")["gap"] == 0
    for row in result["suggestions"]:
        stats = next(p["stats"] for p in players if p["id"] == row["id"])
        assert stats["position"] > 5.5 and stats["innings"] >= 3
        assert stats["phases"]["death"]["balls"] >= 24
        assert "finisher" not in row["fills"]
    assert targets(players, "RCB", focus="finisher", purse=0)["suggestions"] == []


def test_unavailable_finisher_requests_replacements_without_mutation(players):
    tim = next(p for p in players if p["name"] == "Tim David")
    original = targets(players, "RCB")
    result = targets(players, "RCB", absent=[tim["id"]])
    depth = by_key(result["departments"], "finisher")
    assert depth["count"] == by_key(original["departments"], "finisher")["count"] - 1
    assert tim["id"] not in depth["ids"]
    assert tim["id"] not in {p["id"] for p in result["xi"]["players"]}
    first = result["suggestions"][0]
    assert first["backup_for"] == tim["id"] and tim["name"] in first["reason"]
    assert "finisher" in first["skills"]
    peer = next(p for p in players if p["id"] == first["id"])
    assert first["similarity"] == pytest.approx(
        analytics.cosine(tim["vector"], peer["vector"])
    )
    assert targets(players, "RCB") == original


def test_keeper_backup_and_infeasible_lineup(players):
    keepers = [
        p["id"] for p in players if p.get("team") == "KKR" and p["role"] == "keeper"
    ]
    result = targets(players, "KKR", absent=keepers)
    assert not result["xi"]["feasible"] and "wicketkeeper" in result["xi"]["reason"]
    assert result["suggestions"][0]["backup_for"] in keepers
    for row in result["suggestions"]:
        if row["backup_for"]:
            assert "keeper" in row["skills"]


@pytest.mark.parametrize("competition", ["SMAT", "T20I"])
def test_other_competitions_stay_separate(baseline, competition):
    players = analyze(baseline, competition)
    focused = targets(players, "LSG", focus="opener")
    assert focused["suggestions"]
    assert all(
        p["stats"]["competition"] == competition
        and p["stats"]["end"] <= baseline["effective"]
        for p in players
        if p["stats"]
    )


def test_registration_alone_never_enables_bids(players):
    changed = [p for p in players if p.get("team") == "MI"]
    entry = next(
        p for p in players if p.get("eligible") and p.get("rating") is not None
    )
    changed.extend(
        [
            dict(
                entry,
                id="registered",
                status="Registered",
                shortlisted=False,
                base=None,
            ),
            dict(entry, id="unavailable", availability="unavailable"),
            dict(entry, id="unverified", registration=None),
            dict(entry, id="wrong_pool", status="Removed"),
            dict(entry, id="costly", base=99),
            dict(entry, id="no_price", base=None),
            dict(entry, id="within_budget", base=98),
        ]
    )
    response = targets(changed, "MI", purse=98)
    pool = {x["id"]: x for x in response["suggestions"]}
    assert set(pool) == {"registered", "within_budget"}
    assert pool["within_budget"]["eligible"]
    assert not pool["registered"]["eligible"] and pool["registered"]["value"] is None
    assert "Scouting only" in pool["registered"]["reason"]


def test_absence_does_not_refund_overseas_or_squad_places(players):
    domestic = [p for p in players if p.get("team") == "MI" and not p["overseas"]]
    overseas = [dict(p, team="MI") for p in players if p.get("team") and p["overseas"]][
        :8
    ]
    candidates = [p for p in players if p["eligible"]]
    absent = [overseas[0]["id"]]
    full_overseas = targets(domestic + overseas + candidates, "MI", absent=absent)
    allowed = {p["id"] for p in candidates if not p["overseas"]}
    assert {p["id"] for p in full_overseas["suggestions"]} == allowed
    rest = [
        dict(p, team="MI")
        for p in players
        if p.get("team") == "RCB" and not p["overseas"]
    ][: 17 - len(domestic)]
    assert not targets(domestic + rest + overseas + candidates, "MI", absent=absent)[
        "suggestions"
    ]


@pytest.mark.parametrize(
    "invalid",
    [
        {"targets": {"opener": -1}},
        {"targets": {"middle": True}},
        {"targets": {"new": 3}},
        {"purse": 33.5},
        {"focus": "unrecognized"},
        {"absent": ["outside"]},
        {"absent": ["R1", "R1"]},
    ],
)
def test_invalid_requests_report_a_problem(players, invalid):
    with pytest.raises(ValueError):
        targets(players, "CSK", **invalid)

def test_lsg_batting_order_reflects_the_retained_opening_pair(players):
    report = targets(players, "LSG", focus="opener")
    xi = report["xi"]
    openers = by_key(report["departments"], "opener")
    assert xi["players"][0]["id"] in openers["ids"] and xi["players"][0]["duty"] == "opener"
    assert "R80" not in {p["id"] for p in xi["players"]}
    assert xi["coverage"]["filled"] == {"opener": 1, "middle": 2, "finisher": 1}
    assert xi["coverage"]["points"] == 24
    assert all(p["team"] == "LSG" for p in xi["players"])
    assert report["suggestions"][0]["fit"] == pytest.approx(38.39013)

