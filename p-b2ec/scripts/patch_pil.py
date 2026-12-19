#!/usr/bin/env python3
"""Step 3 fallback / surgical single-defect touch-up: deterministic local PIL label patcher.

Zero cv2; optional PIL/numpy guarded so --help works in any environment.
Supports adaptive ring-median background sampling, auto foreground contrast text sampling,
CJK/Latin font auto-discovery, atomic scientific-unit wrapping, auto font fitting, and clean deletion.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import glob
import json
import os
import re
from pathlib import Path
from typing import Any

ATOMIC_TOKEN_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:°C|℃|%|μm|um|nm|mm|cm|mL|μL|uL|mg/mL|μg/mL|mM|μM|nM|kDa|Hz|kHz|MHz|ms|min|h|s)"
    r"|[pP]\s*[<≤>≥=]\s*0\.\d+"
    r"|[nN]\s*=\s*\d+"
)


def _contains_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f" for ch in text)


def _find_font_path(needs_cjk: bool, preferred: str | None = None) -> str | None:
    if preferred and os.path.isfile(preferred):
        return preferred
    search_dirs = [
        "/usr/share/fonts",
        "/usr/local/share/fonts",
        os.path.expanduser("~/.fonts"),
        "C:/Windows/Fonts",
    ]
    cjk_priority = (
        "notosanscjk", "sourcehansans", "msyh.ttc", "msyhbd.ttc", "simhei.ttf",
        "wqy-zenhei", "wqy-microhei", "droidsansfallback", "simsun.ttc", "pingfang",
    )
    latin_priority = (
        "dejavusans.ttf", "arial.ttf", "liberationsans-regular.ttf",
        "calibri.ttf", "helvetica", "freesans.ttf", "roboto-regular.ttf",
    )
    priorities = cjk_priority if needs_cjk else latin_priority
    found: list[str] = []
    for base in search_dirs:
        if not os.path.isdir(base):
            continue
        for ext in ("*.ttf", "*.otf", "*.ttc"):
            found.extend(glob.glob(os.path.join(base, "**", ext), recursive=True))

    lower_map = [(os.path.basename(p).lower(), p) for p in found]
    for pat in priorities:
        for lname, full in lower_map:
            if pat in lname:
                return full
    if needs_cjk:
        for lname, full in lower_map:
            if any(k in lname for k in ("cjk", "noto", "han", "yahei", "hei", "song", "wqy")):
                return full
    for lname, full in lower_map:
        if any(k in lname for k in ("sans", "arial", "dejavu", "liberation")):
            return full
    return found[0] if found else None


def _tokenize_atomic(text: str) -> list[str]:
    """Split text into wrapping units without breaking atomic scientific tokens."""
    protected = ATOMIC_TOKEN_RE.sub(lambda m: m.group(0).replace(" ", "\u00a0"), text)
    if _contains_cjk(protected):
        tokens: list[str] = []
        buf = ""
        for ch in protected:
            if "\u4e00" <= ch <= "\u9fff" or ch in "，。；：！？（）【】、":
                if buf:
                    tokens.append(buf)
                    buf = ""
                tokens.append(ch)
            elif ch == " ":
                if buf:
                    tokens.append(buf)
                    buf = ""
                tokens.append(" ")
            else:
                buf += ch
        if buf:
            tokens.append(buf)
        return [t.replace("\u00a0", " ") for t in tokens]
    return [t.replace("\u00a0", " ") for t in protected.split(" ") if t]


def _wrap_text(draw, text: str, font, max_w: int, is_cjk: bool) -> list[str]:
    lines: list[str] = []
    for raw_line in text.splitlines():
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        tokens = _tokenize_atomic(raw_line)
        cur = ""
        sep = "" if is_cjk else " "
        for tok in tokens:
            cand = (cur + (sep if cur and tok != " " else "") + tok).strip() if not is_cjk else (cur + tok)
            bb = draw.textbbox((0, 0), cand, font=font)
            if (bb[2] - bb[0]) <= max_w or not cur:
                cur = cand
            else:
                lines.append(cur.strip())
                cur = tok.strip() if not is_cjk else tok
        if cur.strip():
            lines.append(cur.strip())
    return lines or [text]


def _parse_hex_rgb(val: str) -> tuple[int, int, int] | None:
    s = val.strip().lstrip("#")
    if len(s) == 6 and all(c in "0123456789abcdefABCDEF" for c in s):
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    return None


def apply_patches(input_path: Path, output_path: Path, patches: list[dict[str, Any]]) -> dict[str, Any]:
    try:
        from PIL import Image, ImageDraw, ImageFont
        import numpy as np
    except ImportError as exc:
        raise RuntimeError(f"Pillow and numpy are required for patch_pil.py: {exc}") from exc

    with Image.open(input_path) as im:
        rgb = im.convert("RGB")
    arr = np.asarray(rgb, dtype=np.uint8)
    h, w = arr.shape[:2]
    draw = ImageDraw.Draw(rgb)

    applied: list[dict[str, Any]] = []
    for idx, p in enumerate(patches, start=1):
        pid = str(p.get("id", f"P{idx:02d}"))
        action = str(p.get("action", "replace")).strip().lower()
        bbox = [int(v) for v in p["bbox"]]
        x0, y0, x1, y1 = max(0, bbox[0]), max(0, bbox[1]), min(w, bbox[2]), min(h, bbox[3])
        if x1 <= x0 or y1 <= y0:
            raise ValueError(f"{pid}: invalid bbox {bbox}")

        # Sample ring median background around bbox
        bg_rgb = _parse_hex_rgb(str(p.get("bg_hex", ""))) if p.get("bg_hex") else None
        if bg_rgb is None:
            pad = 3
            strips = []
            if y0 - pad >= 0:
                strips.append(arr[max(0, y0 - pad):y0, x0:x1].reshape(-1, 3))
            if y1 + pad <= h:
                strips.append(arr[y1:min(h, y1 + pad), x0:x1].reshape(-1, 3))
            if x0 - pad >= 0:
                strips.append(arr[y0:y1, max(0, x0 - pad):x0].reshape(-1, 3))
            if x1 + pad <= w:
                strips.append(arr[y0:y1, x1:min(w, x1 + pad)].reshape(-1, 3))
            ring = np.concatenate([s for s in strips if s.size > 0], axis=0) if strips else arr[y0:y1, x0:x1].reshape(-1, 3)
            med = np.median(ring, axis=0)
            bg_rgb = (int(round(float(med[0]))), int(round(float(med[1]))), int(round(float(med[2]))))

        # Sample foreground ink color before erasing
        fg_rgb = _parse_hex_rgb(str(p.get("fg_hex", ""))) if p.get("fg_hex") else None
        if fg_rgb is None:
            region = arr[y0:y1, x0:x1].reshape(-1, 3).astype(np.float32)
            bg_v = np.array(bg_rgb, dtype=np.float32)
            dist = np.linalg.norm(region - bg_v, axis=1)
            mask = dist > max(35.0, float(np.percentile(dist, 85))) if region.size else np.array([])
            if region.size and bool(np.any(mask)):
                fmed = np.median(region[mask], axis=0)
                fg_rgb = (int(round(float(fmed[0]))), int(round(float(fmed[1]))), int(round(float(fmed[2]))))
            else:
                lum = 0.299 * bg_rgb[0] + 0.587 * bg_rgb[1] + 0.114 * bg_rgb[2]
                fg_rgb = (20, 20, 20) if lum > 128 else (245, 245, 245)

        # Clean background fill
        draw.rectangle([x0, y0, x1 - 1, y1 - 1], fill=bg_rgb)
        text = str(p.get("text", "")).strip()
        if action == "delete" or not text:
            applied.append({"id": pid, "action": "delete", "bbox": [x0, y0, x1, y1], "bg_rgb": list(bg_rgb)})
            continue

        needs_cjk = _contains_cjk(text)
        font_path = _find_font_path(needs_cjk, p.get("font_path"))
        bw = max(8, x1 - x0 - 4)
        bh = max(8, y1 - y0 - 2)
        align = str(p.get("align", "center")).lower()

        best_font = None
        best_lines = [text]
        best_size = max(10, int(p.get("font_size") or min(bh, 48)))
        for sz in range(best_size, 7, -1):
            try:
                fnt = ImageFont.truetype(font_path, size=sz) if font_path else ImageFont.load_default()
            except Exception:
                fnt = ImageFont.load_default()
            lines = _wrap_text(draw, text, fnt, bw, needs_cjk)
            widths = [draw.textbbox((0, 0), ln, font=fnt)[2] - draw.textbbox((0, 0), ln, font=fnt)[0] for ln in lines]
            heights = [draw.textbbox((0, 0), ln, font=fnt)[3] - draw.textbbox((0, 0), ln, font=fnt)[1] for ln in lines]
            line_gap = max(2, int(round(sz * 0.2)))
            tot_h = sum(heights) + line_gap * max(0, len(lines) - 1)
            best_font, best_lines, best_size = fnt, lines, sz
            if (max(widths) <= bw and tot_h <= bh) or font_path is None:
                break

        heights = [draw.textbbox((0, 0), ln, font=best_font)[3] - draw.textbbox((0, 0), ln, font=best_font)[1] for ln in best_lines]
        line_gap = max(2, int(round(best_size * 0.2)))
        tot_h = sum(heights) + line_gap * max(0, len(best_lines) - 1)
        cy = y0 + max(0, (y1 - y0 - tot_h) // 2)
        for ln, lh in zip(best_lines, heights):
            bb = draw.textbbox((0, 0), ln, font=best_font)
            lw = bb[2] - bb[0]
            if align == "left":
                cx = x0 + 2
            elif align == "right":
                cx = max(x0 + 2, x1 - 2 - lw)
            else:
                cx = x0 + max(0, (x1 - x0 - lw) // 2)
            draw.text((cx - bb[0], cy - bb[1]), ln, fill=fg_rgb, font=best_font)
            cy += lh + line_gap

        applied.append({
            "id": pid,
            "action": action,
            "bbox": [x0, y0, x1, y1],
            "text": text,
            "lines": best_lines,
            "font_size": best_size,
            "font_path": font_path,
            "bg_rgb": list(bg_rgb),
            "fg_rgb": list(fg_rgb),
        })

    output_path.parent.mkdir(parents=True, exist_ok=True)
    rgb.save(output_path, format="PNG")
    return {"status": "OK", "input": str(input_path), "output": str(output_path), "patches_applied": applied}


def main() -> int:
    parser = argparse.ArgumentParser(description="Deterministic local PIL label patcher (fallback or surgical touch-up).")
    parser.add_argument("--input", required=True, help="Source image (original.png or already-edited figure.png)")
    parser.add_argument("--output", required=True, help="Output PNG path")
    parser.add_argument("--patches-json", required=True, help="JSON list or {'patches': [...]} of patch objects")
    args = parser.parse_args()

    raw = json.loads(Path(args.patches_json).read_text(encoding="utf-8-sig"))
    patches = raw["patches"] if isinstance(raw, dict) and isinstance(raw.get("patches"), list) else raw
    res = apply_patches(Path(args.input), Path(args.output), patches)
    print(json.dumps(res, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
