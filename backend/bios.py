"""Display-only, pre-reviewed profile facts. No network access or name search."""

import json
from datetime import date
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def _profiles():
    path = Path(__file__).resolve().parent.parent / "data" / "bios.json"
    return json.loads(path.read_text(encoding="utf8"))


def enrich(players, cutoff):
    """Copy inputs and fill only verified gaps. Preserve the analytical role."""
    profiles = _profiles()
    end = date.fromisoformat(cutoff)
    result = []
    for player in players:
        copy = player.copy()
        result.append(copy)
        row = profiles.get(player["id"])
        if not row or date.fromisoformat(row["effective"]) > end:
            continue
        if any(row[key] != player.get(key) for key in ("name", "country", "cricsheet")):
            continue
        for field in ("hand", "style"):
            if not player.get(field) and row[field]:
                copy[field] = row[field]
        copy["bio"] = {k: row[k] for k in ("source", "url", "role")}
    return result
