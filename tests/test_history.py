import csv
import io
import json
import shutil
from zipfile import ZipFile

import pytest

from backend import history, history_import


def delivery(runs=0, *, extras=None, out=None, kind=None, non_boundary=False):
    extras = extras or {}
    extra = sum(extras.values())
    return {
        "batter": "A",
        "non_striker": "B",
        "bowler": "C",
        "extras": extras,
        "runs": {
            "batter": runs,
            "extras": extra,
            "total": runs + extra,
            "non_boundary": non_boundary,
        },
        "wickets": [{"player_out": out, "kind": kind, "fielders": [{"name": "D"}]}]
        if out
        else [],
    }


def fixture(*balls):
    return {
        "info": {
            "dates": ["2026-03-15"],
            "season": 2026,
            "overs": 20,
            "players": {"one": ["A", "B"], "two": ["C", "D"]},
            "registry": {"people": {k: k for k in "ABCD"}},
        },
        "meta": {"revision": 1},
        "innings": [
            {"team": "one", "overs": [{"over": 5, "deliveries": list(balls)}]},
            {
                "team": "one",
                "super_over": True,
                "overs": [{"over": 0, "deliveries": [delivery(6)]}],
            },
        ],
    }


def score(match):
    rows, audit = history_import.score_match("test", match)
    return {p["player"]: p for p in rows}, audit


def test_extras_non_striker_and_super_over():
    rows, audit = score(
        fixture(
            delivery(extras={"wides": 3}),
            delivery(6, extras={"noballs": 1}),
            delivery(extras={"byes": 2}),
            delivery(extras={"legbyes": 4, "noballs": 1}),
            delivery(4, non_boundary=True),
            delivery(4, out="B", kind="run out"),
        )
    )
    bat, bowl = rows["A"], rows["C"]
    assert audit["scores"][0] == {"team": "one", "runs": 25, "outs": 1}
    assert (bat["runs"], bat["balls"], bat["fours"], bat["sixes"]) == (14, 5, 1, 1)
    assert (bowl["bowl_balls"], bowl["conceded"], bowl["wickets"]) == (3, 19, 0)
    assert history.metrics(bat)["boundary_rate"] == 40
    assert history.metrics(bat)["average"] is None
    assert history.metrics(bowl)["bowl_average"] is None
    assert history.metrics(bowl)["economy"] == 38
    assert (rows["B"]["balls"], rows["B"]["innings"], rows["B"]["dismissals"]) == (
        0,
        1,
        1,
    )


@pytest.mark.parametrize(
    ("kind", "outs", "credit"),
    [
        ("bowled", 1, 1),
        ("caught", 1, 1),
        ("hit wicket", 1, 1),
        ("retired hurt", 0, 0),
        ("retired out", 1, 0),
        ("obstructing the field", 1, 0),
        ("run out", 1, 0),
    ],
)
def test_bowler_wickets(kind, outs, credit):
    rows, _ = score(fixture(delivery(out="A", kind=kind)))
    assert (rows["A"]["dismissals"], rows["C"]["wickets"]) == (outs, credit)


def test_phases_shortened_and_stumping():
    match = fixture(delivery(1))
    innings = match["innings"][0]
    innings["powerplays"] = [{"from": 0.1, "to": 3.6, "type": "mandatory"}]
    innings["target"] = {"overs": 16}
    innings["overs"] += [
        {"over": 6, "deliveries": [delivery(2)]},
        {"over": 14, "deliveries": [delivery(1)]},
        {
            "over": 15,
            "deliveries": [delivery(extras={"wides": 1}, out="A", kind="stumped")],
        },
    ]
    rows, audit = score(match)
    assert (rows["A"]["powerplay_runs"], rows["A"]["middle_runs"]) == (1, 3)
    assert rows["A"]["innings"] == 1
    assert rows["C"]["death_bowl_balls"] == 0
    assert rows["C"]["death_wickets"] == rows["D"]["stumpings"] == 1
    assert audit["shortened"] and audit["changed_powerplay"]


def test_reject_bad_delivery_and_duplicate_ids():
    ball = delivery(2)
    ball["runs"]["total"] = 1
    with pytest.raises(ValueError, match="Invalid run"):
        score(fixture(ball))
    match = fixture(delivery())
    match["info"]["registry"]["people"]["A"] = "C"
    with pytest.raises(history_import.AmbiguousMatch):
        score(match)
    with pytest.raises(ValueError, match="Duplicate"):
        history.parse_people(
            b"identifier,name,unique_name\na,A,A\na,A,A\n", b"identifier,name\n"
        )


def test_archive_validation_and_atomic_failure(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    raw.mkdir()
    with ZipFile(raw / "ipl_json.zip", "w") as bad:
        bad.writestr("../escape.txt", "bad")
        with pytest.raises(ValueError, match="Unexpected"):
            history_import.check_archive(bad)
    destination = tmp_path / "live.zip"
    destination.write_bytes(b"known-good")
    monkeypatch.setattr(history_import, "RAW", raw)
    monkeypatch.setattr(history_import, "ARCHIVE", destination)
    with pytest.raises(FileNotFoundError):
        history_import.publish("cached")
    assert destination.read_bytes() == b"known-good"
    shutil.copyfile(history.ARCHIVE, raw / "history.previous.zip")
    assert (
        history_import.publish("rollback")["version"] == history.manifest()["version"]
    )
    assert destination.read_bytes() == history.ARCHIVE.read_bytes()


def test_real_ipl_finals_and_player_totals():
    # Official IPL scorecard, match report, season totals and source links in HISTORY.md.
    with ZipFile(history.ARCHIVE) as archive:
        matches = json.loads(archive.read("IPL/matches.json"))
        for mid, totals in (
            ("1473511", [(190, 9), (184, 7)]),
            ("1535465", [(155, 8), (161, 5)]),
        ):
            assert [(s["runs"], s["outs"]) for s in matches[mid]["scores"]] == totals
        rows = csv.DictReader(io.StringIO(archive.read("IPL.csv").decode()))
        final = {row["player"]: row for row in rows if row["id"] == "1473511"}
    shashank, krunal = final["26989d80"], final["5b8c830e"]
    assert [int(shashank[k]) for k in ("runs", "balls", "dismissals")] == [61, 30, 0]
    assert [int(krunal[k]) for k in ("bowl_balls", "conceded", "wickets")] == [
        24,
        17,
        2,
    ]
    kohli = history.stats("IPL", "recent", "2024-12-31")["ba607b88"]
    assert [kohli[k] for k in ("innings", "runs", "balls", "fours", "sixes")] == [
        15,
        741,
        479,
        62,
        38,
    ]
    assert kohli["average"] == 61.75 and kohli["end"] < "2025"
    recent = history.stats("IPL", "recent", "2026-05-31")["ba607b88"]
    assert recent["runs"] == 741 + 657 + 675
    assert recent["recent"][-1]["runs"] == 75 and recent["recent"][-1]["balls"] == 42
    assert recent["runs"] == sum(s["runs"] for s in recent["phases"].values())
    assert recent["economy"] is None and recent["recent"][-1]["wickets"] is None
    assert history.stats("IPL", "recent", "2023-12-31") == {}
    assert history.people()["ba607b88"]["key_cricinfo"] == "253802"


def test_competition_isolation():
    india = history.stats("T20I", "recent", "2024-06-29")["ba607b88"]
    assert india["recent"][-1]["runs"] == 76 and india["recent"][-1]["id"] == "1415755"
    assert all(item["competition"] == "SMAT" for item in history.stats("SMAT").values())
    with pytest.raises(ValueError, match="Unknown"):
        history.stats("all")
