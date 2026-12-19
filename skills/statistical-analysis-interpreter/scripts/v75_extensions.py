"""Surgical v7.5.0 extensions for statistical-analysis-interpreter:
- Safe whitelisted AST `where` row-filtering and `derive` transforms (e.g., log(Age))
- Full-table `descriptive_table` and all-pairs `corr_matrix` with Simpson's Paradox detection
- Real Shapiro-Wilk, Dunn's Holm post-hoc, Wilcoxon signed-rank, Olkin-Finn CI, Woolf/Haldane OR CI, Cook's D
- SQLite PRAGMA table_info schema audit, surrogate-ID-aware feature duplicate audit, integer group detection
- Clean 4-sig-fig formatting, runtime/seed provenance, CI semantics guard, and manual-confirmation generator
"""

from __future__ import annotations

import ast
import math
import operator
import pathlib
import platform
import sqlite3
import statistics
import sys
from typing import Any, Callable

sys.dont_write_bytecode = True

ID_COL_NAMES = {
    "id", "row_id", "sample_id", "record_id", "obs_id", "index", "idx", "pk", "unnamed: 0", "rowid",
}
INT_GROUP_HINTS = {
    "class", "cultivar", "species", "group", "target", "label", "category",
    "cluster", "type", "grade", "stage", "arm", "cohort", "treatment", "variety",
}

_SAFE_FUNCS: dict[str, Callable[[float], float]] = {
    "log": lambda x: math.log(x) if x > 0 else float("nan"),
    "ln": lambda x: math.log(x) if x > 0 else float("nan"),
    "log1p": lambda x: math.log1p(x) if x > -1.0 else float("nan"),
    "log10": lambda x: math.log10(x) if x > 0 else float("nan"),
    "sqrt": lambda x: math.sqrt(x) if x >= 0 else float("nan"),
    "abs": abs,
    "exp": lambda x: math.exp(min(x, 700.0)),
}
_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: lambda a, b: a / b if b != 0 else float("nan"),
    ast.Pow: lambda a, b: a ** b if abs(b) <= 10 else float("nan"),
}
_CMP_OPS = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}


def fmt4(val: Any) -> str:
    if val is None:
        return "NA"
    if isinstance(val, bool):
        return str(val)
    if isinstance(val, int):
        return str(val)
    if isinstance(val, float):
        if not math.isfinite(val):
            return str(val)
        return f"{val:.4g}"
    return str(val)


def fmt_ci(ci: Any) -> str:
    if not isinstance(ci, (list, tuple)) or len(ci) != 2 or any(v is None for v in ci):
        return "unavailable"
    return f"[{fmt4(ci[0])}, {fmt4(ci[1])}]"


def fmt_kv_inline(mapping: dict[str, Any]) -> str:
    if not isinstance(mapping, dict) or not mapping:
        return "none"
    return ", ".join(f"{k}={fmt4(v)}" for k, v in mapping.items())


def fmt_levene(lev: dict[str, Any]) -> str:
    if not isinstance(lev, dict):
        return str(lev)
    f_s = fmt4(lev.get("f_stat"))
    df1 = fmt4(lev.get("df_between"))
    df2 = fmt4(lev.get("df_within"))
    p_v = lev.get("p_value")
    p_s = "<1e-15" if p_v == 0.0 else (fmt4(p_v) if p_v is not None else "NA")
    return f"Brown-Forsythe/Levene(median) F({df1}, {df2}) = {f_s}, p = {p_s}"


def shapiro_wilk_safe(vals: list[float]) -> dict[str, Any] | None:
    """Compute real Shapiro-Wilk normality test (3 <= n <= 5000) via SciPy when installed."""
    n = len(vals)
    if n < 3 or n > 5000:
        return None
    if min(vals) == max(vals):
        return None
    try:
        from scipy import stats as sp_stats
        w, p = sp_stats.shapiro(vals)
        if math.isfinite(float(w)) and math.isfinite(float(p)):
            return {"w_stat": round(float(w), 6), "p_value": float(p), "n": n}
    except Exception:
        pass
    return None


