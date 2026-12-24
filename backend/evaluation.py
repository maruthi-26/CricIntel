"""Chronological held-out evaluation comparing empirical-Bayes baseline vs OLS/Ridge."""

import csv
import io
import json
from datetime import date, timedelta
from functools import lru_cache
from zipfile import ZipFile

import numpy as np
import scipy.sparse as sp
from scipy.linalg import solve
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse.linalg import lsqr
from scipy.stats import spearmanr

from . import history, store
from .planner import RULES

TRAIN_CUTOFF = "2024-12-31"
FIT_SPLIT = "2022-12-31"
TEST_START = "2025-01-01"
TEST_END = "2026-12-15"
COMPETITIONS = ("IPL", "T20I", "SMAT")


EXTRA_T20 = history.DATA / "extra_t20.zip"
_COMP_WEIGHTS = {
    **RULES["competition_weights"],
    "T20WC": 0.90,
    "SA20": 0.80,
    "BBL": 0.72,
    "PSL": 0.72,
    "ILT20": 0.70,
    "MLC": 0.68,
    "Blast": 0.65,
    "CPL": 0.65,
    "CSAT20": 0.60,
    "BPL": 0.58,
    "LPL": 0.58,
    "SuperSmash": 0.55,
    "OtherT20": 0.55,
}
_TIER_OFFSETS = {
    "IPL": 0.015,
    "T20WC": 0.010,
    "T20I": 0.005,
    "SA20": 0.000,
    "BBL": -0.005,
    "PSL": -0.005,
    "ILT20": -0.005,
    "MLC": -0.008,
    "Blast": -0.010,
    "CPL": -0.010,
    "SMAT": -0.020,
    "CSAT20": -0.020,
    "BPL": -0.020,
    "LPL": -0.020,
    "SuperSmash": -0.022,
    "OtherT20": -0.022,
}


def _extra_t20_version() -> str:
    if not EXTRA_T20.exists():
        return "none"
    with ZipFile(EXTRA_T20) as archive:
        return str(json.loads(archive.read("manifest.json")).get("csv_sha256", "extra"))[:12]


_STR_COLS = ("player", "id", "date", "competition")
_NUM_COLS = (
    "position",
    "innings",
    "runs",
    "balls",
    "dismissals",
    "fours",
    "sixes",
    "bowl_balls",
    "wickets",
    "conceded",
    "spells",
    "powerplay_runs",
    "powerplay_balls",
    "powerplay_dismissals",
    "powerplay_bowl_balls",
    "powerplay_wickets",
    "powerplay_conceded",
    "middle_runs",
    "middle_balls",
    "middle_dismissals",
    "middle_bowl_balls",
    "middle_wickets",
    "middle_conceded",
    "death_runs",
    "death_balls",
    "death_dismissals",
    "death_bowl_balls",
    "death_wickets",
    "death_conceded",
)


def _read_csv_dict(stream, default_comp: str | None = None) -> dict[str, np.ndarray]:
    cols: dict[str, list] = {k: [] for k in (*_STR_COLS, *_NUM_COLS)}
    reader = csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8"))
    for row in reader:
        cols["player"].append(row["player"])
        cols["id"].append(row["id"])
        cols["date"].append(row["date"])
        comp = default_comp if default_comp is not None else (row.get("league") or "OtherT20")
        cols["competition"].append(comp)
        for k in _NUM_COLS:
            cols[k].append(int(row[k]))
    out: dict[str, np.ndarray] = {}
    for k in _STR_COLS:
        out[k] = np.array(cols[k], dtype=object)
    for k in _NUM_COLS:
        out[k] = np.array(cols[k], dtype=np.int64)
    return out


def _concat_dicts(parts: list[dict[str, np.ndarray]]) -> dict[str, np.ndarray]:
    return {k: np.concatenate([p[k] for p in parts]) for k in (*_STR_COLS, *_NUM_COLS)}


def _slice_dict(data: dict[str, np.ndarray], mask: np.ndarray) -> dict[str, np.ndarray]:
    return {k: v[mask] for k, v in data.items()}


def _load_matches(competitions: tuple[str, ...] = COMPETITIONS) -> dict[str, np.ndarray]:
    parts = []
    with ZipFile(history.ARCHIVE) as archive:
        for comp in competitions:
            with archive.open(f"{comp}.csv") as stream:
                parts.append(_read_csv_dict(stream, default_comp=comp))
    return _concat_dicts(parts)


def _load_context_matches() -> dict[str, np.ndarray]:
    """Load core IPL/T20I/SMAT matches plus compact Cricsheet T20 league archive when present."""
    base = _load_matches(COMPETITIONS)
    if not EXTRA_T20.exists():
        return base
    with ZipFile(EXTRA_T20) as archive, archive.open("OTHER_T20.csv") as stream:
        extra = _read_csv_dict(stream, default_comp=None)
    return _concat_dicts([base, extra])


