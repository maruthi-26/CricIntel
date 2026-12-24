"""Lightweight HiGHS MILP and NumPy helpers replacing SciPy in serverless builds."""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace

import highspy
import numpy as np


class coo_matrix:
    """Minimal COO sparse matrix adapter for LinearConstraint."""

    def __init__(self, arg: tuple[np.ndarray, tuple[np.ndarray, np.ndarray]], shape: tuple[int, int]):
        data, (row, col) = arg
        self.data = np.asarray(data, dtype=float)
        self.row = np.asarray(row, dtype=np.int32)
        self.col = np.asarray(col, dtype=np.int32)
        self.shape = shape

    def tocsr(self) -> coo_matrix:
        return self


@dataclass
class Bounds:
    lb: np.ndarray | float
    ub: np.ndarray | float


class LinearConstraint:
    def __init__(self, A: np.ndarray | coo_matrix, lb: np.ndarray | float, ub: np.ndarray | float):
        self.A = A
        self.lb = lb
        self.ub = ub


def _to_csr_rows(A: np.ndarray | coo_matrix, n_cols: int) -> tuple[int, np.ndarray, np.ndarray, np.ndarray]:
    if isinstance(A, coo_matrix):
        m = A.shape[0]
        if len(A.data) == 0:
            return m, np.zeros(m, dtype=np.int32), np.empty(0, dtype=np.int32), np.empty(0, dtype=float)
        order = np.lexsort((A.col, A.row))
        rows = A.row[order]
        cols = A.col[order]
        vals = A.data[order]
        counts = np.bincount(rows, minlength=m)
        starts = np.zeros(m, dtype=np.int32)
        if m > 1:
            starts[1:] = np.cumsum(counts[:-1], dtype=np.int32)
        return m, starts, cols, vals

    arr = np.asarray(A, dtype=float)
    if arr.ndim == 1:
        arr = arr.reshape(1, n_cols)
    m = arr.shape[0]
    nz_r, nz_c = np.nonzero(arr)
    vals = arr[nz_r, nz_c]
    counts = np.bincount(nz_r, minlength=m)
    starts = np.zeros(m, dtype=np.int32)
    if m > 1:
        starts[1:] = np.cumsum(counts[:-1], dtype=np.int32)
    return m, starts, nz_c.astype(np.int32), vals.astype(float)


def milp(
    c: np.ndarray,
    *,
    integrality: np.ndarray | None = None,
    bounds: Bounds | None = None,
    constraints: list[LinearConstraint] | LinearConstraint | None = None,
    options: dict | None = None,
) -> SimpleNamespace:
    c_arr = np.asarray(c, dtype=float)
    n = len(c_arr)
    h = highspy.Highs()
    h.silent()
    if options:
        if "mip_rel_gap" in options:
            h.setOptionValue("mip_rel_gap", float(options["mip_rel_gap"]))
        if "time_limit" in options:
            h.setOptionValue("time_limit", float(options["time_limit"]))

    if bounds is None:
        lb = np.zeros(n, dtype=float)
        ub = np.full(n, np.inf, dtype=float)
    else:
        lb = np.broadcast_to(np.asarray(bounds.lb, dtype=float), (n,)).copy()
        ub = np.broadcast_to(np.asarray(bounds.ub, dtype=float), (n,)).copy()

    h.addVars(n, lb, ub)
    h.changeColsCost(n, np.arange(n, dtype=np.int32), c_arr)

    if integrality is not None:
        integ = np.broadcast_to(np.asarray(integrality, dtype=float), (n,))
        int_idx = np.flatnonzero(integ > 0.5).astype(np.int32)
        if len(int_idx):
            types = np.full(len(int_idx), highspy.HighsVarType.kInteger)
            h.changeColsIntegrality(len(int_idx), int_idx, types)

    con_list = (
        [constraints]
        if isinstance(constraints, LinearConstraint)
        else list(constraints or [])
    )
    for con in con_list:
        m, starts, cols, vals = _to_csr_rows(con.A, n)
        if m == 0:
            continue
        con_lb = np.broadcast_to(np.asarray(con.lb, dtype=float), (m,)).copy()
        con_ub = np.broadcast_to(np.asarray(con.ub, dtype=float), (m,)).copy()
        h.addRows(m, con_lb, con_ub, len(vals), starts, cols, vals)

    h.run()
    status = h.getModelStatus()
    info = h.getInfo()
    msg = h.modelStatusToString(status)
    feasible = info.primal_solution_status == int(highspy.SolutionStatus.kSolutionStatusFeasible)
    if status in (
        highspy.HighsModelStatus.kOptimal,
        highspy.HighsModelStatus.kTimeLimit,
    ) and feasible:
        x = np.array(h.getSolution().col_value, dtype=float)
        return SimpleNamespace(x=x, fun=float(c_arr @ x), success=True, status=0, message=msg)
    return SimpleNamespace(x=None, fun=None, success=False, status=1, message=msg)


def qr_pivots(z: np.ndarray) -> np.ndarray:
    """Return column-pivoted QR pivot order using pure NumPy."""
    mat = np.asarray(z, dtype=float).copy()
    _, d = mat.shape
    pivots = np.arange(d, dtype=int)
    for k in range(d):
        norms = np.sum(mat[:, k:] ** 2, axis=0)
        best = k + int(np.argmax(norms))
        if best != k:
            mat[:, [k, best]] = mat[:, [best, k]]
            pivots[[k, best]] = pivots[[best, k]]
        col_norm = float(np.linalg.norm(mat[:, k]))
        if col_norm > 1e-12:
            q = mat[:, k] / col_norm
            for j in range(k + 1, d):
                mat[:, j] -= float(q @ mat[:, j]) * q
    return pivots


def spearman_rho(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """Compute Spearman rank correlation (handling ties via average ranks) in pure NumPy."""
    if len(y_true) < 3:
        return 0.0

    def _rankdata(a: np.ndarray) -> np.ndarray:
        order = np.argsort(a, kind="mergesort")
        ranks = np.empty(len(a), dtype=float)
        sorted_a = a[order]
        i = 0
        while i < len(a):
            j = i + 1
            while j < len(a) and sorted_a[j] == sorted_a[i]:
                j += 1
            avg_rank = 0.5 * (i + j - 1) + 1.0
            ranks[order[i:j]] = avg_rank
            i = j
        return ranks

    rx = _rankdata(np.asarray(y_true, dtype=float))
    ry = _rankdata(np.asarray(y_pred, dtype=float))
    rx -= rx.mean()
    ry -= ry.mean()
    denom = float(np.sqrt((rx @ rx) * (ry @ ry)))
    return float((rx @ ry) / denom) if denom > 1e-12 else 0.0
