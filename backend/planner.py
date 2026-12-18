"""Role evidence, league baselines, integer XI assignments and phase bowling plans."""

import json
from datetime import date
from math import ceil
from pathlib import Path

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix


def load_rules(path: Path | None = None) -> dict:
    """Load the single planning rules configuration file."""
    src = path or (Path(__file__).resolve().parents[1] / "data" / "planning-rules.json")
    return json.loads(src.read_text(encoding="utf-8"))


RULES = load_rules()
PHASES = tuple(RULES["phase_overs"])
BAT = ("opener", "middle", "finisher", "anchor", "spin_hitter")
BOWLING = ("pace", "spin", "wrist_spin", "off_spin", "left_spin")
PHASE_PACE = tuple(f"{k}_pace" for k in PHASES)
ALLROUND = ("allrounder", "pace_allrounder", "spin_allrounder")
ROLES = BAT + BOWLING + PHASE_PACE + ("keeper",) + ALLROUND
LABEL = {
    "opener": "Opener",
    "middle": "Middle-order batter",
    "anchor": "Top-order anchor",
    "finisher": "Finisher",
    "spin_hitter": "Middle-order spin hitter",
    "pace": "Pace bowler",
    "spin": "Spinner",
    "wrist_spin": "Wrist-spinner",
    "left_spin": "Left-arm spinner",
    "off_spin": "Off-spinner",
    "allrounder": "All-rounder",
    "pace_allrounder": "Pace all-rounder",
    "spin_allrounder": "Spin all-rounder",
    "keeper": "Wicketkeeper",
    "powerplay_pace": "Powerplay pace bowler",
    "middle_pace": "Middle-overs pace bowler",
    "death_pace": "Death pace bowler",
    "bowling": "Bowler",
    "flex": "Lower-order batter or all-rounder",
    "leadership": "Leadership",
}
_PARENT_BASELINE = {
    "powerplay_pace": "pace",
    "middle_pace": "pace",
    "death_pace": "pace",
    "wrist_spin": "spin",
    "off_spin": "spin",
    "left_spin": "spin",
    "pace_allrounder": "allrounder",
    "spin_allrounder": "allrounder",
}


def _family(player: dict) -> tuple[str | None, str | None]:
    """Infer bowling family ('pace' or 'spin') and spin subtype from style/department."""
    style = (player.get("style") or "").lower()
    if any(
        key in style
        for key in ("leg spin", "legbreak", "leg break", "chinaman", "wrist", "unorthodox")
    ):
        return "spin", "wrist_spin"
    if any(
        key in style
        for key in ("orthodox", "left arm slow", "left-arm slow", "slow left")
    ):
        return "spin", "left_spin"
    if any(key in style for key in ("off break", "offbreak", "off spin")):
        return "spin", "off_spin"
    if "spin" in style:
        return "spin", None
    if any(key in style for key in ("fast", "medium", "seam", "pace")):
        return "pace", None
    dept = player.get("department")
    return (dept, None) if dept in ("pace", "spin") else (None, None)


def _stats_comp_weight(
    stats: dict | None, config: dict, _ipl_gate: int = 0
) -> float | None:
    weights = config.get("competition_weights") or {}
    if not stats or not weights:
        return None
    counts = stats.get("competitions")
    if counts:
        total = sum(counts.values())
        if total > 0:
            default_domestic = config.get("state_t20_weight", 0.58)
            return (
                sum(
                    weights.get(c, default_domestic if c == "STATE_T20" else 1.0) * n
                    for c, n in counts.items()
                )
                / total
            )
    comp = stats.get("competition")
    if comp:
        if comp in weights:
            return float(weights[comp])
        if comp == "STATE_T20":
            return float(config.get("state_t20_weight", 0.58))
    return None


def _competition_weight(
    career: dict | None, recent: dict | None, config: dict
) -> float:
    ready = config["ready_innings"]
    r_cw = (
        _stats_comp_weight(recent, config, ready)
        if (recent or {}).get("matches") or (recent or {}).get("competition")
        else None
    )
    c_cw = (
        _stats_comp_weight(career, config, 2 * ready)
        if (career or {}).get("matches") or (career or {}).get("competition")
        else None
    )
    if r_cw is not None and c_cw is not None:
        rw = config["recent_weight"]
        return rw * r_cw + (1.0 - rw) * c_cw
    if r_cw is not None:
        return r_cw
    if c_cw is not None:
        return c_cw
    return 1.0


def _finisher_qualified(stats: dict, config: dict) -> bool:
    if not stats or (stats.get("balls") or 0) < config["min_role_balls"]:
        return False
    death_balls = ((stats.get("phases") or {}).get("death") or {}).get("balls") or 0
    if death_balls < config["phase_balls_min"]:
        return False
    pos = stats.get("position")
    counts = stats.get("role_innings") or {}
    fin_count = (
        counts.get("finisher", 0)
        if "role_innings" in stats
        else (stats.get("innings") or 0)
    )
    return (pos is not None and pos > 5.0) or fin_count >= config["backup_innings"]


