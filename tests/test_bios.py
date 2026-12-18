"""Offline profile coverage and strict identity checks."""

from copy import deepcopy
from urllib.parse import urlparse

import pytest

from backend import bios, store


def test_reviewed_profiles_cover_both_editions_without_mutation():
    used = set()
    for snapshot in store.bundled():
        original = snapshot["players"]
        frozen = deepcopy(original)
        players = bios.enrich(original, snapshot["effective"])
        assert original == frozen
        assert len(players) == len(original)
        for p, before in zip(players, original, strict=True):
            assert p["hand"] in ("RHB", "LHB")
            assert p["role"] == before["role"]
            if before.get("team"):
                assert p["bio"]["role"]
            if "bio" in p:
                used.add(p["id"])
                parsed = urlparse(p["bio"]["url"])
                assert parsed.scheme == "https"
                assert parsed.hostname in {
                    "www.cricbuzz.com",
                    "www.iplt20.com",
                    "www.cricket.com.au",
                    "www.melbournerenegades.com.au",
                    "www.perthscorchers.com.au",
                }
            assert all(p[k] == v for k, v in before.items() if v is not None)
    assert used == bios._profiles().keys()


def test_rcb_and_disambiguated_bowler():
    players = store.bundled()[-1]["players"]
    roster = {p["id"]: p for p in bios.enrich(players, "2026-12-15")}
    ostwal = roster["R164"]
    assert ostwal["name"] == "Vicky Ostwal" and ostwal["hand"] == "RHB"
    assert ostwal["bio"]["role"] == "Bowler"
    assert ostwal["style"] == "LEFT ARM Slow Orthodox"
    assert roster["R154"]["style"] == "RIGHT ARM Off Spin"
    assert roster["R160"]["style"] == "RIGHT ARM Fast"
    assert roster["R161"]["style"] == "RIGHT ARM Leg Spin"
    assert all(p["style"] for p in roster.values() if p.get("team") == "RCB")
    # 2025 rows 220 and 341 share the same name but are different people.
    assert roster["R77"]["name"] == "Akash Singh"
    assert roster["R77"]["bio"]["source"].endswith("row 220")
    assert roster["R77"]["style"] == "LEFT ARM Fast"
    assert roster["A5"]["hand"] == "RHB"
    assert roster["A5"]["style"] == "RIGHT ARM Off Spin"
    assert roster["R99"]["name"] == "Quinton de Kock"
    assert roster["R99"].get("style") is None


@pytest.mark.parametrize("change", [
    {"id": "new"},
    {"name": "Vicky OstwaI"},
    {"country": "England"},
    {"cricsheet": "00000000"},
    {"cricsheet": None},
])
def test_never_reuse_identity(change):
    row = next(p for p in store.bundled()[-1]["players"] if p["id"] == "R164")
    candidate = {**row, **change}
    assert bios.enrich([candidate], "2026-12-15") == [candidate]


def test_effective_date_and_primary_record_precedence():
    row = next(p for p in store.bundled()[-1]["players"] if p["id"] == "R164")
    assert bios.enrich([row], "2026-12-02") == [row]
    new = dict(row, hand="LHB", style="Test style")
    result = bios.enrich([new], "2026-12-15")[0]
    assert result["hand"] == "LHB" and result["style"] == "Test style"
