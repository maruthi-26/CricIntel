"""Independent enumeration checks for the two integer programs."""

import itertools
import json

import pytest

from backend.optimization import DEFAULT_TARGETS, candidate_fit, purchases, squad, xi


def team() -> list[dict]:
    roles = ["keeper"] + ["batter"] * 6 + ["allrounder"] * 2 + ["bowler"] * 5
    return [
        {
            "id": f"p{i}", "role": role, "rating": 44.5 + i * 1.25,
            "overseas": i in (0, 2, 5, 8, 9, 12),
            "availability": "available", "base": 20 + i * 5, "eligible": True,
            "department": "top" if i < 5 else "middle" if i < 7 else "pace" if i < 11 else "spin",
        }
        for i, role in enumerate(roles)
    ]


@pytest.mark.parametrize("strategy", ["balanced", "batting", "bowling"])
@pytest.mark.parametrize("pitch", ["neutral", "spin", "pace", "flat"])
def test_xi_against_exhaustive_search(strategy, pitch):
    players = team()
    result = xi(players, strategy, pitch, locked=["p1"], excluded=["p2"], max_overseas=3)
    json.dumps(result, allow_nan=False)
    assert result["feasible"]
    selected = result["players"]
    assert len(selected) == len({p["id"] for p in selected}) == 11
    assert [p["position"] for p in selected] == list(range(1, 12))
    assert result["bowlers"] >= 5 and result["batters"] >= 5
    assert result["keepers"] >= 1 and result["overseas"] <= 3
    assert any(p["id"] == "p1" for p in selected)
    assert not any(p["id"] == "p2" for p in selected)
    objectives = []
    for lineup in itertools.combinations(players, 11):
        ids = {p["id"] for p in lineup}
        if not {"p0", "p1"} <= ids or "p2" in ids:
            continue
        if sum(p["overseas"] for p in lineup) > 3:
            continue
        n_bowl = sum(p["role"] in ("bowler", "allrounder") for p in lineup)
        n_bat = sum(p["role"] in ("batter", "keeper", "allrounder") for p in lineup)
        if n_bowl < 5 or n_bat < 5:
            continue
        score = sum(p["rating"] for p in lineup)
        if strategy != "balanced":
            focus = ["bowler"] if strategy == "bowling" else ["batter", "keeper"]
            score += 8 * sum(p["role"] in focus for p in lineup)
            score += 4 * sum(p["role"] == "allrounder" for p in lineup)
        if pitch == "flat":
            score += 6 * sum(p["role"] in ("batter", "keeper") for p in lineup)
        if pitch in ("pace", "spin"):
            score += 6 * sum(p["department"] == pitch for p in lineup)
        objectives.append(score)
    assert result["objective"] == max(objectives)


def test_manual_lock_and_swap_validation():
    players = team()
    initial = xi(players)
    ids = [p["id"] for p in initial["players"]]
    replacement = next(p for p in players if p["id"] not in ids and not p["overseas"])
    invalid = xi(players, locked=[i for i in ids if i != "p0"] + [replacement["id"]])
    assert not invalid["feasible"] and "wicketkeeper" in invalid["reason"]
    outgoing = next(p["id"] for p in initial["players"] if p["role"] == "batter")
    proposal = [i for i in ids if i != outgoing] + [replacement["id"]]
    changed = xi(players, locked=proposal)
    assert changed["feasible"] and {p["id"] for p in changed["players"]} == set(proposal)
    assert changed["objective"] < initial["objective"]


@pytest.mark.parametrize(
    "controls,reason",
    [
        ({"max_overseas": 2}, "domestic"),
        ({"locked": ["p0", "p2", "p5", "p8", "p9"]}, "overseas"),
        ({"locked": ["p12"], "excluded": ["p12"]}, "both"),
        ({"locked": ["outside"]}, "outside"),
        ({"locked": [f"p{i}" for i in range(12)]}, "11"),
        ({"excluded": ["p0"]}, "wicketkeeper"),
        ({"min_bowlers": 8}, "bowling"),
        ({"min_batters": 10}, "batting"),
        ({"excluded": ["p0", "p1", "p2", "p3"]}, "eligible"),
    ],
)
def test_infeasible_xi_explains_conflicts(controls, reason):
    result = xi(team(), **controls)
    assert not result["feasible"] and reason in result["reason"]
    assert not result["players"] and result["objective"] is None


def test_unknowns_unavailability_and_invalid_inputs():
    players = team()
    players[0].update(availability="unknown", rating=None)
    players[13].update(availability="unavailable")
    result = xi(players)
    assert result["feasible"] and any("unrated" in w.lower() for w in result["weaknesses"])
    assert "p13" not in {p["id"] for p in result["players"]}
    assert not xi(players, allow_unknown=False)["feasible"]
    assert not xi(players, locked=["p13"])["feasible"]
    with pytest.raises(ValueError, match="Duplicate"):
        xi(players + players[:1])
    with pytest.raises(ValueError, match="Unsupported"):
        xi(players, strategy="other")
    with pytest.raises(ValueError, match="integer"):
        xi(players, max_overseas=-1)