def _sample_and_balls(
    player: dict, stats: dict, role: str, config: dict, *, peer_stats: dict | None = None
) -> tuple[int, int]:
    """Return (role_innings_or_spells, observed_balls) for one stats window."""
    if not stats:
        return 0, 0
    broad = player.get("role")
    phases = stats.get("phases") or {}
    counts = stats.get("role_innings") or {}
    family, subtype = _family(player)
    innings = stats.get("innings") or 0
    spells = stats.get("spells") or 0
    bat_balls = stats.get("balls") or 0
    bowl_balls = stats.get("bowl_balls") or 0
    pos = stats.get("position")
    min_balls = config["min_role_balls"]

    if role == "keeper":
        if broad != "keeper":
            return 0, 0
        if bat_balls < min_balls:
            return 0, bat_balls
        return (stats.get("matches") or innings), bat_balls

    if role in ALLROUND:
        if broad != "allrounder":
            return 0, 0
        if role == "pace_allrounder" and family != "pace":
            return 0, 0
        if role == "spin_allrounder" and family != "spin":
            return 0, 0
        eff_balls = min(bat_balls, bowl_balls)
        if bat_balls < min_balls or bowl_balls < min_balls:
            return 0, eff_balls
        return min(innings, spells), eff_balls

    if role in BAT:
        if broad not in ("batter", "keeper", "allrounder"):
            return 0, 0
        if role == "spin_hitter":
            split = stats.get("against_spin")
            if not split or (split.get("balls") or 0) < min_balls:
                return 0, (split.get("balls") or 0) if split else 0
            n = (
                split.get("innings")
                or counts.get("spin_hitter")
                or counts.get("middle")
                or innings
            )
            return n, int(split["balls"])
        if bat_balls < min_balls:
            return 0, bat_balls
        if role == "opener":
            pp_balls = (phases.get("powerplay") or {}).get("balls") or 0
            n = stats.get("openings") or counts.get("opener", 0)
            return n, (pp_balls if pp_balls >= min_balls else bat_balls)
        if role == "finisher":
            # Qualify on this window or the companion career window so recent small samples aren't dropped if career established.
            if not _finisher_qualified(stats, config) and not (
                peer_stats and _finisher_qualified(peer_stats, config)
            ):
                return 0, 0
            death_balls = (phases.get("death") or {}).get("balls") or 0
            if death_balls <= 0:
                return 0, 0
            n = (
                counts.get("finisher", 0)
                if "role_innings" in stats
                else (innings if pos is not None and pos > 5.0 else 0)
            )
            return n, int(death_balls)
        if role == "middle":
            mid_balls = (phases.get("middle") or {}).get("balls") or 0
            n = (
                counts.get("middle", 0)
                if "role_innings" in stats
                else (innings if pos is not None and 2.5 <= pos <= 5.5 else 0)
            )
            return n, (mid_balls if mid_balls >= min_balls else bat_balls)
        if role == "anchor":
            mid_balls = (phases.get("middle") or {}).get("balls") or 0
            n = (
                counts.get("anchor", 0)
                if "role_innings" in stats
                else (innings if pos is not None and 2.0 <= pos <= 3.5 else 0)
            )
            return n, (mid_balls if mid_balls >= min_balls else bat_balls)

    # Bowling and phase-pace roles.
    if broad not in ("bowler", "allrounder"):
        return 0, 0
    if bowl_balls < min_balls:
        return 0, bowl_balls
    if role.endswith("_pace"):
        if family != "pace":
            return 0, 0
        ph = role.removesuffix("_pace")
        ph_stats = phases.get(ph) or {}
        ph_balls = ph_stats.get("bowl_balls") or 0
        peer_ph_balls = (
            ((peer_stats or {}).get("phases") or {}).get(ph) or {}
        ).get("bowl_balls") or 0
        if max(ph_balls, peer_ph_balls) < config["phase_balls_min"] or ph_balls <= 0:
            return 0, 0
        n = counts.get(role) if role in counts else (ph_stats.get("spells") or 0)
        if n == 0 and ph_balls >= config["phase_balls_min"]:
            n = spells
        return int(n), int(ph_balls)

    if role == family or role == subtype:
        return spells, bowl_balls
    return 0, 0


def _sample(player: dict, stats: dict, role: str, config: dict = RULES) -> int:
    return _sample_and_balls(player, stats, role, config)[0]