def inspect_sqlite_schema(db_path: pathlib.Path, table_name: str) -> list[dict[str, Any]]:
    try:
        con = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)
        q_tgt = '"' + table_name.replace('"', '""') + '"'
        info = [
            {"cid": r[0], "name": r[1], "type": r[2] or "UNTYPED", "notnull": bool(r[3]), "pk": bool(r[5])}
            for r in con.execute(f"PRAGMA table_info({q_tgt})").fetchall()
        ]
        con.close()
        return info
    except Exception:
        return []


def feature_duplicate_count(cols: list[str], rows: list[dict[str, Any]]) -> tuple[int, list[str]]:
    """Count exact duplicates ignoring surrogate row-id columns (e.g. id, row_id, sample_id)."""
    feat_cols = [c for c in cols if c.strip().lower() not in ID_COL_NAMES]
    if not feat_cols or len(feat_cols) == len(cols):
        return 0, []
    seen: set[tuple[str, ...]] = set()
    dups = 0
    for r in rows:
        key = tuple(str(r.get(c, "")) for c in feat_cols)
        if key in seen:
            dups += 1
        else:
            seen.add(key)
    ignored = [c for c in cols if c not in feat_cols]
    return dups, ignored


def is_low_cardinality_int_group(col_name: str, nums: list[float], n_rows: int) -> bool:
    """Detect integer-coded group/cultivar variables (e.g., UCI Wine class 1, 2, 3)."""
    if n_rows < 15 or not nums:
        return False
    nm = col_name.strip().lower()
    if nm in ID_COL_NAMES or nm.endswith("_id"):
        return False
    if not all(math.isfinite(x) and abs(x - round(x)) < 1e-9 for x in nums):
        return False
    uniq = sorted({int(round(x)) for x in nums})
    if not (2 <= len(uniq) <= 8):
        return False
    # Require either semantic hint in name OR well-balanced categorical strata (>=5 obs per level on >=30 rows, contiguous 0..k-1 or 1..k)
    if nm in INT_GROUP_HINTS or any(h in nm for h in ("class", "cultivar", "species", "group", "label", "category", "cluster", "target")):
        return True
    counts = {u: 0 for u in uniq}
    for x in nums:
        counts[int(round(x))] += 1
    is_contiguous = (uniq == list(range(uniq[0], uniq[0] + len(uniq)))) and uniq[0] in (0, 1)
    return is_contiguous and n_rows >= 30 and min(counts.values()) >= 5


def _eval_expr_ast(node: ast.AST, env_num: dict[str, float | None], env_raw: dict[str, Any]) -> Any:
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        if node.id in env_num and env_num[node.id] is not None:
            return env_num[node.id]
        return env_raw.get(node.id)
    if isinstance(node, ast.UnaryOp):
        v = _eval_expr_ast(node.operand, env_num, env_raw)
        if v is None:
            return None
        if isinstance(node.op, ast.USub):
            return -float(v)
        if isinstance(node.op, ast.UAdd):
            return +float(v)
        if isinstance(node.op, ast.Not):
            return not bool(v)
        raise ValueError("unsupported unary op")
    if isinstance(node, ast.BinOp):
        op_fn = _BIN_OPS.get(type(node.op))
        if not op_fn:
            raise ValueError("unsupported binary op")
        a = _eval_expr_ast(node.left, env_num, env_raw)
        b = _eval_expr_ast(node.right, env_num, env_raw)
        if a is None or b is None:
            return None
        return op_fn(float(a), float(b))
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _SAFE_FUNCS or len(node.args) != 1:
            raise ValueError("unsupported function call")
        v = _eval_expr_ast(node.args[0], env_num, env_raw)
        if v is None:
            return None
        return _SAFE_FUNCS[node.func.id](float(v))
    if isinstance(node, ast.BoolOp):
        vals = [bool(_eval_expr_ast(v, env_num, env_raw)) for v in node.values]
        return all(vals) if isinstance(node.op, ast.And) else any(vals)
    if isinstance(node, ast.Compare):
        left = _eval_expr_ast(node.left, env_num, env_raw)
        for op, comp in zip(node.ops, node.comparators):
            right = _eval_expr_ast(comp, env_num, env_raw)
            op_fn = _CMP_OPS.get(type(op))
            if not op_fn or left is None or right is None:
                return False
            try:
                if isinstance(left, (int, float)) and isinstance(right, (int, float)):
                    ok = op_fn(float(left), float(right))
                else:
                    ok = op_fn(str(left).strip(), str(right).strip())
            except Exception:
                return False
            if not ok:
                return False
            left = right
        return True
    raise ValueError(f"unsupported expression node: {type(node).__name__}")


