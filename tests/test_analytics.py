"""Synthetic numerical checks, deliberately outside the data package."""

import json

import numpy as np
import pytest

from backend.analytics import analyze, cosine, decompose, gauss_jordan, similar, talents


def batter(i: int, **overrides) -> dict:
    return {
        "id": str(i), "role": "batter", "base": 10 * (i + 1),
        "stats": {
            "matches": 8, "innings": 5, "balls": 100, "dismissals": 5 - i % 5,
            "strike_rate": 110 + 7 * i, "boundary_rate": 13 + i % 3,
            "position": 1 + i % 8, "end": "2025-04-01",
        },
        **overrides,
    }


def test_known_orthogonal_columns_pca_and_inverse():
    z = np.array([[2, 0], [-2, 0], [0, 1], [0, -1]], dtype=float)
    report = decompose(z)
    assert report["rank"] == 2 and report["nullity"] == 0
    assert report["energy"] == pytest.approx(1)
    assert report["singular_values"] == pytest.approx([np.sqrt(8), np.sqrt(2)])
    assert report["eigenvalues"] == pytest.approx([8 / 3, 2 / 3])
    assert report["explained"] == pytest.approx([0.8, 0.2])
    vectors = np.array(report["eigenvectors"])
    assert np.allclose(vectors @ np.diag(report["eigenvalues"]) @ vectors.T, z.T @ z / 3)
    assert report["error"] < 1e-12
    system = report["system"]
    a = np.array(system["matrix"])
    assert np.allclose(a @ system["inverse"], np.eye(2))
    assert np.allclose(a @ system["solution"], system["rhs"])
    assert system["lu_solution"] == pytest.approx(system["solution"])
    assert system["determinant"] == pytest.approx(16 / 9)
    assert np.allclose(np.polyval(system["polynomial"], system["roots"]), 0)


def test_wide_null_space_and_rank_deficiency():
    z = np.array([[1, 2, 3, 4], [-1, -2, -3, -4]])
    report = decompose(z)
    assert report["rank"] == 1
    assert report["nullity"] == 3
    assert np.shape(report["null_space"]) == (4, 3)
    assert np.allclose(z @ report["null_space"], 0)
    assert report["system"] is None
    empty = decompose(np.zeros((5, 4)))
    assert empty["rank"] == 0 and empty["energy"] is None
    assert empty["error"] is None and not empty["explained"]
    with pytest.raises(ValueError, match="Center"):
        decompose(np.eye(3))
    with pytest.raises(ValueError, match="finite"):
        decompose([[1, 2], [1, float("nan")]])


def test_pivoted_solver_and_cosine_degenerate_inputs():
    assert gauss_jordan([[0, 1], [1, 1]], [1, 3]) == pytest.approx([2, 1])
    with pytest.raises(ValueError, match="Singular"):
        gauss_jordan([[1, 2], [2, 4]], [3, 6])
    assert cosine([1, 1], [1, 0]) == pytest.approx(1 / np.sqrt(2))
    assert cosine([1, 1], [2, 3]) == cosine([2, 3], [1, 1])
    assert cosine([0, 1], [0, -1]) == -1
    assert cosine([0, 0], [1, 1]) is None
    assert cosine(None, [1, 1]) is None
    with pytest.raises(ValueError, match="length"):
        cosine([1], [2, 3])


def test_full_pipeline_reconstruction_rating_and_stable_clusters():
    players = [batter(i) for i in range(12)]
    result = analyze(players)
    assert "vector" not in players[0]
    enriched = result["players"]
    json.dumps(result, allow_nan=False)
    reference = {p["id"]: p for p in analyze(list(reversed(players)))["players"]}
    assert all(p["cluster"] == reference[p["id"]]["cluster"] for p in enriched)
    assert len({p["cluster"] for p in enriched}) == 3
    report = result["math"][enriched[0]["pool"]]
    assert report["shape"] == [12, 3]
    assert report["dimensions"] == 2 and report["rank"] == 3
    z = np.array([p["vector"] for p in enriched])
    assert np.allclose(z.mean(axis=0), 0)
    assert np.allclose(z.std(axis=0), 1)
    basis = np.array(report["basis"])
    assert np.allclose(z @ basis @ basis.T, z)
    reduced = np.array([p["reduced"] for p in enriched])
    error = np.linalg.norm(z - reduced @ basis[:, :2].T) / np.linalg.norm(z)
    assert error == pytest.approx(report["error"])
    assert report["energy"] + error**2 == pytest.approx(1)
    assert np.allclose([p["pca"] for p in enriched], z @ np.array(report["eigenvectors"])[:, :2])
    p = enriched[-1]
    assert p["shrinkage"] == pytest.approx(100 / 190)
    assert p["rating"] == pytest.approx(50 + sum(p["contributions"]))
    assert p["contributions"][-1] == 0
    assert p["strengths"] and p["confidence"] == "medium"