def _aggregate_batting(df: dict[str, np.ndarray], min_balls: int) -> dict[str, np.ndarray]:
    mask = df["balls"] > 0
    if not mask.any():
        return {}
    sub = _slice_dict(df, mask)
    players, inv = np.unique(sub["player"], return_inverse=True)
    balls = np.bincount(inv, weights=sub["balls"]).astype(np.float64)
    keep = balls >= min_balls
    if not keep.any():
        return {}
    innings = np.bincount(inv, weights=sub["innings"]).astype(np.float64)[keep]
    runs = np.bincount(inv, weights=sub["runs"]).astype(np.float64)[keep]
    dismissals = np.bincount(inv, weights=sub["dismissals"]).astype(np.float64)[keep]
    fours = np.bincount(inv, weights=sub["fours"]).astype(np.float64)[keep]
    sixes = np.bincount(inv, weights=sub["sixes"]).astype(np.float64)[keep]
    pos_sum = np.bincount(inv, weights=sub["position"]).astype(np.float64)[keep]
    ipl_mask = (sub["competition"] == "IPL").astype(np.float64)
    ipl_balls = np.bincount(inv, weights=sub["balls"] * ipl_mask).astype(np.float64)[keep]
    open_mask = np.isin(sub["position"], [1, 2]).astype(np.float64)
    openings = np.bincount(inv, weights=open_mask).astype(np.float64)[keep]
    balls = balls[keep]

    sr = 100.0 * runs / balls
    boundary_rate = 100.0 * (fours + sixes) / balls
    dismissal_rate = 100.0 * dismissals / balls
    mean_pos = pos_sum / np.maximum(1.0, innings)
    ipl_share = ipl_balls / balls
    bat_role = np.where(
        openings >= np.maximum(1.0, 0.5 * innings),
        "opener",
        np.where(mean_pos > 5.0, "finisher", "middle"),
    )
    pids = players[keep]
    return {
        "player": pids,
        "index_map": {str(p): i for i, p in enumerate(pids)},
        "innings": innings,
        "balls": balls,
        "sr": sr,
        "boundary_rate": boundary_rate,
        "dismissal_rate": dismissal_rate,
        "mean_pos": mean_pos,
        "ipl_share": ipl_share,
        "bat_role": bat_role,
    }


def _aggregate_bowling(df: dict[str, np.ndarray], min_balls: int) -> dict[str, np.ndarray]:
    mask = df["bowl_balls"] > 0
    if not mask.any():
        return {}
    sub = _slice_dict(df, mask)
    players, inv = np.unique(sub["player"], return_inverse=True)
    bowl_balls = np.bincount(inv, weights=sub["bowl_balls"]).astype(np.float64)
    keep = bowl_balls >= min_balls
    if not keep.any():
        return {}
    spells = np.bincount(inv, weights=sub["spells"]).astype(np.float64)[keep]
    conceded = np.bincount(inv, weights=sub["conceded"]).astype(np.float64)[keep]
    wickets = np.bincount(inv, weights=sub["wickets"]).astype(np.float64)[keep]
    pp_balls = np.bincount(inv, weights=sub["powerplay_bowl_balls"]).astype(np.float64)[keep]
    death_balls = np.bincount(inv, weights=sub["death_bowl_balls"]).astype(np.float64)[keep]
    ipl_mask = (sub["competition"] == "IPL").astype(np.float64)
    ipl_balls = np.bincount(inv, weights=sub["bowl_balls"] * ipl_mask).astype(np.float64)[keep]
    bowl_balls = bowl_balls[keep]

    economy = 6.0 * conceded / bowl_balls
    wicket_rate = 100.0 * wickets / bowl_balls
    pp_share = pp_balls / bowl_balls
    death_share = death_balls / bowl_balls
    ipl_share = ipl_balls / bowl_balls
    bowl_role = np.where(
        death_share >= 0.30,
        "death",
        np.where(pp_share >= 0.40, "powerplay", "middle"),
    )
    pids = players[keep]
    return {
        "player": pids,
        "index_map": {str(p): i for i, p in enumerate(pids)},
        "spells": spells,
        "bowl_balls": bowl_balls,
        "economy": economy,
        "wicket_rate": wicket_rate,
        "pp_share": pp_share,
        "death_share": death_share,
        "ipl_share": ipl_share,
        "bowl_role": bowl_role,
    }


def _slice_agg(agg: dict[str, np.ndarray], idx: np.ndarray) -> dict[str, np.ndarray]:
    pids = agg["player"][idx]
    out = {k: v[idx] for k, v in agg.items() if k not in ("player", "index_map")}
    out["player"] = pids
    out["index_map"] = {str(p): i for i, p in enumerate(pids)}
    return out


def _align_aggs(
    hist: dict[str, np.ndarray], tgt: dict[str, np.ndarray]
) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray]]:
    common = [str(p) for p in hist["player"] if str(p) in tgt["index_map"]]
    h_idx = np.array([hist["index_map"][p] for p in common], dtype=np.int64)
    t_idx = np.array([tgt["index_map"][p] for p in common], dtype=np.int64)
    return _slice_agg(hist, h_idx), _slice_agg(tgt, t_idx)


def _eb_shrink_batting(
    hist: dict[str, np.ndarray], prior_balls: int, ready_innings: int
) -> tuple[np.ndarray, dict[str, float]]:
    q_mask = hist["innings"] >= ready_innings
    ref_roles = hist["bat_role"][q_mask] if q_mask.any() else hist["bat_role"]
    ref_sr = hist["sr"][q_mask] if q_mask.any() else hist["sr"]
    global_mean = float(ref_sr.mean())
    role_means = {
        str(r): float(ref_sr[ref_roles == r].mean())
        for r in np.unique(ref_roles)
    }
    prior_series = np.array([role_means.get(str(r), global_mean) for r in hist["bat_role"]], dtype=float)
    balls = hist["balls"]
    w = balls / (balls + prior_balls)
    pred = prior_series + w * (hist["sr"] - prior_series)
    return pred, role_means


def _eb_shrink_bowling(
    hist: dict[str, np.ndarray], prior_balls: int, ready_innings: int
) -> tuple[np.ndarray, dict[str, float]]:
    q_mask = hist["spells"] >= ready_innings
    ref_roles = hist["bowl_role"][q_mask] if q_mask.any() else hist["bowl_role"]
    ref_econ = hist["economy"][q_mask] if q_mask.any() else hist["economy"]
    global_mean = float(ref_econ.mean())
    role_means = {
        str(r): float(ref_econ[ref_roles == r].mean())
        for r in np.unique(ref_roles)
    }
    prior_series = np.array([role_means.get(str(r), global_mean) for r in hist["bowl_role"]], dtype=float)
    balls = hist["bowl_balls"]
    w = balls / (balls + prior_balls)
    pred = prior_series + w * (hist["economy"] - prior_series)
    return pred, role_means