def _sanitize_col_refs(expr: str, cols: list[str]) -> tuple[str, dict[str, str]]:
    """Map column names containing spaces/punctuation to safe temporary identifiers."""
    alias_map: dict[str, str] = {}
    out = expr
    # Match longest column names first
    for idx, c in enumerate(sorted(cols, key=len, reverse=True)):
        if c.isidentifier():
            continue
        if f"`{c}`" in out:
            alias = f"__col_{idx}__"
            alias_map[alias] = c
            out = out.replace(f"`{c}`", alias)
        elif c in out:
            alias = f"__col_{idx}__"
            alias_map[alias] = c
            out = out.replace(c, alias)
    return out, alias_map


def safe_apply_where_and_derive(
    cols: list[str],
    rows: list[dict[str, Any]],
    where_spec: Any,
    derive_specs: Any,
    to_float_fn: Callable[[Any], float | None],
) -> tuple[list[str], list[dict[str, Any]], int, list[str]]:
    """Safely apply optional row filter (`where`) and derived columns (`derive`) without eval()."""
    cur_cols = list(cols)
    cur_rows = [dict(r) for r in rows]
    notes: list[str] = []

    # 1. Derive columns first (so where can also filter derived columns if needed, or vice versa)
    if isinstance(derive_specs, list):
        for item in derive_specs:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            expr = str(item.get("expr") or "").strip()
            if not name or not expr:
                continue
            expr_clean, amap = _sanitize_col_refs(expr, cur_cols)
            tree = ast.parse(expr_clean, mode="eval").body
            for r in cur_rows:
                env_num = {c: to_float_fn(r.get(c)) for c in cur_cols}
                env_raw = {c: r.get(c) for c in cur_cols}
                for al, orig_c in amap.items():
                    env_num[al] = env_num.get(orig_c)
                    env_raw[al] = env_raw.get(orig_c)
                try:
                    val = _eval_expr_ast(tree, env_num, env_raw)
                    r[name] = val if (isinstance(val, (int, float)) and math.isfinite(float(val))) else None
                except Exception:
                    r[name] = None
            if name not in cur_cols:
                cur_cols.append(name)
            notes.append(f"derived `{name}` = {expr}")

    # 2. Row filter (`where`)
    excluded_where = 0
    if where_spec:
        kept: list[dict[str, Any]] = []
        if isinstance(where_spec, dict):
            wcol = str(where_spec.get("col") or where_spec.get("column") or "").strip()
            wop = str(where_spec.get("op") or "==").strip()
            wval = where_spec.get("value")
            op_map = {"==": operator.eq, "!=": operator.ne, "<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}
            fn = op_map.get(wop)
            if not fn or wcol not in cur_cols:
                raise ValueError(f"invalid where dict: {where_spec}")
            w_num = to_float_fn(wval)
            for r in cur_rows:
                rv = r.get(wcol)
                rn = to_float_fn(rv)
                if rn is not None and w_num is not None:
                    ok = fn(rn, w_num)
                elif rv is not None and wval is not None:
                    ok = fn(str(rv).strip(), str(wval).strip())
                else:
                    ok = False
                if ok:
                    kept.append(r)
            notes.append(f"where `{wcol}` {wop} {wval}")
        elif isinstance(where_spec, str) and where_spec.strip():
            expr_clean, amap = _sanitize_col_refs(where_spec.strip(), cur_cols)
            tree = ast.parse(expr_clean, mode="eval").body
            for r in cur_rows:
                env_num = {c: to_float_fn(r.get(c)) for c in cur_cols}
                env_raw = {c: r.get(c) for c in cur_cols}
                for al, orig_c in amap.items():
                    env_num[al] = env_num.get(orig_c)
                    env_raw[al] = env_raw.get(orig_c)
                try:
                    if bool(_eval_expr_ast(tree, env_num, env_raw)):
                        kept.append(r)
                except Exception:
                    pass
            notes.append(f"where ({where_spec.strip()})")
        else:
            kept = cur_rows
        excluded_where = len(cur_rows) - len(kept)
        cur_rows = kept

    return cur_cols, cur_rows, excluded_where, notes


def olkin_finn_r2_ci(r2: float, n: int, k: int = 1) -> list[float] | None:
    """Olkin-Finn asymptotic 95% CI for variance-explained metrics (R^2, eta^2, epsilon^2)."""
    if n <= k + 2 or not math.isfinite(r2):
        return None
    r2_c = max(0.0, min(0.999999, float(r2)))
    se2 = (4.0 * r2_c * ((1.0 - r2_c) ** 2) * ((n - k - 1) ** 2)) / max(1.0, (n * n - 1.0) * (n + 3.0))
    se = math.sqrt(max(0.0, se2))
    return [round(max(0.0, r2_c - 1.96 * se), 6), round(min(1.0, r2_c + 1.96 * se), 6)]


def woolf_or_ci(a: int, b: int, c: int, d: int) -> dict[str, Any]:
    """Haldane-Anscombe corrected Odds Ratio with Woolf 95% CI."""
    cc = 0.5 if min(a, b, c, d) == 0 else 0.0
    aa, bb, cc_v, dd = a + cc, b + cc, c + cc, d + cc
    or_val = (aa * dd) / (bb * cc_v)
    se_log = math.sqrt(1.0 / aa + 1.0 / bb + 1.0 / cc_v + 1.0 / dd)
    lo = math.exp(math.log(or_val) - 1.96 * se_log)
    hi = math.exp(math.log(or_val) + 1.96 * se_log)
    return {
        "odds_ratio": round(or_val, 6),
        "ci95": [round(lo, 6), round(hi, 6)],
        "haldane_anscombe_applied": cc > 0,
    }


def dunn_posthoc_holm(
    valid_groups: dict[str, list[float]],
    average_ranks_fn: Callable[[list[float]], tuple[list[float], float]],
    norm_sf_two_sided_fn: Callable[[float], float],
) -> dict[str, float]:
    """Exact tie-corrected Dunn's pairwise post-hoc p-values (Holm-adjusted) for Kruskal-Wallis."""
    gnames = list(valid_groups.keys())
    k = len(gnames)
    if k < 2:
        return {}
    all_vals = [x for g in gnames for x in valid_groups[g]]
    N = len(all_vals)
    ranks, tie_sum = average_ranks_fn(all_vals)
    mean_ranks: dict[str, float] = {}
    idx = 0
    for g in gnames:
        ng = len(valid_groups[g])
        mean_ranks[g] = sum(ranks[idx : idx + ng]) / ng
        idx += ng
    tie_adj = tie_sum / (12.0 * (N - 1.0)) if N > 1 else 0.0
    base_var = (N * (N + 1.0) / 12.0) - tie_adj
    raw_pairs: list[tuple[str, float]] = []
    for i in range(k):
        for j in range(i + 1, k):
            ga, gb = gnames[i], gnames[j]
            na, nb = len(valid_groups[ga]), len(valid_groups[gb])
            se = math.sqrt(max(0.0, base_var * (1.0 / na + 1.0 / nb)))
            z = (mean_ranks[ga] - mean_ranks[gb]) / se if se > 0 else 0.0
            raw_pairs.append((f"{ga} vs {gb}", norm_sf_two_sided_fn(z)))
    # Holm step-down adjustment
    m = len(raw_pairs)
    order = sorted(range(m), key=lambda idx_p: raw_pairs[idx_p][1])
    adj = [1.0] * m
    run_max = 0.0
    for rank_i, orig_i in enumerate(order):
        val = min(1.0, raw_pairs[orig_i][1] * (m - rank_i))
        run_max = max(run_max, val)
        adj[orig_i] = run_max
    return {raw_pairs[i][0]: adj[i] for i in range(m)}


def wilcoxon_signed_rank(
    diffs: list[float],
    average_ranks_fn: Callable[[list[float]], tuple[list[float], float]],
    norm_sf_two_sided_fn: Callable[[float], float],
) -> dict[str, Any]:
    """Wilcoxon signed-rank test on non-zero paired differences (SciPy exact/approx or pure-stdlib fallback)."""
    nz = [d for d in diffs if d != 0.0]
    m = len(nz)
    if m == 0:
        return {"n_nonzero": 0, "w_stat": 0.0, "p_value": 1.0, "method": "all_ties"}
    try:
        from scipy import stats as sp_stats
        res = sp_stats.wilcoxon(nz, zero_method="wilcox", alternative="two-sided")
        return {"n_nonzero": m, "w_stat": round(float(res.statistic), 4), "p_value": float(res.pvalue), "method": "scipy_wilcoxon"}
    except Exception:
        pass
    abs_d = [abs(d) for d in nz]
    ranks, tie_sum = average_ranks_fn(abs_d)
    w_pos = sum(r for r, d in zip(ranks, nz) if d > 0)
    w_neg = sum(r for r, d in zip(ranks, nz) if d < 0)
    w_stat = min(w_pos, w_neg)
    mu = m * (m + 1.0) / 4.0
    var = m * (m + 1.0) * (2.0 * m + 1.0) / 24.0 - tie_sum / 48.0
    z = (w_pos - mu) / math.sqrt(var) if var > 0 else 0.0
    return {"n_nonzero": m, "w_stat": round(w_stat, 4), "z_stat": round(z, 6), "p_value": norm_sf_two_sided_fn(z), "method": "normal_tie_corrected"}


def cooks_distance_ols(X_mat: list[list[float]], inv_xtx: list[list[float]], resids: list[float], mse: float) -> dict[str, Any]:
    """Exact leverage h_ii and Cook's Distance D_i for every OLS observation."""
    n = len(resids)
    p = len(X_mat[0]) if X_mat else 1
    cooks: list[float] = []
    leverages: list[float] = []
    for row, e in zip(X_mat, resids):
        # h_ii = x_i^T (X^T X)^-1 x_i
        tmp = [math.fsum(inv_xtx[a][b] * row[b] for b in range(p)) for a in range(p)]
        h_ii = max(0.0, min(0.999999, math.fsum(row[a] * tmp[a] for a in range(p))))
        leverages.append(h_ii)
        if mse > 0 and (1.0 - h_ii) > 1e-9:
            d_i = ((e * e) / (p * mse)) * (h_ii / ((1.0 - h_ii) ** 2))
        else:
            d_i = 0.0
        cooks.append(d_i)
    thresh = 4.0 / max(1, n)
    hi_indices = [i for i, d in enumerate(cooks) if d > thresh]
    return {
        "threshold_4_over_n": round(thresh, 6),
        "n_influential": len(hi_indices),
        "max_cooks_d": round(max(cooks) if cooks else 0.0, 6),
        "max_leverage": round(max(leverages) if leverages else 0.0, 6),
        "influential_indices": hi_indices[:25],
        "cooks_d_values": cooks,
    }


def run_descriptive_table(
    spec_item: dict[str, Any],
    cols: list[str],
    rows: list[dict[str, Any]],
    moments_fn: Callable[[list[float]], dict[str, Any]],
    to_float_fn: Callable[[Any], float | None],
    plot_out: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[str], list[str]]:
    """Summarize all numeric (and categorical) columns in a single publication-ready Table 1."""
    aid = str(spec_item.get("analysis_id", "D1"))
    req_cols = spec_item.get("columns") or spec_item.get("x_cols") or cols
    target_cols = [c for c in req_cols if c in cols and c.strip().lower() not in ID_COL_NAMES]
    if not target_cols:
        return {"status": "failed"}, [f"{aid}: no valid columns for descriptive_table"], []
    units = spec_item.get("units") or {}
    num_rows: list[dict[str, Any]] = []
    cat_rows: list[dict[str, Any]] = []
    best_plot_col, best_plot_vals = "", []
    n_total = len(rows)

    for c in target_cols:
        raw_vals = [r.get(c) for r in rows]
        miss = sum(1 for v in raw_vals if v is None or str(v).strip().lower() in ("", "na", "nan", "null", "none", "n/a", "?"))
        nums = [x for x in (to_float_fn(v) for v in raw_vals) if x is not None]
        if len(nums) >= max(1, (n_total - miss) * 0.8) and nums and not is_low_cardinality_int_group(c, nums, n_total):
            m = moments_fn(nums)
            zeros = sum(1 for x in nums if x == 0.0)
            num_rows.append({
                "column": c,
                "unit": units.get(c, ""),
                "n": m["n"],
                "missing": miss,
                "missing_pct": round(100.0 * miss / max(1, n_total), 2),
                "zero_count": zeros,
                "zero_pct": round(100.0 * zeros / max(1, len(nums)), 2),
                "mean": m["mean"],
                "sd": m["sd"],
                "median": m["median"],
                "q1": m["q1"],
                "q3": m["q3"],
                "iqr": m["iqr"],
                "min": m["min"],
                "max": m["max"],
                "skewness": m["skewness"],
                "iqr_outlier_count": m["iqr_outlier_count"],
                "shapiro_w": m.get("shapiro_w"),
                "shapiro_p": m.get("shapiro_p"),
                "normality_assessment": m["normality_assessment"],
            })
            best_plot_col, best_plot_vals = c, nums
        else:
            clean = [str(v).strip() for v in raw_vals if v is not None and str(v).strip().lower() not in ("", "na", "nan", "null", "none", "n/a", "?")]
            counts: dict[str, int] = {}
            for s in clean:
                counts[s] = counts.get(s, 0) + 1
            cat_rows.append({
                "column": c, "n": len(clean), "missing": miss, "unique_count": len(counts),
                "levels": [[k_lv, cnt_lv] for k_lv, cnt_lv in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:10]],
            })
    if plot_out is not None and len(best_plot_vals) >= 5:
        plot_out[aid] = {"kind": "descriptive_table", "col_name": best_plot_col, "vals": best_plot_vals}
    return {
        "n_included": n_total,
        "excluded_rows": 0,
        "y_col": best_plot_col or (target_cols[-1] if target_cols else ""),
        "numeric_summary": num_rows,
        "categorical_summary": cat_rows,
        "inferential": False,
    }, [], []


