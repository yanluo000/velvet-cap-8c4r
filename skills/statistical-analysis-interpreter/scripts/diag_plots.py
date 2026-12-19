"""Distribution-matched 300-DPI Matplotlib PNG + editable SVG diagnostic chart suite (v7.5.0).

Pure-stdlib-safe: gracefully falls back to clean editable SVG if Matplotlib is unavailable.
Never draws Mean+/-SD dynamite bar charts anchored at y=0 for non-parametric or arbitrary-origin data.
"""

from __future__ import annotations

import contextlib
import html
import math
import pathlib
import random
import statistics
import sys
from typing import Any

sys.dont_write_bytecode = True

PALETTE = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#332288", "#882255"]


def _write_lf(path: pathlib.Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.replace("\r\n", "\n").encode("utf-8"))


def _try_matplotlib():
    try:
        with contextlib.redirect_stdout(sys.stderr):
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
        plt.rcParams.update({
            "font.sans-serif": ["DejaVu Sans", "Noto Sans CJK SC", "SimHei", "Microsoft YaHei", "Arial"],
            "axes.unicode_minus": False,
            "svg.fonttype": "none",
            "axes.spines.top": False,
            "axes.spines.right": False,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "savefig.facecolor": "white",
            "font.size": 9.5,
        })
        return plt
    except Exception:
        return None