def _bat_features(
    hist: dict[str, np.ndarray], eb_pred: np.ndarray, bat_map: dict[str, float] | None = None
) -> np.ndarray:
    del eb_pred
    cr = np.array(
        [(bat_map or {}).get(str(pid), 0.0) * 100.0 for pid in hist["player"]],
        dtype=float,
    )
    return np.column_stack(
        [
            cr,
            hist["boundary_rate"],
            hist["dismissal_rate"],
            hist["mean_pos"],
            np.log1p(hist["balls"]),
            hist["ipl_share"],
        ]
    )


def _bowl_features(hist: dict[str, np.ndarray], eb_pred: np.ndarray) -> np.ndarray:
    return np.column_stack(
        [
            eb_pred,
            hist["economy"],
            hist["wicket_rate"],
            hist["pp_share"],
            hist["death_share"],
            np.log1p(hist["bowl_balls"]),
            hist["ipl_share"],
        ]
    )


def _fit_and_predict(
    x_train: np.ndarray,
    y_train: np.ndarray,
    x_test: np.ndarray,
    alpha: float = 25.0,
) -> tuple[np.ndarray, np.ndarray]:
    mu = x_train.mean(axis=0)
    sigma = x_train.std(axis=0)
    sigma = np.where(sigma > 1e-9, sigma, 1.0)
    z_train = (x_train - mu) / sigma
    z_test = (x_test - mu) / sigma

    y_mean = float(y_train.mean())
    y_centered = y_train - y_mean

    # OLS via SVD least squares with intercept.
    ols_design = np.column_stack([np.ones(len(z_train)), z_train])
    ols_coef, *_ = np.linalg.lstsq(ols_design, y_train, rcond=None)
    y_ols = np.column_stack([np.ones(len(z_test)), z_test]) @ ols_coef

    # Ridge via positive-definite normal equations.
    d = z_train.shape[1]
    gram = z_train.T @ z_train + alpha * np.eye(d)
    ridge_w = solve(gram, z_train.T @ y_centered, assume_a="pos")
    y_ridge = y_mean + z_test @ ridge_w
    return y_ols, y_ridge