def run_corr_matrix(
    spec_item: dict[str, Any],
    cols: list[str],
    rows: list[dict[str, Any]],
    pearson_fn: Callable[[list[float], list[float]], dict[str, Any]],
    spearman_fn: Callable[[list[float], list[float]], dict[str, Any]],
    to_float_fn: Callable[[Any], float | None],
    plot_out: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[str], list[str]]:
    """All-pairs Pearson + Spearman correlation matrix with Holm/BH adjustment and optional group-stratified Simpson's Paradox audit."""
    aid = str(spec_item.get("analysis_id", "CM1"))
    g_col = str(spec_item.get("group_col") or "").strip()
    req_cols = spec_item.get("columns") or spec_item.get("x_cols") or []
    if req_cols:
        num_cols = [c for c in req_cols if c in cols]
    else:
        num_cols = []
        for c in cols:
            if c == g_col or c.strip().lower() in ID_COL_NAMES:
                continue
            nums = [x for x in (to_float_fn(r.get(c)) for r in rows) if x is not None]
            if len(nums) >= max(5, len(rows) * 0.6) and min(nums) != max(nums) and not is_low_cardinality_int_group(c, nums, len(rows)):
                num_cols.append(c)
    num_cols = num_cols[:14]
    if len(num_cols) < 2:
        return {"status": "insufficient_sample"}, [], [f"{aid}: need >=2 varying numeric columns for corr_matrix"]

    pairs: list[dict[str, Any]] = []
    mat_rho = [[1.0 if i == j else 0.0 for j in range(len(num_cols))] for i in range(len(num_cols))]
    simpson_flags: list[dict[str, Any]] = []
    warnings: list[str] = []

    for i in range(len(num_cols)):
        for j in range(i + 1, len(num_cols)):
            cx, cy = num_cols[i], num_cols[j]
            xs, ys, gs = [], [], []
            for r in rows:
                vx, vy = to_float_fn(r.get(cx)), to_float_fn(r.get(cy))
                if vx is not None and vy is not None:
                    xs.append(vx)
                    ys.append(vy)
                    if g_col and g_col in cols:
                        gv = str(r.get(g_col) or "").strip()
                        gs.append(gv)
            if len(xs) < 4 or min(xs) == max(xs) or min(ys) == max(ys):
                continue
            pr = pearson_fn(xs, ys)
            sp = spearman_fn(xs, ys)
            rho = float(sp["rho"])
            mat_rho[i][j] = mat_rho[j][i] = round(rho, 4)
            rec: dict[str, Any] = {
                "x_col": cx, "y_col": cy, "n": len(xs),
                "pearson_r": round(float(pr["r"]), 4), "pearson_p": pr["p_value"],
                "spearman_rho": round(rho, 4), "spearman_p": sp["p_value"],
            }
            # Stratified correlation check for Simpson's Paradox
            if g_col and g_col in cols and len(gs) == len(xs):
                by_g: dict[str, tuple[list[float], list[float]]] = {}
                for xv, yv, gv in zip(xs, ys, gs):
                    if gv:
                        by_g.setdefault(gv, ([], []))
                        by_g[gv][0].append(xv)
                        by_g[gv][1].append(yv)
                g_corrs: dict[str, float] = {}
                for gv, (gxs, gys) in sorted(by_g.items()):
                    if len(gxs) >= 5 and min(gxs) != max(gxs) and min(gys) != max(gys):
                        g_corrs[gv] = round(float(pearson_fn(gxs, gys)["r"]), 4)
                if len(g_corrs) >= 2:
                    rec["stratified_pearson_r"] = g_corrs
                    ov_r = float(pr["r"])
                    if abs(ov_r) >= 0.08:
                        opp = [gv for gv, gr in g_corrs.items() if gr * ov_r < 0 and abs(gr) >= 0.10]
                        if len(opp) >= max(2, math.ceil(len(g_corrs) * 0.6)):
                            flag = {
                                "pair": f"{cx} vs {cy}",
                                "overall_r": round(ov_r, 4),
                                "within_group_r": g_corrs,
                                "group_col": g_col,
                            }
                            simpson_flags.append(flag)
                            warnings.append(
                                f"{aid}: Simpson's Paradox detected for `{cx}` vs `{cy}` "
                                f"(overall r={ov_r:.3f}, within `{g_col}`: {fmt_kv_inline(g_corrs)})"
                            )
            pairs.append(rec)

    # Holm & BH adjustment across all pair Spearman p-values
    m = len(pairs)
    if m > 0:
        order = sorted(range(m), key=lambda k_i: pairs[k_i]["spearman_p"])
        run_max = 0.0
        for rank_i, orig_i in enumerate(order):
            val = min(1.0, pairs[orig_i]["spearman_p"] * (m - rank_i))
            run_max = max(run_max, val)
            pairs[orig_i]["p_holm"] = run_max
        run_min = 1.0
        for rank_i in range(m - 1, -1, -1):
            orig_i = order[rank_i]
            val = min(1.0, pairs[orig_i]["spearman_p"] * m / (rank_i + 1))
            run_min = min(run_min, val)
            pairs[orig_i]["p_bh"] = run_min

    pairs_sorted = sorted(pairs, key=lambda d: -abs(d["spearman_rho"]))
    top_pair = pairs_sorted[0] if pairs_sorted else None
    if plot_out is not None:
        plot_out[aid] = {"kind": "corr_matrix", "labels": num_cols, "matrix": mat_rho}

    return {
        "n_included": len(rows),
        "excluded_rows": 0,
        "columns": num_cols,
        "group_col": g_col,
        "method_displayed": "Spearman rho",
        "pair_count": m,
        "pairs": pairs_sorted,
        "simpson_paradox_flags": simpson_flags,
        "recommended_test": "spearman_matrix",
        "primary_p_value": top_pair["p_holm"] if top_pair else None,
        "primary_effect_size": (
            f"strongest pair {top_pair['x_col']}~{top_pair['y_col']} rho={top_pair['spearman_rho']:.4f} "
            f"(r={top_pair['pearson_r']:.4f}, m={m} pairs)"
            if top_pair
            else ""
        ),
        "inferential": False,
    }, [], warnings