def _rate(
    player: dict, stats: dict, role: str, config: dict = RULES
) -> tuple[float, str] | None:
    if not stats:
        return None
    min_balls = config["min_role_balls"]
    broad = player.get("role")
    family, subtype = _family(player)

    if role in BAT or role == "keeper":
        if broad not in ("batter", "keeper", "allrounder"):
            return None
        if role == "keeper" and broad != "keeper":
            return None
        if role == "spin_hitter":
            s = stats.get("against_spin") or {}
        elif role == "finisher":
            death_s = (stats.get("phases") or {}).get("death") or {}
            d_balls = death_s.get("balls") or 0
            all_balls = stats.get("balls") or 0
            if d_balls >= min_balls and death_s.get("runs") is not None and all_balls >= min_balls and stats.get("runs") is not None:
                d_sr = 100.0 * death_s["runs"] / d_balls
                d_avg = death_s["runs"] / max(1, death_s.get("dismissals") or 0)
                d_score = min(100.0, max(0.0, d_sr / 3.0 + min(22.0, d_avg / 2.0)))
                ovr_sr = 100.0 * stats["runs"] / all_balls
                ovr_avg = stats["runs"] / max(1, stats.get("dismissals") or 0)
                ovr_score = min(100.0, max(0.0, ovr_sr / 3.0 + min(22.0, ovr_avg / 2.0)))
                # Blend death-overs acceleration (55%) with overall T20 scoring reliability (45%).
                return 0.55 * d_score + 0.45 * ovr_score, f"{d_sr:.1f} death / {ovr_sr:.1f} SR"
            s = death_s
        elif role == "opener":
            pp_s = (stats.get("phases") or {}).get("powerplay") or {}
            pp_balls = pp_s.get("balls") or 0
            all_balls = stats.get("balls") or 0
            if pp_balls >= min_balls and pp_s.get("runs") is not None and all_balls >= min_balls and stats.get("runs") is not None:
                pp_sr = 100.0 * pp_s["runs"] / pp_balls
                pp_avg = pp_s["runs"] / max(1, pp_s.get("dismissals") or 0)
                pp_score = min(100.0, max(0.0, pp_sr / 3.0 + min(22.0, pp_avg / 2.0)))
                ovr_sr = 100.0 * stats["runs"] / all_balls
                ovr_avg = stats["runs"] / max(1, stats.get("dismissals") or 0)
                ovr_score = min(100.0, max(0.0, ovr_sr / 3.0 + min(22.0, ovr_avg / 2.0)))
                # Blend Powerplay intent (60%) with full-innings acceleration & consistency (40%).
                return 0.6 * pp_score + 0.4 * ovr_score, f"{pp_sr:.1f} PP / {ovr_sr:.1f} SR"
            s = pp_s if pp_balls >= min_balls else stats
        elif role in ("middle", "anchor"):
            ph = "middle"
            ph_s = (stats.get("phases") or {}).get(ph) or {}
            s = ph_s if (ph_s.get("balls") or 0) >= min_balls else stats
        else:
            s = stats
        balls = s.get("balls") or 0
        if balls < min_balls or s.get("runs") is None:
            return None
        sr = 100.0 * s["runs"] / balls
        avg = s["runs"] / max(1, s.get("dismissals") or 0)
        return min(100.0, max(0.0, sr / 3.0 + min(22.0, avg / 2.0))), f"{sr:.1f} SR"

    if role in ALLROUND:
        if broad != "allrounder":
            return None
        if role == "pace_allrounder" and family != "pace":
            return None
        if role == "spin_allrounder" and family != "spin":
            return None
        bat_balls = stats.get("balls") or 0
        bowl_balls = stats.get("bowl_balls") or 0
        if (
            bat_balls < min_balls
            or bowl_balls < min_balls
            or stats.get("runs") is None
            or stats.get("conceded") is None
            or family not in ("pace", "spin")
        ):
            return None
        sr = 100.0 * stats["runs"] / bat_balls
        avg = stats["runs"] / max(1, stats.get("dismissals") or 0)
        bat_score = min(100.0, max(0.0, sr / 3.0 + min(22.0, avg / 2.0)))
        econ = 6.0 * stats["conceded"] / bowl_balls
        wickets = stats.get("wickets") or 0
        bowl_score = max(0.0, min(100.0, (15.0 - econ) * 6.0 + 450.0 * wickets / bowl_balls))
        return 0.5 * (bat_score + bowl_score), f"{sr:.1f} SR · {econ:.2f} economy"

    # Bowling and phase-pace roles.
    if broad not in ("bowler", "allrounder"):
        return None
    if role.endswith("_pace"):
        if family != "pace":
            return None
        ph = role.removesuffix("_pace")
        s = (stats.get("phases") or {}).get(ph) or {}
    else:
        if role != family and role != subtype:
            return None
        s = stats
    balls = s.get("bowl_balls") or 0
    if balls < min_balls or s.get("conceded") is None:
        return None
    econ = 6.0 * s["conceded"] / balls
    wickets = s.get("wickets") or 0
    score = max(0.0, min(100.0, (15.0 - econ) * 6.5 + 320.0 * wickets / balls))
    return score, f"{econ:.2f} economy"


