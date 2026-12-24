"""Generic 8-rule Needs Engine and analyst validation. Zero team or player names."""

import hashlib
import json
from copy import deepcopy
from math import isfinite

from . import evaluation, manager, planner, store

# Role mapping from composite/domain roles to planner capability keys and broad categories.
ROLE_EXPAND: dict[str, tuple[str, ...]] = {
    "opener": ("opener",),
    "top": ("opener", "anchor"),
    "middle": ("middle", "anchor"),
    "anchor": ("anchor", "middle"),
    "finisher": ("finisher",),
    "spin_hitter": ("spin_hitter", "finisher", "middle"),
    "pace": ("pace",),
    "high_pace": ("pace", "death_pace", "powerplay_pace"),
    "powerplay_pace": ("powerplay_pace", "pace"),
    "middle_pace": ("middle_pace", "pace"),
    "death_pace": ("death_pace", "pace"),
    "spin": ("spin",),
    "wrist_spin": ("wrist_spin",),
    "off_spin": ("off_spin",),
    "left_spin": ("left_spin",),
    "keeper": ("keeper",),
    "allrounder": ("allrounder",),
    "pace_allrounder": ("pace_allrounder", "allrounder", "finisher", "pace"),
    "spin_allrounder": ("spin_allrounder", "allrounder", "spin", "middle"),
    "flex": ("finisher", "allrounder", "middle"),
    "bowling": ("pace", "spin"),
    "leadership": ("anchor", "middle", "opener"),
}

# Semantic family groups for comparing computed needs against analyst references.
ROLE_FAMILY: dict[str, set[str]] = {
    "opener": {"opener", "top"},
    "top": {"opener", "top", "anchor", "middle"},
    "middle": {"middle", "anchor", "spin_hitter", "finisher"},
    "anchor": {"anchor", "middle", "top", "leadership"},
    "finisher": {"finisher", "spin_hitter", "middle"},
    "spin_hitter": {"spin_hitter", "finisher", "middle"},
    "pace": {"pace", "powerplay_pace", "middle_pace", "death_pace", "high_pace", "pace_allrounder"},
    "high_pace": {"pace", "high_pace", "death_pace", "powerplay_pace"},
    "powerplay_pace": {"powerplay_pace", "pace", "death_pace"},
    "middle_pace": {"middle_pace", "pace"},
    "death_pace": {"death_pace", "pace", "powerplay_pace", "pace_allrounder"},
    "spin": {"spin", "wrist_spin", "off_spin", "left_spin", "spin_allrounder"},
    "wrist_spin": {"wrist_spin", "spin"},
    "off_spin": {"off_spin", "spin"},
    "left_spin": {"left_spin", "spin"},
    "keeper": {"keeper"},
    "allrounder": {"allrounder", "pace_allrounder", "spin_allrounder"},
    "pace_allrounder": {"pace_allrounder", "allrounder", "pace", "death_pace"},
    "spin_allrounder": {"spin_allrounder", "allrounder", "spin", "middle"},
    "leadership": {"leadership", "anchor", "middle"},
}

METHOD_LIMIT_ROLES = {
    "spin_hitter": "Bowler-type spin split unavailable in archive",
    "high_pace": "Ball-tracking pace speed unavailable in archive",
    "leadership": "Leadership is a judgment criterion, not an archive metric",
}

PACE_ROLES = ("pace", "powerplay_pace", "middle_pace", "death_pace", "high_pace")
SPIN_ROLES = ("spin", "wrist_spin", "off_spin", "left_spin")


