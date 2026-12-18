"""Same reviewed data for the offline runner and the locked classroom edition."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from backend import forecast, store


def test_standalone_uses_same_inputs_without_database(monkeypatch):
    def reject():
        pytest.fail("Standalone analysis must never open the classroom database")

    monkeypatch.setattr(store, "connection", reject)
    result = forecast.forecast(store.DATA / "yesterday.json", "LSG", "opener")
    assert result["start"] == "2024-01-01"
    assert result["cutoff"] == "2026-12-15"
    assert len(result["xi"]) == len({p["id"] for p in result["xi"]}) == 11
    assert result["competition"] == "ALL"
    first = result["shortlist"][0]
    assert "opener" in first["skills"] and "Opened" in first["reason"]
    assert first["matches"] >= 3 and 0 < first["reserveLakh"] <= result["purseLakh"]
    assert first["fit"] == pytest.approx(sum(first["components"].values()))
    assert "No. 1" in first["assignment"] or "No. 2" in first["assignment"]
    assert len(result["snapshotSHA256"]) == 64
    json.dumps(result, allow_nan=False)


def test_changed_reviewed_input_changes_squad_and_coverage():
    earlier = forecast.forecast(store.DATA / "early.json", "LSG", "opener")
    assert earlier["positions"][0]["count"] == 3
    assert earlier["purseLakh"] == 4745
    assert earlier["cutoff"] == "2026-12-03"
    present = forecast.forecast(store.DATA / "yesterday.json", "LSG", "opener")
    assert present["positions"][0]["count"] == 2
    assert present["purseLakh"] == 5085


def test_cannot_use_unreviewed_identity_or_transaction_fields():
    parent = store.ROOT / ".local"
    parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=parent) as tmp:
        path = Path(tmp) / "case.json"
        for patch, reason in [
            ({"name": "Changed name"}, "identity change"),
            ({"id": "second_id"}, "already assigned"),
            ({"sold": 100}, "None"),
            ({"outcome": "example"}, "Extra inputs"),
        ]:
            sample = store.bundled()[-1]
            sample["players"][0].update(patch)
            path.write_text(json.dumps(sample), encoding="utf8")
            with pytest.raises(ValueError, match=reason):
                forecast.forecast(path, "LSG")


def test_new_plan_can_change_the_absence_and_evidence_window():
    player_id = next(
        p["id"] for p in store.bundled()[-1]["players"] if p["name"] == "Tim David"
    )
    report = forecast.forecast(
        store.DATA / "yesterday.json", "RCB", "finisher", absent=[player_id]
    )
    assert report["shortlist"][0]["backup_for"] == player_id
    assert player_id not in {r["id"] for r in report["xi"]}
    other = forecast.forecast(
        store.DATA / "yesterday.json", "RCB", competition="SMAT", window="career"
    )
    assert other["competition"] == "SMAT" and other["start"] is None
    assert other["archiveThrough"] == "2026-12-06"


def test_rolling_history_is_an_explicit_input():
    later_start = forecast.history.stats(
        "IPL", "recent", "2026-12-15", recent_from="2026-01-01"
    )
    assert later_start["ba607b88"]["runs"] == 675
    assert (
        forecast.history.stats("IPL", "recent", "2026-12-15")["ba607b88"]["runs"]
        == 2073
    )


def test_forecast_includes_team_gap_report_readiness_and_2024_25_window(monkeypatch):
    def reject():
        pytest.fail("Standalone analysis must never open the classroom database")

    monkeypatch.setattr(store, "connection", reject)
    res = forecast.forecast(store.DATA / "yesterday.json", "RCB", window="2024-25")
    assert res["window"] == "2024-25"
    assert res["start"] == "2024-01-01"
    assert "teamReport" in res and len(res["teamReport"]["slots"]) == 11
    assert res.get("readinessSummary")
    assert res["teamReport"]["cutoff"] == "2026-12-15"
    json.dumps(res, allow_nan=False)