def _normal_quantiles(n: int) -> list[float]:
    """Approximate standard normal theoretical quantiles (Blom plotting positions, pure stdlib)."""
    # Beasley-Springer-Moro rational approximation for Phi^-1(p)
    def _inv_norm(p: float) -> float:
        a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
             1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
        b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
             6.680131188771972e+01, -1.328068155288572e+01]
        c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
             -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
        d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00, 3.754408661907416e+00]
        plow, phigh = 0.02425, 1.0 - 0.02425
        if p < plow:
            q = math.sqrt(-2.0 * math.log(max(p, 1e-12)))
            return (((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1.0)
        if p > phigh:
            q = math.sqrt(-2.0 * math.log(max(1.0 - p, 1e-12)))
            return -(((((c[0]*q+c[1])*q+c[2])*q+c[3])*q+c[4])*q+c[5]) / ((((d[0]*q+d[1])*q+d[2])*q+d[3])*q+1.0)
        q = p - 0.5
        r = q * q
        return (((((a[0]*r+a[1])*r+a[2])*r+a[3])*r+a[4])*r+a[5])*q / (((((b[0]*r+b[1])*r+b[2])*r+b[3])*r+b[4])*r+1.0)

    return [_inv_norm((i + 1 - 0.375) / (n + 0.25)) for i in range(n)]


def _save_fig_pair(plt, fig, out_dir: pathlib.Path, stem: str) -> list[str]:
    written: list[str] = []
    png_p = out_dir / f"{stem}.png"
    svg_p = out_dir / f"{stem}.svg"
    try:
        fig.savefig(png_p, dpi=300, bbox_inches="tight")
        if png_p.is_file() and png_p.stat().st_size > 0:
            written.append(png_p.name)
    except Exception:
        pass
    try:
        fig.savefig(svg_p, bbox_inches="tight")
        if svg_p.is_file() and svg_p.stat().st_size > 0:
            written.append(svg_p.name)
    except Exception:
        pass
    plt.close(fig)
    return written


def _fallback_boxplot_svg(
    title: str, subtitle: str, y_label: str, gstats: dict[str, dict[str, Any]], out_svg: pathlib.Path
) -> list[str]:
    keys = [k for k in sorted(gstats) if gstats[k].get("median") is not None]
    if not keys:
        return []
    W, H = 560.0, 320.0
    ml, mr, mt, mb = 68.0, 24.0, 44.0, 54.0
    gw, gh = W - ml - mr, H - mt - mb
    vals_all = [v for k in keys for v in (gstats[k].get("min"), gstats[k].get("max")) if v is not None]
    lo, hi = min(vals_all), max(vals_all)
    pad = (hi - lo) * 0.08 if hi > lo else 1.0
    lo, hi = lo - pad, hi + pad

    def my(v: float) -> float:
        return mt + gh * (1.0 - (v - lo) / (hi - lo))

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{int(W)}" height="{int(H)}" viewBox="0 0 {int(W)} {int(H)}">',
        f'  <rect width="{int(W)}" height="{int(H)}" fill="#ffffff"/>',
        f'  <text x="{W/2:.1f}" y="20" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="11.5" font-weight="bold">{html.escape(title)}</text>',
        f'  <text x="{W/2:.1f}" y="34" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="8.5" fill="#475569">{html.escape(subtitle)}</text>',
        f'  <line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt+gh}" stroke="#222" stroke-width="1.2"/>',
        f'  <line x1="{ml}" y1="{mt+gh}" x2="{ml+gw}" y2="{mt+gh}" stroke="#222" stroke-width="1.2"/>',
        f'  <text x="16" y="{mt+gh/2:.1f}" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="9.5" transform="rotate(-90 16 {mt+gh/2:.1f})">{html.escape(y_label)}</text>',
    ]
    for k_i in range(5):
        yv = lo + k_i * (hi - lo) / 4.0
        yy = my(yv)
        lines.append(f'  <line x1="{ml}" y1="{yy:.1f}" x2="{ml+gw}" y2="{yy:.1f}" stroke="#e5e7eb" stroke-width="0.7"/>')
        lines.append(f'  <text x="{ml-6}" y="{yy+3:.1f}" text-anchor="end" font-family="DejaVu Sans, Arial, sans-serif" font-size="8">{yv:.4g}</text>')
    bw = min(48.0, (gw / len(keys)) * 0.48)
    for i, gk in enumerate(keys):
        st = gstats[gk]
        cx = ml + (i + 0.5) * (gw / len(keys))
        col = PALETTE[i % len(PALETTE)]
        y_min, y_q1, y_med, y_q3, y_max = my(st["min"]), my(st["q1"]), my(st["median"]), my(st["q3"]), my(st["max"])
        lines.append(f'  <line x1="{cx:.1f}" y1="{y_max:.1f}" x2="{cx:.1f}" y2="{y_min:.1f}" stroke="#333" stroke-width="1.0"/>')
        lines.append(f'  <rect x="{cx-bw/2:.1f}" y="{min(y_q3, y_q1):.1f}" width="{bw:.1f}" height="{max(1.5, abs(y_q1-y_q3)):.1f}" fill="{col}" fill-opacity="0.55" stroke="#111" stroke-width="1.0"/>')
        lines.append(f'  <line x1="{cx-bw/2:.1f}" y1="{y_med:.1f}" x2="{cx+bw/2:.1f}" y2="{y_med:.1f}" stroke="#111" stroke-width="2.0"/>')
        lines.append(f'  <text x="{cx:.1f}" y="{mt+gh+15:.1f}" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="8.5">{html.escape(str(gk)[:16])}</text>')
        lines.append(f'  <text x="{cx:.1f}" y="{mt+gh+28:.1f}" text-anchor="middle" font-family="DejaVu Sans, Arial, sans-serif" font-size="8" fill="#555">n={st.get("n", "")}</text>')
    lines.append("</svg>")
    _write_lf(out_svg, "\n".join(lines))
    return [out_svg.name]


def _render_contact_sheet(plt, png_paths: list[pathlib.Path], out_png: pathlib.Path) -> str | None:
    if len(png_paths) < 2:
        return None
    try:
        import matplotlib.image as mpimg
        imgs = [mpimg.imread(str(p)) for p in png_paths[:6]]
        n = len(imgs)
        ncols = 2 if n > 1 else 1
        nrows = math.ceil(n / ncols)
        fig, axes = plt.subplots(nrows, ncols, figsize=(7.0 * ncols, 4.4 * nrows))
        ax_list = list(axes.flat) if hasattr(axes, "flat") else [axes]
        for ax, im, p in zip(ax_list, imgs, png_paths[:6]):
            ax.imshow(im)
            ax.set_title(p.stem, fontsize=10, fontweight="bold")
            ax.axis("off")
        for ax in ax_list[n:]:
            ax.axis("off")
        fig.suptitle("Statistical Diagnostic Overview", fontsize=12.5, fontweight="bold")
        fig.tight_layout(rect=[0, 0, 1, 0.96])
        fig.savefig(out_png, dpi=220, bbox_inches="tight")
        plt.close(fig)
        return out_png.name if out_png.is_file() and out_png.stat().st_size > 0 else None
    except Exception:
        return None


def emit_diagnostic_suite(
    computed_results: list[dict[str, Any]],
    output_dir: pathlib.Path,
    plot_payloads: dict[str, Any] | None = None,
) -> tuple[list[str], list[dict[str, str]]]:
    """Emit distribution-matched 300-DPI PNG + SVG diagnostic charts and chart selection rationales."""
    plt = _try_matplotlib()
    written: list[str] = []
    rationales: list[dict[str, str]] = []
    png_created: list[pathlib.Path] = []
    payloads = plot_payloads or {}
    rng = random.Random(42)
    chart_count = 0

    for r in computed_results:
        if chart_count >= 6 or r.get("status") != "ok":
            continue
        aid = str(r.get("analysis_id", "AN"))
        atype = str(r.get("analysis_type", ""))
        pdata = payloads.get(aid) or {}
        units = r.get("units") or {}
        y_col = str(r.get("y_col", ""))
        y_unit = f" ({units[y_col]})" if units.get(y_col) else ""
        y_lbl = f"{y_col}{y_unit}"

        try:
            # 1. Group comparisons (two_group / multi_group): Boxplot+jitter for non-parametric; Mean+/-95% CI + jitter for parametric
            if atype in ("two_group_comparison", "multi_group_comparison"):
                rec = str(r.get("recommended_test", ""))
                is_nonparam = rec in ("mann_whitney_u", "kruskal_wallis")
                gstats = (
                    {str(r["group_a"]): r["stats_a"], str(r["group_b"]): r["stats_b"]}
                    if atype == "two_group_comparison" and r.get("stats_a") and r.get("stats_b")
                    else (r.get("by_group") or {})
                )
                graw = pdata.get("groups_raw") or {}
                keys = [k for k in sorted(gstats) if gstats[k].get("median") is not None]
                if not keys:
                    continue
                stem = f"diag_{aid}_groups"
                chart_type = "boxplot_with_jitter" if is_nonparam else "mean_ci95_with_jitter"
                reason = (
                    f"Non-parametric `{rec}` selected due to skewness/non-normality; boxplot (median & IQR) + raw jitter avoids misleading Mean±SD bars."
                    if is_nonparam
                    else f"Parametric `{rec}` selected; Mean ± 95% CI with overlaid raw points preserves true data scale without forced zero-origin bars."
                )
                if plt is not None and graw:
                    fig, ax = plt.subplots(figsize=(max(5.8, 1.45 * len(keys) + 2.2), 4.2))
                    data_lists = [graw.get(k, []) for k in keys]
                    positions = list(range(1, len(keys) + 1))
                    if is_nonparam:
                        bp = ax.boxplot(
                            data_lists, positions=positions, widths=0.45, patch_artist=True,
                            showfliers=False, medianprops={"color": "#111111", "linewidth": 2.0},
                        )
                        for idx_p, patch in enumerate(bp["boxes"]):
                            patch.set_facecolor(PALETTE[idx_p % len(PALETTE)])
                            patch.set_alpha(0.45)
                            patch.set_edgecolor("#222222")
                    for idx_p, (pos, vals) in enumerate(zip(positions, data_lists)):
                        if not vals:
                            continue
                        sub_v = vals if len(vals) <= 250 else rng.sample(vals, 250)
                        jx = [pos + rng.uniform(-0.14, 0.14) for _ in sub_v]
                        ax.scatter(jx, sub_v, s=16, alpha=0.50, color=PALETTE[idx_p % len(PALETTE)], edgecolors="none", zorder=3)
                        if not is_nonparam:
                            st = gstats[keys[idx_p]]
                            m_val = st["mean"]
                            lo_ci = st.get("ci95_low", m_val)
                            hi_ci = st.get("ci95_high", m_val)
                            yerr_lo = max(0.0, m_val - (lo_ci if lo_ci is not None else m_val))
                            yerr_hi = max(0.0, (hi_ci if hi_ci is not None else m_val) - m_val)
                            ax.errorbar(
                                [pos], [m_val], yerr=[[yerr_lo], [yerr_hi]],
                                fmt="D", color="#111111", ecolor="#111111", elinewidth=1.8,
                                capsize=6, markersize=6, zorder=5,
                            )
                    ax.set_xticks(positions)
                    ax.set_xticklabels([f"{str(k)[:18]}\n(n={gstats[k].get('n', len(graw.get(k, [])))})" for k in keys])
                    ax.set_ylabel(y_lbl)
                    p_h = r.get("p_value_holm", r.get("primary_p_value"))
                    p_txt = f"p_Holm={p_h:.3g}" if isinstance(p_h, (int, float)) else ""
                    mode_lbl = "Boxplot (Median/IQR) + Raw" if is_nonparam else "Mean ± 95% CI + Raw"
                    ax.set_title(f"{aid}: {y_col} by {r.get('group_col')} — {mode_lbl}\n({rec}, {p_txt})", fontsize=10.5, fontweight="bold")
                    ax.grid(axis="y", linestyle="--", alpha=0.35)
                    files = _save_fig_pair(plt, fig, output_dir, stem)
                else:
                    files = _fallback_boxplot_svg(
                        f"{aid}: {y_col} by {r.get('group_col')}",
                        f"{rec} ({chart_type})", y_lbl, gstats, output_dir / f"{stem}.svg",
                    )
                if files:
                    written.extend(files)
                    if (output_dir / f"{stem}.png").is_file():
                        png_created.append(output_dir / f"{stem}.png")
                    rationales.append({"analysis_id": aid, "chart_type": chart_type, "files": ", ".join(files), "rationale": reason})
                    chart_count += 1

            # 2. Descriptive / Descriptive Table: Histogram + Q-Q Normality Check
            elif atype in ("descriptive", "descriptive_table") and plt is not None:
                vals = list(pdata.get("vals") or [])
                col_nm = str(pdata.get("col_name") or y_col)
                if len(vals) < 5:
                    continue
                stem = f"diag_{aid}_dist_qq"
                fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(8.8, 3.8))
                bins = min(30, max(8, int(round(math.sqrt(len(vals))))))
                ax1.hist(vals, bins=bins, color=PALETTE[0], alpha=0.68, edgecolor="#111111", linewidth=0.6)
                ax1.axvline(statistics.fmean(vals), color=PALETTE[1], linestyle="--", linewidth=1.6, label=f"Mean={statistics.fmean(vals):.4g}")
                ax1.axvline(statistics.median(vals), color=PALETTE[2], linestyle="-", linewidth=1.6, label=f"Median={statistics.median(vals):.4g}")
                ax1.set_xlabel(col_nm)
                ax1.set_ylabel("Count")
                ax1.set_title(f"{aid}: Distribution of {col_nm} (n={len(vals)})", fontsize=10, fontweight="bold")
                ax1.legend(frameon=False, fontsize=8)
                ax1.grid(axis="y", linestyle="--", alpha=0.3)

                sv = sorted(vals)
                qs = _normal_quantiles(len(sv))
                sd_v = statistics.stdev(sv) if len(sv) > 1 else 1.0
                mu_v = statistics.fmean(sv)
                ax2.scatter(qs, sv, s=14, alpha=0.65, color=PALETTE[0], edgecolors="none")
                if sd_v > 0:
                    ax2.plot([qs[0], qs[-1]], [mu_v + sd_v * qs[0], mu_v + sd_v * qs[-1]], color=PALETTE[1], linestyle="--", linewidth=1.4)
                ax2.set_xlabel("Theoretical Normal Quantiles")
                ax2.set_ylabel(f"Observed {col_nm}")
                ax2.set_title(f"{aid}: Normal Q-Q Plot ({col_nm})", fontsize=10, fontweight="bold")
                ax2.grid(linestyle="--", alpha=0.3)
                fig.tight_layout()
                files = _save_fig_pair(plt, fig, output_dir, stem)
                if files:
                    written.extend(files)
                    if (output_dir / f"{stem}.png").is_file():
                        png_created.append(output_dir / f"{stem}.png")
                    rationales.append({
                        "analysis_id": aid, "chart_type": "histogram_and_qq", "files": ", ".join(files),
                        "rationale": "Histogram (Mean vs Median) paired with Normal Q-Q plot visually validates distributional shape, zero-inflation, skewness, and tail outliers.",
                    })
                    chart_count += 1

            # 3. Correlation: Scatter + OLS Trendline + 95% CI Band (optionally colored by group_col)
            elif atype == "correlation" and plt is not None:
                xs = list(pdata.get("xs") or [])
                ys = list(pdata.get("ys") or [])
                grp_lbls = list(pdata.get("groups") or [])
                if len(xs) < 3 or len(xs) != len(ys):
                    continue
                xc = str(r.get("x_col", ""))
                yc = str(r.get("y_col", ""))
                stem = f"diag_{aid}_scatter"
                fig, ax = plt.subplots(figsize=(6.2, 4.3))
                if grp_lbls and len(grp_lbls) == len(xs):
                    ug = sorted(set(grp_lbls))
                    for gi, gval in enumerate(ug):
                        gx = [x for x, g in zip(xs, grp_lbls) if g == gval]
                        gy = [y for y, g in zip(ys, grp_lbls) if g == gval]
                        ax.scatter(gx, gy, s=22, alpha=0.72, color=PALETTE[gi % len(PALETTE)], label=str(gval)[:16])
                    ax.legend(frameon=False, fontsize=8, loc="best")
                else:
                    ax.scatter(xs, ys, s=20, alpha=0.62, color=PALETTE[0], edgecolors="none")
                # Simple OLS fit line + 95% mean confidence band
                mx, my_v = statistics.fmean(xs), statistics.fmean(ys)
                sxx = sum((x - mx) ** 2 for x in xs)
                if sxx > 0 and len(xs) >= 3:
                    slope = sum((x - mx) * (y - my_v) for x, y in zip(xs, ys)) / sxx
                    inter = my_v - slope * mx
                    s_err2 = sum((y - (inter + slope * x)) ** 2 for x, y in zip(xs, ys)) / max(1, len(xs) - 2)
                    x_min, x_max = min(xs), max(xs)
                    gx_line = [x_min + i * (x_max - x_min) / 40.0 for i in range(41)]
                    gy_line = [inter + slope * x for x in gx_line]
                    band = [1.96 * math.sqrt(max(0.0, s_err2 * (1.0 / len(xs) + ((x - mx) ** 2) / sxx))) for x in gx_line]
                    ax.plot(gx_line, gy_line, color="#111111", linewidth=1.6, linestyle="-")
                    ax.fill_between(gx_line, [y - b for y, b in zip(gy_line, band)], [y + b for y, b in zip(gy_line, band)], color="#94A3B8", alpha=0.22)
                x_unit = f" ({units[xc]})" if units.get(xc) else ""
                ax.set_xlabel(f"{xc}{x_unit}")
                ax.set_ylabel(y_lbl)
                pr = r.get("pearson") or {}
                sp = r.get("spearman") or {}
                ax.set_title(
                    f"{aid}: {yc} vs {xc}\nn={len(xs)}, Pearson r={pr.get('r', 0):.3f}, Spearman rho={sp.get('rho', 0):.3f}",
                    fontsize=10, fontweight="bold",
                )
                ax.grid(linestyle="--", alpha=0.3)
                files = _save_fig_pair(plt, fig, output_dir, stem)
                if files:
                    written.extend(files)
                    if (output_dir / f"{stem}.png").is_file():
                        png_created.append(output_dir / f"{stem}.png")
                    rationales.append({
                        "analysis_id": aid, "chart_type": "scatter_with_ols_ci_band", "files": ", ".join(files),
                        "rationale": "Scatter plot with OLS trendline and 95% mean confidence band reveals linearity, monotonicity, outliers, and subgroup structure.",
                    })
                    chart_count += 1

            # 4. Correlation Matrix: Annotated Heatmap
            elif atype == "corr_matrix" and plt is not None:
                labels = list(pdata.get("labels") or [])
                mat = pdata.get("matrix") or []
                if len(labels) < 2 or len(mat) != len(labels):
                    continue
                stem = f"diag_{aid}_corr_heatmap"
                sz = min(10.0, max(5.2, 0.72 * len(labels) + 2.0))
                fig, ax = plt.subplots(figsize=(sz, sz * 0.85))
                im = ax.imshow(mat, cmap="RdBu_r", vmin=-1.0, vmax=1.0)
                ax.set_xticks(range(len(labels)))
                ax.set_yticks(range(len(labels)))
                ax.set_xticklabels([s[:14] for s in labels], rotation=42, ha="right", fontsize=8.5)
                ax.set_yticklabels([s[:14] for s in labels], fontsize=8.5)
                if len(labels) <= 12:
                    for i in range(len(labels)):
                        for j in range(len(labels)):
                            v = mat[i][j]
                            if v is not None and math.isfinite(v):
                                txt_c = "white" if abs(v) >= 0.6 else "#111111"
                                ax.text(j, i, f"{v:.2f}", ha="center", va="center", color=txt_c, fontsize=7.5)
                fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04, label="Spearman rho")
                ax.set_title(f"{aid}: Correlation Matrix Heatmap ({r.get('method_displayed', 'Spearman rho')})", fontsize=10.5, fontweight="bold")
                fig.tight_layout()
                files = _save_fig_pair(plt, fig, output_dir, stem)
                if files:
                    written.extend(files)
                    if (output_dir / f"{stem}.png").is_file():
                        png_created.append(output_dir / f"{stem}.png")
                    rationales.append({
                        "analysis_id": aid, "chart_type": "correlation_heatmap", "files": ", ".join(files),
                        "rationale": "Annotated diverging correlation heatmap exposes multicollinearity clusters and strongest monotonic predictors simultaneously.",
                    })
                    chart_count += 1

            # 5. OLS Regression: 2-Panel Residuals vs Fitted + Residual Q-Q (marking Cook's D > 4/n)
            elif atype == "ols_regression" and plt is not None:
                fitted = list(pdata.get("fitted") or [])
                resids = list(pdata.get("resids") or [])
                cooks = list(pdata.get("cooks_d") or [])
                if len(fitted) < 4 or len(fitted) != len(resids):
                    continue
                stem = f"diag_{aid}_residuals"
                fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.0, 3.9))
                thresh = 4.0 / len(fitted)
                hi_idx = [i for i, cd in enumerate(cooks) if cd is not None and cd > thresh] if len(cooks) == len(fitted) else []
                lo_idx = [i for i in range(len(fitted)) if i not in set(hi_idx)]
                ax1.scatter([fitted[i] for i in lo_idx], [resids[i] for i in lo_idx], s=18, alpha=0.60, color=PALETTE[0], edgecolors="none", label="Regular")
                if hi_idx:
                    ax1.scatter([fitted[i] for i in hi_idx], [resids[i] for i in hi_idx], s=32, alpha=0.88, color=PALETTE[1], marker="^", label=f"Cook's D > 4/n ({len(hi_idx)})")
                ax1.axhline(0.0, color="#111111", linestyle="--", linewidth=1.2)
                ax1.set_xlabel("Fitted Values")
                ax1.set_ylabel("Residuals")
                bp = r.get("breusch_pagan") or {}
                bp_s = f", BP p={bp['p_value']:.3g}" if bp.get("p_value") is not None else ""
                ax1.set_title(f"{aid}: Residuals vs Fitted\n(n={len(fitted)}, R²={r.get('r_squared', 0):.3f}, DW={r.get('durbin_watson', 0):.2f}{bp_s})", fontsize=9.8, fontweight="bold")
                if hi_idx:
                    ax1.legend(frameon=False, fontsize=8)
                ax1.grid(linestyle="--", alpha=0.3)

                sr = sorted(resids)
                qs = _normal_quantiles(len(sr))
                sd_r = statistics.stdev(sr) if len(sr) > 1 else 1.0
                mu_r = statistics.fmean(sr)
                ax2.scatter(qs, sr, s=16, alpha=0.65, color=PALETTE[0], edgecolors="none")
                if sd_r > 0:
                    ax2.plot([qs[0], qs[-1]], [mu_r + sd_r * qs[0], mu_r + sd_r * qs[-1]], color=PALETTE[1], linestyle="--", linewidth=1.4)
                ax2.set_xlabel("Theoretical Normal Quantiles")
                ax2.set_ylabel("Ordered Residuals")
                ax2.set_title(f"{aid}: Residual Normal Q-Q", fontsize=9.8, fontweight="bold")
                ax2.grid(linestyle="--", alpha=0.3)
                fig.tight_layout()
                files = _save_fig_pair(plt, fig, output_dir, stem)
                if files:
                    written.extend(files)
                    if (output_dir / f"{stem}.png").is_file():
                        png_created.append(output_dir / f"{stem}.png")
                    rationales.append({
                        "analysis_id": aid, "chart_type": "ols_residual_and_qq", "files": ", ".join(files),
                        "rationale": "2-panel Residual-vs-Fitted (flagging Cook's D > 4/n influential points) and Residual Q-Q verify linearity, homoscedasticity, and normality.",
                    })
                    chart_count += 1

            # 6. Paired comparison: Before-After Slopegraph
            elif atype in ("paired_t", "paired_sign") and plt is not None:
                pairs = list(pdata.get("pairs") or [])
                if len(pairs) < 2:
                    continue
                stem = f"diag_{aid}_paired"
                fig, ax = plt.subplots(figsize=(5.4, 4.0))
                show_p = pairs if len(pairs) <= 120 else rng.sample(pairs, 120)
                for a_v, b_v in show_p:
                    col = PALETTE[2] if b_v > a_v else (PALETTE[1] if b_v < a_v else "#64748B")
                    ax.plot([0, 1], [a_v, b_v], color=col, alpha=0.55, linewidth=1.1, marker="o", markersize=4)
                ax.set_xticks([0, 1])
                ax.set_xticklabels(["Before", "After"])
                ax.set_xlim(-0.3, 1.3)
                ax.set_ylabel(y_lbl)
                ax.set_title(f"{aid}: Paired Trajectory ({r.get('contrast', '')}, n={len(pairs)})", fontsize=10, fontweight="bold")
                ax.grid(axis="y", linestyle="--", alpha=0.3)
                files = _save_fig_pair(plt, fig, output_dir, stem)
                if files:
                    written.extend(files)
                    if (output_dir / f"{stem}.png").is_file():
                        png_created.append(output_dir / f"{stem}.png")
                    rationales.append({
                        "analysis_id": aid, "chart_type": "paired_slopegraph", "files": ", ".join(files),
                        "rationale": "Paired before-after slopegraph directly displays within-subject directionality and ties rather than independent group bars.",
                    })
                    chart_count += 1
        except Exception:
            continue

    if plt is not None and len(png_created) >= 2:
        ov = _render_contact_sheet(plt, png_created, output_dir / "diagnostic_overview.png")
        if ov:
            written.append(ov)
    return written, rationales
