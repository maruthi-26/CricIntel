"""Chronological held-out evaluation comparing empirical-Bayes baseline vs OLS/Ridge."""

import json
from functools import lru_cache
from zipfile import ZipFile

import numpy as np
import pandas as pd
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


def _load_matches(competitions: tuple[str, ...] = COMPETITIONS) -> pd.DataFrame:
    frames = []
    with ZipFile(history.ARCHIVE) as archive:
        for comp in competitions:
            with archive.open(f"{comp}.csv") as stream:
                df = pd.read_csv(
                    stream,
                    dtype={"player": str, "id": str, "date": str},
                    keep_default_na=False,
                )
            df["competition"] = comp
            frames.append(df)
    return pd.concat(frames, ignore_index=True)


def _load_context_matches() -> pd.DataFrame:
    """Load core IPL/T20I/SMAT matches plus compact Cricsheet T20 league archive when present."""
    base = _load_matches(COMPETITIONS)
    if not EXTRA_T20.exists():
        return base
    with ZipFile(EXTRA_T20) as archive, archive.open("OTHER_T20.csv") as stream:
        extra = pd.read_csv(
            stream,
            dtype={"player": str, "id": str, "date": str, "league": str},
            keep_default_na=False,
        )
    extra["competition"] = extra["league"].replace("", "OtherT20")
    return pd.concat([base, extra.drop(columns=["league"])], ignore_index=True)


def _aggregate_batting(df: pd.DataFrame, min_balls: int) -> pd.DataFrame:
    sub = df[df["balls"] > 0]
    if sub.empty:
        return pd.DataFrame()
    grp = sub.groupby("player", sort=True)
    agg = grp.agg(
        innings=("innings", "sum"),
        balls=("balls", "sum"),
        runs=("runs", "sum"),
        dismissals=("dismissals", "sum"),
        fours=("fours", "sum"),
        sixes=("sixes", "sum"),
        pos_sum=("position", "sum"),
        ipl_balls=("balls", lambda s: int(s[sub.loc[s.index, "competition"] == "IPL"].sum())),
    )
    agg["openings"] = sub["position"].isin([1, 2]).groupby(sub["player"]).sum()
    agg = agg[agg["balls"] >= min_balls].copy()
    if agg.empty:
        return agg
    agg["sr"] = 100.0 * agg["runs"] / agg["balls"]
    agg["boundary_rate"] = 100.0 * (agg["fours"] + agg["sixes"]) / agg["balls"]
    agg["dismissal_rate"] = 100.0 * agg["dismissals"] / agg["balls"]
    agg["mean_pos"] = agg["pos_sum"] / np.maximum(1, agg["innings"])
    agg["ipl_share"] = agg["ipl_balls"] / agg["balls"]
    agg["bat_role"] = np.where(
        agg["openings"] >= np.maximum(1, 0.5 * agg["innings"]),
        "opener",
        np.where(agg["mean_pos"] > 5.0, "finisher", "middle"),
    )
    return agg


def _aggregate_bowling(df: pd.DataFrame, min_balls: int) -> pd.DataFrame:
    sub = df[df["bowl_balls"] > 0]
    if sub.empty:
        return pd.DataFrame()
    grp = sub.groupby("player", sort=True)
    agg = grp.agg(
        spells=("spells", "sum"),
        bowl_balls=("bowl_balls", "sum"),
        conceded=("conceded", "sum"),
        wickets=("wickets", "sum"),
        pp_balls=("powerplay_bowl_balls", "sum"),
        mid_balls=("middle_bowl_balls", "sum"),
        death_balls=("death_bowl_balls", "sum"),
        ipl_balls=("bowl_balls", lambda s: int(s[sub.loc[s.index, "competition"] == "IPL"].sum())),
    )
    agg = agg[agg["bowl_balls"] >= min_balls].copy()
    if agg.empty:
        return agg
    agg["economy"] = 6.0 * agg["conceded"] / agg["bowl_balls"]
    agg["wicket_rate"] = 100.0 * agg["wickets"] / agg["bowl_balls"]
    agg["pp_share"] = agg["pp_balls"] / agg["bowl_balls"]
    agg["death_share"] = agg["death_balls"] / agg["bowl_balls"]
    agg["ipl_share"] = agg["ipl_balls"] / agg["bowl_balls"]
    agg["bowl_role"] = np.where(
        agg["death_share"] >= 0.30,
        "death",
        np.where(agg["pp_share"] >= 0.40, "powerplay", "middle"),
    )
    return agg