def test_similarity_isolated_by_role_and_competition():
    players = [batter(i) for i in range(12)]
    players.extend([batter(i, role="keeper") for i in range(12, 16)])
    players.extend([batter(i, competition="T20I") for i in range(16, 20)])
    enriched = analyze(players)["players"]
    peers = similar(enriched, "0", 99)
    assert len(peers) == 11
    assert all(0 < int(p["id"]) < 12 for p in peers)
    assert peers[0]["score"] >= peers[-1]["score"]
    for p in peers:
        assert sum(m["contribution"] for m in p["differences"]) == pytest.approx(p["score"])
    back = next(p for p in similar(enriched, peers[0]["id"], 99) if p["id"] == "0")
    assert back["score"] == pytest.approx(peers[0]["score"])
    assert back["reduced_score"] == pytest.approx(peers[0]["reduced_score"])
    assert back["differences"][0]["delta"] == -peers[0]["differences"][0]["delta"]


def test_no_rating_or_similarity_on_sparse_missing_or_constant_profiles():
    records = [batter(i) for i in range(7)]
    records[0]["stats"]["balls"] = 29
    records[1]["stats"]["boundary_rate"] = None
    records[2]["stats"] = None
    result = analyze(records)["players"]
    for p in result[:3]:
        assert p["rating"] is None and p["vector"] is None
        assert not similar(result, p["id"])
    assert result[2]["sample"] is None
    twins = [batter(i, stats=batter(0)["stats"]) for i in range(5)]
    assert all(p["rating"] is None for p in analyze(twins)["players"])
    assert not analyze([batter(1), batter(2)])["math"]
    with pytest.raises(ValueError, match="snapshot"):
        analyze(records, "2024-05-01")
    with pytest.raises(ValueError, match="Duplicate"):
        analyze([batter(1), batter(1)])


def test_role_features_and_gates_even_with_zero_wickets():
    records = []
    for i in range(10):
        p = batter(i, role="bowler" if i < 5 else "allrounder", department="spin")
        p["stats"].update(
            bowl_balls=60, economy=10 - i / 2, wickets=i,
            phases={"powerplay": {"bowl_balls": i * 3}},
        )
        records.append(p)
    records[9]["stats"]["bowl_balls"] = 29
    result = analyze(records)["players"]
    assert result[0]["raw"] == [10, 0, 0]
    assert result[0]["rating"] < result[4]["rating"]
    assert len(result[6]["raw"]) == 4 and result[6]["sample"] == 60
    assert set(result[6]["departments"]) == {"allrounder", "spin", "finisher"}
    assert result[9]["rating"] is None


def test_hidden_talent_evidence_and_reserve_logic():
    records = [batter(i) for i in range(12)]
    records[10]["base"] = None
    records[11]["base"] = 5
    records[11]["stats"]["matches"] = 45
    records[11]["stats"]["end"] = "2023-04-02"
    picks = talents(analyze(records, "2025-04-01")["players"])
    assert all(p["rating"] > 50 for p in picks)
    assert next(p for p in picks if p["id"] == "10")["value"] is None
    older = next(p for p in picks if p["id"] == "11")
    assert older["age_days"] == 730
    assert older["talent_score"] == pytest.approx((older["rating"] + 50) / 2)
    assert older["value"] == older["rating"] / 5
    assert "median" in older["reasons"][0]
