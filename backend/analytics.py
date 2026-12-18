"""CricIntel role-relative scoring and linear algebra for a single evidence window.

Inputs are immutable in practice. All public results can go straight to JSON.
See MATH.md for thresholds, conventions and limitations.
"""

from collections import defaultdict
from datetime import date
from math import isfinite
from typing import Any, TypedDict

import numpy as np
from scipy.linalg import qr


class Player(TypedDict, total=False):
    id: str
    name: str
    role: str | None
    department: str | None
    competition: str
    overseas: bool | None
    availability: str
    eligible: bool
    capped: bool | None
    base: int | None
    stats: dict[str, Any] | None
    departments: list[str]
    pool: str
    rating: float | None
    sample: int | None
    vector: list[float] | None
    raw: list[float] | None
    reduced: list[float] | None
    confidence: str
    age_days: int | None


VERSION = "role-z-v1+form-v1"
TOL = 1e-12
MIN_BALLS = 30
PRIOR = 90
BAT = ("Strike rate", "Outs / 100 balls", "Boundary %")
BOWL = ("Economy", "Wickets / 100 balls", "Powerplay share %")
FEATURES = {
    "batter": BAT, "keeper": BAT, "bowler": BOWL,
    "allrounder": BAT[:2] + BOWL[:2],
}
WEIGHTS = {
    "batter": (0.65, -0.35, 0.0), "keeper": (0.65, -0.35, 0.0),
    "bowler": (-0.50, 0.50, 0.0), "allrounder": (0.325, -0.175, -0.25, 0.25),
}


def cosine(a, b) -> float | None:
    """Cosine in [-1,1]. Absent or directionless observations have no match."""
    if a is None or b is None:
        return None
    x, y = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    if x.ndim != 1 or x.shape != y.shape:
        raise ValueError("Use equal-length vectors")
    nx, ny = np.linalg.norm(x), np.linalg.norm(y)
    if min(nx, ny) <= TOL or not isfinite(nx * ny):
        return None
    return float(np.clip((x @ y) / (nx * ny), -1, 1))


def gauss_jordan(a, b) -> list[float]:
    """Small classroom pivoted elimination example. Raises on numerical singularity."""
    aug = np.column_stack((a, b)).astype(float)
    n = len(aug)
    if aug.shape[1] != n + 1:
        raise ValueError("Expected square matrix and one RHS")
    tol = TOL * np.max(np.abs(aug[:, :n]))
    for j in range(n):
        pivot = j + np.argmax(abs(aug[j:, j]))
        if abs(aug[pivot, j]) <= tol:
            raise ValueError("Singular matrix")
        aug[[j, pivot]] = aug[[pivot, j]]
        aug[j] /= aug[j, j]
        for i in range(n):
            if i != j:
                aug[i] -= aug[i, j] * aug[j]
    return aug[:, -1].tolist()


def _system(cov: np.ndarray, pivots: list[int], rank: int) -> dict | None:
    """Explain a 2x2 covariance block and express (1, 0) in its columns."""
    if rank < 2:
        return None
    idx = pivots[:2]
    a = cov[np.ix_(idx, idx)]
    if np.linalg.cond(a) >= 1e9:
        return None
    b = np.array([1.0, 0.0])
    return {
        "indices": idx, "matrix": a.tolist(), "rhs": b.tolist(),
        "determinant": float(np.linalg.det(a)), "inverse": np.linalg.inv(a).tolist(),
        "solution": gauss_jordan(a, b), "lu_solution": np.linalg.solve(a, b).tolist(),
        "polynomial": np.poly(a).tolist(), "roots": np.linalg.eigvalsh(a).tolist(),
    }