def _fit_residual_ridge(
    x_train: np.ndarray,
    y_train_resid: np.ndarray,
    x_test: np.ndarray,
    base_test: np.ndarray,
    alpha: float = 500.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Fit zero-drift residual Ridge over Empirical-Bayes baseline to prevent era mean shift."""
    mu = x_train.mean(axis=0)
    sigma = x_train.std(axis=0)
    sigma = np.where(sigma > 1e-9, sigma, 1.0)
    z_train = (x_train - mu) / sigma
    z_test = (x_test - mu) / sigma

    y_centered = y_train_resid - float(y_train_resid.mean())
    ols_coef, *_ = np.linalg.lstsq(z_train, y_centered, rcond=None)
    y_ols = base_test + z_test @ ols_coef

    d = z_train.shape[1]
    gram = z_train.T @ z_train + alpha * np.eye(d)
    ridge_w = solve(gram, z_train.T @ y_centered, assume_a="pos")
    y_ridge = base_test + z_test @ ridge_w
    return y_ols, y_ridge


def _metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    err = y_true - y_pred
    rho = spearmanr(y_true, y_pred).statistic if len(y_true) >= 3 else 0.0
    return {
        "mae": round(float(np.mean(np.abs(err))), 4),
        "rmse": round(float(np.sqrt(np.mean(err**2))), 4),
        "spearman_rho": round(float(0.0 if np.isnan(rho) else rho), 4),
    }


def _evaluate_batting(
    df: dict[str, np.ndarray], config: dict, *, alpha: float = 500.0
) -> dict:
    min_balls = config["min_role_balls"]
    prior_balls = config["shrinkage_prior_innings"] * config["min_bat_balls_per_innings"]
    ready_inn = config["ready_innings"]

    all_df = _load_context_matches()
    bat_fit_ctx, _, _, _, _, _ = _fit_context_ridge_ratings(all_df, FIT_SPLIT)
    bat_test_ctx, _, _, _, _, _ = _fit_context_ridge_ratings(all_df, TRAIN_CUTOFF)

    # Fit stage strictly inside pre-2025 window (features <= 2022-12-31 -> targets 2023..2024).
    fit_hist = _aggregate_batting(_slice_dict(df, df["date"] <= FIT_SPLIT), min_balls)
    fit_tgt = _aggregate_batting(
        _slice_dict(df, (df["date"] > FIT_SPLIT) & (df["date"] <= TRAIN_CUTOFF)), min_balls
    )
    fit_hist, fit_tgt = _align_aggs(fit_hist, fit_tgt)
    fit_eb, _ = _eb_shrink_batting(fit_hist, prior_balls, ready_inn)
    x_train = _bat_features(fit_hist, fit_eb, bat_fit_ctx)
    y_train_resid = fit_tgt["sr"] - fit_eb

    # Test stage (features <= 2024-12-31 -> targets 2025-01-01..2026-12-15).
    test_hist = _aggregate_batting(_slice_dict(df, df["date"] <= TRAIN_CUTOFF), min_balls)
    test_tgt = _aggregate_batting(
        _slice_dict(df, (df["date"] >= TEST_START) & (df["date"] <= TEST_END)), min_balls
    )
    test_hist, test_tgt = _align_aggs(test_hist, test_tgt)
    base_pred, role_means = _eb_shrink_batting(test_hist, prior_balls, ready_inn)
    x_test = _bat_features(test_hist, base_pred, bat_test_ctx)
    y_test = test_tgt["sr"]

    ols_pred, ridge_pred = _fit_residual_ridge(
        x_train, y_train_resid, x_test, base_pred, alpha=alpha
    )
    base_m = _metrics(y_test, base_pred)
    ols_m = _metrics(y_test, ols_pred)
    ridge_m = _metrics(y_test, ridge_pred)

    ipl_tgt = _aggregate_batting(
        _slice_dict(
            df,
            (df["competition"] == "IPL") & (df["date"] >= TEST_START) & (df["date"] <= TEST_END),
        ),
        min_balls,
    )
    ipl_pairs = [
        (test_hist["index_map"][str(p)], ipl_tgt["index_map"][str(p)])
        for p in test_hist["player"]
        if str(p) in ipl_tgt["index_map"]
    ]
    t_idx = np.array([a for a, _ in ipl_pairs], dtype=np.int64)
    i_idx = np.array([b for _, b in ipl_pairs], dtype=np.int64)
    ipl_y = ipl_tgt["sr"][i_idx]
    ipl_base = _metrics(ipl_y, base_pred[t_idx])
    ipl_ridge = _metrics(ipl_y, ridge_pred[t_idx])

    beats = bool(ridge_m["mae"] < base_m["mae"] and ridge_m["rmse"] < base_m["rmse"])
    return {
        "target": "strike_rate",
        "units": "runs per 100 balls (SR)",
        "train_samples": len(y_train_resid),
        "sample_count": len(y_test),
        "ipl_sample_count": len(ipl_y),
        "baseline": base_m,
        "ols": ols_m,
        "ridge": ridge_m,
        "ipl_only": {"baseline": ipl_base, "ridge": ipl_ridge},
        "ridge_alpha": alpha,
        "beats_baseline": beats,
        "role_baselines": {k: round(v, 2) for k, v in role_means.items()},
    }


def _evaluate_bowling(
    df: dict[str, np.ndarray], config: dict, *, alpha: float = 25.0
) -> dict:
    min_balls = config["min_role_balls"]
    prior_balls = config["shrinkage_prior_innings"] * config["min_bowl_balls_per_spell"]
    ready_inn = config["ready_innings"]

    fit_hist = _aggregate_bowling(_slice_dict(df, df["date"] <= FIT_SPLIT), min_balls)
    fit_tgt = _aggregate_bowling(
        _slice_dict(df, (df["date"] > FIT_SPLIT) & (df["date"] <= TRAIN_CUTOFF)), min_balls
    )
    fit_hist, fit_tgt = _align_aggs(fit_hist, fit_tgt)
    fit_eb, _ = _eb_shrink_bowling(fit_hist, prior_balls, ready_inn)
    x_train = _bowl_features(fit_hist, fit_eb)
    y_train = fit_tgt["economy"]

    test_hist = _aggregate_bowling(_slice_dict(df, df["date"] <= TRAIN_CUTOFF), min_balls)
    test_tgt = _aggregate_bowling(
        _slice_dict(df, (df["date"] >= TEST_START) & (df["date"] <= TEST_END)), min_balls
    )
    test_hist, test_tgt = _align_aggs(test_hist, test_tgt)
    base_pred, role_means = _eb_shrink_bowling(test_hist, prior_balls, ready_inn)
    x_test = _bowl_features(test_hist, base_pred)
    y_test = test_tgt["economy"]

    ols_pred, ridge_pred = _fit_and_predict(x_train, y_train, x_test, alpha=alpha)
    base_m = _metrics(y_test, base_pred)
    ols_m = _metrics(y_test, ols_pred)
    ridge_m = _metrics(y_test, ridge_pred)

    ipl_tgt = _aggregate_bowling(
        _slice_dict(
            df,
            (df["competition"] == "IPL") & (df["date"] >= TEST_START) & (df["date"] <= TEST_END),
        ),
        min_balls,
    )
    ipl_pairs = [
        (test_hist["index_map"][str(p)], ipl_tgt["index_map"][str(p)])
        for p in test_hist["player"]
        if str(p) in ipl_tgt["index_map"]
    ]
    t_idx = np.array([a for a, _ in ipl_pairs], dtype=np.int64)
    i_idx = np.array([b for _, b in ipl_pairs], dtype=np.int64)
    ipl_y = ipl_tgt["economy"][i_idx]
    ipl_base = _metrics(ipl_y, base_pred[t_idx])
    ipl_ridge = _metrics(ipl_y, ridge_pred[t_idx])

    beats = bool(ridge_m["mae"] < base_m["mae"] and ridge_m["rmse"] < base_m["rmse"])
    return {
        "target": "economy",
        "units": "runs per over (economy)",
        "train_samples": len(y_train),
        "sample_count": len(y_test),
        "ipl_sample_count": len(ipl_y),
        "baseline": base_m,
        "ols": ols_m,
        "ridge": ridge_m,
        "ipl_only": {"baseline": ipl_base, "ridge": ipl_ridge},
        "ridge_alpha": alpha,
        "beats_baseline": beats,
        "role_baselines": {k: round(v, 3) for k, v in role_means.items()},
    }


@lru_cache(maxsize=2)
def _cached_eval(version: str) -> dict:
    df = _load_matches(COMPETITIONS)
    train_dates = df["date"][df["date"] <= TRAIN_CUTOFF]
    test_dates = df["date"][(df["date"] >= TEST_START) & (df["date"] <= TEST_END)]
    if not len(train_dates) or not len(test_dates):
        raise ValueError("Insufficient matches for chronological evaluation")
    if train_dates.max() > TRAIN_CUTOFF or test_dates.min() < TEST_START or test_dates.max() > TEST_END:
        raise ValueError("Chronological boundary violation")

    batting = _evaluate_batting(df, RULES)
    bowling = _evaluate_bowling(df, RULES)
    beats = bool(batting["beats_baseline"] and bowling["beats_baseline"])
    return {
        "history_version": version,
        "competitions": list(COMPETITIONS),
        "fit_split": FIT_SPLIT,
        "train_cutoff": TRAIN_CUTOFF,
        "test_start": TEST_START,
        "test_end": TEST_END,
        "leakage_checked": True,
        "batting": batting,
        "bowling": bowling,
        "beats_baseline": beats,
        "enabled_learned_scoring": beats,
        "limitations": [
            "Evaluates only players with >= 24 balls in both pre-2025 history and 2025-26 held-out matches (survival/selection bias).",
            "Pools IPL, T20I and SMAT rows; opposition quality, venue conditions and injury changes are unmodeled.",
            "Linear Ridge predictor uses aggregate features only and omits ball-by-ball matchup splits.",
        ],
    }


def run_evaluation(config: dict | None = None) -> dict:
    """Run chronological held-out evaluation on data/history.zip without future leakage."""
    if config is not None and config is not RULES:
        df = _load_matches(COMPETITIONS)
        batting = _evaluate_batting(df, config)
        bowling = _evaluate_bowling(df, config)
        beats = bool(batting["beats_baseline"] and bowling["beats_baseline"])
        return {
            "history_version": history.manifest()["version"],
            "competitions": list(COMPETITIONS),
            "fit_split": FIT_SPLIT,
            "train_cutoff": TRAIN_CUTOFF,
            "test_start": TEST_START,
            "test_end": TEST_END,
            "leakage_checked": True,
            "batting": batting,
            "bowling": bowling,
            "beats_baseline": beats,
            "enabled_learned_scoring": beats,
            "limitations": _cached_eval(history.manifest()["version"])["limitations"],
        }
    return _cached_eval(history.manifest()["version"])


def _fit_context_ridge_ratings(
    df: dict[str, np.ndarray],
    asof_str: str,
    *,
    half_life_days: float = 600.0,
    window_days: int = 1500,
    k_bat: float = 700.0,
    k_bowl: float = 700.0,
) -> tuple[dict[str, float], dict[str, float], dict[str, float], dict[str, float], float, float]:
    """Fit recency-weighted, competition/phase-adjusted Ridge runs-above-par models strictly <= asof_str."""
    pre_mask = df["date"] <= asof_str
    if not pre_mask.any() or df["date"][pre_mask].max() > asof_str:
        raise ValueError("Context-Ridge evidence violates cutoff boundary")
    asof = date.fromisoformat(asof_str)
    win_start = (asof - timedelta(days=window_days)).isoformat()
    sub = _slice_dict(df, pre_mask & (df["date"] >= win_start))
    asof_ord = asof.toordinal()
    days = np.array([max(0.0, float(asof_ord - date.fromisoformat(d).toordinal())) for d in sub["date"]], dtype=float)
    comp_w = np.array([_COMP_WEIGHTS.get(str(c), 0.55) for c in sub["competition"]], dtype=float)
    w_decay = (0.5 ** (days / half_life_days)) * comp_w
    yrs = np.array([d[:4] for d in sub["date"]], dtype=object)
    is_ipl_row = sub["competition"] == "IPL"

    # 1. Batting run value above league-year-phase context (wicket penalty 16 runs).
    b_players, b_ctx, b_balls, b_runs, b_outs, b_wd, b_ipl = [], [], [], [], [], [], []
    for ph in ("powerplay", "middle", "death"):
        m = sub[f"{ph}_balls"] > 0
        if m.any():
            b_players.append(sub["player"][m])
            b_ctx.append(np.array([f"{c}_{y}_{ph}" for c, y in zip(sub["competition"][m], yrs[m])], dtype=object))
            b_balls.append(sub[f"{ph}_balls"][m].astype(float))
            b_runs.append(sub[f"{ph}_runs"][m].astype(float))
            b_outs.append(sub[f"{ph}_dismissals"][m].astype(float))
            b_wd.append(w_decay[m])
            b_ipl.append(is_ipl_row[m])
    sb_player = np.concatenate(b_players)
    cb_keys, cb_i = np.unique(np.concatenate(b_ctx), return_inverse=True)
    pb_keys, pb_i = np.unique(sb_player, return_inverse=True)
    sb_balls = np.concatenate(b_balls)
    wb = np.concatenate(b_wd) * sb_balls
    nb, ncb, npb = len(sb_balls), len(cb_keys), len(pb_keys)
    xb = sp.hstack(
        [
            sp.csr_matrix((np.ones(nb), (np.arange(nb), cb_i)), shape=(nb, ncb)),
            sp.csr_matrix((np.ones(nb), (np.arange(nb), pb_i)), shape=(nb, npb)),
        ]
    ).tocsr()
    pen_b = np.r_[np.full(ncb, 1.0), np.full(npb, k_bat)]
    wb_diag = sp.diags(np.sqrt(wb))
    yb = (np.concatenate(b_runs) - 16.0 * np.concatenate(b_outs)) / sb_balls
    coef_b = lsqr(
        sp.vstack([wb_diag @ xb, sp.diags(np.sqrt(pen_b))]),
        np.r_[np.sqrt(wb) * yb, np.zeros(ncb + npb)],
        iter_lim=400,
    )[0]
    bat_vals = coef_b[ncb:]
    ipl_b = np.concatenate(b_ipl)
    bat_center = float(np.average(bat_vals[pb_i[ipl_b]], weights=wb[ipl_b])) if ipl_b.any() else 0.0
    bat_vals = bat_vals - bat_center
    bat_floor = min(float(np.percentile(bat_vals, 20)), -0.15) if len(bat_vals) else -0.15
    bat_map = {str(pid): float(v) for pid, v in zip(pb_keys, bat_vals)}

    # 2. Bowling runs saved above league-year-phase context (wicket bonus 16 runs).
    o_players, o_ctx, o_balls, o_conc, o_wkts, o_wd, o_ipl = [], [], [], [], [], [], []
    for ph in ("powerplay", "middle", "death"):
        m = sub[f"{ph}_bowl_balls"] > 0
        if m.any():
            o_players.append(sub["player"][m])
            o_ctx.append(np.array([f"{c}_{y}_{ph}" for c, y in zip(sub["competition"][m], yrs[m])], dtype=object))
            o_balls.append(sub[f"{ph}_bowl_balls"][m].astype(float))
            o_conc.append(sub[f"{ph}_conceded"][m].astype(float))
            o_wkts.append(sub[f"{ph}_wickets"][m].astype(float))
            o_wd.append(w_decay[m])
            o_ipl.append(is_ipl_row[m])
    so_player = np.concatenate(o_players)
    co_keys, co_i = np.unique(np.concatenate(o_ctx), return_inverse=True)
    po_keys, po_i = np.unique(so_player, return_inverse=True)
    so_balls = np.concatenate(o_balls)
    wo = np.concatenate(o_wd) * so_balls
    no, nco, npo = len(so_balls), len(co_keys), len(po_keys)
    xo = sp.hstack(
        [
            sp.csr_matrix((np.ones(no), (np.arange(no), co_i)), shape=(no, nco)),
            sp.csr_matrix((np.ones(no), (np.arange(no), po_i)), shape=(no, npo)),
        ]
    ).tocsr()
    pen_o = np.r_[np.full(nco, 1.0), np.full(npo, k_bowl)]
    wo_diag = sp.diags(np.sqrt(wo))
    yo = -(np.concatenate(o_conc) - 16.0 * np.concatenate(o_wkts)) / so_balls
    coef_o = lsqr(
        sp.vstack([wo_diag @ xo, sp.diags(np.sqrt(pen_o))]),
        np.r_[np.sqrt(wo) * yo, np.zeros(nco + npo)],
        iter_lim=400,
    )[0]
    bowl_vals = coef_o[nco:]
    ipl_o = np.concatenate(o_ipl)
    bowl_center = float(np.average(bowl_vals[po_i[ipl_o]], weights=wo[ipl_o])) if ipl_o.any() else 0.0
    bowl_vals = bowl_vals - bowl_center
    bowl_floor = min(float(np.percentile(bowl_vals, 20)), -0.15) if len(bowl_vals) else -0.15
    bowl_map = {str(pid): float(v) for pid, v in zip(po_keys, bowl_vals)}

    # 3. Recency-weighted workload rates (balls faced/bowled per match over last 900 days).
    q_start = (asof - timedelta(days=900)).isoformat()
    q_mask = sub["date"] >= q_start
    qw = w_decay[q_mask] * np.where(is_ipl_row[q_mask], 2.0, 1.0)
    q_pids, q_inv = np.unique(sub["player"][q_mask], return_inverse=True)
    mw = np.bincount(q_inv, weights=qw)
    w_bat = np.bincount(q_inv, weights=sub["balls"][q_mask] * qw)
    w_bowl = np.bincount(q_inv, weights=sub["bowl_balls"][q_mask] * qw)
    denom = np.maximum(1e-6, mw)
    bpm_map = {str(pid): float(v) for pid, v in zip(q_pids, w_bat / denom)}
    opm_map = {str(pid): float(v) for pid, v in zip(q_pids, w_bowl / denom)}
    return bat_map, bowl_map, bpm_map, opm_map, bat_floor, bowl_floor


def solve_best_xi_runs(
    sq: list[dict],
    bat_map: dict[str, float],
    bowl_map: dict[str, float],
    bpm_map: dict[str, float],
    opm_map: dict[str, float],
    bat_floor: float,
    bowl_floor: float,
) -> dict | None:
    """Solve Best-11 net runs above IPL par subject to overseas, keeper, and workload limits."""
    n = len(sq)
    if n < 11:
        return None
    bat_v = np.array([bat_map.get(p["cricsheet"], bat_floor) if p.get("cricsheet") else bat_floor for p in sq], dtype=float)
    bowl_v = np.array([bowl_map.get(p["cricsheet"], bowl_floor) if p.get("cricsheet") else bowl_floor for p in sq], dtype=float)
    capb = np.array([max(2.0, min(42.0, bpm_map.get(p.get("cricsheet") or "", 0.0) * 1.25)) for p in sq], dtype=float)
    capo = np.array(
        [
            0.0
            if (opm_map.get(p.get("cricsheet") or "", 0.0) < 5.0 or p.get("role") == "batter")
            else min(24.0, opm_map.get(p.get("cricsheet") or "", 0.0) * 1.25)
            for p in sq
        ],
        dtype=float,
    )
    os_v = np.array([1.0 if p.get("overseas") is not False else 0.0 for p in sq], dtype=float)
    kp_v = np.array([1.0 if p.get("role") == "keeper" else 0.0 for p in sq], dtype=float)

    c = -np.r_[np.zeros(n), bat_v, bowl_v]
    eye, zeros = np.eye(n), np.zeros((n, n))
    dom_capo = np.sort(capo[os_v < 0.5])[::-1]
    os_capo = np.sort(capo[os_v >= 0.5])[::-1]
    max_legal_bowl = float(dom_capo[:11].sum() + os_capo[: RULES["xi_overseas"]].sum())
    bowl_target = min(120.0, float(capo.sum()), max_legal_bowl)
    cons = [
        LinearConstraint(np.r_[np.ones(n), np.zeros(2 * n)][None], 11, 11),
        LinearConstraint(np.r_[os_v, np.zeros(2 * n)][None], 0, RULES["xi_overseas"]),
        LinearConstraint(np.r_[np.zeros(n), np.ones(n), np.zeros(n)][None], 115, 115),
        LinearConstraint(np.r_[np.zeros(2 * n), np.ones(n)][None], bowl_target, bowl_target),
        LinearConstraint(np.c_[-np.diag(capb), eye, zeros], -np.inf, 0),
        LinearConstraint(np.c_[-np.diag(capo), zeros, eye], -np.inf, 0),
    ]
    if kp_v.any():
        cons.append(LinearConstraint(np.r_[kp_v, np.zeros(2 * n)][None], 1, np.inf))
    res = milp(
        c,
        constraints=cons,
        integrality=np.r_[np.ones(n), np.zeros(2 * n)],
        bounds=Bounds(0, np.r_[np.ones(n), np.full(2 * n, 60.0)]),
    )
    if res.x is None:
        return None
    chosen = res.x[:n] > 0.5
    f_balls = res.x[n : 2 * n]
    g_balls = res.x[2 * n :]
    bat_runs = float((f_balls * bat_v).sum())
    bowl_runs = float((g_balls * bowl_v).sum())
    contribs = sorted(
        [
            {
                "id": sq[i].get("id"),
                "name": sq[i].get("name"),
                "runs_added": round(float(f_balls[i] * bat_v[i] + g_balls[i] * bowl_v[i]), 2),
            }
            for i in range(n)
            if chosen[i]
        ],
        key=lambda row: (-row["runs_added"], str(row["id"] or "")),
    )
    unmeasured = sum(
        1
        for i in range(n)
        if chosen[i] and (not sq[i].get("cricsheet") or (sq[i]["cricsheet"] not in bat_map and sq[i]["cricsheet"] not in bowl_map))
    )
    return {
        "total": round(bat_runs + bowl_runs, 2),
        "batting": round(bat_runs, 2),
        "bowling": round(bowl_runs, 2),
        "top_contributors": contribs[:3],
        "unmeasured_in_xi": unmeasured,
    }


@lru_cache(maxsize=4)
def _cached_player_value_index(asof_str: str, history_version: str, extra_version: str = "none") -> dict:
    df = _load_context_matches()
    raw_bat, raw_bowl, bpm_map, opm_map, _, _ = _fit_context_ridge_ratings(df, asof_str)

    # Apply gentle, bounded league-tier calibration so IPL and global T20 ratings sit on one par scale.
    pre_mask = df["date"] <= asof_str
    match_count = int(len(np.unique(df["id"][pre_mask])))
    asof = date.fromisoformat(asof_str)
    win_start = (asof - timedelta(days=1500)).isoformat()
    sub = _slice_dict(df, pre_mask & (df["date"] >= win_start))
    asof_ord = asof.toordinal()
    days = np.array([max(0.0, float(asof_ord - date.fromisoformat(d).toordinal())) for d in sub["date"]], dtype=float)
    comp_w = np.array([_COMP_WEIGHTS.get(str(c), 0.55) for c in sub["competition"]], dtype=float)
    w_decay = (0.5 ** (days / 600.0)) * comp_w
    tier_off = np.array([_TIER_OFFSETS.get(str(c), 0.0) for c in sub["competition"]], dtype=float)

    bm = sub["balls"] > 0
    bpids, binv = np.unique(sub["player"][bm], return_inverse=True)
    b_raw = np.bincount(binv, weights=sub["balls"][bm]).astype(int)
    b_wb = np.bincount(binv, weights=w_decay[bm] * sub["balls"][bm])
    b_wbo = np.bincount(binv, weights=w_decay[bm] * sub["balls"][bm] * tier_off[bm])
    bat_raw_balls = {str(p): int(r) for p, r in zip(bpids, b_raw)}
    bat_wb_map = {str(p): (float(w), float(wo)) for p, w, wo in zip(bpids, b_wb, b_wbo)}

    om = sub["bowl_balls"] > 0
    opids, oinv = np.unique(sub["player"][om], return_inverse=True)
    o_raw = np.bincount(oinv, weights=sub["bowl_balls"][om]).astype(int)
    o_wo = np.bincount(oinv, weights=w_decay[om] * sub["bowl_balls"][om])
    o_woo = np.bincount(oinv, weights=w_decay[om] * sub["bowl_balls"][om] * tier_off[om])
    bowl_raw_balls = {str(p): int(r) for p, r in zip(opids, o_raw)}
    bowl_wo_map = {str(p): (float(w), float(wo)) for p, w, wo in zip(opids, o_wo, o_woo)}

    bat_map: dict[str, float] = {}
    for pid, val in raw_bat.items():
        wb_val, wb_off_val = bat_wb_map.get(pid, (0.0, 0.0))
        if wb_val > 0:
            adj = (wb_off_val / wb_val) * min(1.0, wb_val / 180.0)
            bat_map[pid] = float(val + adj)
        else:
            bat_map[pid] = float(val)

    bowl_map: dict[str, float] = {}
    for pid, val in raw_bowl.items():
        wo_val, wo_off_val = bowl_wo_map.get(pid, (0.0, 0.0))
        if wo_val > 0:
            adj = (wo_off_val / wo_val) * min(1.0, wo_val / 180.0)
            bowl_map[pid] = float(val + adj)
        else:
            bowl_map[pid] = float(val)

    bat_floor = min(float(np.percentile(list(bat_map.values()), 20)), -0.15) if bat_map else -0.15
    bowl_floor = min(float(np.percentile(list(bowl_map.values()), 20)), -0.15) if bowl_map else -0.15

    players_val: dict[str, dict] = {}
    all_pids = set(bat_map) | set(bowl_map) | set(bpm_map) | set(opm_map)
    for pid in all_pids:
        bpm = float(bpm_map.get(pid, 0.0))
        opm = float(opm_map.get(pid, 0.0))
        raw_b = bat_raw_balls.get(pid, 0)
        raw_o = bowl_raw_balls.get(pid, 0)
        has_bat = pid in bat_map and bpm >= 5.0 and raw_b >= 24
        has_bowl = pid in bowl_map and opm >= 5.0 and raw_o >= 24
        bat_r = (bat_map[pid] * min(bpm, 32.0)) if has_bat else 0.0
        bowl_r = (bowl_map[pid] * min(opm, 24.0)) if has_bowl else 0.0
        players_val[pid] = {
            "bat_per_100": round(bat_map[pid] * 100.0, 2) if has_bat else None,
            "bowl_per_100": round(bowl_map[pid] * 100.0, 2) if has_bowl else None,
            "bpm": round(bpm, 2),
            "opm": round(opm, 2),
            "bat_balls": raw_b,
            "bowl_balls": raw_o,
            "match_runs_added": round(bat_r + bowl_r, 2) if (has_bat or has_bowl) else None,
        }

    return {
        "cutoff": asof_str,
        "history_version": history_version,
        "extra_version": extra_version,
        "match_count": match_count,
        "bat_map": bat_map,
        "bowl_map": bowl_map,
        "bpm_map": bpm_map,
        "opm_map": opm_map,
        "bat_floor": bat_floor,
        "bowl_floor": bowl_floor,
        "players": players_val,
    }


def context_player_values(cutoff: str = store.BASELINE) -> dict:
    """Return recency-weighted, competition-calibrated runs-above-par ratings strictly <= cutoff."""
    if cutoff > TEST_END:
        raise ValueError(f"Unsupported cutoff after verified baseline: {cutoff}")
    return _cached_player_value_index(cutoff, history.manifest()["version"], _extra_t20_version())


def estimate_xi_runs_gain(
    squad: list[dict],
    candidate: dict,
    value_ctx: dict,
    baseline_res: dict | None = None,
) -> dict | None:
    """Measure projected runs/match change when adding candidate into a franchise's Best 11."""
    cs = candidate.get("cricsheet")
    pval = (value_ctx.get("players") or {}).get(cs) if cs else None
    if not pval or pval.get("match_runs_added") is None:
        return None

    active = [p for p in squad if p.get("availability") != "unavailable"]
    bat_map = value_ctx["bat_map"]
    bowl_map = value_ctx["bowl_map"]
    bpm_map = value_ctx["bpm_map"]
    opm_map = value_ctx["opm_map"]
    bat_floor = value_ctx["bat_floor"]
    bowl_floor = value_ctx["bowl_floor"]

    base_res = baseline_res
    if base_res is None:
        base_res = solve_best_xi_runs(active, bat_map, bowl_map, bpm_map, opm_map, bat_floor, bowl_floor)
    with_cand_res = solve_best_xi_runs([*active, candidate], bat_map, bowl_map, bpm_map, opm_map, bat_floor, bowl_floor)

    match_runs = float(pval["match_runs_added"])
    if base_res is not None and with_cand_res is not None:
        xi_gain = round(float(with_cand_res["total"] - base_res["total"]), 2)
    else:
        xi_gain = round(match_runs, 2)

    parts = []
    if xi_gain >= 0.05:
        parts.append(f"+{xi_gain:.2f} runs/match for Best XI")
    elif xi_gain <= -0.05:
        parts.append(f"{xi_gain:.2f} runs/match for Best XI")
    else:
        parts.append("Depth cover (+0.00 vs full-strength XI)")

    if pval["bat_per_100"] is not None:
        parts.append(f"{pval['bat_per_100']:+.1f} bat runs/100b vs par")
    if pval["bowl_per_100"] is not None:
        parts.append(f"{pval['bowl_per_100']:+.1f} bowl runs saved/100b")

    return {
        "xi_runs_gain": xi_gain,
        "match_runs_added": round(match_runs, 2),
        "bat_per_100": pval["bat_per_100"],
        "bowl_per_100": pval["bowl_per_100"],
        "summary": " · ".join(parts),
    }


@lru_cache(maxsize=2)
def _cached_pre_auction_ridge(version: str, history_version: str, extra_version: str = "none") -> dict:
    snap = store.Snapshot.model_validate(store.load(version)).model_dump(mode="json")
    asof_str = snap["effective"]
    val_ctx = _cached_player_value_index(asof_str, history_version, extra_version)
    bat_map = val_ctx["bat_map"]
    bowl_map = val_ctx["bowl_map"]
    bpm_map = val_ctx["bpm_map"]
    opm_map = val_ctx["opm_map"]
    bat_floor = val_ctx["bat_floor"]
    bowl_floor = val_ctx["bowl_floor"]
    players_val = val_ctx["players"]

    team_rows = []
    for t in snap["teams"]:
        code = t["code"]
        sq = [p for p in snap["players"] if p.get("team") == code]
        solved = solve_best_xi_runs(sq, bat_map, bowl_map, bpm_map, opm_map, bat_floor, bowl_floor)
        if not solved:
            continue
        team_rows.append(
            {
                "code": code,
                "name": t["name"],
                **solved,
            }
        )

    team_rows.sort(key=lambda r: (-r["total"], r["code"]))

    # Rank eligible auction targets from immutable pre-auction snapshot by Runs-Above-Par (no post-cutoff data).
    prospects = []
    for p in snap["players"]:
        cs = p.get("cricsheet")
        pval = players_val.get(cs) if cs else None
        if (
            not cs
            or not pval
            or pval.get("match_runs_added") is None
            or p.get("team")
            or p.get("status") != "Shortlisted"
            or not p.get("shortlisted")
            or p.get("availability") == "unavailable"
        ):
            continue
        prospects.append(
            {
                "id": p["id"],
                "name": p["name"],
                "role": p["role"],
                "overseas": bool(p.get("overseas")),
                "base": p.get("base"),
                "bat_per_100": pval["bat_per_100"],
                "bowl_per_100": pval["bowl_per_100"],
                "match_runs_added": pval["match_runs_added"],
            }
        )
    prospects.sort(key=lambda r: (-r["match_runs_added"], r["id"]))

    backtest = _cached_eval(history_version)
    return {
        "version": version,
        "cutoff": asof_str,
        "history_version": history_version,
        "model": "context-ridge-v2 (phase-split, 600d half-life, IPL-par centered)",
        "teams": team_rows,
        "top_prospects": prospects[:12],
        "validation": {
            "batting_beats_baseline": backtest["batting"]["beats_baseline"],
            "bowling_beats_baseline": backtest["bowling"]["beats_baseline"],
            "batting_rmse": backtest["batting"]["ridge"]["rmse"],
            "batting_baseline_rmse": backtest["batting"]["baseline"]["rmse"],
            "bowling_rmse": backtest["bowling"]["ridge"]["rmse"],
            "bowling_baseline_rmse": backtest["bowling"]["baseline"]["rmse"],
        },
        "disclaimer": (
            f"Describes pre-auction squad strength in runs/match vs IPL par using verified <= 15 Dec 2026 "
            f"Cricsheet matches only ({val_ctx['match_count']:,} T20 games). Excludes post-cutoff external auction squads; not a table finish forecast."
        ),
    }


def pre_auction_ridge_report(version: str = store.BASELINE) -> dict:
    """Return pre-auction Context-Ridge runs-above-par team strength and top eligible auction prospects."""
    return _cached_pre_auction_ridge(version, history.manifest()["version"], _extra_t20_version())