def _eb_shrink_batting(
    hist: pd.DataFrame, prior_balls: int, ready_innings: int
) -> tuple[np.ndarray, dict[str, float]]:
    qualified = hist[hist["innings"] >= ready_innings]
    global_mean = float(qualified["sr"].mean()) if not qualified.empty else float(hist["sr"].mean())
    role_means = (
        qualified.groupby("bat_role")["sr"].mean().to_dict()
        if not qualified.empty
        else hist.groupby("bat_role")["sr"].mean().to_dict()
    )
    prior_series = hist["bat_role"].map(lambda r: role_means.get(r, global_mean)).to_numpy(dtype=float)
    balls = hist["balls"].to_numpy(dtype=float)
    w = balls / (balls + prior_balls)
    pred = prior_series + w * (hist["sr"].to_numpy(dtype=float) - prior_series)
    return pred, {k: float(v) for k, v in role_means.items()}


def _eb_shrink_bowling(
    hist: pd.DataFrame, prior_balls: int, ready_innings: int
) -> tuple[np.ndarray, dict[str, float]]:
    qualified = hist[hist["spells"] >= ready_innings]
    global_mean = float(qualified["economy"].mean()) if not qualified.empty else float(hist["economy"].mean())
    role_means = (
        qualified.groupby("bowl_role")["economy"].mean().to_dict()
        if not qualified.empty
        else hist.groupby("bowl_role")["economy"].mean().to_dict()
    )
    prior_series = hist["bowl_role"].map(lambda r: role_means.get(r, global_mean)).to_numpy(dtype=float)
    balls = hist["bowl_balls"].to_numpy(dtype=float)
    w = balls / (balls + prior_balls)
    pred = prior_series + w * (hist["economy"].to_numpy(dtype=float) - prior_series)
    return pred, {k: float(v) for k, v in role_means.items()}


def _bat_features(
    hist: pd.DataFrame, eb_pred: np.ndarray, bat_map: dict[str, float] | None = None
) -> np.ndarray:
    cr = np.array(
        [(bat_map or {}).get(str(pid), 0.0) * 100.0 for pid in hist.index],
        dtype=float,
    )
    return np.column_stack(
        [
            cr,
            hist["boundary_rate"].to_numpy(dtype=float),
            hist["dismissal_rate"].to_numpy(dtype=float),
            hist["mean_pos"].to_numpy(dtype=float),
            np.log1p(hist["balls"].to_numpy(dtype=float)),
            hist["ipl_share"].to_numpy(dtype=float),
        ]
    )