def _combine_window_rates(
    player: dict, career: dict, recent: dict, n: int, m: int, role: str, config: dict
) -> tuple[float | None, tuple[float, str] | None, tuple[float, str] | None]:
    career_rate = _rate(player, career, role, config) if n else None
    recent_rate = _rate(player, recent, role, config) if m else None
    # Prevent sparse role splits from letting stale career stats completely mask current form slump.
    overall_recent = (
        (recent.get("spells") or 0)
        if role in BOWLING or role in PHASE_PACE
        else (recent.get("innings") or 0)
    ) if recent else 0
    eff_recent = max(m, overall_recent) if m > 0 else 0
    scale = min(1.0, eff_recent / max(1, config["ready_innings"])) if career_rate else 1.0
    rw = config["recent_weight"] * scale
    measures = [
        (r, w)
        for r, w in ((recent_rate, rw), (career_rate, 1.0 - rw))
        if r is not None
    ]
    raw_score = (
        sum(r[0] * w for r, w in measures) / sum(w for _, w in measures)
        if measures
        else None
    )
    return raw_score, career_rate, recent_rate


def _prior_balls(role: str, config: dict) -> int:
    prior_inn = config["shrinkage_prior_innings"]
    if role in BOWLING or role in PHASE_PACE:
        return int(prior_inn * config["min_bowl_balls_per_spell"])
    return int(prior_inn * config["min_bat_balls_per_innings"])


def league_baselines(players: list[dict], config: dict = RULES) -> dict:
    """Compute role-specific league means from measured players (>= ready_innings)."""
    role_scores: dict[str, list[float]] = {r: [] for r in ROLES}
    phases = tuple(config["phase_overs"])
    phase_econs: dict[str, list[float]] = {ph: [] for ph in phases}
    ready_inn = config["ready_innings"]
    min_balls = config["min_role_balls"]

    for p in players:
        career = p.get("career_stats") or {}
        recent = p.get("stats") or {}
        for role in ROLES:
            n, c_balls = _sample_and_balls(p, career, role, config, peer_stats=recent)
            m, r_balls = _sample_and_balls(p, recent, role, config, peer_stats=career)
            if max(n, m) < ready_inn or max(c_balls, r_balls) < min_balls:
                continue
            raw_score, _, _ = _combine_window_rates(p, career, recent, n, m, role, config)
            if raw_score is not None:
                role_scores[role].append(raw_score)

        if p.get("role") in ("bowler", "allrounder"):
            s = recent if (recent.get("spells") or 0) >= config["ready_recent"] and (recent.get("bowl_balls") or 0) >= min_balls else career
            if (s.get("spells") or 0) >= config["backup_innings"]:
                for ph in phases:
                    row = (s.get("phases") or {}).get(ph) or {}
                    legal = row.get("bowl_balls") or 0
                    if legal >= config["phase_balls_min"] and row.get("conceded") is not None:
                        phase_econs[ph].append(6.0 * row["conceded"] / legal)

    baselines: dict = {}
    for role in ROLES:
        vals = role_scores[role]
        if vals:
            arr = np.asarray(vals, dtype=float)
            baselines[role] = {
                "mean": float(arr.mean()),
                "std": float(arr.std()),
                "count": len(vals),
            }
    for sub, parent in _PARENT_BASELINE.items():
        if sub not in baselines and parent in baselines:
            baselines[sub] = dict(baselines[parent])
    baselines["_phases"] = {
        ph: {
            "mean_economy": float(np.mean(vals)),
            "count": len(vals),
        }
        for ph, vals in phase_econs.items()
        if vals
    }
    return baselines


def _baseline_mean(baselines: dict | None, role: str) -> float | None:
    if not baselines:
        return None
    for key in (role, _PARENT_BASELINE.get(role)):
        if not key:
            continue
        entry = baselines.get(key)
        if isinstance(entry, dict) and entry.get("mean") is not None:
            return float(entry["mean"])
        if isinstance(entry, (int, float)):
            return float(entry)
    return None


def _last_role_date(
    career: dict, recent: dict, role: str, n: int, m: int
) -> str | None:
    if role in ALLROUND:
        dates = []
        for s in (recent, career):
            rl = s.get("role_last") or {}
            bat_d, bowl_d = rl.get("batting"), rl.get("bowling")
            if bat_d and bowl_d:
                dates.append(min(bat_d, bowl_d))
        last = max(dates, default=None)
    elif role in BOWLING:
        c_last = (career.get("role_last") or {}).get(role) or (career.get("role_last") or {}).get("bowling")
        r_last = (recent.get("role_last") or {}).get(role) or (recent.get("role_last") or {}).get("bowling")
        last = max(filter(None, (c_last, r_last)), default=None)
    else:
        c_last = (career.get("role_last") or {}).get(role)
        r_last = (recent.get("role_last") or {}).get(role)
        last = max(filter(None, (c_last, r_last)), default=None)
    if last is None and (m or n):
        last = (recent if m else career).get("end")
    return last


