"""Tests for role planning, capabilities, shrinkage, zero fallbacks and chronological evaluation."""

import json
from copy import deepcopy

import pytest

from backend import cover, optimization, targets
from backend.planner import RULES, _load, assign, capabilities, league_baselines


def _make_stats(
    *,
    end="2026-12-01",
    matches=20,
    innings=16,
    balls=320,
    runs=480,
    dismissals=12,
    position=2.0,
    openings=16,
    spells=0,
    bowl_balls=0,
    conceded=0,
    wickets=0,
    heavy_spells=0,
    role_innings=None,
    role_last=None,
    phases=None,
    against_spin=None,
    competition="IPL",
    competitions=None,
):
    if role_innings is None:
        role_innings = {"opener": openings} if openings else {"middle": innings}
    if phases is None:
        phases = {
            "powerplay": {
                "balls": balls if openings else 0,
                "runs": runs if openings else 0,
                "dismissals": dismissals if openings else 0,
                "bowl_balls": bowl_balls // 3 if bowl_balls else 0,
                "conceded": conceded // 3 if conceded else 0,
                "wickets": wickets // 3 if wickets else 0,
                "spells": spells,
            },
            "middle": {
                "balls": 0 if openings else balls,
                "runs": 0 if openings else runs,
                "dismissals": 0 if openings else dismissals,
                "bowl_balls": bowl_balls // 3 if bowl_balls else 0,
                "conceded": conceded // 3 if conceded else 0,
                "wickets": wickets // 3 if wickets else 0,
                "spells": spells,
            },
            "death": {
                "balls": 0,
                "runs": 0,
                "dismissals": 0,
                "bowl_balls": bowl_balls - 2 * (bowl_balls // 3) if bowl_balls else 0,
                "conceded": conceded - 2 * (conceded // 3) if conceded else 0,
                "wickets": wickets - 2 * (wickets // 3) if wickets else 0,
                "spells": spells,
            },
        }
    out = {
        "end": end,
        "matches": matches,
        "innings": innings,
        "balls": balls,
        "runs": runs,
        "dismissals": dismissals,
        "position": position,
        "openings": openings,
        "spells": spells,
        "bowl_balls": bowl_balls,
        "conceded": conceded,
        "wickets": wickets,
        "heavy_spells": heavy_spells,
        "role_innings": role_innings,
        "role_last": role_last or {},
        "phases": phases,
        "recent": [{"id": "m1", "date": end, "runs": 30, "balls": 20}],
        "competition": competition,
    }
    if competitions is not None:
        out["competitions"] = competitions
    if against_spin is not None:
        out["against_spin"] = against_spin
    return out


def _player(
    pid,
    name,
    role,
    *,
    overseas=False,
    availability="available",
    style=None,
    department=None,
    stats=None,
    career_stats=None,
    team="T1",
):
    return {
        "id": pid,
        "name": name,
        "team": team,
        "role": role,
        "overseas": overseas,
        "availability": availability,
        "style": style,
        "department": department,
        "stats": stats,
        "career_stats": career_stats if career_stats is not None else stats,
    }


def _balanced_squad():
    op1 = _player(
        "p01",
        "Batter Opener A",
        "batter",
        stats=_make_stats(innings=18, openings=18, balls=360, runs=540, position=1.5),
    )
    op2 = _player(
        "p02",
        "Keeper Opener B",
        "keeper",
        overseas=True,
        stats=_make_stats(innings=16, openings=16, balls=320, runs=480, position=1.8),
    )
    mid1 = _player(
        "p03",
        "Batter Middle A",
        "batter",
        stats=_make_stats(innings=18, openings=0, balls=360, runs=504, position=3.2, role_innings={"middle": 18, "anchor": 16}),
    )
    mid2 = _player(
        "p04",
        "Batter Middle B",
        "batter",
        stats=_make_stats(innings=18, openings=0, balls=340, runs=476, position=4.0, role_innings={"middle": 18}),
    )
    mid3 = _player(
        "p05",
        "Batter Middle C",
        "batter",
        overseas=True,
        stats=_make_stats(innings=18, openings=0, balls=350, runs=510, position=4.5, role_innings={"middle": 18}),
    )
    fin = _player(
        "p06",
        "Batter Finisher A",
        "batter",
        stats=_make_stats(
            innings=18,
            openings=0,
            balls=240,
            runs=420,
            position=6.3,
            role_innings={"finisher": 16},
            phases={
                "powerplay": {"balls": 0, "runs": 0, "dismissals": 0},
                "middle": {"balls": 60, "runs": 80, "dismissals": 3},
                "death": {"balls": 180, "runs": 340, "dismissals": 8},
            },
        ),
    )
    ar1 = _player(
        "p07",
        "Allrounder Pace A",
        "allrounder",
        department="pace",
        style="RIGHT ARM Fast Medium",
        overseas=True,
        stats=_make_stats(
            innings=18,
            openings=0,
            balls=240,
            runs=384,
            position=6.8,
            spells=18,
            bowl_balls=360,
            conceded=510,
            wickets=20,
            heavy_spells=6,
            role_innings={"finisher": 14, "middle": 4},
            phases={
                "powerplay": {"balls": 0, "runs": 0, "dismissals": 0, "bowl_balls": 90, "conceded": 120, "wickets": 5, "spells": 12},
                "middle": {"balls": 80, "runs": 110, "dismissals": 3, "bowl_balls": 150, "conceded": 200, "wickets": 8, "spells": 14},
                "death": {"balls": 160, "runs": 274, "dismissals": 7, "bowl_balls": 120, "conceded": 190, "wickets": 7, "spells": 12},
            },
        ),
    )
    ar2 = _player(
        "p08",
        "Allrounder Spin A",
        "allrounder",
        department="spin",
        style="LEFT ARM Slow Orthodox",
        stats=_make_stats(
            innings=18,
            openings=0,
            balls=220,
            runs=310,
            position=7.0,
            spells=18,
            bowl_balls=360,
            conceded=450,
            wickets=18,
            heavy_spells=5,
            role_innings={"finisher": 12, "middle": 6},
            phases={
                "powerplay": {"balls": 0, "runs": 0, "dismissals": 0, "bowl_balls": 60, "conceded": 75, "wickets": 3, "spells": 10},
                "middle": {"balls": 90, "runs": 120, "dismissals": 4, "bowl_balls": 240, "conceded": 290, "wickets": 12, "spells": 18},
                "death": {"balls": 130, "runs": 190, "dismissals": 6, "bowl_balls": 60, "conceded": 85, "wickets": 3, "spells": 6},
            },
        ),
    )
    b1 = _player(
        "p09",
        "Bowler Pace A",
        "bowler",
        department="pace",
        style="RIGHT ARM Fast",
        overseas=True,
        stats=_make_stats(
            innings=4,
            openings=0,
            balls=20,
            runs=18,
            position=9.5,
            spells=20,
            bowl_balls=480,
            conceded=600,
            wickets=28,
            heavy_spells=16,
            role_innings={"powerplay_pace": 18, "middle_pace": 18, "death_pace": 18},
        ),
    )
    b2 = _player(
        "p10",
        "Bowler Pace B",
        "bowler",
        department="pace",
        style="LEFT ARM Fast Medium",
        stats=_make_stats(
            innings=4,
            openings=0,
            balls=16,
            runs=14,
            position=10.0,
            spells=20,
            bowl_balls=460,
            conceded=590,
            wickets=24,
            heavy_spells=14,
            role_innings={"powerplay_pace": 16, "middle_pace": 16, "death_pace": 16},
        ),
    )
    b3 = _player(
        "p11",
        "Bowler Wrist Spin A",
        "bowler",
        department="spin",
        style="LEFT ARM Unorthodox",
        stats=_make_stats(
            innings=5,
            openings=0,
            balls=30,
            runs=25,
            position=10.5,
            spells=20,
            bowl_balls=460,
            conceded=530,
            wickets=26,
            heavy_spells=15,
            role_innings={},
        ),
    )
    return [op1, op2, mid1, mid2, mid3, fin, ar1, ar2, b1, b2, b3]


def test_rules_config_exposes_all_required_thresholds_and_caps():
    for key, expected in {
        "ready_innings": 12,
        "backup_innings": 6,
        "ready_recent": 3,
        "ready_age_days": 730,
        "backup_age_days": 1461,
        "min_role_balls": 24,
        "min_bat_balls_per_innings": 6,
        "min_bowl_balls_per_spell": 12,
        "min_pace_overs": 8,
        "min_spin_overs": 4,
        "shrinkage_prior_innings": 15,
        "candidate_limit": 10,
        "per_need": 5,
        "uncapped_ceiling": 7,
        "minimum_squad": 18,
        "minimum_reserve": 30,
        "squad_limit": 25,
        "overseas_limit": 8,
        "xi_overseas": 4,
        "max_overs": 4,
    }.items():
        assert RULES[key] == expected
    assert RULES["competition_weights"] == {"IPL": 1.0, "T20I": 0.85, "SMAT": 0.65}
    assert RULES["phase_overs"] == {"powerplay": 6, "middle": 9, "death": 5}


def test_capabilities_role_guards_family_splits_and_spin_hitter():
    squad = _balanced_squad()
    # Bowler with late-order batting counts must never become Ready/Backup batter.
    bowler_slugger = _player(
        "b_bat",
        "Bowler Slugger",
        "bowler",
        department="pace",
        style="RIGHT ARM Fast",
        stats=_make_stats(
            innings=25,
            openings=0,
            balls=220,
            runs=360,
            position=7.5,
            spells=30,
            bowl_balls=660,
            conceded=880,
            wickets=34,
            role_innings={"finisher": 20, "middle": 8},
            phases={
                "powerplay": {"balls": 0, "runs": 0, "dismissals": 0, "bowl_balls": 200, "conceded": 250, "wickets": 10, "spells": 20},
                "middle": {"balls": 40, "runs": 50, "dismissals": 3, "bowl_balls": 220, "conceded": 280, "wickets": 10, "spells": 22},
                "death": {"balls": 180, "runs": 310, "dismissals": 12, "bowl_balls": 240, "conceded": 350, "wickets": 14, "spells": 25},
            },
        ),
    )
    # Keeper with occasional off-spin must never become Ready/Backup bowler.
    keeper_part_timer = _player(
        "k_bowl",
        "Keeper Part Timer",
        "keeper",
        style="RIGHT ARM Off Spin",
        stats=_make_stats(
            innings=30,
            openings=20,
            balls=600,
            runs=920,
            position=2.2,
            spells=10,
            bowl_balls=120,
            conceded=160,
            wickets=5,
        ),
    )
    # Opener with < min_role_balls must not be Ready/Backup.
    tiny_bat = _player(
        "tiny",
        "Tiny Sample Batter",
        "batter",
        stats=_make_stats(innings=12, openings=12, balls=18, runs=36, position=1.5),
    )
    # Middle-order batter (#4.2) with death balls but zero finisher innings must not be finisher.
    non_finisher_mid = _player(
        "mid_no_fin",
        "Middle Only Batter",
        "batter",
        stats=_make_stats(
            innings=20,
            openings=0,
            balls=400,
            runs=580,
            position=4.2,
            role_innings={"middle": 20, "finisher": 0},
            phases={
                "powerplay": {"balls": 0, "runs": 0, "dismissals": 0},
                "middle": {"balls": 280, "runs": 390, "dismissals": 10},
                "death": {"balls": 120, "runs": 190, "dismissals": 6},
            },
        ),
    )
    # Spin hitter with explicit against_spin split.
    spin_crusher = _player(
        "sh_ok",
        "Spin Hitter Measured",
        "batter",
        stats=_make_stats(
            innings=18,
            openings=0,
            balls=340,
            runs=520,
            position=4.1,
            role_innings={"middle": 18},
            against_spin={"innings": 16, "balls": 150, "runs": 255, "dismissals": 5},
        ),
    )
    pool = squad + [bowler_slugger, keeper_part_timer, tiny_bat, non_finisher_mid, spin_crusher]
    baselines = league_baselines(pool, RULES)
    opts = {"cutoff": "2026-12-15"}

    ev_bowler = capabilities(bowler_slugger, opts, RULES, baselines)
    for bat_role in ("opener", "middle", "anchor", "finisher", "spin_hitter"):
        assert ev_bowler[bat_role]["status"] == "Development"
        assert ev_bowler[bat_role]["score"] is None

    ev_keeper = capabilities(keeper_part_timer, opts, RULES, baselines)
    for bowl_role in ("pace", "spin", "off_spin", "wrist_spin", "left_spin", "powerplay_pace", "middle_pace", "death_pace"):
        assert ev_keeper[bowl_role]["status"] == "Development"
        assert ev_keeper[bowl_role]["score"] is None

    ev_tiny = capabilities(tiny_bat, opts, RULES, baselines)
    assert ev_tiny["opener"]["status"] == "Development"

    ev_mid = capabilities(non_finisher_mid, opts, RULES, baselines)
    assert ev_mid["middle"]["status"] == "Ready"
    assert ev_mid["finisher"]["status"] == "Development"

    # Spin allrounder must score spin_allrounder and allrounder without hardcoded pace!
    ev_spin_ar = capabilities(squad[7], opts, RULES, baselines)
    assert ev_spin_ar["allrounder"]["status"] == "Ready"
    assert ev_spin_ar["allrounder"]["score"] is not None
    assert ev_spin_ar["spin_allrounder"]["status"] == "Ready"
    assert ev_spin_ar["spin_allrounder"]["score"] is not None
    assert ev_spin_ar["pace_allrounder"]["status"] == "Development"
    assert ev_spin_ar["pace_allrounder"]["score"] is None

    # Pace allrounder must score pace_allrounder, not spin_allrounder.
    ev_pace_ar = capabilities(squad[6], opts, RULES, baselines)
    assert ev_pace_ar["pace_allrounder"]["status"] == "Ready"
    assert ev_pace_ar["spin_allrounder"]["status"] == "Development"

    # Left-arm unorthodox maps to wrist_spin.
    ev_wrist = capabilities(squad[10], opts, RULES, baselines)
    assert ev_wrist["spin"]["status"] == "Ready"
    assert ev_wrist["wrist_spin"]["status"] == "Ready"

    # spin_hitter without against_spin stays Development / score None with explicit reason.
    assert ev_mid["spin_hitter"]["status"] == "Development"
    assert ev_mid["spin_hitter"]["score"] is None
    assert "Bowler-type spin split unavailable in archive" in ev_mid["spin_hitter"]["reason"]

    # spin_hitter with against_spin becomes Ready with measured score.
    ev_sh = capabilities(spin_crusher, opts, RULES, baselines)
    assert ev_sh["spin_hitter"]["status"] == "Ready"
    assert ev_sh["spin_hitter"]["score"] is not None


def test_capabilities_shrinkage_uncertainty_availability_and_cutoff():
    squad = _balanced_squad()
    baselines = league_baselines(squad, RULES)
    low_sample = _player(
        "low1",
        "Low Sample Opener",
        "batter",
        stats=_make_stats(
            matches=3,
            innings=3,
            openings=3,
            balls=28,
            runs=70,
            dismissals=1,
            position=1.5,
            phases={
                "powerplay": {"balls": 28, "runs": 70, "dismissals": 1},
                "middle": {"balls": 0, "runs": 0, "dismissals": 0},
                "death": {"balls": 0, "runs": 0, "dismissals": 0},
            },
        ),
    )
    zero_data = _player("zero1", "Unknown Prospect", "batter", stats=None, career_stats=None)
    recovering = _player(
        "rec1",
        "Recovering Opener",
        "batter",
        availability="recovering",
        stats=deepcopy(squad[0]["stats"]),
    )
    injured = _player(
        "inj1",
        "Injured Opener",
        "batter",
        availability="injured",
        stats=deepcopy(squad[0]["stats"]),
    )
    unknown_avail = _player(
        "unk1",
        "Unknown Avail Opener",
        "batter",
        availability="unknown",
        stats=deepcopy(squad[0]["stats"]),
    )

    ev_low = capabilities(low_sample, {"cutoff": "2026-12-15"}, RULES, baselines)["opener"]
    prior_balls = RULES["shrinkage_prior_innings"] * RULES["min_bat_balls_per_innings"]
    expected_w = 28 / (28 + prior_balls)
    assert ev_low["balls"] == 28
    assert ev_low["shrinkage"] == pytest.approx(expected_w, rel=1e-3)
    assert "Low sample:" in ev_low["uncertainty"]
    assert "28 balls" in ev_low["uncertainty"]
    # Shrunk strictly between raw score and role baseline (never 50 or 35).
    assert ev_low["score"] != 50 and ev_low["score"] != 35
    assert baselines["opener"]["mean"] < ev_low["score"] < 100.0

    ev_zero = capabilities(zero_data, {"cutoff": "2026-12-15"}, RULES, baselines)["opener"]
    assert ev_zero["score"] is None
    assert ev_zero["status"] == "Development"
    assert ev_zero["uncertainty"] == "Unknown"

    ev_rec = capabilities(recovering, {"cutoff": "2026-12-15"}, RULES, baselines)["opener"]
    assert ev_rec["status"] == "Backup"

    ev_inj = capabilities(injured, {"cutoff": "2026-12-15"}, RULES, baselines)["opener"]
    assert ev_inj["status"] == "Unavailable"

    ev_unk_strict = capabilities(unknown_avail, {"cutoff": "2026-12-15", "allow_unknown": False}, RULES, baselines)["opener"]
    assert ev_unk_strict["status"] == "Unavailable"

    # Reject any post-cutoff data with ValueError.
    future = _player("fut1", "Future Player", "batter", stats=_make_stats(end="2026-12-16"))
    with pytest.raises(ValueError):
        capabilities(future, {"cutoff": "2026-12-15"}, RULES, baselines)


def test_load_enforces_death_over_guard_and_phase_normalization():
    batter = _player("b1", "Pure Batter", "batter", stats=_make_stats(innings=15, balls=300, runs=450))
    assert _load(batter, RULES) == (0, {})

    ar_no_death = _player(
        "ar_nd",
        "Allrounder Non Death",
        "allrounder",
        department="spin",
        style="RIGHT ARM Off Spin",
        stats=_make_stats(
            innings=15,
            balls=200,
            runs=280,
            spells=12,
            bowl_balls=180,
            conceded=220,
            wickets=8,
            heavy_spells=1,
            phases={
                "powerplay": {"bowl_balls": 30, "conceded": 40, "wickets": 1, "spells": 4},
                "middle": {"bowl_balls": 120, "conceded": 140, "wickets": 6, "spells": 12},
                "death": {"bowl_balls": 30, "conceded": 40, "wickets": 1, "spells": 2},
            },
        ),
    )
    workload, allowed = _load(ar_no_death, RULES)
    assert 1 <= workload <= 3
    assert "death" not in allowed

    # Phase normalization: a pacer beating death baseline outscores a spinner worse than middle baseline.
    pacer = _player(
        "p_death",
        "Death Pacer",
        "bowler",
        department="pace",
        style="RIGHT ARM Fast",
        stats=_make_stats(
            spells=20,
            bowl_balls=480,
            conceded=600,
            wickets=25,
            phases={
                "powerplay": {"bowl_balls": 180, "conceded": 225, "wickets": 9, "spells": 18},
                "middle": {"bowl_balls": 120, "conceded": 160, "wickets": 6, "spells": 12},
                "death": {"bowl_balls": 180, "conceded": 261, "wickets": 10, "spells": 18},  # 8.70 econ
            },
        ),
    )
    spinner = _player(
        "s_mid",
        "Middle Spinner",
        "bowler",
        department="spin",
        style="RIGHT ARM Leg Spin",
        stats=_make_stats(
            spells=20,
            bowl_balls=480,
            conceded=600,
            wickets=22,
            phases={
                "powerplay": {"bowl_balls": 60, "conceded": 85, "wickets": 2, "spells": 10},
                "middle": {"bowl_balls": 360, "conceded": 480, "wickets": 18, "spells": 20},  # 8.00 econ
                "death": {"bowl_balls": 60, "conceded": 110, "wickets": 2, "spells": 6},  # 11.00 econ
            },
        ),
    )
    phase_baselines = {"powerplay": 8.0, "middle": 7.2, "death": 10.2}
    _, p_phases = _load(pacer, RULES, phase_baselines=phase_baselines)
    _, s_phases = _load(spinner, RULES, phase_baselines=phase_baselines)
    assert p_phases["death"] > s_phases["middle"]


def test_assign_known_solution_vacancies_bowling_gaps_and_tactical():
    squad = _balanced_squad()
    baselines = league_baselines(squad, RULES)
    evidence = {p["id"]: capabilities(p, {"cutoff": "2026-12-15"}, RULES, baselines) for p in squad}

    plan = assign(squad, evidence, {"cutoff": "2026-12-15"}, RULES)
    json.dumps(plan, allow_nan=False)
    assert plan["feasible"] is True
    assert plan["conflicts"] == []
    assert "objective" in plan and isinstance(plan["objective"], float)
    assert len(plan["slots"]) == 11
    assert all(s["id"] is not None for s in plan["slots"])
    assert plan["bowling"]["total"] == 20
    assert plan["bowling"]["gaps"] == {"powerplay": 0, "middle": 0, "death": 0}
    # Balanced pace + spin mix used when available.
    by_id = {p["id"]: p for p in squad}
    bowled_families = {by_id[row["id"]]["department"] for row in plan["bowling"]["allocations"] if row["total"] > 0}
    assert bowled_families == {"pace", "spin"}

    # Remove finisher -> slot 6 must stay Vacant ("Finisher required"), even if extra bowler/dev batter exists.
    dev_batter = _player("p12", "Dev Finisher", "batter", stats=_make_stats(innings=2, openings=0, balls=26, runs=40, position=6.5, role_innings={"finisher": 2}))
    no_fin_squad = [
        (
            {
                **p,
                "stats": _make_stats(
                    innings=18,
                    openings=0,
                    balls=240,
                    runs=340,
                    position=4.6,
                    spells=18,
                    bowl_balls=360,
                    conceded=460,
                    wickets=18,
                    heavy_spells=5,
                    role_innings={"middle": 18},
                    phases={
                        "powerplay": {"balls": 0, "runs": 0, "dismissals": 0, "bowl_balls": 90, "conceded": 115, "wickets": 4, "spells": 10},
                        "middle": {"balls": 180, "runs": 250, "dismissals": 6, "bowl_balls": 180, "conceded": 220, "wickets": 10, "spells": 16},
                        "death": {"balls": 60, "runs": 90, "dismissals": 3, "bowl_balls": 90, "conceded": 125, "wickets": 4, "spells": 8},
                    },
                ),
                "career_stats": None,
            }
            if p["id"] in ("p07", "p08")
            else p
        )
        for p in squad
        if p["id"] != "p06"
    ] + [dev_batter]
    for p in no_fin_squad:
        if p["career_stats"] is None:
            p["career_stats"] = p["stats"]
    ev2 = {p["id"]: capabilities(p, {"cutoff": "2026-12-15"}, RULES, baselines) for p in no_fin_squad}
    plan_vacant = assign(no_fin_squad, ev2, {"cutoff": "2026-12-15"}, RULES)
    assert plan_vacant["feasible"] is False
    slot6 = plan_vacant["slots"][5]
    assert slot6["status"] == "Vacant"
    assert slot6["id"] is None
    assert "Finisher required" in slot6["reason"]

    # Tactical override places Development player at slot 6 without duplication or purchase.
    plan_tactical = assign(no_fin_squad, ev2, {"cutoff": "2026-12-15", "tactical": {"6": "p12"}}, RULES)
    assert plan_tactical["slots"][5]["id"] == "p12"
    assert plan_tactical["slots"][5]["status"] == "Tactical choice"
    assigned_ids = [s["id"] for s in plan_tactical["slots"] if s["id"]]
    assert len(assigned_ids) == len(set(assigned_ids))
    assert set(assigned_ids) <= {p["id"] for p in no_fin_squad}

    # Remove two pace bowlers -> bowling gap reported in exact format.
    short_bowl_squad = [p for p in squad if p["id"] not in ("p09", "p10")]
    ev3 = {p["id"]: capabilities(p, {"cutoff": "2026-12-15"}, RULES, baselines) for p in short_bowl_squad}
    plan_gap = assign(short_bowl_squad, ev3, {"cutoff": "2026-12-15"}, RULES)
    assert plan_gap["feasible"] is False
    assert any(c.startswith("Bowling gap: ") and " phase" in c for c in plan_gap["conflicts"])


def test_assign_backup_used_only_when_no_ready_exists():
    squad = _balanced_squad()
    # Replace second opener with Backup opener (6 innings, 100 balls) and also add a spare Ready opener.
    backup_op = _player(
        "op_bak",
        "Backup Opener",
        "batter",
        stats=_make_stats(innings=6, openings=6, balls=110, runs=180, position=1.5),
    )
    no_second_ready = [p for p in squad if p["id"] != "p02"] + [
        # Keep a keeper in middle order so keeper rule stays satisfied.
        _player("k_mid", "Keeper Middle", "keeper", stats=_make_stats(innings=18, openings=0, balls=320, runs=460, position=4.0, role_innings={"middle": 18})),
        backup_op,
    ]
    baselines = league_baselines(no_second_ready, RULES)
    ev = {p["id"]: capabilities(p, {"cutoff": "2026-12-15"}, RULES, baselines) for p in no_second_ready}
    assert ev["op_bak"]["opener"]["status"] == "Backup"
    plan = assign(no_second_ready, ev, {"cutoff": "2026-12-15"}, RULES)
    opener_ids = {plan["slots"][0]["id"], plan["slots"][1]["id"]}
    assert "op_bak" in opener_ids
    assert any(s["id"] == "op_bak" and s["status"] == "Backup" for s in plan["slots"][:2])


def test_determinism_renaming_id_remapping_team_rotation_and_threshold_sensitivity():
    squad = _balanced_squad()
    baselines = league_baselines(squad, RULES)
    ev1 = {p["id"]: capabilities(p, {"cutoff": "2026-12-15"}, RULES, baselines) for p in squad}
    res1 = assign(squad, ev1, {"cutoff": "2026-12-15"}, RULES)

    # Renaming players and rotating team labels preserves exact selections.
    rotated = [
        {**p, "name": f"Renamed {i}", "team": "T9"}
        for i, p in enumerate(reversed(squad))
    ]
    b_rot = league_baselines(rotated, RULES)
    ev_rot = {p["id"]: capabilities(p, {"cutoff": "2026-12-15"}, RULES, b_rot) for p in rotated}
    res_rot = assign(rotated, ev_rot, {"cutoff": "2026-12-15"}, RULES)
    assert [s["id"] for s in res_rot["slots"]] == [s["id"] for s in res1["slots"]]
    assert res_rot["objective"] == pytest.approx(res1["objective"])

    # ID remapping preserves decisions for distinct-score squad.
    id_map = {p["id"]: f"z{99 - i:02d}" for i, p in enumerate(squad)}
    remapped = [{**p, "id": id_map[p["id"]]} for p in squad]
    b_rem = league_baselines(remapped, RULES)
    ev_rem = {p["id"]: capabilities(p, {"cutoff": "2026-12-15"}, RULES, b_rem) for p in remapped}
    res_rem = assign(remapped, ev_rem, {"cutoff": "2026-12-15"}, RULES)
    assert [s["id"] for s in res_rem["slots"]] == [id_map[s["id"]] for s in res1["slots"]]

    # Threshold sensitivity: raising ready_innings above 18 turns 16-18 innings players into Backup.
    strict_cfg = {**RULES, "ready_innings": 25}
    b_strict = league_baselines(squad, strict_cfg)
    ev_strict = capabilities(squad[0], {"cutoff": "2026-12-15"}, strict_cfg, b_strict)
    assert ev_strict["opener"]["status"] == "Backup"


def test_zero_50_or_35_fallbacks_in_optimization_cover_and_targets():
    squad = [
        {
            "id": f"u{i}",
            "name": f"Squad {i}",
            "role": "keeper" if i == 0 else "batter" if i < 6 else "allrounder" if i < 8 else "bowler",
            "overseas": i in (0, 2, 7, 9),
            "availability": "available",
            "base": 30 + i * 10,
            "eligible": True,
            "department": "top" if i < 4 else "middle" if i < 6 else "pace" if i < 10 else "spin",
            "rating": None if i == 5 else 60.0 + i,
            "form": {"score": None if i == 5 else 60.0 + i, "trust": "Established", "summary": "Measured"},
            "stats": {"innings": 10, "openings": 10 if i < 2 else 0, "position": 1.5 if i < 2 else 4.0},
        }
        for i in range(12)
    ]
    res_xi = optimization.xi(squad)
    assert "unrated_prior" not in res_xi["constraints"]
    unrated_pick = next((p for p in res_xi["players"] if p["id"] == "u5"), None)
    if unrated_pick:
        assert "35" not in unrated_pick["rationale"]
        assert "50" not in unrated_pick["rationale"]
        assert "prior" not in unrated_pick["rationale"].lower()

    # Candidate fit without rating has 0 performance (no 50 fallback).
    gaps = [{"key": "middle", "gap": 1, "target": 4}]
    unrated_cand = {
        "id": "c_unrated",
        "name": "Unrated Cand",
        "role": "batter",
        "department": "middle",
        "rating": None,
        "base": 30,
        "overseas": False,
        "eligible": True,
        "availability": "available",
    }
    fit = optimization.candidate_fit(unrated_cand, gaps)
    assert fit["fit"] == pytest.approx(2.5)  # 0.0 performance + 10 * 1 / 4
    assert fit["rated"] is False
    assert fit["unmeasured"] is True

    # Purchases constraints must not contain unrated_prior.
    pur = optimization.purchases([], [unrated_cand], 100, 2, 1)
    assert "unrated_prior" not in pur["constraints"]
    fit_empty = optimization.candidate_fit(unrated_cand, optimization.squad([])["gaps"])
    assert fit_empty["fit"] == pytest.approx(10.0)
    assert pur["objective"] == pytest.approx(fit_empty["fit"])

    # Cover points must return 0.0 for unmeasured form (never 35).
    assert cover.points({"form": {"score": None}}) == 0.0

    # Targets _suggestion must give 0.0 performance for rating=None (never 30 / 50).
    sug = targets._suggestion(
        {
            **unrated_cand,
            "skills": ["middle"],
            "confidence": "insufficient",
        },
        {"middle": {"key": "middle", "count": 3, "target": 4, "gap": 1}},
        gaps,
        [],
        "middle",
    )
    assert sug["components"]["performance"] == 0.0
    assert "50" not in sug["reason"]


def test_chronological_evaluation_reports_honest_metrics_without_leakage():
    from backend import evaluation

    report = evaluation.run_evaluation()
    json.dumps(report, allow_nan=False)
    assert report["train_cutoff"] == "2024-12-31"
    assert report["test_start"] == "2025-01-01"
    assert report["test_end"] == "2026-12-15"
    assert report["leakage_checked"] is True
    assert report["beats_baseline"] is True
    assert report["enabled_learned_scoring"] is True

    for discipline in ("batting", "bowling"):
        block = report[discipline]
        assert block["sample_count"] > 50
        assert block["ipl_sample_count"] > 50
        assert block["beats_baseline"] is True
        assert block["baseline"]["mae"] > 0
        assert block["baseline"]["rmse"] >= block["baseline"]["mae"]
        assert "spearman_rho" in block["baseline"]
        assert block["ridge"]["mae"] > 0
        assert block["ridge"]["rmse"] >= block["ridge"]["mae"]
        assert "spearman_rho" in block["ridge"]
        assert block["ipl_only"]["ridge"]["rmse"] < block["ipl_only"]["baseline"]["rmse"]
        assert "units" in block
    assert report["limitations"]


def test_assign_keeper_overseas_tactical_conflicts_and_finisher_branches():
    squad = _balanced_squad()
    baselines = league_baselines(squad, RULES)
    ev = {p["id"]: capabilities(p, {"cutoff": "2026-12-15"}, RULES, baselines) for p in squad}

    # Excluding the only keeper triggers Wicketkeeper required.
    no_keeper = assign(squad, ev, {"cutoff": "2026-12-15", "excluded": ["p02"]}, RULES)
    assert no_keeper["feasible"] is False
    assert "Wicketkeeper required." in no_keeper["conflicts"]

    # Tight overseas cap respects min(xi_overseas, max_overseas).
    by_id = {p["id"]: p for p in squad}
    capped = assign(squad, ev, {"cutoff": "2026-12-15", "max_overseas": 2}, RULES)
    chosen_os = sum(
        1 for s in capped["slots"] if s["id"] and by_id[s["id"]]["overseas"]
    )
    assert chosen_os <= 2

    # Conflicting tactical + excluded returns feasible=False and conflict note.
    conflict_plan = assign(
        squad, ev, {"cutoff": "2026-12-15", "excluded": ["p01"], "tactical": {"1": "p01"}}, RULES
    )
    assert conflict_plan["feasible"] is False
    assert conflict_plan["conflicts"]

    # Finisher with mean position <= 5.0 still qualifies via role_innings["finisher"] >= backup_innings.
    hybrid_fin = _player(
        "hf1",
        "Hybrid Finisher",
        "batter",
        stats=_make_stats(
            innings=20,
            openings=0,
            balls=300,
            runs=480,
            position=4.7,
            role_innings={"middle": 12, "finisher": 8},
            phases={
                "powerplay": {"balls": 0, "runs": 0, "dismissals": 0},
                "middle": {"balls": 150, "runs": 210, "dismissals": 5},
                "death": {"balls": 150, "runs": 270, "dismissals": 6},
            },
        ),
    )
    ev_hf = capabilities(hybrid_fin, {"cutoff": "2026-12-15"}, RULES, baselines)
    assert ev_hf["finisher"]["status"] == "Backup"

    # Competition weights scale SMAT below equal-stat IPL, while keeping uncapped SMAT standouts above weak IPL.
    ipl_op = _player("ci", "IPL Op", "batter", stats=_make_stats(innings=12, openings=12, balls=200, runs=380, competition="IPL"))
    smat_op = _player("cs", "SMAT Op", "batter", stats=_make_stats(innings=12, openings=12, balls=200, runs=380, competition="SMAT"))
    weak_ipl_op = _player("cw", "Weak IPL Op", "batter", stats=_make_stats(innings=12, openings=12, balls=200, runs=120, dismissals=12, competition="IPL"))
    s_ipl = capabilities(ipl_op, {"cutoff": "2026-12-15"}, RULES, baselines)["opener"]["score"]
    s_smat = capabilities(smat_op, {"cutoff": "2026-12-15"}, RULES, baselines)["opener"]["score"]
    s_weak = capabilities(weak_ipl_op, {"cutoff": "2026-12-15"}, RULES, baselines)["opener"]["score"]
    assert s_ipl > s_smat > s_weak > 0

    # Cutoff leakage via recent match date or role_last raises ValueError.
    bad_recent = _player("br", "Bad Recent", "batter", stats=_make_stats(end="2026-12-01"))
    bad_recent["stats"]["recent"] = [{"id": "m2", "date": "2026-12-16", "runs": 10, "balls": 5}]
    with pytest.raises(ValueError):
        capabilities(bad_recent, {"cutoff": "2026-12-15"}, RULES, baselines)
    bad_role_last = _player("brl", "Bad Role Last", "batter", stats=_make_stats(end="2026-12-01", role_last={"opener": "2026-12-16"}))
    with pytest.raises(ValueError):
        capabilities(bad_role_last, {"cutoff": "2026-12-15"}, RULES, baselines)


def test_pre_auction_context_ridge_strength_and_cutoff_guard():
    from backend import evaluation

    rep = evaluation.pre_auction_ridge_report("2026-12-15")
    json.dumps(rep, allow_nan=False)
    assert rep["cutoff"] == "2026-12-15"
    assert len(rep["teams"]) == 10
    for row in rep["teams"]:
        assert row["total"] == pytest.approx(row["batting"] + row["bowling"], abs=0.05)
        assert row["top_contributors"]
    assert rep["top_prospects"]
    assert "excludes post-cutoff" in rep["disclaimer"].lower()
    pv = evaluation.context_player_values("2026-12-15")
    assert pv["match_count"] >= 10000
    assert pv["players"]
    with pytest.raises(ValueError):
        evaluation.pre_auction_ridge_report("2026-12-16")
    with pytest.raises(ValueError):
        evaluation.context_player_values("2026-12-16")

