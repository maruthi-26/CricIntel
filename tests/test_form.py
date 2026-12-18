"""Role selection evidence. Fixed records test the weighting, never player IDs."""

import json
from copy import deepcopy

import pytest

from backend import all_evidence, form, store

CUTOFF = "2026-12-15"


def sample():
    return {
        "role": "batter",
        "rating": 60,
        "sample": 120,
        "age_days": 0,
        "stats": {
            "end": CUTOFF,
            "competition": "IPL",
            "matches": 30,
            "innings": 20,
            "position": 2.5,
            "phases": {
                "powerplay": {"balls": 24, "strike_rate": 168},
            },
            "recent": [
                {"id": "1", "date": CUTOFF, "runs": 60, "balls": 30},
                {"id": "2", "date": CUTOFF, "runs": None, "balls": None},
            ],
        },
    }


def assess(p):
    return form.enrich([p], CUTOFF)[0]["form"]


def test_components_are_dated_and_reproducible():
    player = sample()
    original = deepcopy(player)
    evidence = assess(player)
    assert player == original
    assert evidence["score"] == sum(evidence["components"].values())
    assert evidence["trust"] == "Established"
    assert (
        evidence["summary"] == "Fast scoring · 60 runs at 200.0 SR · Last 2 IPL matches"
    )
    assert evidence["phase"] == "Powerplay SR 168.0"
    parts = evidence["components"]
    assert parts["role"] == pytest.approx(4.5)
    # The unused innings is not a duck. Cap the signal before shrinking.
    assert parts["recent"] == pytest.approx(16 * 30 / 66)
    assert parts["phase"] == pytest.approx(3.5)
    player["stats"]["phases"]["powerplay"]["balls"] = 23
    assert assess(player)["phase"] == ""
    player["stats"]["recent"][0]["date"] = "2025-12-15"
    assert assess(player)["components"]["recent"] == pytest.approx(parts["recent"] / 2)


def test_stale_model_retains_fresh_appearances_and_limited_context():
    player = sample()
    current = assess(player)
    player["age_days"] = 730
    old = assess(player)
    assert old["trust"] == "Dated" and "730 days old" in old["reason"]
    assert old["components"]["recent"] == current["components"]["recent"]
    assert old["components"]["experience"] == current["components"]["experience"] / 2
    player["stats"]["competition"] = "SMAT"
    assert assess(player)["score"] < old["score"]


def test_unmeasured_and_zero_are_distinct():
    assert assess({"stats": None})["score"] is None
    player = sample()
    player["role"] = "bowler"
    unused = assess(player)
    assert unused["components"]["recent"] == 0
    assert "No recent" in unused["summary"]
    spell = player["stats"]["recent"][0]
    spell.update(bowl_balls=18, wickets=0, conceded=36)
    result = assess(player)
    assert "0 wickets at 12.00 econ" in result["summary"]
    assert result["components"]["recent"] < 0
    player["rating"] = None
    assert assess(player)["score"] is None
    assert "0 wickets" in assess(player)["summary"]
    spell.update(bowl_balls=0, conceded=0)
    assert "econ" not in assess(player)["summary"]
    player["rating"] = 62
    player["sample"] = 29
    assert assess(player)["score"] is None


def test_allrounder_uses_both_measured_disciplines():
    player = sample()
    player["stats"]["recent"][0].update(bowl_balls=24, wickets=0, conceded=45)
    batting = assess(player)["components"]["recent"]
    bowling = assess({**player, "role": "bowler"})["components"]["recent"]
    both = assess({**player, "role": "allrounder"})
    assert "60 runs" in both["summary"] and "0 wickets" in both["summary"]
    assert both["components"]["recent"] == pytest.approx(0.7 * batting + 0.3 * bowling)


def test_enforce_cutoff_for_stats_appearances_and_model():
    player = sample()
    with pytest.raises(ValueError, match="beyond"):
        form.enrich([player], "2026-12-14")
    player["stats"]["recent"][0]["date"] = "2026-12-16"
    with pytest.raises(ValueError, match="beyond"):
        assess(player)
    with pytest.raises(ValueError, match="beyond"):
        assess({**sample(), "age_days": -1})


def test_revised_edition_comparisons_and_sample_caveats():
    snap = store.PreAuction.model_validate(store.bundled()[-1]).model_dump(mode="json")
    report = all_evidence.assess_all(snap["players"], CUTOFF, "recent")
    players = form.enrich(report["players"], CUTOFF)
    reviews = {p["name"]: p["form"] for p in players if p["team"] == "RCB"}
    keeper = reviews["Jitesh Sharma"]
    assert "173 runs at 211.0 SR" in keeper["summary"]
    assert keeper["score"] > reviews["Jordan Cox"]["score"]
    spinner = reviews["Suyash Sharma"]
    assert "8 wickets at 6.32 econ" in spinner["summary"]
    assert "28 IPL" in spinner["reason"]
    assert spinner["score"] > reviews["Vicky Ostwal"]["score"]
    assert "7 wickets at 5.70 econ" in reviews["Vicky Ostwal"]["summary"]
    assert reviews["Vicky Ostwal"]["trust"] == "Limited"
    assert reviews["Romario Shepherd"]["score"] is not None
    assert reviews["Kanishk Chouhan"]["score"] is None
    for p in players:
        result = p["form"]
        assert result["score"] is None or 0 <= result["score"] <= 100
        assert "balls" not in result["summary"]
        json.dumps(result, allow_nan=False)
