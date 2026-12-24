"""Keep the data report and portrait credits reproducible from the local edition."""

import csv
import hashlib
import json
from urllib.parse import unquote

from backend import history, store


def test_reviewed_register_matches_every_directory_entry():
    roster = store.bundled()[-1]
    identities = json.loads((store.DATA / "identities.json").read_text("utf-8"))
    with (store.DATA / "history-links.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    audit = {r["player_id"]: r for r in rows}
    assert len(audit) == len(rows) == len(roster["players"]) == 484
    assert len(identities) == len(set(identities.values())) == 399
    for player in roster["players"]:
        key = player["id"]
        assert player["name"] == audit[key]["roster_name"]
        assert (
            player.get("cricsheet")
            == identities.get(key)
            == (audit[key]["cricsheet_id"] or None)
        )
        assert player["source"] in roster["sources"] and player["reference"]


def test_every_portrait_has_an_identity_a_local_asset_and_a_license():
    registry = json.loads((store.ROOT / "frontend/src/photos.json").read_text("utf-8"))
    roster = {p["id"]: p for p in store.bundled()[-1]["players"]}
    credits = (store.ROOT / "PRODUCTION_PLAN.md").read_text("utf-8").splitlines()
    directory = store.ROOT / "frontend/public/players"
    assert len(registry) == len({p["file"] for p in registry.values()}) == 98
    assert {roster[k].get("team") for k in registry} == store.CODES | {None}
    assert sum(roster[k]["status"] == "Shortlisted" for k in registry) == 38
    for key, photo in registry.items():
        assert photo["file"].startswith("/players/" + key + ".")
        path = (store.ROOT / "frontend/public" / photo["file"].lstrip("/")).resolve()
        assert path.parent == directory.resolve()
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        assert photo["author"] and photo["license"]
        assert photo["source"].startswith("https://commons.wikimedia.org/wiki/File:")
        (entry,) = (unquote(line) for line in credits if photo["file"] in line)
        for field in (
            roster[key]["name"],
            photo["source"],
            photo["licenseUrl"],
            digest,
        ):
            assert unquote(field) in entry


def test_shortlist_and_historical_match_coverage():
    snapshot = store.bundled()[-1]
    listed = [p for p in snapshot["players"] if p["status"] == "Shortlisted"]
    assert all(
        p["source"] == "revised" and p["registration"] and p["base"] > 0 for p in listed
    )
    assert sum(p["overseas"] for p in listed) == 82
    assert sum(p.get("capped") is False for p in listed) == 210
    assert sum(p.get("capped") is None for p in listed) == 2
    present = set()
    for competition, official, complete in (
        ("IPL", 73, 246),
        ("SMAT", 128, 222),
        ("T20I", 61, 159),
    ):
        games = history.stats(competition, "recent", snapshot["effective"])
        assert sum(p.get("cricsheet") in games for p in listed) == official
        present.update(games)
        assert sum(p.get("cricsheet") in games for p in snapshot["players"]) == complete
        assert all(p["end"] <= snapshot["effective"] for p in games.values())
    assert sum(p.get("cricsheet") in present for p in listed) == 199
    assert sum(p.get("cricsheet") in present for p in snapshot["players"]) == 385