def compute_roster_digest(players: list[dict], teams: list[dict]) -> str:
    """Compute a deterministic digest distinguishing any team/player/stats mutation."""
    summary = {
        "teams": sorted(
            (t["code"], t["purse"], t["size"], t["overseas"]) for t in teams
        ),
        "players": sorted(
            (
                p["id"],
                p.get("name"),
                p.get("team"),
                p.get("status"),
                p.get("role"),
                p.get("department"),
                p.get("style"),
                p.get("overseas"),
                p.get("capped"),
                p.get("availability"),
                p.get("base"),
                bool(p.get("eligible")),
                (p.get("stats") or {}).get("end"),
                (p.get("stats") or {}).get("matches"),
                (p.get("stats") or {}).get("innings"),
                (p.get("stats") or {}).get("spells"),
                (p.get("stats") or {}).get("balls"),
                (p.get("stats") or {}).get("bowl_balls"),
                (p.get("stats") or {}).get("runs"),
                (p.get("stats") or {}).get("wickets"),
                (p.get("career_stats") or {}).get("end"),
                (p.get("career_stats") or {}).get("matches"),
            )
            for p in players
        ),
    }
    raw = json.dumps(summary, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _inject_matchups(players: list[dict], matchups: dict[str, dict[str, dict]]) -> list[dict]:
    if not matchups:
        return players
    out = []
    for p in players:
        m = matchups.get(p["id"]) or (matchups.get(p["cricsheet"]) if p.get("cricsheet") else None)
        if not m or "spin" not in m:
            out.append(p)
            continue
        copy = dict(p)
        for key in ("stats", "career_stats"):
            if copy.get(key):
                st = dict(copy[key])
                st["against_spin"] = dict(m["spin"])
                copy[key] = st
        out.append(copy)
    return out


def _apply_availability_notes(
    players: list[dict],
    changes: list[dict],
    team_code: str,
    cutoff: str,
) -> tuple[list[dict], dict[str, dict]]:
    """Attach availability notes without mutating input snapshots."""
    notes_by_id: dict[str, dict] = {}
    retired_confirmed_ids: set[str] = set()
    for ch in changes:
        if ch.get("team") != team_code or (ch.get("effective") or "") > cutoff:
            continue
        pid = ch.get("player_id")
        if not pid:
            continue
        if ch.get("change_type") == "retired" and ch.get("confirmation_status") == "confirmed":
            retired_confirmed_ids.add(pid)
        if ch.get("availability_note"):
            notes_by_id[pid] = ch

    out = []
    for p in players:
        pid = p["id"]
        if p.get("team") == team_code and (pid in retired_confirmed_ids or pid in notes_by_id):
            copy = dict(p)
            if pid in retired_confirmed_ids:
                copy["availability"] = "unavailable"
            elif notes_by_id[pid].get("availability_note") == "recovering" and copy.get("availability") in (None, "unknown", "available"):
                copy["availability"] = "recovering"
            out.append(copy)
        else:
            out.append(p)
    return out, notes_by_id


def _is_ready_for(ev: dict, role: str) -> bool:
    for r in ROLE_EXPAND.get(role, (role,)):
        if ev.get(r, {}).get("status") == "Ready":
            return True
    return False


def _best_cap_for(
    ev: dict, role: str, player: dict | None = None
) -> tuple[str, dict] | None:
    best: tuple[str, dict] | None = None
    fam = planner._family(player)[0] if player is not None else None
    p_role = player.get("role") if player is not None else None
    if role == "pace_allrounder" and player is not None and fam != "pace":
        return None
    if role == "spin_allrounder" and player is not None and fam != "spin":
        return None
    if role == "high_pace" and player is not None and fam != "pace":
        return None
    for idx, r in enumerate(ROLE_EXPAND.get(role, (role,))):
        if role == "pace_allrounder" and r in ("finisher", "pace", "allrounder"):
            if p_role not in ("allrounder", "batter") or fam != "pace":
                continue
            # Require genuine pace capability alongside finisher/batting if falling back.
            if ev.get("pace", {}).get("status") not in ("Ready", "Backup") and ev.get("death_pace", {}).get("status") not in ("Ready", "Backup"):
                continue
        if role == "spin_allrounder" and r in ("middle", "spin", "allrounder"):
            if p_role not in ("allrounder", "batter") or fam != "spin":
                continue
            if ev.get("spin", {}).get("status") not in ("Ready", "Backup"):
                continue
        entry = ev.get(r)
        if not entry or entry.get("status") not in ("Ready", "Backup"):
            continue
        score = entry.get("score")
        if score is None or not isfinite(score):
            continue
        # Prefer direct role match, then readiness, then score.
        rank = (idx == 0, entry["status"] == "Ready", float(score))
        if best is None or rank > (best[0] == role, best[1]["status"] == "Ready", float(best[1]["score"])):
            best = (r, entry)
    return best


def _primary_role_from_change(change: dict) -> str:
    roles = change.get("roles") or []
    for r in roles:
        if r in planner.ROLES or r in ROLE_EXPAND:
            return r
    return change.get("role") or "allrounder"


def _add_or_merge_need(needs: list[dict], new_need: dict, *, merge_same_role: bool = False) -> None:
    """Keep distinct needs cleanly consolidated without losing origins or reasons."""
    for existing in needs:
        same_player = existing["player"] == new_need["player"]
        compat_origin = (
            existing["origin"] == new_need["origin"]
            or "any" in (existing["origin"], new_need["origin"])
        )
        if existing["role"] == new_need["role"] and (
            (existing["rule"] == new_need["rule"] and same_player)
            or (merge_same_role and compat_origin and "Judgment, not data" not in new_need["reason"])
        ):
            if existing["origin"] != new_need["origin"]:
                if "domestic" in (existing["origin"], new_need["origin"]) and "overseas" not in (existing["origin"], new_need["origin"]):
                    existing["origin"] = "domestic"
                elif "overseas" in (existing["origin"], new_need["origin"]) and "domestic" not in (existing["origin"], new_need["origin"]):
                    existing["origin"] = "overseas"
                else:
                    existing["origin"] = "any"
            existing["quantity"] = max(existing["quantity"], new_need["quantity"])
            if not existing.get("player") and new_need.get("player"):
                existing["player"] = new_need["player"]
            if new_need["reason"] not in existing["reason"]:
                existing["reason"] = f"{existing['reason']}; {new_need['reason']}"
            existing["priority"] = min(existing["priority"], new_need["priority"])
            return
    needs.append(new_need)


def _squad_fit_profile(
    squad: list[dict],
    base_xi: dict,
    readiness: dict[str, dict],
    open_slots: int,
    walk_away: int,
    cutoff: str,
) -> dict:
    """Compute generic squad phase/handedness/budget profile for team-specific ranking."""
    xi_ids = {s["id"] for s in base_xi["slots"] if s.get("id")}
    xi_players = [p for p in squad if p["id"] in xi_ids]
    lhb_top = sum(
        1
        for s in base_xi["slots"][:7]
        if s.get("id")
        and "LHB" in str(next((m.get("hand") for m in xi_players if m["id"] == s["id"]), ""))
    )
    phase_avgs: dict[str, float] = {}
    for ph_role in ("powerplay_pace", "middle_pace", "death_pace", "wrist_spin", "left_spin", "off_spin"):
        vals = [
            float(readiness[p["id"]][ph_role]["score"])
            for p in xi_players
            if readiness.get(p["id"], {}).get(ph_role, {}).get("status") in ("Ready", "Backup")
            and readiness[p["id"]][ph_role].get("score") is not None
        ]
        if vals:
            phase_avgs[ph_role] = sum(vals) / len(vals)

    weak_pace_phase = None
    pace_ph = [(k, phase_avgs[k]) for k in ("powerplay_pace", "death_pace", "middle_pace") if k in phase_avgs]
    if pace_ph:
        weak_pace_phase = min(pace_ph, key=lambda x: x[1])[0]

    missing_spin_types = {
        sp
        for sp in ("wrist_spin", "left_spin", "off_spin")
        if not any(
            readiness.get(p["id"], {}).get(sp, {}).get("status") in ("Ready", "Backup")
            for p in xi_players
        )
    }
    has_keeper_depth = (
        sum(
            1
            for p in squad
            if readiness.get(p["id"], {}).get("keeper", {}).get("status") in ("Ready", "Backup")
        )
        >= 2
    )
    weakest_slot_by_role: dict[str, float] = {}
    for s in base_xi["slots"]:
        sr = s.get("role")
        sc = s.get("score")
        if sr and sc is not None:
            weakest_slot_by_role[sr] = min(weakest_slot_by_role.get(sr, float(sc)), float(sc))

    lhb_pace_missing = not any(
        "LEFT" in str(p.get("style") or "").upper() and planner._family(p)[0] == "pace"
        for p in xi_players
    )
    lower_finisher_deficit = (
        sum(1 for p in xi_players if readiness.get(p["id"], {}).get("finisher", {}).get("status") == "Ready")
        < 2
    )
    purse_per_slot = walk_away / max(1, open_slots)
    return {
        "lhb_deficit": lhb_top < 2,
        "lhb_pace_missing": lhb_pace_missing,
        "lower_finisher_deficit": lower_finisher_deficit,
        "weak_pace_phase": weak_pace_phase,
        "missing_spin_types": missing_spin_types,
        "needs_keeper_cover": not has_keeper_depth,
        "weakest_slot_by_role": weakest_slot_by_role,
        "purse_per_slot": purse_per_slot,
        "cutoff": cutoff,
    }


def _rank_candidates(
    need: dict,
    pool: list[dict],
    readiness: dict[str, dict],
    squad: list[dict],
    base_xi: dict,
    open_slots: int,
    open_overseas: int,
    walk_away: int,
    config: dict,
    *,
    squad_profile: dict | None = None,
    buzz_map: dict[str, dict] | None = None,
    player_values: dict | None = None,
) -> list[dict]:
    """Return all qualifying Ready/Backup candidates for a need (zero fillers)."""
    origin = need.get("origin") or "any"
    role = need["role"]
    if open_slots <= 0 or walk_away <= 0:
        return []
    if origin == "overseas" and open_overseas <= 0:
        return []

    profile = squad_profile or _squad_fit_profile(
        squad, base_xi, readiness, open_slots, walk_away, str(config.get("cutoff", "2026-12-15"))
    )
    xi_vacant = sum(1 for s in base_xi["slots"] if not s.get("id"))
    xi_backup = sum(1 for s in base_xi["slots"] if s.get("status") == "Backup")
    bowling_gap = sum(max(0, v) for v in (base_xi.get("bowling") or {}).get("gaps", {}).values())
    xi_os = sum(
        1
        for s in base_xi["slots"]
        if s.get("id")
        and next((m for m in squad if m["id"] == s["id"]), {}).get("overseas") is not False
    )
    player_by_id = {p["id"]: p for p in squad}
    need_player_id = need.get("player")
    protected_player = player_by_id.get(need_player_id) if need_player_id else None
    need_player_name = protected_player["name"] if protected_player else ""
    protected_ev = readiness.get(need_player_id, {}) if need_player_id else {}
    protected_sec_roles = {
        r
        for r, c in protected_ev.items()
        if r != role and c.get("status") in ("Ready", "Backup")
    }
    protected_lhb = bool(protected_player and "LHB" in str(protected_player.get("hand") or ""))
    protected_keeper = bool(protected_player and protected_player.get("role") == "keeper")
    is_backup_rule = need.get("rule") == "backup"

    ranked = []
    for p in pool:
        if not p.get("eligible") or p.get("team"):
            continue
        if p.get("availability") == "unavailable":
            continue
        base = p.get("base")
        if type(base) is not int or base <= 0 or base > walk_away:
            continue
        is_os = p.get("overseas") is not False
        if is_os and open_overseas <= 0:
            continue
        if origin == "domestic" and is_os:
            continue
        if origin == "overseas" and not is_os:
            continue

        ev = readiness.get(p["id"], {})
        if role == "leadership":
            # Leadership cannot be measured by stats; allow experienced >= 40-innings Ready or Backup captains.
            cand_cap = _best_cap_for(ev, "anchor", p) or _best_cap_for(ev, "middle", p)
            if not cand_cap or cand_cap[1]["status"] not in ("Ready", "Backup") or cand_cap[1].get("career", 0) < 40:
                continue
        else:
            cand_cap = _best_cap_for(ev, role, p)
        if not cand_cap:
            continue

        matched_role, cap = cand_cap
        score = float(cap["score"])
        upgrade_bonus = 0.0
        if xi_vacant > 0 and role in ("opener", "middle", "anchor", "finisher", "pace", "spin", "keeper"):
            upgrade_bonus += 6.0
        elif xi_backup > 0:
            upgrade_bonus += 3.0
        if bowling_gap > 0 and role in PACE_ROLES + SPIN_ROLES + ("allrounder", "pace_allrounder", "spin_allrounder"):
            upgrade_bonus += 4.0
        if is_os and xi_os >= config["xi_overseas"]:
            upgrade_bonus -= 2.0

        # Readiness reliability lift (lets proven stars and high-upside Backup standouts compete cleanly).
        readiness_lift = 3.5 if cap["status"] == "Ready" else 0.0
        # Team-specific complementary fit adjustments (zero team/player names).
        team_fit = 0.0
        weak_ph = profile.get("weak_pace_phase")
        if weak_ph and weak_ph in ev and ev[weak_ph].get("status") in ("Ready", "Backup"):
            ph_score = ev[weak_ph].get("score") or 0.0
            if ph_score >= 56.0:
                team_fit += min(7.5, (ph_score - 55.0) * 0.40)
        for miss_sp in profile.get("missing_spin_types") or ():
            if ev.get(miss_sp, {}).get("status") in ("Ready", "Backup") and (ev[miss_sp].get("score") or 0.0) >= 56.0:
                team_fit += 3.0
                break
        if profile.get("lhb_deficit") and p.get("role") in ("batter", "keeper", "allrounder") and "LHB" in str(p.get("hand") or ""):
            team_fit += 2.8
        if profile.get("needs_keeper_cover") and matched_role != "keeper" and ev.get("keeper", {}).get("status") in ("Ready", "Backup"):
            team_fit += 2.2
        if p.get("role") == "allrounder" and role in ("pace_allrounder", "spin_allrounder", "finisher"):
            other_ar = ev.get(role, {}).get("score") or score
            if other_ar >= 58.0:
                team_fit += 2.5

        # Versatile Ready skills across multiple phases earn a modest boost for tactical flexibility.
        ready_duties = sum(
            1
            for r_key in ("powerplay_pace", "death_pace", "middle_pace", "wrist_spin", "off_spin", "left_spin", "keeper", "opener", "finisher", "middle")
            if ev.get(r_key, {}).get("status") == "Ready"
        )
        if ready_duties >= 2:
            team_fit += min(2.4, 0.8 * ready_duties)

        # Marginal XI improvement relative to that team's existing XI floor in this role.
        floor_score = (profile.get("weakest_slot_by_role") or {}).get(matched_role)
        if floor_score is not None:
            team_fit += max(-2.0, min(4.0, (score - floor_score) * 0.22))

        # Exact primary role fit beats cross-role fallback substitutes.
        if matched_role == role:
            team_fit += 4.0
        elif role != "leadership":
            team_fit -= 1.5

        if (
            profile.get("lhb_pace_missing")
            and role in PACE_ROLES
            and "LEFT" in str(p.get("style") or "").upper()
        ):
            team_fit += 4.2

        stats = p.get("stats") or p.get("career_stats") or {}
        if (
            p.get("role") in ("batter", "keeper", "allrounder")
            and matched_role in ("opener", "middle", "finisher", "spin_hitter", "pace_allrounder", "spin_allrounder")
        ):
            ovr_sr = float(stats.get("strike_rate") or 0.0)
            ovr_avg = float(stats.get("average") or 0.0)
            if ovr_sr >= 165.0:
                team_fit += 3.5
            elif ovr_sr >= 156.0:
                team_fit += 2.2
            elif 0 < ovr_sr < 128.0:
                team_fit -= 4.5
            if ovr_avg >= 40.0 and ovr_sr >= 150.0:
                team_fit += 1.8
        if p.get("role") in ("bowler", "allrounder") and matched_role in PACE_ROLES + SPIN_ROLES:
            ovr_econ = float(stats.get("economy") or 0.0)
            if 0 < ovr_econ <= 6.6:
                team_fit += 3.5
            elif 0 < ovr_econ <= 7.2:
                team_fit += 2.2
            elif ovr_econ >= 8.9:
                team_fit -= 4.0

        # Purse-efficiency & domestic prospect fit: balance marquee capped pedigree with high-value domestic depth.
        pps = profile.get("purse_per_slot", 500.0)
        if pps < 350.0 and walk_away > 0:
            team_fit += max(0.0, min(4.0, 4.0 * (1.0 - base / max(1, walk_away))))
        elif pps >= 440.0 and p.get("capped") is True and (cap.get("career", 0) >= 25 or (stats.get("matches") or 0) >= 35):
            team_fit += 4.5 if cap["status"] == "Ready" else 3.8
            if p.get("role") == "allrounder" and (cap.get("career", 0) >= 40 or (stats.get("matches") or 0) >= 50):
                team_fit += 3.5

        if p.get("capped") is False and base <= 50 and (origin == "domestic" or pps < 380.0) and score >= 54.0:
            team_fit += 4.0
            if cap["status"] == "Backup" and (
                float(stats.get("strike_rate") or 0.0) >= 155.0
                or (0 < float(stats.get("economy") or 0.0) <= 7.0)
            ):
                team_fit += 2.2

        # Duty & handedness mirroring against protected starter (for backup/lost-role needs).
        if protected_sec_roles:
            shared_sec = sum(
                1
                for sr in protected_sec_roles
                if sr != matched_role and ev.get(sr, {}).get("status") in ("Ready", "Backup")
            )
            team_fit += min(4.0, shared_sec * 1.4)
        if protected_lhb and "LHB" in str(p.get("hand") or ""):
            team_fit += 1.5
        if protected_keeper and ev.get("keeper", {}).get("status") in ("Ready", "Backup"):
            team_fit += 2.5

        # Active recency lift vs established pedigree (do not penalize 40+ career IPL/T20I matches heavily).
        recent_n = cap.get("recent", 0)
        if (stats.get("matches") or 0) >= 8 and recent_n >= config["ready_recent"]:
            team_fit += 1.5
        elif recent_n == 0 and cap.get("career", 0) < 40:
            team_fit -= 1.5

        # Optional bounded AI Market Buzz tie-breaker across already-qualified candidates only.
        buzz_entry = (buzz_map or {}).get(p["id"])
        buzz_delta = 0.0
        if buzz_entry:
            sent = buzz_entry.get("sentiment")
            if sent == "positive":
                buzz_delta = 2.5
            elif sent == "negative":
                buzz_delta = -2.5

        # Context-Ridge runs-above-par value adjustment scaled by Cricsheet ball confidence.
        ridge_delta = 0.0
        cs_id = p.get("cricsheet")
        pval = ((player_values or {}).get("players") or {}).get(cs_id) if cs_id else None
        if pval and pval.get("match_runs_added") is not None:
            total_balls = int(pval.get("bat_balls") or 0) + int(pval.get("bowl_balls") or 0)
            conf = min(1.0, total_balls / 240.0)
            net_m = float(pval["match_runs_added"])
            if matched_role in ("opener", "top", "middle", "anchor", "finisher", "spin_hitter", "keeper") and pval.get("bat_per_100") is not None:
                role_rate = float(pval["bat_per_100"])
            elif matched_role in PACE_ROLES + SPIN_ROLES and pval.get("bowl_per_100") is not None:
                role_rate = float(pval["bowl_per_100"])
            else:
                role_rate = net_m * 3.0
            raw_ridge = net_m * 0.65 + role_rate * 0.11
            if total_balls < 240:
                raw_ridge = max(0.0, raw_ridge)
            ridge_delta = max(-2.5, min(4.0, raw_ridge)) * conf

        rank_score = round(score + upgrade_bonus + readiness_lift + team_fit + buzz_delta + ridge_delta, 4)

        if cap["status"] == "Ready" and recent_n >= config["ready_recent"] and not is_os:
            confidence = "Strong fit"
        elif cap["status"] == "Ready" and (recent_n >= config["ready_recent"] or cap.get("career", 0) >= config["ready_innings"]):
            confidence = "Strong fit" if not (is_os and xi_os >= config["xi_overseas"]) else "Moderate fit"
        elif cap["status"] == "Backup" and cap.get("balls", 0) >= config["min_role_balls"] * 2:
            confidence = "Moderate fit"
        else:
            confidence = "Needs review"

        risk_parts = []
        if cap.get("uncertainty") and not cap["uncertainty"].startswith("Established"):
            risk_parts.append(cap["uncertainty"])
        if p.get("capped") is False:
            risk_parts.append("Uncapped prospect")
        if is_os and xi_os >= config["xi_overseas"]:
            risk_parts.append("Requires overseas XI swap")
        if p.get("availability") == "unknown":
            risk_parts.append("Availability unconfirmed")
        if not risk_parts:
            risk_parts.append("Low statistical sample risk; verify role balance in XI")

        comps = stats.get("competitions") or (
            {stats["competition"]: stats.get("matches", 0)}
            if stats.get("competition")
            else {}
        )
        comp_text = (
            ", ".join(f"{c} ({m})" for c, m in comps.items() if m)
            if comps
            else "Recent T20 record"
        )
        matches_n = stats.get("matches") or 0
        balls_n = cap.get("balls") or 0
        last_dt = cap.get("last") or stats.get("end") or "earlier window"
        evidence_str = f"{matches_n} T20s ({comp_text}) · Active {last_dt}"
        if p.get("capped") is None:
            evidence_str += " · Unclassified cap status"

        role_lbl = planner.LABEL.get(matched_role, matched_role)
        role_lower = role_lbl.lower()
        if is_os and xi_os >= config["xi_overseas"]:
            adjustment = f"Uses 1 overseas XI slot ({xi_os}/{config['xi_overseas']} already in starting XI)"
        elif is_backup_rule and need_player_name:
            adjustment = f"Ready backup behind {need_player_name} — protects your starting XI"
        elif xi_vacant > 0 and role in ("opener", "middle", "anchor", "finisher", "pace", "spin", "keeper"):
            adjustment = f"Fills your open {role_lower} spot in the starting XI"
        elif xi_backup > 0:
            adjustment = f"Upgrades a tentative XI role with proven {role_lower} depth"
        else:
            adjustment = f"Strengthens {role_lower} bench cover without disrupting starters"
        if need_player_name and not is_backup_rule:
            adjustment += f" (cover for {need_player_name})"

        if cap["status"] == "Ready" and recent_n >= config["ready_recent"]:
            reason_summary = f"Match-ready {role_lower} in regular form ({recent_n} recent games across {comp_text})."
        elif cap["status"] == "Ready":
            reason_summary = f"Experienced {role_lower} with {matches_n} career-window T20s ({comp_text})."
        else:
            reason_summary = f"Developing {role_lower} option ({balls_n} role balls logged) — best phased in as squad depth."

        if risk_parts:
            clean_risks = []
            for r_note in risk_parts:
                if r_note == "Uncapped prospect":
                    clean_risks.append("Uncapped domestic player stepping up to IPL pace")
                elif r_note == "Requires overseas XI swap":
                    clean_risks.append("Overseas XI cap full — needs rotation")
                elif r_note == "Availability unconfirmed":
                    clean_risks.append("Availability status needs final confirmation")
                elif r_note.startswith("Low sample"):
                    clean_risks.append("Smaller recent T20 sample — check match rhythm")
                elif r_note.startswith("Dated"):
                    clean_risks.append("Few recent T20 appearances in latest window")
                else:
                    clean_risks.append(r_note)
            risk_text = " · ".join(clean_risks)
        else:
            risk_text = "Low form risk · Ready for auction shortlist"

        duties = [matched_role]
        if p.get("role") == "keeper" and ev.get("keeper", {}).get("status") in ("Ready", "Backup") and "keeper" not in duties:
            duties.append("keeper")
        for extra_role in ("pace", "spin", "pace_allrounder", "spin_allrounder", "opener", "middle", "finisher"):
            if extra_role not in duties and _best_cap_for(ev, extra_role, p) is not None and ev.get(extra_role, {}).get("status") == "Ready":
                duties.append(extra_role)

        item = {
            "id": p["id"],
            "name": p["name"],
            "role": matched_role,
            "duties": duties[:4],
            "status": cap["status"],
            "score": round(score, 2),
            "rank_key": (
                True,
                rank_score,
                -base,
                p["id"],
            ),
            "reason": reason_summary,
            "evidence": evidence_str,
            "adjustment": adjustment,
            "confidence": confidence,
            "risk": risk_text,
            "reserve": base,
            "capped": p.get("capped"),
            "uncapped": bool(p.get("capped") is False),
            "overseas": is_os,
        }
        if buzz_entry:
            item["market_buzz"] = {
                "sentiment": buzz_entry.get("sentiment", "mixed"),
                "note": buzz_entry.get("note", ""),
                "sources": buzz_entry.get("sources", []),
                "updated": buzz_entry.get("updated"),
                "mode": buzz_entry.get("mode", "gemini"),
            }
        ranked.append(item)

    ranked.sort(
        key=lambda c: (
            -c["rank_key"][1],
            c["reserve"],
            c["id"],
        )
    )
    return ranked


def _evaluate_needs_engine(
    squad: list[dict],
    pool: list[dict],
    readiness: dict[str, dict],
    base_xi: dict,
    team_info: dict,
    team_changes: list[dict],
    avail_notes: dict[str, dict],
    xi_options: dict,
    config: dict,
    *,
    has_spin_matchup: bool,
    buzz_map: dict[str, dict] | None = None,
    player_values: dict | None = None,
) -> tuple[list[dict], list[dict], dict[str, str]]:
    """Run all 8 generic rules to produce needs and capped recommendations."""
    open_slots = max(0, config["squad_limit"] - len(squad))
    current_overseas = sum(1 for p in squad if p.get("overseas") is not False)
    open_overseas = max(0, config["overseas_limit"] - current_overseas)
    required_future = max(0, config["minimum_squad"] - len(squad) - 1)
    minimum_reserve = config["minimum_reserve"] * required_future
    walk_away = max(0, int(team_info["purse"]) - minimum_reserve)

    excluded_set = set(xi_options.get("excluded") or [])
    xi_ids = {s["id"] for s in base_xi["slots"] if s.get("id")}
    active_squad = [
        p
        for p in squad
        if p["id"] not in excluded_set and p.get("availability") != "unavailable"
    ]
    bench = [p for p in active_squad if p["id"] not in xi_ids]
    raw_needs: list[dict] = []

    def origin_allowed(desired: str) -> str:
        if desired == "overseas" and open_overseas <= 0:
            return "domestic"
        return desired

    # Rule 1 & Rule 2: Squad changes first -> lost roles & pending retirements.
    departures = [
        ch
        for ch in team_changes
        if ch.get("change_type") in ("released", "traded_out", "retired")
    ]
    arrivals = [
        ch for ch in team_changes if ch.get("change_type") == "traded_in"
    ]

    # Pending retirements create conditional lost_role needs.
    for ch in departures:
        if ch.get("confirmation_status") == "pending":
            role = _primary_role_from_change(ch)
            orig = origin_allowed("any")
            _add_or_merge_need(
                raw_needs,
                {
                    "id": f"pending-{ch.get('player_id') or role}",
                    "role": role,
                    "rule": "lost_role",
                    "reason": f"Conditional: pending retirement confirmation ({ch.get('source', 'review')}); role cover for {planner.LABEL.get(role, role)}",
                    "origin": orig,
                    "quantity": 1,
                    "player": ch.get("player_id"),
                    "candidates": [],
                    "priority": 2,
                },
            )

    # Rule 7 (Leadership departures): judgment, not data.
    for ch in departures:
        if ch.get("leadership") and ch.get("confirmation_status") == "confirmed":
            _add_or_merge_need(
                raw_needs,
                {
                    "id": "judgment-leadership",
                    "role": "leadership",
                    "rule": "judgment",
                    "reason": "Judgment, not data: departed leadership role without confirmed replacement",
                    "origin": "any" if open_overseas > 0 else "domestic",
                    "quantity": 1,
                    "player": ch.get("player_id"),
                    "candidates": [],
                    "priority": 2,
                },
            )

    # Confirmed departures grouped by primary role, offset by confirmed incoming trades & surplus Ready bench.
    confirmed_deps = [
        ch for ch in departures if ch.get("confirmation_status") == "confirmed"
    ]
    role_groups = (
        ("pace", PACE_ROLES),
        ("spin", SPIN_ROLES),
        ("opener", ("opener",)),
        ("middle", ("middle", "anchor", "spin_hitter")),
        ("finisher", ("finisher",)),
        ("keeper", ("keeper",)),
    )
    for group_role, matching_tags in role_groups:
        lost = [
            ch
            for ch in confirmed_deps
            if any(r in matching_tags for r in (ch.get("roles") or [ch.get("role")]))
        ]
        if not lost:
            continue
        gained = [
            ch
            for ch in arrivals
            if any(r in matching_tags for r in (ch.get("roles") or [ch.get("role")]))
            and ch.get("player_id") in readiness
            and any(_is_ready_for(readiness[ch["player_id"]], tag) for tag in matching_tags)
        ]
        net_lost = len(lost) - len(gained)
        if net_lost <= 0:
            continue
        surplus_ready = [
            b for b in bench if _is_ready_for(readiness[b["id"]], group_role)
        ]
        total_ready_in_role = sum(
            1 for p in active_squad if _is_ready_for(readiness[p["id"]], group_role)
        )
        xi_non_ready_in_role = sum(
            1
            for s in base_xi["slots"]
            if s.get("role") in matching_tags and s.get("status") != "Ready"
        )
        xi_slots_in_role = sum(
            1 for s in base_xi["slots"] if s.get("role") in matching_tags
        )
        uncovered = net_lost - len(surplus_ready) + min(1, xi_non_ready_in_role)
        if (
            group_role not in ("pace", "spin")
            and xi_non_ready_in_role == 0
            and total_ready_in_role > xi_slots_in_role + max(0, net_lost - 1)
        ):
            # Squad retains full Ready starter & bench depth for this role despite utility departures.
            uncovered = 0
        if group_role in ("pace", "spin") and total_ready_in_role < 2 and net_lost > 0:
            uncovered = max(1, uncovered)
        if uncovered <= 0:
            continue
        lost_os = sum(1 for ch in lost if ch.get("overseas"))
        lost_dom = len(lost) - lost_os
        if lost_os > 0 and lost_dom == 0 and open_overseas > 0:
            orig = "overseas"
        elif lost_dom > 0 and lost_os == 0:
            orig = "domestic"
        elif lost_os > 0 and lost_dom > 0 and open_overseas > 0:
            orig = "both"
        else:
            orig = "any" if open_overseas > 0 else "domestic"
        orig = origin_allowed(orig)
        qty = min(2, max(1, uncovered))
        # Refine specific sub-role if all lost entries shared a specific sub-role (e.g. wrist_spin).
        specific = group_role
        if group_role == "spin" and all("wrist_spin" in (ch.get("roles") or []) for ch in lost):
            specific = "wrist_spin"
        _add_or_merge_need(
            raw_needs,
            {
                "id": f"lost-{specific}",
                "role": specific,
                "rule": "lost_role",
                "reason": (
                    f"{len(lost)} outgoing {planner.LABEL.get(specific, specific).lower()} departure(s) "
                    f"({len(gained)} incoming offset, {len(surplus_ready)} surplus Ready bench)"
                ),
                "origin": orig,
                "quantity": qty,
                "player": lost[0].get("player_id") if len(lost) == 1 else None,
                "candidates": [],
                "priority": 1 if xi_non_ready_in_role > 0 or len(surplus_ready) == 0 else 2,
            },
        )

    # Rule 3 & Rule 7: Single Point of Failure (SPOF) + recovering/workload starters.
    base_obj = base_xi.get("objective") or 0.0
    spof_candidates: list[tuple[tuple, dict]] = []
    seen_spof_roles: set[str] = set()
    for slot in base_xi["slots"]:
        pid = slot.get("id")
        if not pid:
            continue
        alt = planner.assign(
            squad,
            readiness,
            {**xi_options, "excluded": [*xi_options.get("excluded", []), pid]},
            config=config,
        )
        alt_obj = alt.get("objective") or 0.0
        drop = base_obj - alt_obj
        alt_slot = next((x for x in alt["slots"] if x["position"] == slot["position"]), None)
        repl_status = alt_slot["status"] if alt_slot else "Vacant"
        non_ready_deputy = repl_status != "Ready" or any(
            x["status"] != "Ready" for x in alt["slots"]
        )
        infeasible = not alt["feasible"]
        note_entry = avail_notes.get(pid)
        avail_note = note_entry.get("availability_note") if note_entry else None
        starter = next((m for m in squad if m["id"] == pid), {})
        starter_os = starter.get("overseas") is not False

        os_pace_spearhead = (
            starter.get("overseas") is not False
            and starter.get("role") == "bowler"
            and planner._family(starter)[0] == "pace"
            and drop >= 3.5
        )
        if not (infeasible or non_ready_deputy or avail_note or drop >= config["minimum_backup_loss"] or os_pace_spearhead):
            continue

        role = slot["role"]
        # Map generic XI slot role to specific bowling family for bowlers.
        if role in ("pace", "spin") or starter.get("role") == "bowler":
            fam, sub = planner._family(starter)
            if sub:
                role = sub
            elif fam:
                role = fam
        elif starter.get("role") == "keeper" and role != "keeper":
            role = "keeper" if any(x["role"] == "keeper" for x in [slot]) else role

        orig = (
            origin_allowed("overseas")
            if starter_os and role in PACE_ROLES and open_overseas > 0
            else ("any" if open_overseas > 0 else "domestic")
        )
        if avail_note:
            reason = (
                f"Judgment, not data — injury/workload watch on {starter.get('name', 'starter')}: "
                "add reliable backup cover in case recovery affects early availability"
            )
            severity = (0, -drop)
        elif infeasible:
            reason = f"Backup for {starter.get('name', 'starter')}: without him, the XI cannot cover every required duty"
            severity = (1, -drop)
        elif non_ready_deputy:
            reason = f"Backup for {starter.get('name', 'starter')}: next in-house option lacks established match proof"
            severity = (2, -drop)
        else:
            reason = f"Backup for {starter.get('name', 'starter')}: losing him noticeably weakens the starting XI"
            severity = (3, -drop)

        spof_candidates.append(
            (
                (severity[0], severity[1], slot["position"], role),
                {
                    "id": f"backup-{pid}-{role}",
                    "role": role,
                    "rule": "backup",
                    "reason": reason,
                    "origin": orig,
                    "quantity": 1,
                    "player": pid,
                    "candidates": [],
                    "priority": 1 if (infeasible or avail_note) else 2,
                },
            )
        )

    spof_candidates.sort(key=lambda item: (item[0], item[1]["id"]))
    quality_only_added = 0
    seen_spof_disciplines: set[str] = set()

    def _spof_discipline(r: str) -> str:
        if r in PACE_ROLES:
            return "pace"
        if r in SPIN_ROLES:
            return "spin"
        if r in ("allrounder", "pace_allrounder", "spin_allrounder"):
            return "allrounder"
        return "batting"

    for severity, spof in spof_candidates:
        disc = _spof_discipline(spof["role"])
        # Include critical SPOFs + top quality SPOFs across distinct disciplines (pace, spin, batting, allrounder).
        if severity[0] <= 2:
            if spof["role"] not in seen_spof_roles or severity[0] == 0:
                _add_or_merge_need(raw_needs, spof, merge_same_role=(severity[0] > 0))
                seen_spof_roles.add(spof["role"])
                seen_spof_disciplines.add(disc)
        elif (
            quality_only_added < 3
            and disc not in seen_spof_disciplines
            and spof["role"] not in seen_spof_roles
            and not any(n["role"] == spof["role"] for n in raw_needs)
        ):
            _add_or_merge_need(raw_needs, spof, merge_same_role=True)
            seen_spof_roles.add(spof["role"])
            seen_spof_disciplines.add(disc)
            quality_only_added += 1

    # Structural all-rounder dependency backup: check active-squad lower/allrounder specialists
    # so teams with only 1 Ready specialist finisher/all-rounder get contingency backup (Indian or overseas).
    for starter in active_squad:
        if starter.get("role") != "allrounder":
            continue
        pid = starter["id"]
        fam, _ = planner._family(starter)
        if fam not in ("pace", "spin"):
            continue
        ar_sub = f"{fam}_allrounder"
        if readiness[pid].get(ar_sub, {}).get("status") != "Ready":
            continue
        is_xi_or_finisher = pid in xi_ids or readiness[pid].get("finisher", {}).get("status") == "Ready"
        if not is_xi_or_finisher:
            continue
        specialist_ar_depth = [
            p
            for p in active_squad
            if p.get("role") == "allrounder"
            and planner._family(p)[0] == fam
            and readiness[p["id"]].get(ar_sub, {}).get("status") == "Ready"
            and (
                fam == "spin"
                or readiness[p["id"]].get("finisher", {}).get("status") == "Ready"
                or (p.get("stats") or {}).get("position", 4) >= 5.5
            )
        ]
        if len(specialist_ar_depth) < 2 and ar_sub not in seen_spof_roles:
            orig_scope = "Indian or overseas" if open_overseas > 0 else "domestic"
            _add_or_merge_need(
                raw_needs,
                {
                    "id": f"backup-{pid}-{ar_sub}",
                    "role": ar_sub,
                    "rule": "backup",
                    "reason": (
                        f"Backup for {starter['name']} ({orig_scope}): add another {planner.LABEL.get(ar_sub, ar_sub).lower()} "
                        "behind your sole specialist in this role"
                    ),
                    "origin": "any" if open_overseas > 0 else "domestic",
                    "quantity": 1,
                    "player": pid,
                    "candidates": [],
                    "priority": 2,
                },
            )
            seen_spof_roles.add(ar_sub)

    # Non-XI overseas specialist bowler check: if an overseas pace/spin spearhead sits outside
    # the 4-overseas XI cap and the squad has no other Ready overseas option in that discipline,
    # emit a backup need when overseas auction slots remain open.
    if open_overseas > 0:
        for starter in active_squad:
            pid = starter["id"]
            if pid in xi_ids or starter.get("overseas") is not True or starter.get("role") != "bowler":
                continue
            fam, _ = planner._family(starter)
            if fam not in ("pace", "spin"):
                continue
            cap_score = readiness[pid].get(fam, {}).get("score") or 0.0
            if readiness[pid].get(fam, {}).get("status") != "Ready" or cap_score < 65.0:
                continue
            os_disc_depth = [
                p
                for p in active_squad
                if p.get("overseas") is True
                and p.get("role") == "bowler"
                and planner._family(p)[0] == fam
                and readiness[p["id"]].get(fam, {}).get("status") == "Ready"
            ]
            if len(os_disc_depth) < 2 and fam not in seen_spof_roles:
                _add_or_merge_need(
                    raw_needs,
                    {
                        "id": f"backup-{pid}-{fam}",
                        "role": fam,
                        "rule": "backup",
                        "reason": (
                            f"Backup for {starter['name']}: sole Ready overseas {fam} bowler in squad "
                            "(rotation/injury cover)"
                        ),
                        "origin": "overseas",
                        "quantity": 1,
                        "player": pid,
                        "candidates": [],
                        "priority": 2,
                    },
                    merge_same_role=True,
                )
                seen_spof_roles.add(fam)

    # Rule 4: Composition balance.
    # 4a. Vacant starting XI slots.
    vacant_counts: dict[str, int] = {}
    for s in base_xi["slots"]:
        if not s.get("id") or s.get("status") == "Vacant":
            vacant_counts[s["role"]] = vacant_counts.get(s["role"], 0) + 1
    for vrole, cnt in sorted(vacant_counts.items()):
        _add_or_merge_need(
            raw_needs,
            {
                "id": f"vacant-{vrole}",
                "role": vrole,
                "rule": "composition",
                "reason": f"Open starting XI slot: add a match-ready {planner.LABEL.get(vrole, vrole).lower()}",
                "origin": "any" if open_overseas > 0 else "domestic",
                "quantity": cnt,
                "player": None,
                "candidates": [],
                "priority": 1,
            },
            merge_same_role=True,
        )

    # 4b. Non-Ready (Backup) starting XI slots (when not already covered by Vacant or lost_role).
    for s in base_xi["slots"]:
        if s.get("id") and s.get("status") == "Backup":
            brole = s["role"]
            if not any(n["role"] == brole for n in raw_needs):
                _add_or_merge_need(
                    raw_needs,
                    {
                        "id": f"upgrade-{brole}",
                        "role": brole,
                        "rule": "composition",
                        "reason": f"Starting XI slot #{s['position']} currently relies on a Backup {planner.LABEL.get(brole, brole)}",
                        "origin": "any" if open_overseas > 0 else "domestic",
                        "quantity": 1,
                        "player": None,
                        "candidates": [],
                        "priority": 2,
                    },
                    merge_same_role=True,
                )

    # 4c. Bowling phase gaps.
    for ph, gap_overs in (base_xi.get("bowling") or {}).get("gaps", {}).items():
        if gap_overs > 0:
            ph_role = f"{ph}_pace" if ph in ("powerplay", "death") else "spin"
            _add_or_merge_need(
                raw_needs,
                {
                    "id": f"phase-{ph}",
                    "role": ph_role,
                    "rule": "composition",
                    "reason": f"Bowling gap: {gap_overs} over(s) uncovered in the {ph} phase",
                    "origin": "any" if open_overseas > 0 else "domestic",
                    "quantity": 1,
                    "player": None,
                    "candidates": [],
                    "priority": 1,
                },
                merge_same_role=True,
            )

    # 4d. Domestic wrist-spin / spin depth.
    dom_ready_spin = [
        p
        for p in active_squad
        if p.get("overseas") is False
        and p.get("role") == "bowler"
        and _is_ready_for(readiness[p["id"]], "spin")
    ]
    dom_ready_wrist = [
        p
        for p in dom_ready_spin
        if _is_ready_for(readiness[p["id"]], "wrist_spin")
    ]
    if not dom_ready_spin:
        _add_or_merge_need(
            raw_needs,
            {
                "id": "comp-domestic-wrist-spin",
                "role": "wrist_spin",
                "rule": "composition",
                "reason": "No Ready domestic specialist spinner in squad",
                "origin": "domestic",
                "quantity": 1,
                "player": None,
                "candidates": [],
                "priority": 2,
            },
            merge_same_role=True,
        )
    elif len(dom_ready_wrist) <= 1:
        _add_or_merge_need(
            raw_needs,
            {
                "id": "comp-domestic-wrist-spin",
                "role": "wrist_spin",
                "rule": "composition",
                "reason": (
                    "Thin domestic wrist-spin depth behind your single squad option"
                    if len(dom_ready_wrist) == 1
                    else "Add a proven domestic wrist-spinner"
                ),
                "origin": "domestic",
                "quantity": 1,
                "player": None,
                "candidates": [],
                "priority": 3,
            },
            merge_same_role=True,
        )

    # 4e. Indian powerplay & death pace depth (specialist domestic bowlers).
    dom_pp_death = [
        p
        for p in active_squad
        if p.get("overseas") is False
        and p.get("role") == "bowler"
        and _is_ready_for(readiness[p["id"]], "powerplay_pace")
        and _is_ready_for(readiness[p["id"]], "death_pace")
    ]
    if len(dom_pp_death) < 2:
        _add_or_merge_need(
            raw_needs,
            {
                "id": "comp-domestic-pace-depth",
                "role": "death_pace",
                "rule": "composition",
                "reason": f"Only {len(dom_pp_death)} Ready Indian fast bowler(s) proven across both powerplay and death overs",
                "origin": "domestic",
                "quantity": max(1, 2 - len(dom_pp_death)),
                "player": None,
                "candidates": [],
                "priority": 2,
            },
            merge_same_role=True,
        )

    # 4f. Lower-order finisher / spin-hitter depth.
    ready_finishers = [
        p
        for p in active_squad
        if _is_ready_for(readiness[p["id"]], "finisher")
    ]
    if len(ready_finishers) < 2:
        fin_role = "spin_hitter" if has_spin_matchup else "finisher"
        _add_or_merge_need(
            raw_needs,
            {
                "id": "comp-finisher",
                "role": fin_role,
                "rule": "composition",
                "reason": f"Only {len(ready_finishers)} Ready finisher(s) in squad",
                "origin": "any" if open_overseas > 0 else "domestic",
                "quantity": 1,
                "player": None,
                "candidates": [],
                "priority": 2,
            },
            merge_same_role=True,
        )

    # 4g. Backup wicketkeeper (at least 2 Ready/Backup keepers including at least 1 domestic option).
    keepers_rb = [
        p
        for p in active_squad
        if readiness[p["id"]].get("keeper", {}).get("status") in ("Ready", "Backup")
    ]
    dom_keepers_rb = [p for p in keepers_rb if p.get("overseas") is False]
    if len(keepers_rb) < 2 or not dom_keepers_rb:
        _add_or_merge_need(
            raw_needs,
            {
                "id": "comp-backup-keeper",
                "role": "keeper",
                "rule": "composition",
                "reason": (
                    "No domestic Ready/Backup wicketkeeper in squad"
                    if not dom_keepers_rb
                    else "Fewer than 2 Ready/Backup wicketkeepers in squad"
                ),
                "origin": "domestic" if not dom_keepers_rb else ("any" if open_overseas > 0 else "domestic"),
                "quantity": 1,
                "player": None,
                "candidates": [],
                "priority": 2 if len(keepers_rb) < 2 else 3,
            },
            merge_same_role=True,
        )

    # Sort needs deterministically by priority, rule order, role, and origin before ID tie-break.
    rule_order = {"lost_role": 0, "composition": 1, "backup": 2, "judgment": 3}
    raw_needs.sort(
        key=lambda n: (
            n["priority"],
            rule_order.get(n["rule"], 9),
            n["role"],
            n.get("origin") or "",
            n["id"],
        )
    )

    # Rule 5, Rule 6, Rule 8: Candidate matching, fundability & recommendation caps.
    per_need = int(config["per_need"])
    cand_limit = int(config["candidate_limit"])
    uncapped_cap = int(config["uncapped_ceiling"])

    squad_profile = _squad_fit_profile(
        active_squad,
        base_xi,
        readiness,
        open_slots,
        walk_away,
        str(xi_options.get("cutoff", "2026-12-15")),
    )
    per_need_ranked: dict[str, list[dict]] = {}
    for need in raw_needs:
        # Enforce Rule 5 strictly on origin before candidate lookup.
        if need["origin"] == "overseas" and open_overseas <= 0:
            need["origin"] = "domestic"
        ranked = _rank_candidates(
            need,
            pool,
            readiness,
            active_squad,
            base_xi,
            open_slots,
            open_overseas,
            walk_away,
            config,
            squad_profile=squad_profile,
            buzz_map=buzz_map,
            player_values=player_values,
        )
        per_need_ranked[need["id"]] = ranked
        need["fundable"] = bool(
            open_slots > 0
            and walk_away > 0
            and (need["origin"] != "overseas" or open_overseas > 0)
            and (len(ranked) > 0 or walk_away >= config["minimum_reserve"])
        )
        if walk_away <= 0 or open_slots <= 0:
            need["fundable"] = False
        need["evidence"] = (
            f"{open_slots} slots open ({open_overseas} overseas) · Safe bid ceiling ₹{walk_away} L · {len(ranked)} matching targets"
        )

    # Round-robin selection across needs respecting per_need, candidate_limit, and uncapped_ceiling from planning-rules.json.
    # Needs that have zero capped alternatives get first claim on uncapped quota in pass 0.
    selected: dict[str, dict] = {}
    uncapped_used = 0
    need_picks: dict[str, list[str]] = {n["id"]: [] for n in raw_needs}

    pass_order = sorted(
        raw_needs,
        key=lambda n: (
            n["priority"],
            rule_order.get(n["rule"], 9),
            any(c.get("capped") is not False for c in per_need_ranked[n["id"]]),
            n["id"],
        ),
    )

    for pass_idx in range(per_need):
        ordered_for_pass = pass_order if pass_idx == 0 else raw_needs
        for need in ordered_for_pass:
            nid = need["id"]
            if len(need_picks[nid]) >= per_need:
                continue
            for cand in per_need_ranked[nid]:
                cid = cand["id"]
                if cid in need_picks[nid]:
                    continue
                if cid in selected:
                    need_picks[nid].append(cid)
                    if nid not in selected[cid]["needs"]:
                        selected[cid]["needs"].append(nid)
                        selected[cid]["priority"] = min(
                            selected[cid]["priority"], int(need["priority"])
                        )
                        for duty in cand["duties"]:
                            if duty not in selected[cid]["duties"]:
                                selected[cid]["duties"].append(duty)
                        if cand["reason"] not in selected[cid]["reason"]:
                            selected[cid]["reason"] = f"{selected[cid]['reason']} · {cand['reason']}"
                        if cand["adjustment"] not in selected[cid]["adjustment"]:
                            selected[cid]["adjustment"] = f"{selected[cid]['adjustment']} · {cand['adjustment']}"
                        selected[cid]["score"] = max(selected[cid]["score"], cand["score"])
                        selected[cid]["_rank_score"] = max(
                            selected[cid]["_rank_score"], cand["rank_key"][1]
                        )
                        if cand.get("market_buzz") and "market_buzz" not in selected[cid]:
                            selected[cid]["market_buzz"] = cand["market_buzz"]
                    if len(need_picks[nid]) >= per_need:
                        break
                    # Keep scanning this pass so each need also brings in a fresh unique player toward cand_limit.
                    if len(selected) < cand_limit:
                        continue
                    break
                if len(selected) >= cand_limit:
                    continue
                is_uncapped = cand.get("capped") is False
                if is_uncapped and uncapped_used >= uncapped_cap:
                    continue
                if is_uncapped:
                    uncapped_used += 1
                selected[cid] = {
                    "id": cid,
                    "name": cand["name"],
                    "needs": [nid],
                    "role": cand["role"],
                    "duties": list(cand["duties"]),
                    "reason": cand["reason"],
                    "evidence": cand["evidence"],
                    "adjustment": cand["adjustment"],
                    "confidence": cand["confidence"],
                    "risk": cand["risk"],
                    "reserve": cand["reserve"],
                    "score": cand["score"],
                    "_rank_score": cand["rank_key"][1],
                    "priority": int(need["priority"]),
                    "capped": cand["capped"],
                    "uncapped": cand["uncapped"],
                    **({"market_buzz": cand["market_buzz"]} if cand.get("market_buzz") else {}),
                }
                need_picks[nid].append(cid)
                break

    unfilled_reasons: dict[str, str] = {}
    for need in raw_needs:
        need["candidates"] = need_picks[need["id"]]
        if not need["candidates"]:
            if open_slots <= 0:
                note = "No open squad slots remaining"
            elif walk_away <= 0:
                note = f"Purse exhausted after ₹{minimum_reserve}L minimum reserve"
            elif len(selected) >= cand_limit and per_need_ranked[need["id"]]:
                note = f"Deferred behind {cand_limit} higher-priority recommendations; {len(per_need_ranked[need['id']])} qualifying option(s) available"
            else:
                note = "No eligible shortlisted candidate satisfies Ready/Backup role evidence within purse/overseas constraints"
            unfilled_reasons[need["id"]] = note
            if note not in need["reason"]:
                need["reason"] = f"{need['reason']} ({note})"

    recommendations = list(selected.values())
    val_ctx = player_values or evaluation.context_player_values(str(xi_options.get("cutoff", "2026-12-15")))
    base_xi_runs = evaluation.solve_best_xi_runs(
        active_squad,
        val_ctx["bat_map"],
        val_ctx["bowl_map"],
        val_ctx["bpm_map"],
        val_ctx["opm_map"],
        val_ctx["bat_floor"],
        val_ctx["bowl_floor"],
    )
    pool_by_id = {p["id"]: p for p in pool}
    for r in recommendations:
        cand_p = pool_by_id.get(r["id"])
        vi = (
            evaluation.estimate_xi_runs_gain(
                active_squad,
                cand_p,
                val_ctx,
                baseline_res=base_xi_runs,
            )
            if cand_p
            else None
        )
        if vi:
            r["value_impact"] = vi
            if vi["xi_runs_gain"] >= 0.3:
                r["adjustment"] = f"{r['adjustment']} · +{vi['xi_runs_gain']:.2f} runs/match in Best XI"

    recommendations.sort(
        key=lambda r: (
            r["priority"],
            min(
                next(i for i, n in enumerate(raw_needs) if n["id"] == nid)
                for nid in r["needs"]
            ),
            -r.get("_rank_score", r["score"]),
            r["reserve"],
            r["id"],
        )
    )
    for r in recommendations:
        r.pop("_rank_score", None)
    return raw_needs, recommendations, unfilled_reasons


def _expand_ref_roles(roles: list[str]) -> set[str]:
    tokens: set[str] = set()
    for r in roles:
        for part in r.split("&"):
            tokens.add(part.strip())
    return tokens


def _need_matches_ref(computed: dict, ref_need: dict) -> bool:
    c_role = computed["role"]
    c_family = ROLE_FAMILY.get(c_role, {c_role})
    r_tokens = _expand_ref_roles(ref_need.get("roles") or [])
    r_family = set()
    for tok in r_tokens:
        r_family |= ROLE_FAMILY.get(tok, {tok})

    player_match = bool(
        ref_need.get("player")
        and computed.get("player")
        and ref_need["player"] == computed["player"]
    )
    role_overlap = bool(c_family & r_tokens) or (c_role in r_family)
    if not (player_match or role_overlap):
        return False

    ref_orig = ref_need.get("origin") or "any"
    c_orig = computed.get("origin") or "any"
    if ref_orig == "overseas" and c_orig == "domestic":
        return False
    return not (ref_orig == "domestic" and c_orig == "overseas")


def validate_team(
    team_code: str,
    computed_needs: list[dict],
    squad: list[dict],
    team_info: dict,
    analyst_ref: dict | None,
    team_changes: list[dict],
    config: dict,
    *,
    has_spin_matchup: bool = False,
) -> dict | None:
    """Compare computed needs and roster against analyst_reference without forcing agreement."""
    if not analyst_ref:
        return None

    analyst_payload = {
        "core": analyst_ref.get("core", ""),
        "weaknesses": analyst_ref.get("weaknesses", ""),
        "notes": analyst_ref.get("notes", ""),
        "purse": analyst_ref.get("purse", 0),
        "slots": analyst_ref.get("slots", [0, 0]),
        "overseas": analyst_ref.get("overseas", [0, 0]),
        "needs": [
            {"label": n["label"], "rule": n["rule"]}
            for n in analyst_ref.get("needs", [])
        ],
    }

    conflicts: list[str] = []
    actual_purse = int(team_info["purse"])
    if analyst_ref.get("purse") != actual_purse:
        conflicts.append(
            f"Purse difference: analyst states ₹{analyst_ref.get('purse')}L vs reviewed snapshot ₹{actual_purse}L"
        )

    open_slots = max(0, config["squad_limit"] - len(squad))
    slot_range = analyst_ref.get("slots") or [open_slots, open_slots]
    if open_slots < slot_range[0] or open_slots > slot_range[1]:
        conflicts.append(
            f"Open slots mismatch: analyst states {slot_range[0]}–{slot_range[1]} vs snapshot {open_slots}"
        )
    elif slot_range[0] != slot_range[1]:
        conflicts.append(
            f"Analyst supplied unverified slot range {slot_range[0]}–{slot_range[1]}; reviewed snapshot shows {open_slots}"
        )

    open_overseas = max(
        0, config["overseas_limit"] - sum(1 for p in squad if p.get("overseas") is not False)
    )
    os_range = analyst_ref.get("overseas") or [open_overseas, open_overseas]
    if open_overseas < os_range[0] or open_overseas > os_range[1]:
        conflicts.append(
            f"Open overseas mismatch: analyst states {os_range[0]}–{os_range[1]} vs snapshot {open_overseas}"
        )
    elif os_range[0] != os_range[1]:
        conflicts.append(
            f"Analyst supplied unverified overseas range {os_range[0]}–{os_range[1]}; reviewed snapshot shows {open_overseas}"
        )

    # Check if analyst's core mentions any departed player absent from the reviewed squad.
    core_text = str(analyst_ref.get("core") or "").lower()
    squad_names = {p["name"].lower() for p in squad}
    for ch in team_changes:
        if ch.get("change_type") in ("released", "retired", "traded_out") and ch.get("confirmation_status") == "confirmed":
            pname = str(ch.get("player_name") or "")
            parts = [pt.lower() for pt in pname.split() if len(pt) >= 4]
            if pname.lower() not in squad_names and (
                pname.lower() in core_text or any(pt in core_text for pt in parts)
            ):
                conflicts.append(
                    f"Analyst lists {pname} in retained core, but reviewed roster shows departure ({ch['change_type']})"
                )

    matches: list[dict] = []
    analyst_only: list[dict] = []
    method_check: list[dict] = []
    matched_computed_ids: set[str] = set()

    for ref_need in analyst_ref.get("needs", []):
        tokens = _expand_ref_roles(ref_need.get("roles") or [])
        for tok in sorted(tokens):
            if tok in METHOD_LIMIT_ROLES and not (tok == "spin_hitter" and has_spin_matchup):
                method_check.append({"label": ref_need["label"], "rule": ref_need["rule"]})
                break

        hits_for_ref = [
            c for c in computed_needs if _need_matches_ref(c, ref_need)
        ]
        if hits_for_ref:
            matched_computed_ids.update(c["id"] for c in hits_for_ref)
            matches.append(
                {
                    "label": ref_need["label"],
                    "computed": [
                        f"{planner.LABEL.get(c['role'], c['role'])} ({c['rule']})"
                        for c in hits_for_ref
                    ],
                }
            )
        else:
            analyst_only.append(
                {"label": ref_need["label"], "rule": ref_need["rule"]}
            )

    computed_only = [
        f"{planner.LABEL.get(c['role'], c['role'])} ({c['rule']}): {c['reason']}"
        for c in computed_needs
        if c["id"] not in matched_computed_ids
    ]

    return {
        "analyst": analyst_payload,
        "hits": len(matches),
        "total": len(analyst_ref.get("needs", [])),
        "matches": matches,
        "computed_only": computed_only,
        "analyst_only": analyst_only,
        "conflicts": conflicts,
        "method_check": method_check,
    }


def build_team_report(
    players: list[dict],
    teams: list[dict],
    team_code: str,
    *,
    cutoff: str,
    version: str = "",
    roster_digest: str = "",
    scoring_version: str = "",
    options: dict | None = None,
    squad_changes: list[dict] | None = None,
    analyst_reference: list[dict] | dict | None = None,
    config: dict | None = None,
    baselines: dict | None = None,
    readiness: dict[str, dict] | None = None,
    matchups: dict | None = None,
    market_buzz: dict[str, dict] | None = None,
    player_values: dict | None = None,
    persist_validation: bool = False,
) -> dict:
    """Build a TeamReport matching src/planTypes.ts without team/player hardcoding."""
    cfg = config or planner.RULES
    opts = dict(options or {})
    opts.setdefault("cutoff", cutoff)
    opts.setdefault("allow_unknown", True)

    team_info = next((t for t in teams if t["code"] == team_code), None)
    if not team_info:
        raise ValueError(f"Unknown franchise {team_code}")

    all_changes = (
        squad_changes
        if squad_changes is not None
        else store.load_squad_changes(cutoff=cutoff)
    )
    team_changes = [
        ch
        for ch in all_changes
        if ch.get("team") == team_code and (ch.get("effective") or "") <= cutoff
    ]

    eff_matchups = matchups if matchups is not None else manager.imported_matchups(cutoff=cutoff)
    has_spin_matchup = bool(eff_matchups)
    working_players = _inject_matchups(players, eff_matchups)
    working_players, avail_notes = _apply_availability_notes(
        working_players, team_changes, team_code, cutoff
    )

    if baselines is None:
        baselines = planner.league_baselines(working_players, cfg)
    opts["baselines"] = baselines

    squad = [p for p in working_players if p.get("team") == team_code]
    pool = [p for p in working_players if p.get("eligible") and not p.get("team")]

    preview_id = opts.get("preview")
    preview_player = None
    if preview_id:
        preview_player = next(
            (p for p in pool if p["id"] == preview_id),
            None,
        )
        if not preview_player:
            raise ValueError(f"Preview target {preview_id} is not an eligible auction candidate")

    eval_squad = list(squad)
    if preview_player:
        eval_squad.append(deepcopy(preview_player))

    if readiness is None:
        relevant = eval_squad + pool
        team_readiness_map = {
            p["id"]: planner.capabilities(p, opts, config=cfg, baselines=baselines)
            for p in relevant
        }
    else:
        team_readiness_map = dict(readiness)
        # Recompute capabilities only for squad members with team-specific availability notes/retirements.
        changed_ids = set(avail_notes) | {
            ch.get("player_id")
            for ch in team_changes
            if ch.get("change_type") == "retired" and ch.get("confirmation_status") == "confirmed"
        }
        for p in eval_squad:
            if p["id"] in changed_ids or p["id"] not in team_readiness_map:
                team_readiness_map[p["id"]] = planner.capabilities(
                    p, opts, config=cfg, baselines=baselines
                )
    xi = planner.assign(eval_squad, team_readiness_map, opts, config=cfg)

    slots = []
    for s in xi["slots"]:
        status = s["status"]
        if preview_player and s.get("id") == preview_player["id"]:
            status = "Auction target"
        slots.append(
            {
                "position": s["position"],
                "role": s["role"],
                "id": s["id"],
                "name": s["name"],
                "status": status,
                "reason": s["reason"],
            }
        )

    # Needs engine runs against the team's actual squad (excluding preview target so needs stay honest).
    base_xi = (
        xi
        if not preview_player
        else planner.assign(squad, team_readiness_map, opts, config=cfg)
    )
    eff_player_values = player_values if player_values is not None else evaluation.context_player_values(cutoff)
    needs_list, recommendations, unfilled_reasons = _evaluate_needs_engine(
        squad,
        pool,
        team_readiness_map,
        base_xi,
        team_info,
        team_changes,
        avail_notes,
        opts,
        cfg,
        has_spin_matchup=has_spin_matchup,
        buzz_map=market_buzz,
        player_values=eff_player_values,
    )

    if isinstance(analyst_reference, dict):
        ref_row = analyst_reference if analyst_reference.get("team") == team_code else analyst_reference.get(team_code)
    elif isinstance(analyst_reference, list):
        ref_row = next((r for r in analyst_reference if r.get("team") == team_code), None)
    else:
        refs = store.load_analyst_reference(team_code)
        ref_row = refs[0] if refs else None

    validation = validate_team(
        team_code,
        needs_list,
        squad,
        team_info,
        ref_row,
        team_changes,
        cfg,
        has_spin_matchup=has_spin_matchup,
    )
    digest = roster_digest or compute_roster_digest(players, teams)
    if persist_validation and validation and version:
        store.save_validation_results(
            version,
            team_code,
            validation,
            roster_digest=digest,
            scoring_version=scoring_version or cfg.get("version", ""),
        )

    def _coverage_label(cap_row: dict) -> str:
        if cap_row.get("score") is None:
            return "unknown"
        unc = str(cap_row.get("uncertainty") or "")
        if unc.startswith("Low sample"):
            return "low_sample"
        if unc.startswith("Dated"):
            return "dated"
        return "established"

    team_readiness = {
        p["id"]: {
            role: {
                "status": cap["status"],
                "reason": cap["reason"],
                "score": cap["score"],
                "career": cap.get("career", 0),
                "recent": cap.get("recent", 0),
                "last": cap.get("last"),
                "latest": cap.get("last"),
                "shrinkage": cap.get("shrinkage"),
                "balls": cap.get("balls"),
                "sample_size": cap.get("balls"),
                "uncertainty": cap.get("uncertainty"),
                "evidence": cap["reason"],
                "coverage": _coverage_label(cap),
            }
            for role, cap in team_readiness_map[p["id"]].items()
        }
        for p in eval_squad
    }

    report = {
        "team": team_code,
        "slots": slots,
        "feasible": xi["feasible"],
        "conflicts": xi["conflicts"],
        "objective": xi.get("objective"),
        "bowling": xi["bowling"],
        "needs": needs_list,
        "recommendations": recommendations,
        "readiness": team_readiness,
        "unfilled_reasons": unfilled_reasons,
        "roster_digest": digest,
        "cutoff": cutoff,
        "scoring_version": scoring_version or cfg.get("version", ""),
    }
    if validation is not None:
        report["validation"] = validation
    return report