def test_squad_coverage_phase_adjustments_and_missing_evidence():
    players = team()
    players[0].update(stats={"strike_rate": 150, "phases": {"powerplay": {"balls": 30, "strike_rate": 190}}})
    players[1].update(rating=None, overseas=None)
    players[2].update(availability="unavailable")
    initial = squad(players[:3])
    assert initial["rated"] == 1 and initial["quality"] == players[0]["rating"]
    assert initial["overseas"] == 3 and initial["unknown_origin"] == 1
    top = next(d for d in initial["departments"] if d["key"] == "top")
    assert top["count"] == 2 and top["gap"] == 2 and top["rated"] == 1
    assert top["strength"] == players[0]["rating"] + 4
    assert initial["score"] == pytest.approx(0.6 * initial["quality"] + 0.4 * initial["depth"])
    assert squad([players[1]])["quality"] is None and squad([])["score"] is None
    changed = squad(players[:3], {"top": 2})
    assert "top" not in [g["key"] for g in changed["gaps"]]
    assert changed["depth"] > initial["depth"]
    with pytest.raises(ValueError, match="Unknown"):
        squad(players, {"random": 2})
    with pytest.raises(ValueError, match="integer"):
        squad(players, {"middle": -1})


@pytest.mark.parametrize("budget", [30, 60, 99, 130, 170, 200])
def test_purchase_optimizer_matches_exhaustive_search(budget):
    players = team()
    current = [players[3], players[5]]
    candidates = players[:12]
    limit, slots, overseas = 4, 3, 1
    result = purchases(current, candidates, budget, slots, overseas, limit=limit)
    json.dumps(result, allow_nan=False)
    assert result["feasible"]
    assert result["cost"] == sum(p["base"] for p in result["players"]) <= budget
    assert sum(p["overseas"] for p in result["players"]) <= overseas
    assert len(result["players"]) <= slots
    assert not any(p in current for p in candidates if p["id"] in {q["id"] for q in result["players"]})
    outcomes = []
    for size in range(1, min(slots, limit) + 1):
        for basket in itertools.combinations(candidates, size):
            if any(p in current for p in basket) or sum(p["base"] for p in basket) > budget:
                continue
            if sum(p["overseas"] for p in basket) > overseas:
                continue
            score = sum(0.70 * p["rating"] for p in basket)
            for key, target in DEFAULT_TARGETS.items():
                needs = target - sum(p["department"] == key for p in current)
                covered = sum(key in (p["department"], p["role"]) for p in basket)
                for i in range(min(needs, covered)):
                    score += 10 * (needs - i) / target
            outcomes.append(score)
    assert result["objective"] == pytest.approx(max(outcomes))


def test_purchase_rejects_invalid_or_unaffordable_choices():
    candidates = team()
    candidates[0].update(eligible=False)
    candidates[1].update(base=None)
    candidates[2].update(availability="withdrawn")
    candidates[3].update(overseas=None)
    candidates[4].update(base=1.5)
    candidates[5].update(rating=None)
    assert not purchases([], candidates[:5], 100, 3, 0)["feasible"]
    assert not purchases([], candidates, 0, 2, 2)["feasible"]
    assert not purchases([], candidates, 500, 0, 2)["feasible"]
    assert not purchases([], candidates, 44, 3, 0)["feasible"]
    assert not purchases([], candidates, 500, 5, 2, limit=0)["feasible"]
    single = purchases([], candidates[:6], 45, 3, 1)
    assert single["feasible"]
    assert single["objective"] == pytest.approx(single["players"][0]["fit"])
    assert candidate_fit(candidates[5], squad([])["gaps"])["value"] is None
    with pytest.raises(ValueError, match="integer"):
        purchases([], candidates, 500.5, 2, 1)
    with pytest.raises(ValueError, match="Duplicate"):
        purchases([], [candidates[0], candidates[0]], 500, 2, 1)

@pytest.mark.parametrize("enabled", [True, False])
def test_batting_coverage_matches_exhaustive_search(enabled):
    players = team()
    # Three observed openers (including a keeper), two middle-order options and
    # one finisher. p5 also meets the opener rule and must earn only one place.
    for index in (0, 1, 5):
        players[index]["stats"] = {"innings": 6, "openings": 3, "position": 3.8}
    for index in (6, 7):
        players[index]["stats"] = {"innings": 6, "position": 5}
    players[8]["stats"] = {"innings": 6, "position": 7, "phases": {"death": {"balls": 24}}}
    result = xi(players, reward_coverage=enabled)
    scores = []
    for subset in itertools.combinations(range(len(players)), 11):
        chosen = set(subset)
        if 0 not in chosen or sum(players[i]["overseas"] for i in chosen) > 4:
            continue
        if len(chosen & set(range(7, 14))) < 5 or len(chosen & set(range(9))) < 5:
            continue
        base = sum(players[i]["rating"] for i in chosen)
        units = min(2, len(chosen & {0, 1, 5})) + len(chosen & {6, 7, 8})
        scores.append(base + (6 * units if enabled else 0))
    assert result["objective"] == pytest.approx(max(scores))
    assert result["objective"] == pytest.approx(sum(p["points"] for p in result["players"]) + result["coverage"]["points"])
    assert result["coverage"]["points"] <= 30
    if not enabled:
        assert result["coverage"]["points"] == 0


def test_soft_coverage_cannot_override_locks_or_missing_evidence():
    players = team()
    players[1]["stats"] = {"innings": 2, "openings": 2}
    players[7]["stats"] = {"innings": 4, "position": 7, "phases": {"death": {"balls": 23}}}
    players[8]["stats"] = {"innings": 4, "position": 7, "phases": {"death": {"balls": 24}}}
    locked = [p["id"] for i,p in enumerate(players) if i not in (2, 5, 8)]
    result = xi(players, locked=locked)
    assert result["feasible"]
    assert {p["id"] for p in result["players"]} == set(locked)
    assert result["coverage"]["points"] == 0

