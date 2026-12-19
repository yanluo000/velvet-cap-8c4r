"""Pure-stdlib read-only probes, heterogeneous contract extraction & typography pre-budgeting."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import contextlib
import csv
import importlib.util
import json
import os
import re
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

SCHEMA_META_KEYS = {
    "$schema", "$id", "$defs", "definitions", "type", "properties", "required",
    "additionalProperties", "items", "description", "title", "enum", "default",
    "allOf", "anyOf", "oneOf", "$ref", "examples", "format", "minItems", "maxItems",
}
IMG_OUT_CANDIDATES = (
    "figure", "output_image", "updated_image", "output_images", "image_path",
    "images", "edited_image", "edited_figure_path", "revised_image", "figure_path",
    "output_figure", "final_image", "result_image", "artifacts",
)
LABEL_CHECK_CANDIDATES = (
    "label_checks", "labels_check", "label_verification", "label_audit_table",
    "audit_table", "label_results", "text_checks", "checks", "labels", "verification",
)
IMG_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".svg", ".pdf", ".bmp", ".tif", ".tiff")
RASTER_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif")

NUM_UNIT_RE = re.compile(
    r"(?<!\d)\d+(?:\.\d+)?(?:\s*[×x]\s*10[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+)?"
    r"(?:\s*(?:mg/mL|μg/mL|µg/mL|cm⁻²|cm\^-2|m²|m\^2|L⁻¹|L\^-1|s⁻¹|s\^-1|"
    r"kHz|MHz|GHz|keV|MeV|kPa|MPa|GPa|mmol|µM|μM|mM|nM|pM|µm|μm|ms|min|"
    r"Hz|eV|mV|mA|mW|MW|kW|Pa|mol|kg|mg|µg|μg|mL|µL|μL|℃|°C|%|‰|Ω|nm|s|h|V|A|K|g|L|W))?"
    r"(?![A-Za-z0-9])"
)
STAT_P_RE = re.compile(r"(?i)(?<![A-Za-z0-9])p\s*[<≤=>]\s*\d+(?:\.\d+)?")
STAT_N_RE = re.compile(r"(?i)(?<![A-Za-z0-9])n\s*=\s*\d+")
STAT_R2_RE = re.compile(r"(?i)(?<![A-Za-z0-9])r(?:²|\^2)\s*=\s*\d+(?:\.\d+)?")
PAREN_COND_RE = re.compile(r"[\(（]([^()（）]{1,72})[\)）]")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
LATIN_RE = re.compile(r"[A-Za-z]")

LATEX_HINTS: list[tuple[str, str]] = [
    (r"\Delta", "Δ"), (r"\alpha", "α"), (r"\beta", "β"), (r"\gamma", "γ"),
    (r"\lambda", "λ"), (r"\sigma", "σ"), (r"\mu", "µ"), (r"\um", "µm"),
    (r"\uM", "µM"), (r"\pm", "±"), (r"\times", "×"), (r"\leq", "≤"),
    (r"\geq", "≥"), (r"\approx", "≈"), (r"\Omega", "Ω"),
    (r"^{\circ}C", "℃"), (r"^\circ C", "℃"), ("CO_2", "CO₂"), ("H_2O", "H₂O"),
    ("Fe_2O_3", "Fe₂O₃"), ("TiO_2", "TiO₂"), ("cm^{-2}", "cm⁻²"), ("cm^-2", "cm⁻²"),
    ("L^{-1}", "L⁻¹"), ("L^-1", "L⁻¹"), ("m^2", "m²"), ("^{-1}", "⁻¹"), ("^-1", "⁻¹"),
    ("^2", "²"), ("^3", "³"),
]
CORE_SYMBOLS = set("%‰℃°µμ±×Ω≤≥≈Δαβγλσ⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻₀₁₂₃₄₅₆₇₈₉")

ATOMIC_UNIT_RE = re.compile(
    r"(\d+(?:\.\d+)?(?:\s*[×x]\s*10[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+)?(?:[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+)?)\s+"
    r"(mg/mL|μg/mL|µg/mL|cm⁻²|cm\^-2|m²|m\^2|L⁻¹|s⁻¹|kPa|MPa|GPa|kHz|MHz|keV|MeV|"
    r"mmol|µM|μM|mM|nM|µm|μm|ms|min|mL|µL|μL|Pa|Hz|eV|mol|mW|MW|℃|°C|%|‰|Ω|nm|s|h|V|A|K|g|L|W)"
)
ATOMIC_STAT_RE = re.compile(r"(?i)\b([pn]|r²|r\^2)\s*([<≤=>])\s*(\d+(?:\.\d+)?)")


def is_img_field_name(k: str) -> bool:
    kl = k.lower()
    return (
        not any(x in kl for x in ("label", "check", "audit", "verif", "table", "input", "source"))
        and any(x in kl for x in ("image", "figure", "fig", "img", "artifact", "path"))
    )


def is_check_field_name(k: str) -> bool:
    return any(x in k.lower() for x in ("label", "check", "audit", "verif", "table"))


def is_literal_secret_kv(key: str, val: str) -> bool:
    """Redact only raw hardcoded credential values while preserving api_key_env / ${VAR} pointers."""
    kl = key.strip().lower()
    vs = val.strip().strip("'\"")
    if kl.endswith(("_env", "_var", "_name")):
        return False
    if not any(tok in kl for tok in ("api_key", "apikey", "token", "secret", "password", "passwd")):
        return False
    if not vs or vs.startswith(("$", "${", "<", "YOUR_", "REPLACE_")) or re.fullmatch(r"[A-Z][A-Z0-9_]{2,}", vs):
        return False
    return len(vs) >= 8


def resolve_io_paths(input_arg: str, output_arg: str, work_arg: str) -> tuple[Path, Path, Path, Path, Path]:
    inp, outp = Path(input_arg), Path(output_arg)
    in_dir, case_j = (inp.parent, inp) if (inp.is_file() or inp.suffix.lower() == ".json") else (inp, inp / "case.json")
    out_dir, res_j = (outp.parent, outp) if (outp.is_file() or outp.suffix.lower() == ".json") else (outp, outp / "result.json")
    return in_dir, case_j, out_dir, res_j, Path(work_arg)


def resolve_input_ref(ref: str, input_dir: Path) -> Path:
    p = Path(ref)
    if p.is_absolute():
        return p
    return (input_dir / p) if ((input_dir / p).exists() or not (Path.cwd() / p).exists()) else (Path.cwd() / p)


def resolve_output_ref(ref: str, out_dir: Path, work_dir: Path) -> Path:
    p = Path(ref)
    if p.is_absolute():
        return p
    for base in (out_dir, out_dir.parent, work_dir, Path.cwd()):
        if (base / p).exists():
            return base / p
    return out_dir / p


def load_json_safe(path: Path) -> tuple[Any, str | None]:
    if not path.exists():
        return None, f"missing file: {path}"
    try:
        return json.loads(path.read_text(encoding="utf-8-sig")), None
    except Exception as exc:
        return None, f"invalid json ({path}): {exc}"


def discover_aux_inputs(input_dir: Path) -> list[dict[str, Any]]:
    """List read-only auxiliary input files (terms.json, font_rules.json, capability_scope.json, task.md)."""
    if not input_dir.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for p in sorted(input_dir.iterdir()):
        if not p.is_file() or p.name == "case.json":
            continue
        if p.suffix.lower() in (".json", ".md", ".csv", ".tsv", ".txt", ".yaml", ".yml"):
            out.append({"name": p.name, "path": str(p), "size_bytes": p.stat().st_size})
    return out


def extract_case_id(case_data: Any) -> tuple[str, bool]:
    if not isinstance(case_data, dict):
        return "unknown", True
    for obj in [case_data] + [case_data[k] for k in ("meta", "case", "task", "metadata") if isinstance(case_data.get(k), dict)]:
        for k in ("case_id", "id", "task_id"):
            if isinstance(obj.get(k), str) and obj[k].strip():
                return obj[k].strip(), False
    return "unknown", True


def detect_target_language(case_data: Any, cap_scope: Any, task_md: str) -> tuple[str, str]:
    raw_vals: list[str] = []
    sources: list[dict[str, Any]] = []
    if isinstance(cap_scope, dict):
        sources.append(cap_scope)
    if isinstance(case_data, dict):
        sources.append(case_data)
        for subk in ("requirements", "constraints", "config", "meta", "capability_scope"):
            if isinstance(case_data.get(subk), dict):
                sources.append(case_data[subk])
    for obj in sources:
        for k in ("requested_language_mode", "target_language", "output_language", "language_mode", "language", "lang"):
            v = obj.get(k)
            if isinstance(v, str) and v.strip():
                raw_vals.append(v.strip())
    joined = " | ".join(raw_vals)
    low, tlow = joined.lower(), task_md.lower()
    if any(x in low for x in ("bilingual", "zh-en", "zh_en", "zh+en", "en+zh", "中英", "双语")):
        return "bilingual", joined or "bilingual"
    if low in ("en", "english", "en-us", "en_us", "en_only") or "english only" in low or "keep english" in low:
        return "en", joined
    if low in ("zh", "zh-cn", "zh_cn", "chinese", "cn", "zh_only") or "chinese only" in low:
        return "zh", joined
    if re.search(r"(中英双语|双语版本|bilingual)", tlow):
        return "bilingual", "task.md:bilingual"
    if re.search(r"(保持英文|英文版本|仅英文|保留英文|english only|keep english|in english)", tlow):
        return "en", "task.md:en_directive"
    if re.search(r"(改译为中文|转为中文|中文版本|仅中文|输出中文|chinese only|in chinese)", tlow):
        return "zh", "task.md:zh_directive"
    return "unspecified", joined or "none"


def _is_schema_node(v: Any) -> bool:
    return isinstance(v, dict) and (
        isinstance(v.get("properties"), dict)
        or isinstance(v.get("required"), list)
        or isinstance(v.get("allOf"), list)
        or isinstance(v.get("$defs"), dict)
        or isinstance(v.get("definitions"), dict)
    )


def _merge_schema(node: dict[str, Any], defs: dict[str, Any], depth: int = 0) -> tuple[dict[str, Any], list[str]]:
    if depth > 3 or not isinstance(node, dict):
        return {}, []
    ref = node.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/") and len(ref[2:].split("/")) == 2:
        sec, name = ref[2:].split("/")
        if sec in ("$defs", "definitions") and isinstance(defs.get(name), dict):
            node = defs[name]
    props = dict(node.get("properties", {})) if isinstance(node.get("properties"), dict) else {}
    raw_reqs = node.get("required")
    reqs = [str(r) for r in raw_reqs if isinstance(r, str)] if isinstance(raw_reqs, list) else []
    for sub in node.get("allOf", []) if isinstance(node.get("allOf"), list) else []:
        if isinstance(sub, dict):
            sp, sr = _merge_schema(sub, defs, depth + 1)
            props.update(sp)
            reqs.extend(r for r in sr if r not in reqs)
    return props, reqs


def extract_output_contract(case_data: Any) -> dict[str, Any]:
    raw = next(
        (case_data[k] for k in ("output_contract", "contract", "output_schema", "expected_output", "schema")
         if isinstance(case_data, dict) and case_data.get(k) is not None),
        None,
    )
    req: list[str] = []
    opt: list[str] = []
    all_f: dict[str, str] = {}
    req_path_files: dict[str, str] = {}
    mode = "fallback_default"

    if isinstance(raw, list):
        mode = "field_list"
        req = [x for x in dict.fromkeys(raw) if isinstance(x, str) and x not in SCHEMA_META_KEYS]
        all_f = {k: "field" for k in req}
    elif isinstance(raw, dict):
        defs = {
            k: v
            for sd in [raw] + [x for x in raw.values() if isinstance(x, dict)]
            for dk in ("$defs", "definitions")
            if isinstance(sd.get(dk), dict)
            for k, v in sd[dk].items()
        }
        if _is_schema_node(raw) or any(k in raw for k in ("$schema", "$ref")) or any(_is_schema_node(v) for v in raw.values()):
            mode = "json_schema"
            props, reqs = _merge_schema(raw, defs)
            if not props and not reqs:
                for v in raw.values():
                    if _is_schema_node(v):
                        props, reqs = _merge_schema(v, defs)
                        break
            req = list(dict.fromkeys(reqs))
            for k, v in props.items():
                if k in SCHEMA_META_KEYS:
                    continue
                t = v.get("type", "any") if isinstance(v, dict) else "any"
                d = str(v.get("description", ""))[:60] if isinstance(v, dict) else ""
                all_f[k] = f"{t}: {d}".strip(": ")
                if k not in req:
                    opt.append(k)
            if not req and props:
                req, opt = [k for k in props if k not in SCHEMA_META_KEYS], []
        else:
            mode = "kv_dict"
            for k, v in raw.items():
                if k in SCHEMA_META_KEYS:
                    continue
                all_f[k] = type(v).__name__
                is_opt = isinstance(v, dict) and v.get("required") is False
                (opt if is_opt else req).append(k)
                if isinstance(v, dict) and not is_opt and v.get("type") == "path" and isinstance(v.get("value"), str) and v["value"].strip():
                    req_path_files[k] = v["value"].strip()

    if not req and not opt:
        mode = "fallback_default"
        req = ["case_id", "status", "output_image", "label_checks"]
        opt = ["uncertainty", "notes"]
        all_f = {k: "default" for k in req + opt}

    all_keys = list(all_f.keys()) or (req + opt)
    img_f = next((c for c in IMG_OUT_CANDIDATES if c in all_keys), None) or next((k for k in all_keys if is_img_field_name(k)), "output_image")
    chk_f = next((c for c in LABEL_CHECK_CANDIDATES if c in all_keys), None) or next((k for k in all_keys if is_check_field_name(k)), "label_checks")
    return {
        "mode": mode,
        "required_fields": req,
        "optional_fields": opt,
        "all_fields": all_f,
        "required_path_files": req_path_files,
        "image_output_field": img_f,
        "label_check_field": chk_f,
    }


def _norm_label_item(item: dict[str, Any], idx: int, target_lang: str) -> dict[str, Any]:
    lid = str(item.get("label_id") or item.get("id") or f"L{idx:02d}")
    src = str(item.get("source_text") or item.get("source") or item.get("old") or item.get("original") or item.get("wrong") or "").strip()
    zh = item.get("zh_text") or item.get("zh") or item.get("chinese")
    en = item.get("en_text") or item.get("en") or item.get("english")
    zh_s = str(zh).strip() if isinstance(zh, str) and zh.strip() else None
    en_s = str(en).strip() if isinstance(en, str) and en.strip() else None
    tgt = item.get("target_text") or item.get("target") or item.get("new") or item.get("corrected") or item.get("replacement")
    tgt_s = str(tgt).strip() if isinstance(tgt, str) and tgt.strip() else ""
    if not src and (en_s or zh_s):
        src = en_s if (target_lang == "zh" and en_s) else (zh_s if (target_lang == "en" and zh_s) else (en_s or zh_s or ""))
    if not tgt_s:
        if target_lang == "bilingual" and zh_s and en_s:
            tgt_s = f"{zh_s}\n{en_s}"
        elif target_lang == "zh" and zh_s:
            tgt_s = zh_s
        elif target_lang == "en" and en_s:
            tgt_s = en_s
        else:
            tgt_s = zh_s or en_s or ""
    occ = item.get("occurrence_index")
    return {
        "label_id": lid,
        "source_text": src,
        "target_text": tgt_s,
        "zh_text": zh_s,
        "en_text": en_s,
        "expected_language": str(item.get("expected_language") or item.get("language") or target_lang),
        "location_hint": str(item.get("location_hint") or item.get("location") or item.get("region") or ""),
        "panel": str(item["panel"]) if item.get("panel") is not None else None,
        "occurrence_index": int(occ) if isinstance(occ, int) else None,
        "max_width_hint": float(item["max_width_hint"]) if isinstance(item.get("max_width_hint"), (int, float)) else None,
    }


def _parse_md_tables(task_md: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    lines, i = task_md.splitlines(), 0
    while i < len(lines) - 1:
        if "|" in lines[i] and "|" in lines[i + 1] and re.match(r"^\s*\|?[\s:\-|]+\|?\s*$", lines[i + 1]):
            headers = [h.strip().lower() for h in lines[i].strip().strip("|").split("|")]
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                d: dict[str, Any] = {}
                for h, val in zip(headers, [c.strip() for c in lines[i].strip().strip("|").split("|")]):
                    if any(k in h for k in ("source", "old", "原", "错")):
                        d["source_text"] = val
                    elif any(k in h for k in ("target", "new", "正", "修正", "替换")):
                        d["target_text"] = val
                    elif any(k in h for k in ("zh", "中文")):
                        d["zh_text"] = val
                    elif any(k in h for k in ("en", "英文")):
                        d["en_text"] = val
                    elif "panel" in h or "子图" in h:
                        d["panel"] = val
                    elif "loc" in h or "位置" in h:
                        d["location_hint"] = val
                if d:
                    rows.append(d)
                i += 1
            continue
        i += 1
    return rows


def extract_label_tasks(case_data: Any, input_dir: Path, task_md: str, target_lang: str) -> list[dict[str, Any]]:
    """Extract explicit label tasks declared in case.json or task.md tables (never force-parse unknown aux files)."""
    raw: list[dict[str, Any]] = []
    if isinstance(case_data, dict):
        for k in (
            "labels", "label_pairs", "replacements", "bilingual_table", "corrections",
            "targets", "glossary", "label_tasks", "edits", "text_replacements",
            "glossary_file", "labels_file",
        ):
            val = case_data.get(k)
            if isinstance(val, list):
                raw.extend(x for x in val if isinstance(x, dict))
            elif isinstance(val, dict):
                raw.extend({"source_text": sk, **(sv if isinstance(sv, dict) else {"target_text": str(sv)})} for sk, sv in val.items())
            elif isinstance(val, str) and val.strip():
                ext_p = resolve_input_ref(val.strip(), input_dir)
                if ext_p.exists() and ext_p.suffix.lower() == ".json":
                    jd, _ = load_json_safe(ext_p)
                    if isinstance(jd, list):
                        raw.extend(x for x in jd if isinstance(x, dict))
                    elif isinstance(jd, dict):
                        raw.extend({"source_text": sk, **(sv if isinstance(sv, dict) else {"target_text": str(sv)})} for sk, sv in jd.items())
                elif ext_p.exists() and ext_p.suffix.lower() in (".csv", ".tsv"):
                    with ext_p.open("r", encoding="utf-8-sig", newline="") as fh:
                        raw.extend(
                            {k2.strip(): v2 for k2, v2 in row.items() if k2}
                            for row in csv.DictReader(fh, delimiter="\t" if ext_p.suffix.lower() == ".tsv" else ",")
                        )
    if not raw and task_md:
        raw = _parse_md_tables(task_md)
    return [_norm_label_item(it, idx + 1, target_lang) for idx, it in enumerate(raw)]


def extract_source_figure_paths(case_data: Any, input_dir: Path, task_md: str) -> list[Path]:
    cands: list[str] = []
    if isinstance(case_data, dict):
        for k in ("input_image", "source_image", "figure", "image", "figures", "images", "input_images", "files"):
            v = case_data.get(k)
            if isinstance(v, str) and v.strip():
                cands.append(v.strip())
            elif isinstance(v, list):
                cands.extend(str(x).strip() for x in v if isinstance(x, str) and x.strip())
            elif isinstance(v, dict):
                cands.extend(str(sv).strip() for sv in v.values() if isinstance(sv, str) and sv.strip())
    paths = list(dict.fromkeys(p for p in (resolve_input_ref(c, input_dir) for c in cands) if p.suffix.lower() in IMG_EXTS))
    if not paths and input_dir.exists() and input_dir.is_dir():
        paths = [f for f in sorted(input_dir.iterdir()) if f.is_file() and f.suffix.lower() in IMG_EXTS]
    return paths


def _probe_raster_header(data: bytes, ext: str) -> tuple[bool, str, int | None, int | None]:
    if ext == ".png" and data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24 and data[12:16] == b"IHDR":
        w, h = struct.unpack(">II", data[16:24])
        return (w > 0 and h > 0), "png", w, h
    if ext in (".jpg", ".jpeg") and data.startswith(b"\xff\xd8\xff"):
        i = 2
        while i + 9 < len(data) and data[i] == 0xFF:
            m = data[i + 1]
            if m in (0xD8, 0xD9) or (0xD0 <= m <= 0xD7):
                i += 2
                continue
            slen = struct.unpack(">H", data[i + 2:i + 4])[0]
            if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC) and i + 9 <= len(data):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return (w > 0 and h > 0), "jpeg", w, h
            i += 2 + max(slen, 2)
        return True, "jpeg", None, None
    if ext == ".webp" and data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return True, "webp", None, None
    if ext == ".pdf" and data.startswith(b"%PDF-"):
        return True, "pdf", None, None
    return False, "unknown", None, None


def _parse_svg_dim(val: str | None) -> int | None:
    m = re.match(r"^\s*(\d+(?:\.\d+)?)", val) if val else None
    return int(round(float(m.group(1)))) if m else None


def probe_figure(path: Path, label_tasks: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    ext = path.suffix.lower()
    info: dict[str, Any] = {
        "path": str(path), "ext": ext, "size_bytes": 0, "width": None, "height": None,
        "aspect_ratio": None, "valid_header": False, "format_detected": "missing",
        "pil_error": None, "is_monochrome_suspect": False,
        "svg_editable_text_count": 0, "svg_has_target_matches": False, "svg_text_nodes": [],
    }
    if not path.exists() or not path.is_file():
        return info
    data = path.read_bytes()
    info["size_bytes"] = len(data)
    if not data:
        return info
    if ext == ".svg":
        try:
            root = ET.fromstring(data.decode("utf-8-sig", errors="strict"))
            if root.tag.split("}")[-1].lower() != "svg":
                return info
            info["valid_header"], info["format_detected"] = True, "svg"
            w, h = _parse_svg_dim(root.attrib.get("width")), _parse_svg_dim(root.attrib.get("height"))
            if (w is None or h is None) and root.attrib.get("viewBox"):
                vb = re.split(r"[\s,]+", root.attrib["viewBox"].strip())
                if len(vb) == 4:
                    w, h = w or _parse_svg_dim(vb[2]), h or _parse_svg_dim(vb[3])
            nodes = [
                {
                    "id": el.attrib.get("id", ""),
                    "text": "".join(el.itertext()).strip(),
                    "x": el.attrib.get("x"),
                    "y": el.attrib.get("y"),
                    "font_size": el.attrib.get("font-size"),
                    "font_family": el.attrib.get("font-family"),
                }
                for el in root.iter()
                if el.tag.split("}")[-1] == "text" and "".join(el.itertext()).strip()
            ]
            info.update({
                "width": w, "height": h,
                "aspect_ratio": round(w / h, 4) if w and h else None,
                "svg_text_nodes": nodes, "svg_editable_text_count": len(nodes),
            })
            if label_tasks and nodes:
                folded = fold_text(" ".join(n["text"] for n in nodes))
                info["svg_has_target_matches"] = any(
                    fold_text(t["source_text"]) in folded for t in label_tasks if t.get("source_text")
                )
        except Exception:
            info["valid_header"] = False
        return info

    valid, fmt, w, h = _probe_raster_header(data, ext)
    info.update({"valid_header": valid, "format_detected": fmt, "width": w, "height": h})
    if ext in RASTER_EXTS:
        try:
            with contextlib.redirect_stdout(sys.stderr):
                from PIL import Image
            with Image.open(path) as im:
                im.load()
                info["width"], info["height"] = im.size
                if im.size[0] >= 32 and im.size[1] >= 32 and all(mn == mx for mn, mx in im.convert("RGB").getextrema()):
                    info["is_monochrome_suspect"] = True
        except ImportError:
            pass
        except Exception as exc:
            info["pil_error"], info["valid_header"] = str(exc), False
    if info["width"] and info["height"]:
        info["aspect_ratio"] = round(info["width"] / info["height"], 4)
    return info


def fold_text(s: str) -> str:
    return re.sub(
        r"\s+", "",
        str(s or "").replace("\u03bc", "\u00b5").replace("\u2103", "°C")
        .replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-").replace("\u00a0", " "),
    )


def has_equiv_char_diff(a: str, b: str) -> bool:
    return a != b and fold_text(a) == fold_text(b) and any(c in a + b for c in ("\u03bc", "\u2103", "\u2212", "\u2013", "\u2014"))


def extract_num_units(s: str) -> list[str]:
    return [fold_text(m.group(0)) for m in NUM_UNIT_RE.finditer(s)]


def extract_core_symbols(s: str) -> list[str]:
    return sorted({c for c in fold_text(s) if c in CORE_SYMBOLS})


def extract_qualifiers(s: str) -> list[str]:
    return (
        [fold_text(m.group(0)) for m in STAT_P_RE.finditer(s)]
        + [fold_text(m.group(0)) for m in STAT_N_RE.finditer(s)]
        + [fold_text(m.group(0)) for m in STAT_R2_RE.finditer(s)]
        + [
            fold_text(m.group(1))
            for m in PAREN_COND_RE.finditer(s)
            if re.search(r"\d|vs|ctrl|control|对照|℃|°C|%|h|min|mg|µM|μM|wt%", m.group(1), re.I)
        ]
    )


def calc_equiv_width(text: str) -> float:
    return round(
        sum(
            0.30 if c.isspace() else (1.00 if ord(c) >= 0x2E80 else (0.72 if ("A" <= c <= "Z" or c in CORE_SYMBOLS) else 0.55))
            for c in text
        ),
        2,
    )


def atomic_wrap(text: str, tier: str) -> str:
    if "\n" in text or tier == "normal":
        return text
    m_bi = re.search(r"([\u4e00-\u9fff][^\n]*?)\s+([A-Za-z(])", text)
    if m_bi and CJK_RE.search(text) and LATIN_RE.search(text):
        return text[:m_bi.start(2)].rstrip() + "\n" + text[m_bi.start(2):].lstrip()
    prot = ATOMIC_UNIT_RE.sub(lambda m: f"{m.group(1)}\u00a0{m.group(2)}", text)
    prot = ATOMIC_STAT_RE.sub(lambda m: f"{m.group(1)}\u00a0{m.group(2)}\u00a0{m.group(3)}", prot)
    tokens = prot.split(" ")
    if len(tokens) <= 1:
        return text
    lines: list[str] = []
    cur, limit = "", max(calc_equiv_width(text) * 0.55, 10.0)
    for tok in tokens:
        cand = f"{cur} {tok}".strip() if cur else tok
        if cur and calc_equiv_width(cand) > limit:
            lines.append(cur.replace("\u00a0", " "))
            cur = tok
        else:
            cur = cand
    if cur:
        lines.append(cur.replace("\u00a0", " "))
    return "\n".join(lines)


def build_pre_budget(label_tasks: list[dict[str, Any]], target_lang: str) -> list[dict[str, Any]]:
    budgets: list[dict[str, Any]] = []
    for t in label_tasks:
        src, tgt = t.get("source_text", ""), t.get("target_text", "")
        ws, wt = calc_equiv_width(src), calc_equiv_width(tgt)
        ratio = round(wt / max(ws, 1.0), 3) if ws > 0 else 1.0
        is_bi = bool(CJK_RE.search(tgt) and LATIN_RE.search(tgt))
        if target_lang in ("zh", "en"):
            if ratio <= 1.25:
                tier, dir_ = "normal", "原位等宽替换，保持原字号与锚点，0% 删减科学限定语。"
            else:
                tier, dir_ = "wrap", "在原框内按 atomic_wrapped_text 断行并微缩字号（85%–90%），禁止劈裂数值与单位，不改原图拓扑。"
        else:
            if ratio <= 1.20 and not is_bi:
                tier, dir_ = "normal", "原位等宽替换，保持原字号与锚点，0% 删减科学限定语。"
            elif ratio <= 2.20:
                tier, dir_ = "wrap", "按 atomic_wrapped_text 断行并微缩字号（约 85%–90%），禁止劈裂数值与单位。"
            else:
                tier, dir_ = "callout_bilingual", "采用双行主副排版（副行约主行 80% 字号），向空白区外移并加细引导线，0% 删减科学限定语。"
        budgets.append({
            "label_id": t["label_id"],
            "equiv_width_source": ws,
            "equiv_width_target": wt,
            "width_ratio": ratio,
            "layout_tier": tier,
            "atomic_wrapped_text": atomic_wrap(tgt, tier),
            "latex_to_unicode_hints": [{"pattern": pat, "unicode": uni} for pat, uni in LATEX_HINTS if pat in tgt],
            "layout_directive": dir_,
        })
    return budgets


def parse_resources_yaml(path: Path | None) -> list[dict[str, Any]]:
    if not path or not path.exists():
        return []
    items: list[dict[str, Any]] = []
    cur: dict[str, Any] = {}
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        no_cmt = raw.split("#", 1)[0]
        s = no_cmt.strip()
        if not s:
            continue
        indent = len(no_cmt) - len(no_cmt.lstrip(" "))
        if s.startswith("- "):
            if any(v != "" for v in cur.values()):
                items.append(cur)
            cur = {}
            s = s[2:].strip()
        elif indent == 0 and s.endswith(":"):
            if any(v != "" for v in cur.values()):
                items.append(cur)
                cur = {}
            continue
        if ":" in s:
            k, v = s.split(":", 1)
            ks, vs = k.strip(), v.strip().strip("'\"")
            if not vs:
                if indent > 0:
                    cur.setdefault("section", ks)
                continue
            cur[ks] = "<REDACTED>" if is_literal_secret_kv(ks, vs) else vs
    if any(v != "" for v in cur.values()):
        items.append(cur)
    return items


def probe_environment(resources_path: Path | None) -> dict[str, Any]:
    declared = parse_resources_yaml(resources_path)
    img_kws = (
        "image", "img", "gen", "edit", "flux", "diffusion", "dall", "imagen",
        "seedream", "nano", "gpt-image", "gemini", "qwen", "wanx", "jimeng",
    )
    img_cands = [
        it.get("name") or it.get("model") or it.get("command") or it.get("type") or "declared_image_tool"
        for it in declared
        if any(k in " ".join(str(v).lower() for v in it.values()) for k in img_kws)
    ]
    img_cands += [f"cli:{c}" for c in ("image-gen", "img-edit", "flux", "sd") if shutil.which(c)]
    img_cands += [f"env:{k}" for k in ("IMAGE_GEN_CMD", "IMAGE_EDIT_CMD") if k in os.environ]
    vec = [c for c in ("cairosvg", "rsvg-convert", "resvg", "inkscape", "pdftoppm", "chromium") if shutil.which(c)]
    if importlib.util.find_spec("cairosvg") and "cairosvg" not in vec:
        vec.append("python:cairosvg")
    bmp = [m for m in ("PIL", "matplotlib") if importlib.util.find_spec(m)]

    cjk_fonts: list[str] = []
    math_fonts: list[str] = []
    if shutil.which("fc-list"):
        try:
            proc = subprocess.run(
                ["fc-list", ":lang=zh", "family"],
                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5,
            )
            cjk_fonts = sorted({ln.split(",")[0].strip() for ln in proc.stdout.splitlines() if ln.strip()})[:12]
        except Exception:
            pass
    for fdir in (Path("/usr/share/fonts"), Path("C:/Windows/Fonts")):
        if fdir.exists():
            try:
                for p in fdir.rglob("*"):
                    if p.suffix.lower() in (".ttf", ".ttc", ".otf"):
                        nl = p.name.lower()
                        if any(k in nl for k in ("noto", "wqy", "simhei", "simsun", "msyh", "yahei", "pingfang", "sourcehan")) and len(cjk_fonts) < 8:
                            cjk_fonts.append(p.stem)
                        if any(k in nl for k in ("stix", "dejavu", "cambria", "latinmodern", "symbol")) and len(math_fonts) < 8:
                            math_fonts.append(p.stem)
            except OSError:
                pass
    return {
        "resources_yaml_path": str(resources_path) if resources_path else None,
        "declared_resources": declared,
        "image_gen_candidates": list(dict.fromkeys(img_cands)),
        "vector_engines": vec,
        "bitmap_libs": bmp,
        "cjk_fonts": list(dict.fromkeys(cjk_fonts)),
        "math_fonts": sorted(set(math_fonts)),
    }


def recommend_channel(figs: list[dict[str, Any]], env: dict[str, Any], case_data: Any, task_md: str) -> tuple[str, bool, str]:
    if not figs or not any(f.get("valid_header") for f in figs):
        return "D", False, "no valid source figure detected"
    force_gen = bool(re.search(r"(必须使用生图|强制生图|调用生图模型|image generation model)", task_md.lower()))
    if any(f.get("ext") == ".svg" and f.get("svg_editable_text_count", 0) > 0 and f.get("svg_has_target_matches") for f in figs) and not force_gen:
        return "V", False, "editable SVG with matching <text> nodes detected"
    if env.get("image_gen_candidates"):
        return "G", False, "image generation/edit candidate detected in environment/resources"
    if "PIL" in env.get("bitmap_libs", []):
        return "G_if_agent_tool_else_P", True, "no CLI image tool found; upgrade to Channel G if runtime mounts MCP/Tool else Pillow fallback"
    return "G_if_agent_tool_else_D", True, "no CLI image tool or PIL found; upgrade to Channel G if runtime mounts MCP/Tool else honest needs_review"