def decompose(z) -> dict:
    """Inspect a centered n × d feature matrix. Basis vectors are columns."""
    z = np.asarray(z, dtype=float)
    if z.ndim != 2 or len(z) < 2 or not z.shape[1] or not np.isfinite(z).all():
        raise ValueError("Expected at least two finite rows and one feature")
    n, d = z.shape
    if not np.allclose(z.mean(axis=0), 0, atol=1e-10):
        raise ValueError("Center each feature before decomposition")
    # Complete right basis even if n < d, without allocating n x n for tall inputs.
    _, s, vt = np.linalg.svd(z, full_matrices=n < d)
    tolerance = float(max(TOL, max(n, d) * np.finfo(float).eps * s[0]))
    rank = int(np.sum(s > tolerance))
    covariance = z.T @ z / (n - 1)
    eigenvalues, vectors = np.linalg.eigh(covariance)
    eigenvalues, vectors = np.maximum(0.0, eigenvalues[::-1]), vectors[:, ::-1]
    # Pin signs for stable plots across repeated analyses.
    for v in (vectors, vt.T):
        for col in v.T:
            if col[np.argmax(abs(col))] < 0:
                col *= -1
    k = min(2, rank)
    reduced = z @ vt[:k].T
    _, _, pivots = qr(z, mode="economic", pivoting=True)
    total = float(s @ s)
    return {
        "shape": [n, d], "rank": rank, "nullity": d - rank,
        "rank_tolerance": tolerance, "independent": pivots[:rank].tolist(),
        "basis": vt[:rank].T.tolist(), "null_space": vt[rank:].T.tolist(),
        "singular_values": s.tolist(), "dimensions": k,
        "energy": float(np.clip((s[:k] @ s[:k]) / total, 0, 1)) if rank else None,
        "error": float(np.linalg.norm(z - reduced @ vt[:k]) / np.sqrt(total)) if rank else None,
        "covariance": covariance.tolist(), "eigenvalues": eigenvalues.tolist(),
        "eigenvectors": vectors.tolist(),
        "explained": (eigenvalues / eigenvalues.sum()).tolist() if rank else [],
        "system": _system(covariance, pivots.tolist(), rank),
        "preview": z[:5].tolist(),
    }


def _clusters(z: np.ndarray, features: tuple[str, ...]) -> list[str | None]:
    """Three deterministic Lloyd groups initialized farthest-first in full z-space."""
    if len(z) < 9 or len(np.unique(z, axis=0)) < 3:
        return [None] * len(z)
    centers = [z[np.argmax(np.sum(z * z, axis=1))]]
    while len(centers) < 3:
        nearest = np.min(np.sum((z[:, None] - centers) ** 2, axis=2), axis=1)
        centers.append(z[np.argmax(nearest)])
    centers = np.stack(centers)
    for _ in range(60):
        labels = np.argmin(np.sum((z[:, None] - centers) ** 2, axis=2), axis=1)
        updated = np.stack([
            z[labels == i].mean(axis=0) if np.any(labels == i) else centers[i]
            for i in range(3)
        ])
        if np.allclose(updated, centers, atol=TOL, rtol=0):
            break
        centers = updated
    names = []
    for i, center in enumerate(centers):
        j = int(np.argmax(abs(center)))
        if abs(center[j]) < 0.20:
            name = "Near peer mean"
        else:
            name = f"{features[j]} {'above' if center[j] > 0 else 'below'} mean"
        names.append(f"{chr(65 + i)} · {name}")
    return [names[i] for i in labels]


def _role(stats: dict) -> str | None:
    if stats.get("stumpings") or stats.get("keeper"):
        return "keeper"
    bat, bowl = stats.get("balls") or 0, stats.get("bowl_balls") or 0
    if min(bat, bowl) >= MIN_BALLS and 0.4 <= bat / bowl <= 2.5:
        return "allrounder"
    if max(bat, bowl) < MIN_BALLS:
        return None
    return "batter" if bat > bowl else "bowler"


def departments(player: Player) -> list[str]:
    """One batting assignment plus confirmed keeper, all-round or bowling skills."""
    stats = player.get("stats") or {}
    role, dept = player.get("role"), player.get("department")
    result = []
    if dept in ("top", "middle", "finisher"):
        result.append(dept)
    elif role in ("batter", "keeper", "allrounder"):
        pos = stats.get("position")
        if pos is not None and (stats.get("innings") or 0) >= 3:
            result.append("top" if pos <= 3.5 else "middle" if pos <= 5.5 else "finisher")
    if role in ("keeper", "allrounder"):
        result.append(role)
    if dept in ("pace", "spin") and role in ("bowler", "allrounder"):
        result.append(dept)
    return result