def capabilities(
    player: dict, options: dict, config: dict = RULES, baselines: dict | None = None
) -> dict:
    """Assess player readiness, role scores, shrinkage and uncertainty across all roles."""
    career = player.get("career_stats") or {}
    recent = player.get("stats") or {}
    cutoff = options["cutoff"]
    cutoff_date = date.fromisoformat(cutoff)

    for s in (career, recent):
        if (s.get("end") or "") > cutoff:
            raise ValueError("Role evidence after decision date")
        if any((row.get("date") or "") > cutoff for row in (s.get("recent") or [])):
            raise ValueError("Role evidence after decision date")
        if any(d > cutoff for d in (s.get("role_last") or {}).values() if d):
            raise ValueError("Role evidence after decision date")

    raw_avail = (player.get("availability") or "unknown").lower()
    raw_status = (player.get("status") or "").lower()
    available = not (
        raw_avail in ("unavailable", "retired", "injured")
        or raw_status == "retired"
        or (not options.get("allow_unknown", True) and raw_avail in ("unknown", ""))
        or raw_avail not in ("available", "recovering", "unknown", "")
    )

    comp_weight = _competition_weight(career, recent, config)
    result = {}
    for role in ROLES:
        n, c_balls = _sample_and_balls(player, career, role, config, peer_stats=recent)
        m, r_balls = _sample_and_balls(player, recent, role, config, peer_stats=career)
        balls = max(c_balls, r_balls)
        last = _last_role_date(career, recent, role, n, m)
        if last and last > cutoff:
            raise ValueError("Role evidence after decision date")

        age = (cutoff_date - date.fromisoformat(last)).days if last else float("inf")
        samples = max(n, m)
        state = "Development"
        if samples >= config["backup_innings"] and age <= config["backup_age_days"]:
            state = "Backup"
        if (
            samples >= config["ready_innings"]
            and m >= config["ready_recent"]
            and age <= config["ready_age_days"]
        ):
            state = "Ready"

        if not available:
            state = "Unavailable"
        elif raw_avail == "recovering" and state == "Ready":
            state = "Backup"

        raw_score, career_rate, recent_rate = _combine_window_rates(
            player, career, recent, n, m, role, config
        )

        # Require min_role_balls for any non-Development score.
        if raw_score is None or balls < config["min_role_balls"] or samples == 0:
            raw_score = None
            if available:
                state = "Development"

        if raw_score is not None:
            prior = _prior_balls(role, config)
            eff_balls = balls * (0.75 + 0.25 * comp_weight)
            w = eff_balls / (eff_balls + prior)
            b_mean = _baseline_mean(baselines, role)
            shrunk = b_mean + w * (raw_score - b_mean) if b_mean is not None else raw_score
            # Single Bayesian shrinkage via eff_balls, competition-level multiplier,
            # IPL durability & match-level bonus, and bounded recent-form momentum adjustment.
            smat_floor = float((config.get("competition_weights") or {}).get("SMAT", 0.65))
            level_factor = 0.84 + 0.16 * comp_weight
            level_adj = max(0.0, (comp_weight - smat_floor) * 8.0)
            ipl_recent = ((recent.get("competitions") or {}).get("IPL") or 0) if recent else 0
            ipl_career = ((career.get("competitions") or {}).get("IPL") or 0) if career else 0
            ipl_lift = 3.0 if (ipl_recent >= config["ready_recent"] or ipl_career >= config["ready_innings"]) else 0.0
            exp_bonus = min(
                6.0,
                1.6 * comp_weight * max(0.0, float(np.log1p(samples * comp_weight) - np.log1p(config["backup_innings"]))),
            )
            form_obj = player.get("form") or {}
            form_val = form_obj.get("score")
            form_comps = form_obj.get("components") or {}
            recent_signal = float(form_comps.get("recent") or 0.0) + float(form_comps.get("phase") or 0.0)
            overall_recent = (
                (recent.get("spells") or 0)
                if role in BOWLING or role in PHASE_PACE
                else (recent.get("innings") or 0)
            ) if recent else 0
            form_delta = 0.0
            if max(m, overall_recent) >= config["ready_recent"]:
                if comp_weight >= 0.8 and form_val is not None:
                    form_delta = max(-6.0, min(5.0, (float(form_val) - 52.0) * 0.30))
                else:
                    # Do not penalize domestic SMAT/State-T20 standouts solely due to lower exposure multipliers.
                    form_delta = max(0.0, min(5.0, recent_signal * 0.45))
            score = min(100.0, max(0.0, shrunk * level_factor + level_adj + ipl_lift + exp_bonus + form_delta))
            shrinkage = round(w, 4)
            if samples < config["ready_innings"]:
                uncertainty = (
                    f"Low sample: {samples} innings / {balls} balls shrunk toward role mean"
                )
            elif m < config["ready_recent"] or age > config["ready_age_days"]:
                uncertainty = f"Dated sample: {samples} innings / {balls} balls ({m} recent)"
            else:
                uncertainty = f"Established: {samples} innings / {balls} balls"
        else:
            score = None
            shrinkage = None
            uncertainty = "Unknown"

        metric = (
            "appearances as listed keeper"
            if role == "keeper"
            else (
                "bowling innings"
                if role in BOWLING or role in PHASE_PACE
                else "role innings"
            )
        )
        recent_text = recent_rate[1] if recent_rate else "rate unavailable"
        career_text = career_rate[1] if career_rate else "rate unavailable"
        if role == "spin_hitter" and score is None and player.get("role") in ("batter", "keeper", "allrounder"):
            reason = "Bowler-type spin split unavailable in archive"
        elif score is not None:
            reason = f"{n} career {metric} ({career_text}); {m} recent ({recent_text}) · {uncertainty}"
        else:
            reason = f"{n} career {metric} ({career_text}); {m} recent ({recent_text})"

        result[role] = {
            "status": state,
            "score": round(score, 3) if score is not None else None,
            "career": n,
            "recent": m,
            "balls": balls,
            "shrinkage": shrinkage,
            "uncertainty": uncertainty,
            "last": last,
            "reason": reason,
        }
    return result


