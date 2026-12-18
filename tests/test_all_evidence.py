"""Combined display, single-source role models and snapshot isolation."""

import csv
import io
import json
from statistics import fmean, pstdev
from zipfile import ZipFile

import pytest

from backend import all_evidence, analytics, history, store


@pytest.fixture(scope="module")
def reviewed():
    doc = store.PreAuction.model_validate(store.bundled()[-1]).model_dump(mode="json")
    return doc["players"], doc["effective"]


@pytest.fixture(scope="module")
def assessment(reviewed):
    players, cutoff = reviewed
    return all_evidence.assess_all(players, cutoff, "recent")


def test_summary_matches_original_appearances(assessment):
    player = next(p for p in assessment["players"] if p["name"] == "Jitesh Sharma")
    stats = player["stats"]
    assert stats["competitions"] == {"IPL": 45, "T20I": 7, "SMAT": 11}
    assert stats["matches"] == 63
    assert [r["runs"] for r in stats["recent"]] == [10, 55, 57, 51, None]
    assert [r["competition"] for r in stats["recent"]] == ["SMAT"] * 5
    assert stats["recent"][-1]["balls"] is None
    rows = []
    with ZipFile(history.ARCHIVE) as archive:
        for name in all_evidence.SOURCES:
            stream = io.StringIO(archive.read(name + ".csv").decode())
            rows.extend(
                r
                for r in csv.DictReader(stream)
                if r["player"] == player["cricsheet"]
                and "2024-01-01" <= r["date"] <= "2026-12-15"
            )
    rows.sort(key=lambda row: (row["date"], row["id"]))
    assert stats["match_ids"] == [r["id"] for r in rows]
    runs = [int(r["runs"]) for r in rows if int(r["innings"])]
    positions = [int(r["position"]) for r in rows if int(r["innings"])]
    assert stats["consistency"] == pytest.approx(pstdev(runs))
    assert stats["position"] == pytest.approx(fmean(positions))
    assert stats["openings"] == sum(p in (1, 2) for p in positions)
    assert stats["strike_rate"] == pytest.approx(
        100 * sum(runs) / sum(int(r["balls"]) for r in rows)
    )
    for phase in history.PHASES:
        assert stats["phases"][phase] == history.metrics(
            {k: sum(int(row[f"{phase}_{k}"]) for row in rows) for k in history.COUNTS}
        )


def test_all_keeps_full_role_models_and_source_samples(reviewed, assessment):
    players, cutoff = reviewed
    assert len(assessment["players"]) == len(players) == 484
    assert sum(bool(p["stats"]) for p in assessment["players"]) == 385
    assert sum(p["eligible"] for p in assessment["players"]) == 296
    assert len(assessment["math"]) == 12
    rated = set()
    for name in all_evidence.SOURCES:
        stats = history.stats(name, "recent", cutoff)
        analyzed = analytics.analyze(
            [
                dict(p, competition=name, stats=stats.get(p["cricsheet"]))
                for p in players
            ],
            cutoff,
        )
        for pool, model in analyzed["math"].items():
            assert assessment["math"][pool] == model
        for player, original in zip(
            assessment["players"], analyzed["players"], strict=True
        ):
            assert player["competition"] == "ALL"
            if original["rating"] is None or player["id"] in rated:
                continue
            rated.add(player["id"])
            assert player["model_competition"] == name
            for field in (
                "sample",
                "pool",
                "rating",
                "age_days",
                "raw",
                "vector",
                "pca",
            ):
                assert player[field] == original[field]
            assert all("competition" not in m for m in original["stats"]["recent"])
    assert rated == {p["id"] for p in assessment["players"] if p["rating"] is not None}
    assert all(
        p["model_competition"] is None and p["stats"] is None
        for p in assessment["players"]
        if not p["cricsheet"]
    )
    json.dumps(assessment, allow_nan=False)


def test_cutoff_window_and_missing_data(reviewed):
    players, _ = reviewed
    player = next(p for p in players if p["name"] == "Jitesh Sharma")
    single = all_evidence.assess_all(
        [player], "2026-12-02", "recent", recent_from="2026-12-02"
    )["players"][0]
    stats = single["stats"]
    assert stats["competitions"] == {"SMAT": 1}
    assert stats["runs"] == 57
    assert stats["consistency"] is None
    assert stats["economy"] is None
    assert single["rating"] is None
    before = all_evidence.assess_all([player], "2023-12-31", "recent")
    assert before["players"][0]["stats"] is None
    career = all_evidence.assess_all([player], "2023-12-31", "career")
    assert career["players"][0]["stats"]["end"] <= "2023-12-31"
    with pytest.raises(ValueError, match="Unknown competition or evidence window"):
        all_evidence.assess_all([player], "2026-12-15", "future")
    with pytest.raises(ValueError, match="Duplicate player"):
        all_evidence.assess_all([player, player], "2026-12-15", "recent")