def specialist_departments(player: dict) -> list[str]:
    """Separate observed opening and late hitting from generic batting depth."""
    skills = departments(player)
    stats = player.get("stats") or {}
    innings = stats.get("innings") or 0
    openings = stats.get("openings") or 0
    death = (stats.get("phases") or {}).get("death") or {}
    if "finisher" in skills and (
        (death.get("balls") or 0) < 24
        or innings < 3
        or (stats.get("position") or 0) <= 5.5
    ):
        skills.remove("finisher")
    if (
        player.get("role") in {"batter", "keeper", "allrounder"}
        and 3 <= openings <= innings
        and openings * 2 >= innings
    ):
        skills.insert(0, "opener")
    return skills


def _profile(role: str | None, stats: dict) -> tuple[int | None, list | None]:
    """Return observed evidence volume and a complete feature row or None."""
    bat = stats.get("balls")
    bowl = stats.get("bowl_balls")
    if role not in FEATURES:
        return None, None
    volumes = [bat, bowl] if role == "allrounder" else [bowl if role == "bowler" else bat]
    if None in volumes:
        return None, None
    n = min(volumes)
    if n < MIN_BALLS:
        return n, None
    if role != "bowler":
        outs = stats.get("dismissals")
        batting = [stats.get("strike_rate"), None if outs is None else 100 * outs / bat]
    if role in ("bowler", "allrounder"):
        wickets = stats.get("wickets")
        bowling = [stats.get("economy"), None if wickets is None else 100 * wickets / bowl]
    if role == "allrounder":
        row = batting + bowling
    elif role == "bowler":
        power = ((stats.get("phases") or {}).get("powerplay") or {}).get("bowl_balls")
        row = bowling + [None if power is None else 100 * power / bowl]
    else:
        row = batting + [stats.get("boundary_rate")]
    return n, row if all(x is not None and isfinite(x) for x in row) else None


def _highlights(raw, z, weights, features) -> tuple[list[str], list[str]]:
    high, low = [], []
    for i in np.argsort(-np.abs(z * weights)):
        if not weights[i] or abs(z[i]) < 0.25:
            continue
        label = f"{features[i]} {raw[i]:.2f} ({z[i]:+.2f} SD)"
        (high if z[i] * weights[i] > 0 else low).append(label)
    return high, low