def runtime_provenance() -> dict[str, Any]:
    versions: dict[str, str | None] = {
        "python": platform.python_version(),
        "platform": platform.platform(),
    }
    for mod in ("scipy", "numpy", "matplotlib"):
        try:
            m = __import__(mod)
            versions[mod] = getattr(m, "__version__", "installed")
        except Exception:
            versions[mod] = None
    return {
        "runtime_versions": versions,
        "rng_seeds": {
            "bootstrap_hedges_g": 1729,
            "bootstrap_median_diff": 42,
            "bootstrap_spearman": 42,
            "permutation_two_sample": 42,
            "diagnostic_plot_jitter": 42,
        },
    }


def build_executive_summary_and_confirmations(
    computed_results: list[dict[str, Any]],
    profiles: list[dict[str, Any]],
    warnings: list[str],
    study_design: str,
    spec_exec: str,
    spec_confirm: list[str],
    answer_text: str,
) -> tuple[str, str, list[str]]:
    """Produce substantive executive summary, CI semantics guard, and manual-confirmation checklist."""
    ci_guard = (
        "All 95% confidence intervals quantify uncertainty of population parameters "
        "(means, mean/median differences, proportions, correlations, or regression slopes) "
        "rather than the range of individual observations."
    )
    confirmations: list[str] = [str(x).strip() for x in (spec_confirm or []) if str(x).strip()]
    # Auto-detect items requiring human confirmation
    undeclared_units = [
        r["analysis_id"] for r in computed_results
        if r.get("status") == "ok" and not r.get("units") and r.get("analysis_type") not in ("categorical_chi2", "binary_comparison", "proportion_test")
    ]
    if undeclared_units:
        confirmations.append(
            f"Measurement units were not explicitly declared in spec for {', '.join(undeclared_units[:6])}; confirm physical units before publication."
        )
    for pr in profiles:
        d_raw = int(pr.get("duplicate_rows") or 0)
        d_feat = int(pr.get("feature_duplicate_rows") or 0)
        if d_raw > 0:
            confirmations.append(
                f"`{pr['source_rel']}` contains {d_raw} exact duplicate row(s) (N={pr['row_count']}); confirm whether replicates are genuine measurements or repeated entries (sensitivity reported)."
            )
        elif d_feat > 0:
            confirmations.append(
                f"`{pr['source_rel']}` contains {d_feat} feature-identical row(s) masked by surrogate ID column(s) {pr.get('ignored_id_columns', [])}; confirm deduplication policy."
            )
    for r in computed_results:
        for sf in r.get("simpson_paradox_flags") or []:
            confirmations.append(
                f"Simpson's Paradox in `{r['analysis_id']}` ({sf['pair']}): overall r={sf['overall_r']} reverses sign within `{sf['group_col']}` ({fmt_kv_inline(sf['within_group_r'])}); report stratified rather than pooled trend."
            )
        cd = r.get("cooks_distance") or {}
        if cd.get("n_influential", 0) > 0:
            confirmations.append(
                f"OLS `{r['analysis_id']}` has {cd['n_influential']} influential observation(s) with Cook's D > 4/n (max D={cd['max_cooks_d']}); verify measurement validity and compare Cook's-D refit sensitivity."
            )
    if study_design != "randomized_experiment":
        confirmations.append(
            f"Study design is `{study_design}`; interpret all relationships as statistical associations rather than causal effects and verify unmeasured confounders."
        )
    # Deduplicate while preserving order
    confirmations = list(dict.fromkeys(confirmations))

    if answer_text.strip():
        return answer_text.strip(), ci_guard, confirmations
    if spec_exec.strip():
        return spec_exec.strip(), ci_guard, confirmations

    # Synthesize substantive scientific summary (never a boilerplate "Processed 4 analyses..." stub)
    ok_res = [r for r in computed_results if r.get("status") == "ok"]
    inf_res = [r for r in ok_res if r.get("inferential")]
    sig_res = [r for r in inf_res if (r.get("p_value_holm") or r.get("primary_p_value") or 1.0) < 0.05]
    parts = [
        f"Executed {len(ok_res)}/{len(computed_results)} statistical analyses under `{study_design}` design "
        f"({len(inf_res)} inferential test(s), {len(sig_res)} statistically significant after Holm adjustment at alpha=0.05)."
    ]
    for r in inf_res[:4]:
        p_h = r.get("p_value_holm", r.get("primary_p_value"))
        p_s = "<1e-15" if p_h == 0.0 else fmt4(p_h)
        sv = r.get("significance_vs_practical") or {}
        mag = sv.get("effect_magnitude", "")
        mag_s = f" ({mag} effect)" if mag and mag != "undetermined" else ""
        parts.append(
            f"{r['analysis_id']} ({r.get('recommended_test')} on `{r.get('y_col', '')}`, n={r.get('n_included', '')}): "
            f"{r.get('primary_effect_size', '')}{mag_s}, Holm p={p_s}."
        )
    if warnings:
        parts.append(f"Diagnostic audit flagged {len(warnings)} assumption/sensitivity advisory note(s); see manual-confirmation checklist.")
    return " ".join(parts), ci_guard, confirmations
