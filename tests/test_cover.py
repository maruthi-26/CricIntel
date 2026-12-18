"""Check real squad decisions and the cap on credit for economical spells."""

from itertools import combinations

import pytest

from backend import forecast, optimization, store, targets


@pytest.fixture(scope="module")
def players():
    snap = store.PreAuction.model_validate(store.bundled()[-1]).model_dump(mode="json")
    return forecast.assess(snap["players"], snap["effective"], "ALL", "recent")[
        "players"
    ]


def test_cover_chain_mentions_the_actual_deputy(players):
    search = targets.targets(players, "RCB", cover_for="R161")
    first = search["suggestions"][0]
    assert first["assignment"].startswith("Second backup for Suyash Sharma")
    assert "Vicky Ostwal" in first["fallback"]
    reserve = targets.targets(players, "RCB", cover_for="R164")
    assert "Cover for reserve Vicky Ostwal" in reserve["suggestions"][0]["assignment"]
    assert search["xi"] == reserve["xi"]
    assert all(p["id"] != "R164" for p in reserve["xi"]["players"])
    no_spend = targets.targets(players, "RCB", cover_for="R160", purse=0)
    assert no_spend["suggestions"] == [] and no_spend["xi"] == reserve["xi"]


def test_control_bonus_requires_recent_measured_evidence():
    p = {
        "role": "bowler",
        "form": {"score": 55, "trust": "Developing"},
        "stats": {"recent": [{"bowl_balls": 24, "conceded": 24}]},
    }
    assert optimization._control(p) == pytest.approx(3 * 24 / 60)
    p["form"]["trust"] = "Dated"
    assert optimization._control(p) == 0
    p["form"]["trust"] = "Developing"
    p["stats"]["recent"][0]["bowl_balls"] = 23
    assert optimization._control(p) == 0


def test_full_form_xi_matches_enumeration(players):
    pool = [
        p
        for p in players
        if p.get("team") == "RCB"
        and p["id"] not in {"R147", "R150", "R152", "R154", "R156", "R163", "R166"}
    ]
    # Make every specialist bowler economical in this synthetic optimization fixture.
    pool = [
        {
            **p,
            "stats": {**p["stats"], "recent": [{"bowl_balls": 60, "conceded": 50 + i}]},
        }
        if p["role"] in ("bowler", "allrounder")
        else p
        for i, p in enumerate(pool)
    ]

    def utility(group):
        base = sum(p["form"]["score"] for p in group)
        extras = sorted((optimization._control(p) for p in group), reverse=True)
        return base + sum(extras[:5])

    optimal = max(
        utility(group)
        for group in combinations(pool, 11)
        if any(p["role"] == "keeper" for p in group)
        and sum(p["overseas"] for p in group) <= 4
        and sum(p["role"] in ("bowler", "allrounder") for p in group) >= 5
        and sum(p["role"] != "bowler" for p in group) >= 5
    )
    xi = optimization.xi(pool)
    assert xi["objective"] == pytest.approx(optimal)
    assert sum("run control" in p["rationale"] for p in xi["players"]) == 5