def _load(
    player: dict, config: dict = RULES, phase_baselines: dict[str, float] | None = None
) -> tuple[int, dict[str, float]]:
    """Compute max overs and normalized phase quality for bowlers/all-rounders."""
    if player.get("role") not in ("bowler", "allrounder"):
        return 0, {}
    recent = player.get("stats") or {}
    career = player.get("career_stats") or {}
    min_balls = config["min_role_balls"]
    use_recent = (recent.get("spells") or 0) >= config["ready_recent"] and (
        recent.get("bowl_balls") or 0
    ) >= min_balls
    s = recent if use_recent else career
    spells = s.get("spells") or 0
    balls = s.get("bowl_balls") or 0
    if not spells or balls < min_balls:
        return 0, {}
    workload = max(1, min(config["max_overs"], ceil(balls / (6 * spells))))
    if (
        player.get("role") == "allrounder"
        and workload == config["max_overs"]
        and (
            s.get("heavy_spells", 0) < config["heavy_spell_count"]
            or balls / spells < config["allround_heavy_balls"]
        )
    ):
        workload = min(3, config["max_overs"] - 1)

    phases_out: dict[str, float] = {}
    phase_names = tuple(config["phase_overs"])
    overall_econ = (6.0 * s["conceded"] / balls) if s.get("conceded") is not None else 9.0
    for ph in phase_names:
        row = (s.get("phases") or {}).get(ph) or {}
        legal = row.get("bowl_balls") or 0
        if legal < config["phase_balls_min"] or row.get("conceded") is None:
            continue
        if ph == "death" and player.get("role") == "allrounder":
            r_death = (recent.get("phases") or {}).get("death") or {}
            c_death = (career.get("phases") or {}).get("death") or {}
            r_sp = r_death.get("spells")
            if r_sp is None:
                r_sp = (recent.get("role_innings") or {}).get("death_pace")
            c_sp = c_death.get("spells")
            if c_sp is None:
                c_sp = (career.get("role_innings") or {}).get("death_pace")
            r_ok = r_sp is not None and r_sp >= config["ready_recent"]
            c_ok = c_sp is not None and c_sp >= config["backup_innings"]
            if not (r_ok or c_ok):
                continue
        econ = 6.0 * row["conceded"] / legal
        ref = (
            float(phase_baselines[ph])
            if phase_baselines and ph in phase_baselines
            else overall_econ
        )
        wickets_bonus = 18.0 * (row.get("wickets") or 0) / legal
        # Centered relative to phase baseline so spinners in middle overs do not crowd out death pacers.
        phases_out[ph] = max(0.05, 10.0 + (ref - econ) + wickets_bonus)
    return workload, phases_out


def _choices(position: str, evidence: dict) -> list[tuple[str, dict]]:
    group = {
        "middle": ("middle", "anchor"),
        "flex": ("finisher", "allrounder", "pace_allrounder", "spin_allrounder", "middle"),
        "bowling": ("pace", "spin"),
    }.get(position, (position,))
    return [
        (role, evidence[role])
        for role in group
        if role in evidence and evidence[role]["status"] in ("Ready", "Backup")
    ]


def _squad_phase_baselines(squad: list[dict], config: dict) -> dict[str, float]:
    phases = tuple(config["phase_overs"])
    collected: dict[str, list[float]] = {ph: [] for ph in phases}
    min_balls = config["min_role_balls"]
    for p in squad:
        if p.get("role") not in ("bowler", "allrounder"):
            continue
        recent = p.get("stats") or {}
        career = p.get("career_stats") or {}
        s = (
            recent
            if (recent.get("spells") or 0) >= config["ready_recent"]
            and (recent.get("bowl_balls") or 0) >= min_balls
            else career
        )
        for ph in phases:
            row = (s.get("phases") or {}).get(ph) or {}
            legal = row.get("bowl_balls") or 0
            if legal >= config["phase_balls_min"] and row.get("conceded") is not None:
                collected[ph].append(6.0 * row["conceded"] / legal)
    return {ph: float(np.mean(vals)) for ph, vals in collected.items() if vals}