def analyze(players: list[Player], as_of: str | None = None) -> dict:
    """Attach evidence, model scores and transformations by competition and role.

    The caller selects the evidence window. Reject any future-dated summary.
    """
    if len({p["id"] for p in players}) != len(players):
        raise ValueError("Duplicate player ID")
    end_dates = [(p.get("stats") or {}).get("end") for p in players]
    cutoff = as_of or max(filter(None, end_dates), default=None)
    pools = defaultdict(list)
    result, reports = [], {}
    for source, end in zip(players, end_dates):
        stats = source.get("stats") or {}
        age = (date.fromisoformat(cutoff) - date.fromisoformat(end)).days if end else None
        if age is not None and age < 0:
            raise ValueError("Stats extend beyond the selected snapshot")
        role = source.get("role") or _role(stats)
        sample, raw = _profile(role, stats)
        competition = source.get("competition") or stats.get("competition") or "IPL"
        pool = f"{competition} · {role or 'unknown'}"
        player = {
            **source, "role": role, "role_inferred": not source.get("role") and bool(role),
            "pool": pool, "sample": sample, "raw": raw, "age_days": age,
            "rating": None, "vector": None, "confidence": "insufficient",
            "cluster": None, "pca": None, "reduced": None, "shrinkage": None,
            "contributions": None, "strengths": [], "weaknesses": [],
        }
        player["departments"] = departments(player)
        result.append(player)
        if raw is not None:
            pools[pool].append(player)

    for pool, group in pools.items():
        if len(group) < 3:
            continue
        group.sort(key=lambda p: p["id"])
        role = group[0]["role"]
        features, weights = FEATURES[role], np.array(WEIGHTS[role])
        x = np.array([p["raw"] for p in group], dtype=float)
        mean, scale = x.mean(axis=0), x.std(axis=0)
        z = np.divide(x - mean, scale, out=np.zeros_like(x), where=scale > TOL)
        report = decompose(z)
        reports[pool] = {
            **report, "features": list(features), "weights": weights.tolist(),
            "mean": mean.tolist(), "scale": scale.tolist(),
            "preview_ids": [p["id"] for p in group[:5]],
        }
        if not report["rank"]:
            continue
        clusters = _clusters(z, features)
        projections = z @ np.array(report["eigenvectors"])[:, :2]
        reduced = z @ np.array(report["basis"])[:, :report["dimensions"]]
        for i, player in enumerate(group):
            n = player["sample"]
            shrinkage = n / (n + PRIOR)
            contributions = 20 * shrinkage * np.clip(z[i], -2.5, 2.5) * weights
            high, low = _highlights(x[i], z[i], weights, features)
            player.update(
                vector=z[i].tolist(), reduced=reduced[i].tolist(), cluster=clusters[i],
                pca=projections[i].tolist() if report["rank"] >= 2 else None,
                strengths=high, weaknesses=low, shrinkage=shrinkage,
                contributions=contributions.tolist(), rating=50 + float(contributions.sum()),
                confidence="high" if n >= 180 else "medium" if n >= 75 else "low",
            )
    return {"players": result, "math": reports}


def similar(players: list[Player], player_id: str, limit: int = 8) -> list[dict]:
    """Closest peers in full standardized space, with per-feature cosine terms."""
    focus = next((p for p in players if p["id"] == player_id), None)
    if not focus or focus.get("vector") is None:
        return []
    peers = []
    for other in players:
        if other["id"] == player_id or other.get("pool") != focus["pool"]:
            continue
        score = cosine(focus["vector"], other.get("vector"))
        if score is None:
            continue
        u, v = np.array(focus["vector"]), np.array(other["vector"])
        terms = u * v / (np.linalg.norm(u) * np.linalg.norm(v))
        peers.append({
            "id": other["id"], "score": score,
            "reduced_score": cosine(focus["reduced"], other["reduced"]),
            "differences": [
                {"metric": key, "delta": other["raw"][j] - focus["raw"][j],
                 "contribution": float(terms[j])}
                for j, key in enumerate(FEATURES[focus["role"]])
            ],
        })
    return sorted(peers, key=lambda p: (-p["score"], p["id"]))[:max(0, limit)]


def talents(players: list[Player]) -> list[dict]:
    """Rank above-mean, dated evidence among low-exposure or reserve-value peers."""
    prices = defaultdict(list)
    for p in players:
        if (p.get("base") or 0) > 0:
            prices[p["pool"]].append(p["base"])
    median = {pool: float(np.median(v)) for pool, v in prices.items() if len(v) >= 3}
    picks = []
    for p in players:
        rating, age = p.get("rating"), p.get("age_days")
        if rating is None or rating <= 50 or age is None:
            continue
        matches, base = (p.get("stats") or {}).get("matches"), p.get("base")
        value = rating / base if base and base > 0 else None
        reasons = []
        if p.get("capped") is False:
            reasons.append("Uncapped")
        if matches is not None and 0 < matches <= 12:
            reasons.append(f"{matches} matches in window")
        if value and base < median.get(p["pool"], 0):
            reasons.append(f"Reserve below peer median of ₹{median[p['pool']]:g} lakh")
        if not reasons:
            continue
        reasons.append(f"{rating - 50:+.1f} above role baseline · {p['sample']} balls · {age} days since last match")
        picks.append({
            **p, "reasons": reasons, "value": value,
            "talent_score": 50 + (rating - 50) * 2 ** (-age / 730),
        })
    return sorted(picks, key=lambda p: (-p["talent_score"], p["id"]))