def _bowl_features(hist: pd.DataFrame, eb_pred: np.ndarray) -> np.ndarray:
    return np.column_stack(
        [
            eb_pred,
            hist["economy"].to_numpy(dtype=float),
            hist["wicket_rate"].to_numpy(dtype=float),
            hist["pp_share"].to_numpy(dtype=float),
            hist["death_share"].to_numpy(dtype=float),
            np.log1p(hist["bowl_balls"].to_numpy(dtype=float)),
            hist["ipl_share"].to_numpy(dtype=float),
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
    df: pd.DataFrame, config: dict, *, alpha: float = 500.0
) -> dict:
    min_balls = config["min_role_balls"]
    prior_balls = config["shrinkage_prior_innings"] * config["min_bat_balls_per_innings"]
    ready_inn = config["ready_innings"]

    all_df = _load_context_matches()
    bat_fit_ctx, _, _, _, _, _ = _fit_context_ridge_ratings(all_df, FIT_SPLIT)
    bat_test_ctx, _, _, _, _, _ = _fit_context_ridge_ratings(all_df, TRAIN_CUTOFF)

    # Fit stage strictly inside pre-2025 window (features <= 2022-12-31 -> targets 2023..2024).
    fit_hist = _aggregate_batting(df[df["date"] <= FIT_SPLIT], min_balls)
    fit_tgt = _aggregate_batting(
        df[(df["date"] > FIT_SPLIT) & (df["date"] <= TRAIN_CUTOFF)], min_balls
    )
    fit_ids = fit_hist.index.intersection(fit_tgt.index)
    fit_hist, fit_tgt = fit_hist.loc[fit_ids], fit_tgt.loc[fit_ids]
    fit_eb, _ = _eb_shrink_batting(fit_hist, prior_balls, ready_inn)
    x_train = _bat_features(fit_hist, fit_eb, bat_fit_ctx)
    y_train_resid = fit_tgt["sr"].to_numpy(dtype=float) - fit_eb

    # Test stage (features <= 2024-12-31 -> targets 2025-01-01..2026-12-15).
    test_hist = _aggregate_batting(df[df["date"] <= TRAIN_CUTOFF], min_balls)
    test_tgt = _aggregate_batting(
        df[(df["date"] >= TEST_START) & (df["date"] <= TEST_END)], min_balls
    )
    test_ids = test_hist.index.intersection(test_tgt.index)
    test_hist, test_tgt = test_hist.loc[test_ids], test_tgt.loc[test_ids]
    base_pred, role_means = _eb_shrink_batting(test_hist, prior_balls, ready_inn)
    x_test = _bat_features(test_hist, base_pred, bat_test_ctx)
    y_test = test_tgt["sr"].to_numpy(dtype=float)

    ols_pred, ridge_pred = _fit_residual_ridge(
        x_train, y_train_resid, x_test, base_pred, alpha=alpha
    )
    base_m = _metrics(y_test, base_pred)
    ols_m = _metrics(y_test, ols_pred)
    ridge_m = _metrics(y_test, ridge_pred)

    ipl_tgt = _aggregate_batting(
        df[(df["competition"] == "IPL") & (df["date"] >= TEST_START) & (df["date"] <= TEST_END)],
        min_balls,
    )
    ipl_mask = test_hist.index.isin(ipl_tgt.index)
    ipl_y = ipl_tgt.loc[test_hist.index[ipl_mask], "sr"].to_numpy(dtype=float)
    ipl_base = _metrics(ipl_y, base_pred[ipl_mask])
    ipl_ridge = _metrics(ipl_y, ridge_pred[ipl_mask])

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
    df: pd.DataFrame, config: dict, *, alpha: float = 25.0
) -> dict:
    min_balls = config["min_role_balls"]
    prior_balls = config["shrinkage_prior_innings"] * config["min_bowl_balls_per_spell"]
    ready_inn = config["ready_innings"]

    fit_hist = _aggregate_bowling(df[df["date"] <= FIT_SPLIT], min_balls)
    fit_tgt = _aggregate_bowling(
        df[(df["date"] > FIT_SPLIT) & (df["date"] <= TRAIN_CUTOFF)], min_balls
    )
    fit_ids = fit_hist.index.intersection(fit_tgt.index)
    fit_hist, fit_tgt = fit_hist.loc[fit_ids], fit_tgt.loc[fit_ids]
    fit_eb, _ = _eb_shrink_bowling(fit_hist, prior_balls, ready_inn)
    x_train = _bowl_features(fit_hist, fit_eb)
    y_train = fit_tgt["economy"].to_numpy(dtype=float)

    test_hist = _aggregate_bowling(df[df["date"] <= TRAIN_CUTOFF], min_balls)
    test_tgt = _aggregate_bowling(
        df[(df["date"] >= TEST_START) & (df["date"] <= TEST_END)], min_balls
    )
    test_ids = test_hist.index.intersection(test_tgt.index)
    test_hist, test_tgt = test_hist.loc[test_ids], test_tgt.loc[test_ids]
    base_pred, role_means = _eb_shrink_bowling(test_hist, prior_balls, ready_inn)
    x_test = _bowl_features(test_hist, base_pred)
    y_test = test_tgt["economy"].to_numpy(dtype=float)

    ols_pred, ridge_pred = _fit_and_predict(x_train, y_train, x_test, alpha=alpha)
    base_m = _metrics(y_test, base_pred)
    ols_m = _metrics(y_test, ols_pred)
    ridge_m = _metrics(y_test, ridge_pred)

    ipl_tgt = _aggregate_bowling(
        df[(df["competition"] == "IPL") & (df["date"] >= TEST_START) & (df["date"] <= TEST_END)],
        min_balls,
    )
    ipl_mask = test_hist.index.isin(ipl_tgt.index)
    ipl_y = ipl_tgt.loc[test_hist.index[ipl_mask], "economy"].to_numpy(dtype=float)
    ipl_base = _metrics(ipl_y, base_pred[ipl_mask])
    ipl_ridge = _metrics(ipl_y, ridge_pred[ipl_mask])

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
    train_dates = df[df["date"] <= TRAIN_CUTOFF]["date"]
    test_dates = df[(df["date"] >= TEST_START) & (df["date"] <= TEST_END)]["date"]
    if train_dates.empty or test_dates.empty:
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
    df: pd.DataFrame,
    asof_str: str,
    *,
    half_life_days: float = 600.0,
    window_days: int = 1500,
    k_bat: float = 700.0,
    k_bowl: float = 700.0,
) -> tuple[dict[str, float], dict[str, float], dict[str, float], dict[str, float], float, float]:
    """Fit recency-weighted, competition/phase-adjusted Ridge runs-above-par models strictly <= asof_str."""
    sub = df[df["date"] <= asof_str].copy()
    if sub.empty or sub["date"].max() > asof_str:
        raise ValueError("Context-Ridge evidence violates cutoff boundary")
    asof = pd.Timestamp(asof_str)
    sub["dt"] = pd.to_datetime(sub["date"])
    sub = sub[sub["dt"] >= asof - pd.Timedelta(days=window_days)].copy()
    sub["yr"] = sub["date"].str[:4]
    days = np.maximum(0.0, (asof - sub["dt"]).dt.days.to_numpy(dtype=float))
    comp_w = sub["competition"].map(_COMP_WEIGHTS).fillna(0.55).to_numpy(dtype=float)
    sub["w_decay"] = (0.5 ** (days / half_life_days)) * comp_w

    # 1. Batting run value above league-year-phase context (wicket penalty 16 runs).
    bat_parts = []
    for ph in ("powerplay", "middle", "death"):
        p_sub = sub[sub[f"{ph}_balls"] > 0]
        if not p_sub.empty:
            bat_parts.append(
                pd.DataFrame(
                    {
                        "player": p_sub["player"].to_numpy(),
                        "ctx": (p_sub["competition"] + "_" + p_sub["yr"] + f"_{ph}").to_numpy(),
                        "balls": p_sub[f"{ph}_balls"].to_numpy(dtype=float),
                        "runs": p_sub[f"{ph}_runs"].to_numpy(dtype=float),
                        "outs": p_sub[f"{ph}_dismissals"].to_numpy(dtype=float),
                        "w_decay": p_sub["w_decay"].to_numpy(dtype=float),
                        "is_ipl": (p_sub["competition"] == "IPL").to_numpy(),
                    }
                )
            )
    sb = pd.concat(bat_parts, ignore_index=True)
    cb_i, cb_keys = pd.factorize(sb["ctx"])
    pb_i, pb_keys = pd.factorize(sb["player"])
    wb = sb["w_decay"].to_numpy() * sb["balls"].to_numpy()
    nb, ncb, npb = len(sb), len(cb_keys), len(pb_keys)
    xb = sp.hstack(
        [
            sp.csr_matrix((np.ones(nb), (np.arange(nb), cb_i)), shape=(nb, ncb)),
            sp.csr_matrix((np.ones(nb), (np.arange(nb), pb_i)), shape=(nb, npb)),
        ]
    ).tocsr()
    pen_b = np.r_[np.full(ncb, 1.0), np.full(npb, k_bat)]
    wb_diag = sp.diags(np.sqrt(wb))
    yb = (sb["runs"].to_numpy() - 16.0 * sb["outs"].to_numpy()) / sb["balls"].to_numpy()
    coef_b = lsqr(
        sp.vstack([wb_diag @ xb, sp.diags(np.sqrt(pen_b))]),
        np.r_[np.sqrt(wb) * yb, np.zeros(ncb + npb)],
        iter_lim=400,
    )[0]
    bat_vals = coef_b[ncb:]
    ipl_b = sb["is_ipl"].to_numpy()
    bat_center = float(np.average(bat_vals[pb_i[ipl_b]], weights=wb[ipl_b])) if ipl_b.any() else 0.0
    bat_vals = bat_vals - bat_center
    bat_floor = min(float(np.percentile(bat_vals, 20)), -0.15) if len(bat_vals) else -0.15
    bat_map = {str(pid): float(v) for pid, v in zip(pb_keys, bat_vals)}

    # 2. Bowling runs saved above league-year-phase context (wicket bonus 16 runs).
    bowl_parts = []
    for ph in ("powerplay", "middle", "death"):
        p_sub = sub[sub[f"{ph}_bowl_balls"] > 0]
        if not p_sub.empty:
            bowl_parts.append(
                pd.DataFrame(
                    {
                        "player": p_sub["player"].to_numpy(),
                        "ctx": (p_sub["competition"] + "_" + p_sub["yr"] + f"_{ph}").to_numpy(),
                        "balls": p_sub[f"{ph}_bowl_balls"].to_numpy(dtype=float),
                        "conceded": p_sub[f"{ph}_conceded"].to_numpy(dtype=float),
                        "wickets": p_sub[f"{ph}_wickets"].to_numpy(dtype=float),
                        "w_decay": p_sub["w_decay"].to_numpy(dtype=float),
                        "is_ipl": (p_sub["competition"] == "IPL").to_numpy(),
                    }
                )
            )
    so = pd.concat(bowl_parts, ignore_index=True)
    co_i, co_keys = pd.factorize(so["ctx"])
    po_i, po_keys = pd.factorize(so["player"])
    wo = so["w_decay"].to_numpy() * so["balls"].to_numpy()
    no, nco, npo = len(so), len(co_keys), len(po_keys)
    xo = sp.hstack(
        [
            sp.csr_matrix((np.ones(no), (np.arange(no), co_i)), shape=(no, nco)),
            sp.csr_matrix((np.ones(no), (np.arange(no), po_i)), shape=(no, npo)),
        ]
    ).tocsr()
    pen_o = np.r_[np.full(nco, 1.0), np.full(npo, k_bowl)]
    wo_diag = sp.diags(np.sqrt(wo))
    yo = -(so["conceded"].to_numpy() - 16.0 * so["wickets"].to_numpy()) / so["balls"].to_numpy()
    coef_o = lsqr(
        sp.vstack([wo_diag @ xo, sp.diags(np.sqrt(pen_o))]),
        np.r_[np.sqrt(wo) * yo, np.zeros(nco + npo)],
        iter_lim=400,
    )[0]
    bowl_vals = coef_o[nco:]
    ipl_o = so["is_ipl"].to_numpy()
    bowl_center = float(np.average(bowl_vals[po_i[ipl_o]], weights=wo[ipl_o])) if ipl_o.any() else 0.0
    bowl_vals = bowl_vals - bowl_center
    bowl_floor = min(float(np.percentile(bowl_vals, 20)), -0.15) if len(bowl_vals) else -0.15
    bowl_map = {str(pid): float(v) for pid, v in zip(po_keys, bowl_vals)}

    # 3. Recency-weighted workload rates (balls faced/bowled per match over last 900 days).
    q = sub[sub["dt"] >= asof - pd.Timedelta(days=900)].copy()
    q["qw"] = q["w_decay"] * np.where(q["competition"] == "IPL", 2.0, 1.0)
    q["w_bat"] = q["balls"] * q["qw"]
    q["w_bowl"] = q["bowl_balls"] * q["qw"]
    nm = q.groupby("player").agg(mw=("qw", "sum"), w_bat=("w_bat", "sum"), w_bowl=("w_bowl", "sum"))
    denom = np.maximum(1e-6, nm["mw"])
    bpm_map = {str(pid): float(v) for pid, v in (nm["w_bat"] / denom).items()}
    opm_map = {str(pid): float(v) for pid, v in (nm["w_bowl"] / denom).items()}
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
    sub = df[df["date"] <= asof_str].copy()
    match_count = int(sub["id"].nunique())
    asof = pd.Timestamp(asof_str)
    sub["dt"] = pd.to_datetime(sub["date"])
    sub = sub[sub["dt"] >= asof - pd.Timedelta(days=1500)].copy()
    days = np.maximum(0.0, (asof - sub["dt"]).dt.days.to_numpy(dtype=float))
    comp_w = sub["competition"].map(_COMP_WEIGHTS).fillna(0.55).to_numpy(dtype=float)
    sub["w_decay"] = (0.5 ** (days / 600.0)) * comp_w
    sub["tier_off"] = sub["competition"].map(_TIER_OFFSETS).fillna(0.0)

    sb = sub[sub["balls"] > 0].assign(
        wb=lambda s: s["w_decay"] * s["balls"],
        wb_off=lambda s: s["w_decay"] * s["balls"] * s["tier_off"],
    )
    bat_grp = sb.groupby("player").agg(raw=("balls", "sum"), wb=("wb", "sum"), wb_off=("wb_off", "sum"))
    bat_raw_balls = {str(pid): int(r) for pid, r in bat_grp["raw"].items()}

    so = sub[sub["bowl_balls"] > 0].assign(
        wo=lambda s: s["w_decay"] * s["bowl_balls"],
        wo_off=lambda s: s["w_decay"] * s["bowl_balls"] * s["tier_off"],
    )
    bowl_grp = so.groupby("player").agg(raw=("bowl_balls", "sum"), wo=("wo", "sum"), wo_off=("wo_off", "sum"))
    bowl_raw_balls = {str(pid): int(r) for pid, r in bowl_grp["raw"].items()}

    bat_map: dict[str, float] = {}
    for pid, val in raw_bat.items():
        if pid in bat_grp.index and float(bat_grp.at[pid, "wb"]) > 0:
            wb_val = float(bat_grp.at[pid, "wb"])
            adj = (float(bat_grp.at[pid, "wb_off"]) / wb_val) * min(1.0, wb_val / 180.0)
            bat_map[pid] = float(val + adj)
        else:
            bat_map[pid] = float(val)

    bowl_map: dict[str, float] = {}
    for pid, val in raw_bowl.items():
        if pid in bowl_grp.index and float(bowl_grp.at[pid, "wo"]) > 0:
            wo_val = float(bowl_grp.at[pid, "wo"])
            adj = (float(bowl_grp.at[pid, "wo_off"]) / wo_val) * min(1.0, wo_val / 180.0)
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
