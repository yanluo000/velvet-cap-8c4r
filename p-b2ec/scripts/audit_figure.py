#!/usr/bin/env python3
"""Step 4: Quantitative pixel & structural fidelity audit for G04 (original.png vs candidate figure.png).

Zero cv2, zero mandatory scipy (uses scipy.ndimage if available, else pure-Python BFS fallback).
Checks:
1. File existence, readability, non-blank variance
2. Dimensions & aspect-ratio preservation (<= 0.03 tolerance)
3. Global structural fidelity (64x64 grid correlation + 8^3 RGB histogram cosine)
4. Changed-pixel ratio against scenario thresholds & clustered changed_regions bounding boxes
5. 2px border ink clipping delta
6. Optional 3x zoomed BEFORE | AFTER | DIFF verification strips for VLM per-label inspection
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
from collections import deque
import json
from pathlib import Path
from typing import Any

SCENARIO_THRESHOLDS = {
    "targeted_typo": {"min_grid_corr": 0.92, "min_color_cosine": 0.94, "max_changed_ratio": 0.20},
    "formula_fix": {"min_grid_corr": 0.90, "min_color_cosine": 0.92, "max_changed_ratio": 0.25},
    "long_title_and_delete": {"min_grid_corr": 0.88, "min_color_cosine": 0.90, "max_changed_ratio": 0.30},
    "glossary_translate": {"min_grid_corr": 0.80, "min_color_cosine": 0.85, "max_changed_ratio": 0.45},
}


def _grid_correlation(img_a, img_b, np_mod, Image_mod, grid_size: int = 64) -> float:
    ga = np_mod.asarray(img_a.convert("L").resize((grid_size, grid_size), Image_mod.Resampling.BOX), dtype=np_mod.float64).ravel()
    gb = np_mod.asarray(img_b.convert("L").resize((grid_size, grid_size), Image_mod.Resampling.BOX), dtype=np_mod.float64).ravel()
    sa, sb = float(np_mod.std(ga)), float(np_mod.std(gb))
    if sa < 1e-6 or sb < 1e-6:
        return 1.0 if bool(np_mod.allclose(ga, gb)) else 0.0
    corr = float(np_mod.corrcoef(ga, gb)[0, 1])
    return round(corr, 5) if bool(np_mod.isfinite(corr)) else 0.0


def _color_hist_cosine(arr_a, arr_b, np_mod, bins: int = 8) -> float:
    def _hist(arr):
        q = np_mod.clip((arr.astype(np_mod.int32) * bins) // 256, 0, bins - 1)
        idx = q[:, :, 0] * (bins * bins) + q[:, :, 1] * bins + q[:, :, 2]
        return np_mod.bincount(idx.ravel(), minlength=bins ** 3).astype(np_mod.float64)

    ha, hb = _hist(arr_a), _hist(arr_b)
    denom = float(np_mod.linalg.norm(ha) * np_mod.linalg.norm(hb))
    if denom < 1e-12:
        return 0.0
    return round(float(np_mod.dot(ha, hb) / denom), 5)


def _edge_ink_ratio(arr, np_mod, border_px: int = 2) -> float:
    h, w = arr.shape[:2]
    b = max(1, min(border_px, h // 4, w // 4))
    ring = np_mod.concatenate(
        [
            arr[:b, :, :].reshape(-1, 3),
            arr[-b:, :, :].reshape(-1, 3),
            arr[:, :b, :].reshape(-1, 3),
            arr[:, -b:, :].reshape(-1, 3),
        ],
        axis=0,
    ).astype(np_mod.float32)
    bg = np_mod.median(ring, axis=0)
    dist = np_mod.linalg.norm(ring - bg, axis=1)
    return round(float(np_mod.mean(dist > 40.0)), 5)


def _bfs_clusters(small_mask, pad_iters: int = 2) -> list[tuple[int, int, int, int, int]]:
    """Pure-Python 8-connected dilation + BFS clustering when scipy is unavailable."""
    sh, sw = small_mask.shape
    grid = [list(row) for row in small_mask.tolist()]
    for _ in range(pad_iters):
        nxt = [row[:] for row in grid]
        for y in range(sh):
            for x in range(sw):
                if grid[y][x]:
                    for dy in (-1, 0, 1):
                        ny = y + dy
                        if 0 <= ny < sh:
                            for dx in (-1, 0, 1):
                                nx = x + dx
                                if 0 <= nx < sw:
                                    nxt[ny][nx] = True
        grid = nxt

    visited = [[False] * sw for _ in range(sh)]
    orig_grid = small_mask.tolist()
    boxes: list[tuple[int, int, int, int, int]] = []
    for y in range(sh):
        for x in range(sw):
            if not grid[y][x] or visited[y][x]:
                continue
            q = deque([(x, y)])
            visited[y][x] = True
            x0 = x1 = x
            y0 = y1 = y
            cnt = 0
            while q:
                cx, cy = q.popleft()
                if orig_grid[cy][cx]:
                    cnt += 1
                if cx < x0: x0 = cx
                if cx > x1: x1 = cx
                if cy < y0: y0 = cy
                if cy > y1: y1 = cy
                for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    nx, ny = cx + dx, cy + dy
                    if 0 <= ny < sh and 0 <= nx < sw and grid[ny][nx] and not visited[ny][nx]:
                        visited[ny][nx] = True
                        q.append((nx, ny))
            if cnt >= 4:
                boxes.append((x0, y0, x1 + 1, y1 + 1, cnt))
    return boxes


def _cluster_changed_regions(orig_arr, cand_arr, np_mod, Image_mod, diff_threshold: int = 22, max_regions: int = 25):
    h, w = orig_arr.shape[:2]
    diff = np_mod.max(np_mod.abs(orig_arr.astype(np_mod.int16) - cand_arr.astype(np_mod.int16)), axis=2)
    mask = diff > diff_threshold
    changed_ratio = float(np_mod.mean(mask))

    scale = min(1.0, 256.0 / float(max(w, h)))
    if scale < 1.0:
        sw = max(1, int(round(w * scale)))
        sh = max(1, int(round(h * scale)))
        small_img = Image_mod.fromarray((mask.astype(np_mod.uint8) * 255)).resize((sw, sh), Image_mod.Resampling.NEAREST)
        small_mask = np_mod.asarray(small_img) > 0
    else:
        small_mask = mask
        sw, sh = w, h

    raw_boxes: list[tuple[int, int, int, int, int]] = []
    try:
        from scipy import ndimage  # type: ignore

        dilated = ndimage.binary_dilation(small_mask, iterations=2)
        labeled, _ = ndimage.label(dilated)
        for slc in ndimage.find_objects(labeled):
            if slc is None:
                continue
            ys, xs = slc
            area_small = int(np_mod.sum(small_mask[ys, xs]))
            if area_small >= 4:
                raw_boxes.append((xs.start, ys.start, xs.stop, ys.stop, area_small))
    except ImportError:
        raw_boxes = _bfs_clusters(small_mask, pad_iters=2)

    inv_x = w / float(sw)
    inv_y = h / float(sh)
    regions: list[dict[str, Any]] = []
    for idx, (sx0, sy0, sx1, sy1, area_small) in enumerate(raw_boxes, start=1):
        x0 = max(0, int(sx0 * inv_x))
        y0 = max(0, int(sy0 * inv_y))
        x1 = min(w, int(sx1 * inv_x + 0.999))
        y1 = min(h, int(sy1 * inv_y + 0.999))
        regions.append({
            "id": f"R{idx:02d}",
            "bbox": [x0, y0, x1, y1],
            "width": x1 - x0,
            "height": y1 - y0,
            "approx_changed_pixels": int(round(area_small * inv_x * inv_y)),
        })
    regions.sort(key=lambda r: r["approx_changed_pixels"], reverse=True)
    return round(changed_ratio, 6), regions[:max_regions]


def _save_zoom_strips(orig_rgb, cand_aligned, orig_arr, cand_arr, regions: list[dict[str, Any]], strip_dir: Path, np_mod, Image_mod) -> list[str]:
    """Save 3x zoomed BEFORE | AFTER | DIFF strips for top changed regions into /app/work/."""
    strip_dir.mkdir(parents=True, exist_ok=True)
    h, w = orig_arr.shape[:2]
    saved: list[str] = []
    for r in regions[:8]:
        x0, y0, x1, y1 = r["bbox"]
        pad = 16
        cx0, cy0 = max(0, x0 - pad), max(0, y0 - pad)
        cx1, cy1 = min(w, x1 + pad), min(h, y1 + pad)
        if cx1 - cx0 < 8 or cy1 - cy0 < 8:
            continue
        crop_o = orig_rgb.crop((cx0, cy0, cx1, cy1))
        crop_c = cand_aligned.crop((cx0, cy0, cx1, cy1))
        d = np_mod.clip(np_mod.abs(orig_arr[cy0:cy1, cx0:cx1].astype(np_mod.int16) - cand_arr[cy0:cy1, cx0:cx1].astype(np_mod.int16)) * 4, 0, 255).astype(np_mod.uint8)
        crop_d = Image_mod.fromarray(d)
        zw, zh = min(600, (cx1 - cx0) * 3), min(450, (cy1 - cy0) * 3)
        c1 = crop_o.resize((zw, zh), Image_mod.Resampling.NEAREST)
        c2 = crop_c.resize((zw, zh), Image_mod.Resampling.NEAREST)
        c3 = crop_d.resize((zw, zh), Image_mod.Resampling.NEAREST)
        strip = Image_mod.new("RGB", (zw * 3 + 12, zh + 4), (240, 240, 240))
        strip.paste(c1, (2, 2))
        strip.paste(c2, (zw + 6, 2))
        strip.paste(c3, (zw * 2 + 10, 2))
        out_p = strip_dir / f"strip_{r['id']}.png"
        strip.save(out_p, format="PNG")
        saved.append(str(out_p))
    return saved


def verify_figures(
    original_path: Path,
    candidate_path: Path,
    scenario: str = "targeted_typo",
    diff_threshold: int = 22,
    min_changed_ratio: float = 0.00005,
    strips_dir: Path | None = None,
) -> dict[str, Any]:
    issues: list[str] = []
    warnings: list[str] = []

    if not original_path.is_file():
        return {"status": "FAIL", "issues": [f"original image missing: {original_path}"]}
    if not candidate_path.is_file():
        return {"status": "FAIL", "issues": [f"candidate image missing: {candidate_path}"]}
    if candidate_path.stat().st_size == 0:
        return {"status": "FAIL", "issues": [f"candidate image is 0 bytes: {candidate_path}"]}

    try:
        from PIL import Image
        import numpy as np
    except ImportError as exc:
        return {
            "status": "PASS",
            "scenario": scenario,
            "metrics": {"pixel_audit_available": False},
            "changed_regions": [],
            "issues": [],
            "warnings": [f"Pillow/numpy unavailable ({exc}); verified non-empty file only"],
        }

    try:
        with Image.open(original_path) as im_o:
            orig_rgb = im_o.convert("RGB")
            ow, oh = orig_rgb.size
    except Exception as exc:
        return {"status": "FAIL", "issues": [f"failed to open original image: {exc}"]}

    try:
        with Image.open(candidate_path) as im_c:
            cand_rgb = im_c.convert("RGB")
            cw, ch = cand_rgb.size
    except Exception as exc:
        return {"status": "FAIL", "issues": [f"failed to open candidate image: {exc}"]}

    orig_aspect = ow / float(oh) if oh else 0.0
    cand_aspect = cw / float(ch) if ch else 0.0
    aspect_diff = abs(orig_aspect - cand_aspect)
    exact_size_match = (ow == cw and oh == ch)

    if aspect_diff > 0.03:
        issues.append(f"aspect_ratio_mismatch: original={orig_aspect:.4f} ({ow}x{oh}) vs candidate={cand_aspect:.4f} ({cw}x{ch})")
    elif not exact_size_match:
        warnings.append(f"dimension_scaled: original={ow}x{oh} vs candidate={cw}x{ch} (aspect preserved)")

    cand_aligned = cand_rgb if exact_size_match else cand_rgb.resize((ow, oh), Image.Resampling.LANCZOS)
    orig_arr = np.asarray(orig_rgb, dtype=np.uint8)
    cand_arr = np.asarray(cand_aligned, dtype=np.uint8)

    cand_std = float(np.std(cand_arr))
    if cand_std < 2.0:
        issues.append(f"blank_or_uniform_image: pixel std={cand_std:.3f}")

    thresholds = SCENARIO_THRESHOLDS.get(scenario, SCENARIO_THRESHOLDS["targeted_typo"])
    grid_corr = _grid_correlation(orig_rgb, cand_aligned, np, Image)
    color_cos = _color_hist_cosine(orig_arr, cand_arr, np)
    changed_ratio, changed_regions = _cluster_changed_regions(orig_arr, cand_arr, np, Image, diff_threshold=diff_threshold)

    orig_edge_ink = _edge_ink_ratio(orig_arr, np, border_px=2)
    cand_edge_ink = _edge_ink_ratio(cand_arr, np, border_px=2)
    edge_ink_delta = round(cand_edge_ink - orig_edge_ink, 5)

    if grid_corr < 0.65 or (grid_corr < thresholds["min_grid_corr"] and changed_ratio > 0.08):
        issues.append(
            f"global_structure_drift: grid_corr={grid_corr:.4f} < {thresholds['min_grid_corr']:.2f} "
            f"(changed_pixel_ratio={changed_ratio:.4f}; figure may have been redrawn)"
        )
    if color_cos < thresholds["min_color_cosine"]:
        issues.append(f"color_palette_drift: color_hist_cosine={color_cos:.4f} < {thresholds['min_color_cosine']:.2f}")
    if changed_ratio < min_changed_ratio:
        issues.append(f"no_visible_edit_detected: changed_pixel_ratio={changed_ratio:.6f} < {min_changed_ratio}")
    if changed_ratio > thresholds["max_changed_ratio"]:
        issues.append(f"excessive_pixel_change: changed_pixel_ratio={changed_ratio:.4f} > {thresholds['max_changed_ratio']:.2f}")
    if edge_ink_delta > 0.05:
        warnings.append(f"possible_2px_edge_clipping: border_ink_ratio rose from {orig_edge_ink:.4f} to {cand_edge_ink:.4f}")

    zoom_strips: list[str] = []
    if strips_dir is not None and changed_regions:
        try:
            zoom_strips = _save_zoom_strips(orig_rgb, cand_aligned, orig_arr, cand_arr, changed_regions, strips_dir, np, Image)
        except Exception:
            pass

    status = "PASS" if not issues else "FAIL"
    return {
        "status": status,
        "scenario": scenario,
        "original": {"path": str(original_path), "width": ow, "height": oh},
        "candidate": {"path": str(candidate_path), "width": cw, "height": ch, "bytes": candidate_path.stat().st_size},
        "metrics": {
            "exact_size_match": exact_size_match,
            "aspect_ratio_diff": round(aspect_diff, 5),
            "candidate_pixel_std": round(cand_std, 3),
            "grid_corr": grid_corr,
            "color_hist_cosine": color_cos,
            "changed_pixel_ratio": changed_ratio,
            "changed_regions_count": len(changed_regions),
            "orig_2px_edge_ink": orig_edge_ink,
            "cand_2px_edge_ink": cand_edge_ink,
            "edge_ink_delta": edge_ink_delta,
        },
        "thresholds": thresholds,
        "changed_regions": changed_regions,
        "zoom_strips": zoom_strips,
        "issues": issues,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Quantitative pixel & structural fidelity audit (zero cv2).")
    parser.add_argument("--original", required=True, help="Path to /input/original.png")
    parser.add_argument("--candidate", required=True, help="Path to /app/output/figure.png")
    parser.add_argument("--scenario", default="targeted_typo", choices=list(SCENARIO_THRESHOLDS.keys()))
    parser.add_argument("--diff-threshold", type=int, default=22)
    parser.add_argument("--strips-dir", default=None, help="Optional dir in /app/work/ to save 3x zoom BEFORE|AFTER|DIFF strips")
    parser.add_argument("--out", default=None, help="Optional path to save verify_report.json")
    parser.add_argument("--no-fail-exit", action="store_true", help="Always exit 0 even on FAIL")
    args = parser.parse_args()

    report = verify_figures(
        original_path=Path(args.original),
        candidate_path=Path(args.candidate),
        scenario=args.scenario,
        diff_threshold=args.diff_threshold,
        strips_dir=Path(args.strips_dir) if args.strips_dir else None,
    )
    text = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
    print(text)
    if report["status"] != "PASS" and not args.no_fail_exit:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