def assign(squad: list[dict], evidence: dict, options: dict, config: dict = RULES) -> dict:
    """Jointly allocate 11 batting positions and integer overs across phases."""
    slots = config["batting_positions"]
    phase_names = tuple(config["phase_overs"])
    players = sorted(squad, key=lambda p: p["id"])
    excluded = set(options.get("excluded") or [])
    locked = set(options.get("locked") or [])

    conflicts: list[str] = []
    tactical: dict[int, str] = {}
    for k, pid in (options.get("tactical") or {}).items():
        try:
            idx = int(k) - 1
        except (TypeError, ValueError):
            conflicts.append("Invalid tactical position.")
            continue
        if idx in tactical:
            conflicts.append("Duplicate tactical position.")
        tactical[idx] = pid

    ids = {p["id"] for p in players}
    if (locked | excluded | set(tactical.values())) - ids or locked & excluded:
        conflicts.append("A selection or exclusion conflicts with squad membership.")
    if len(set(tactical.values())) != len(tactical) or any(
        i < 0 or i >= len(slots) for i in tactical
    ):
        conflicts.append("Choose a different player for each tactical position.")
    if excluded & set(tactical.values()):
        conflicts.append("A tactical player is excluded.")
    if any(
        evidence.get(pid, {}).get("keeper", {}).get("status") == "Unavailable"
        for pid in tactical.values()
        if pid in evidence
    ):
        conflicts.append("A tactical player is unavailable.")

    phase_baselines = _squad_phase_baselines(players, config)
    ext_baselines = options.get("baselines") or {}
    if isinstance(ext_baselines, dict) and "_phases" in ext_baselines:
        for ph, entry in ext_baselines["_phases"].items():
            if ph not in phase_baselines and isinstance(entry, dict) and "mean_economy" in entry:
                phase_baselines[ph] = float(entry["mean_economy"])

    variables, costs, upper = [], [], []
    rows, lows, highs = [], [], []

    def var(key, cost: float, bound: int = 1) -> int:
        i = len(costs)
        variables.append(key)
        costs.append(-float(cost))
        upper.append(bound)
        return i

    def rule(coeffs: dict[int, float | int], lo: float, hi: float) -> None:
        rows.append(coeffs)
        lows.append(lo)
        highs.append(hi)

    pairs: dict[int, tuple] = {}
    overs: dict[int, tuple[str, str, str | None]] = {}
    at: list[list[int]] = [[] for _ in slots]
    by: dict[str, list[int]] = {pid: [] for pid in ids}
    keeper: list[int] = []
    pace_over_vars: list[int] = []
    spin_over_vars: list[int] = []

    for p in players:
        pid = p["id"]
        ev = evidence[pid]
        if pid in excluded or ev["keeper"]["status"] == "Unavailable":
            continue
        family, _ = _family(p)
        for pos, duty in enumerate(slots):
            forced = tactical.get(pos) == pid
            if (pos in tactical and not forced) or (
                pid in tactical.values() and not forced
            ):
                continue
            choices = _choices(duty, ev)
            if not choices and not forced:
                continue
            if choices:
                role, best = max(
                    choices,
                    key=lambda x: (x[1]["status"] == "Ready", x[1]["score"] or 0.0),
                )
                if forced and duty in ev and ev[duty]["status"] == "Development":
                    # Preserve tactical slot role label when forcing a Development player.
                    role = duty
                    best = ev[duty]
            else:
                role = duty
                dev_entry = ev.get(duty) or {}
                best = {
                    "score": dev_entry.get("score"),
                    "reason": dev_entry.get("reason") or "Manual assignment",
                }
            value = float(best["score"] or 0.0)
            condition = options.get("pitch")
            if condition == "flat" and role in BAT or condition in BOWLING and role == condition:
                value *= 1.05
            strategy = options.get("strategy", "balanced")
            if (
                strategy == "batting"
                and role in BAT
                or strategy == "bowling"
                and role in BOWLING
            ):
                value *= 1.08
            status = "Tactical choice" if forced else best["status"]
            # Ready strictly preferred over Backup; Development never enters without forced.
            if status == "Backup":
                value += 5000.0
            else:
                value += 10000.0
            i = var(("position", pid, pos), value)
            pairs[i] = (p, pos, role, status, best)
            at[pos].append(i)
            by[pid].append(i)
            if ev["keeper"]["status"] in ("Ready", "Backup"):
                keeper.append(i)

        cap, allowed = _load(p, config, phase_baselines=phase_baselines)
        group = {}
        if cap and by[pid]:
            for ph, quality in allowed.items():
                index = var(("overs", pid, ph), 2000.0 + quality, cap)
                overs[index] = (pid, ph, family)
                group[index] = 1
                if family == "pace":
                    pace_over_vars.append(index)
                elif family == "spin":
                    spin_over_vars.append(index)
        if group:
            rule({**group, **{j: -cap for j in by[pid]}}, -np.inf, 0)

    for i, indices in enumerate(at):
        if indices:
            rule(dict.fromkeys(indices, 1), 1 if i in tactical else 0, 1)
        elif i in tactical:
            conflicts.append("Tactical slot cannot be filled.")

    for pid, indices in sorted(by.items()):
        if indices:
            rule(dict.fromkeys(indices, 1), 1 if pid in locked else 0, 1)
        elif pid in locked:
            conflicts.append("A locked player lacks an eligible or available role.")

    overseas_vars = {
        i: 1 for i, (p, *_) in pairs.items() if p.get("overseas") is not False
    }
    if overseas_vars:
        rule(
            overseas_vars,
            0,
            min(
                config["xi_overseas"],
                options.get("max_overseas", config["xi_overseas"]),
            ),
        )

    keeper_missing = var(("keeper",), -20000.0)
    rule({**dict.fromkeys(keeper, 1), keeper_missing: 1}, 1, np.inf)

    for ph, target in config["phase_overs"].items():
        ph_vars = {i: 1 for i, (_, phase, _) in overs.items() if phase == ph}
        if ph_vars:
            rule(ph_vars, 0, target)

    # Soft preference for balanced pace + spin mix when available.
    if pace_over_vars and spin_over_vars:
        min_pace = config.get("min_pace_overs", 0)
        min_spin = config.get("min_spin_overs", 0)
        if min_pace > 0:
            pace_cov = var(("mix", "pace"), 40.0, bound=min_pace)
            rule({**dict.fromkeys(pace_over_vars, 1), pace_cov: -1}, 0, np.inf)
        if min_spin > 0:
            spin_cov = var(("mix", "spin"), 40.0, bound=min_spin)
            rule({**dict.fromkeys(spin_over_vars, 1), spin_cov: -1}, 0, np.inf)

    x = np.zeros(len(costs))
    objective: float | None = None
    if not conflicts and len(costs) > 0:
        tuples = [(i, j, v) for i, row in enumerate(rows) for j, v in row.items()]
        if tuples:
            r, c, v = zip(*tuples)
            matrix = coo_matrix((v, (r, c)), shape=(len(rows), len(costs))).tocsr()
            solution = milp(
                costs,
                integrality=np.ones(len(costs)),
                bounds=Bounds(0, upper),
                constraints=LinearConstraint(matrix, lows, highs),
                options={"mip_rel_gap": 0.0},
            )
            if solution.success:
                x = np.rint(solution.x).astype(int)
                objective = float(-solution.fun)
            else:
                conflicts.append(
                    "Locks, availability, tactical assignments and overseas limit conflict."
                )

    order = [
        {
            "position": i + 1,
            "role": duty,
            "id": None,
            "name": None,
            "status": "Vacant",
            "reason": f"{LABEL[duty]} required",
        }
        for i, duty in enumerate(slots)
    ]
    for i, (p, pos, role, status, best) in pairs.items():
        if x[i]:
            order[pos].update(
                role=role,
                id=p["id"],
                name=p["name"],
                status=status,
                reason=best["reason"],
                score=best["score"],
            )

    # Players assigned to identical duties occupy their usual observed entry order.
    for duty in dict.fromkeys(slots):
        indexes = [i for i, d in enumerate(slots) if d == duty and i not in tactical]
        rows_for_duty = sorted(
            (order[i] for i in indexes),
            key=lambda s: (
                s["id"] is None,
                next(
                    (
                        (p.get("stats") or {}).get("position")
                        or (p.get("career_stats") or {}).get("position")
                        or 11
                        for p in players
                        if p["id"] == s["id"]
                    ),
                    12,
                ),
                s["id"] or "",
            ),
        )
        for i, s in zip(indexes, rows_for_duty):
            order[i] = {**s, "position": i + 1}

    workloads: dict[str, dict] = {}
    gaps = dict(config["phase_overs"])
    names = {p["id"]: p["name"] for p in players}
    for i, (pid, ph, _) in overs.items():
        if x[i]:
            row = workloads.setdefault(
                pid,
                dict.fromkeys(phase_names, 0)
                | {"id": pid, "name": names[pid], "total": 0},
            )
            row[ph] = int(x[i])
            row["total"] += int(x[i])
            gaps[ph] -= int(x[i])

    if any(not s["id"] for s in order):
        conflicts.append("A batting position lacks an available role-qualified player.")
    if not any(x[j] for j in keeper):
        conflicts.append("Wicketkeeper required.")
    conflicts.extend(
        f"Bowling gap: {n} overs, {ph} phase" for ph, n in gaps.items() if n > 0
    )

    allocations = sorted(
        workloads.values(), key=lambda r: (-r["total"], r["id"])
    )
    return {
        "slots": order,
        "bowling": {
            "allocations": allocations,
            "gaps": gaps,
            "total": sum(r["total"] for r in allocations),
        },
        "feasible": not conflicts,
        "conflicts": conflicts,
        "objective": round(objective, 4) if objective is not None else None,
    }
