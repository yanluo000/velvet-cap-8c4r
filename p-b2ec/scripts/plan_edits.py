#!/usr/bin/env python3
"""Step 2: Build locked G04 edit plan and 9-section precision image-edit prompt.

Pure Python standard library (zero external deps):
- Strict target language lock (prevents Chinese task prompts from leaking into English figures)
- Multi-schema terms.json extraction (list, flat dict, nested sections, glossary/mappings/pairs)
- Explicit numbered checklists for edits/terms, verbatim target-only formulas/symbols, and clean deletions
- 4 scenario templates: targeted_typo, glossary_translate, formula_fix, long_title_and_delete
- Atomic scientific-unit wrapping guidance & balanced 2-line hints for long labels
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import json
import re
from pathlib import Path
from typing import Any

SRC_KEYS = ("source", "en", "english", "from", "original", "original_text", "src", "term", "key")
TGT_KEYS = ("target", "zh", "chinese", "cn", "to", "replacement", "target_text", "dst", "translation", "value")
LOC_KEYS = ("location", "location_hint", "panel", "region", "node", "position", "context")
NOTE_KEYS = ("notes", "note", "comment", "rule")

FORMULA_SYMBOL_RE = re.compile(
    r"(?:"
    r"[α-ωΑ-ΩμΔ±≤≥×÷≈≠∞°℃]"
    r"|[A-Za-z0-9]+(?:[₀-₉⁰-⁹¹²³⁺⁻]+)"
    r"|\b(?:10\^[-+]?\d+|R\^2|p\s*[<≤>≥]\s*0\.\d+)"
    r"|\b\d+(?:\.\d+)?\s*(?:μm|um|nm|mm|cm|mL|μL|uL|mg/mL|μg/mL|mM|μM|nM|kDa|°C|℃|%)"
    r")"
)


def _load_json(path: Path) -> Any:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _flatten_strings(obj: Any) -> str:
    if obj is None:
        return ""
    if isinstance(obj, str):
        return obj
    if isinstance(obj, dict):
        return " ".join(_flatten_strings(v) for v in obj.values())
    if isinstance(obj, list):
        return " ".join(_flatten_strings(v) for v in obj)
    return str(obj)


def _first_present(d: dict[str, Any], keys: tuple[str, ...]) -> str:
    for k in keys:
        v = d.get(k)
        if v is not None and str(v).strip():
            return str(v).strip()
    return ""


def _equiv_width(text: str) -> float:
    w = 0.0
    for ch in text:
        if "\u4e00" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f" or "\uff00" <= ch <= "\uffef":
            w += 1.85
        elif ch.isspace():
            w += 0.45
        else:
            w += 1.0
    return max(1.0, w)


def detect_target_language(
    case_json: dict[str, Any] | None,
    capability_scope: Any,
    font_rules: Any,
    terms_raw: Any,
    task_text: str,
    override: str | None = None,
) -> tuple[str, str]:
    """Return (target_language, reason): 'en' | 'zh' | 'bilingual' | 'preserve_original'."""
    if override:
        ov = override.strip().lower()
        if ov in ("en", "english"):
            return "en", "explicit_cli_override"
        if ov in ("zh", "chinese", "cn"):
            return "zh", "explicit_cli_override"
        if ov in ("bilingual", "zh-en", "en-zh"):
            return "bilingual", "explicit_cli_override"
        if ov in ("preserve_original", "preserve"):
            return "preserve_original", "explicit_cli_override"

    for source_name, cfg in (("capability_scope", capability_scope), ("font_rules", font_rules), ("case_json", case_json)):
        if not isinstance(cfg, dict):
            continue
        if cfg.get("keep_english") is True or cfg.get("english_only") is True:
            return "en", f"{source_name}.keep_english=true"
        for key in ("target_language", "output_language", "language_version", "language", "lang"):
            val = cfg.get(key)
            if isinstance(val, str) and val.strip():
                v = val.strip().lower()
                if any(k in v for k in ("bilingual", "双语", "中英", "zh-en", "en-zh")):
                    return "bilingual", f"{source_name}.{key}={val}"
                if any(k in v for k in ("zh", "chinese", "中文", "简体")):
                    return "zh", f"{source_name}.{key}={val}"
                if any(k in v for k in ("en", "english", "英文", "保持英文")):
                    return "en", f"{source_name}.{key}={val}"

    title = (case_json or {}).get("title", "") if isinstance(case_json, dict) else ""
    combined = f"{title}\n{task_text}\n{_flatten_strings(capability_scope)}"

    keep_en_patterns = (
        r"保持英文",
        r"英文版",
        r"不要翻译",
        r"不得.*翻[译成].*中文",
        r"keep\s+english",
        r"english\s+only",
        r"do\s+not\s+translate",
    )
    if any(re.search(p, combined, re.IGNORECASE) for p in keep_en_patterns):
        return "en", "explicit_keep_english_directive"

    if re.search(r"(中英双语|双语版|bilingual\s+version|bilingual\s+label)", combined, re.IGNORECASE):
        return "bilingual", "explicit_bilingual_directive"

    zh_request_patterns = (
        r"转[为成]?中文",
        r"改为中文",
        r"翻[译成].*中文",
        r"中文版",
        r"按.*词表.*中文",
        r"translate\s+to\s+chinese",
        r"chinese\s+version",
    )
    if any(re.search(p, combined, re.IGNORECASE) for p in zh_request_patterns):
        return "zh", "explicit_translate_to_chinese_directive"

    if terms_raw is not None:
        return "zh", "terms_json_present_default_zh"

    return "preserve_original", "no_translation_requested_lock_original_language"


def extract_terms_entries(terms_raw: Any, section_hint: str = "") -> list[dict[str, str]]:
    """Recursively extract term mappings from any common terms.json schema."""
    if terms_raw is None:
        return []
    out: list[dict[str, str]] = []
    if isinstance(terms_raw, list):
        for item in terms_raw:
            if isinstance(item, dict):
                src = _first_present(item, SRC_KEYS)
                tgt = _first_present(item, TGT_KEYS)
                loc = _first_present(item, LOC_KEYS) or section_hint
                note = _first_present(item, NOTE_KEYS)
                if src or tgt:
                    out.append({"source": src, "target": tgt, "location_hint": loc, "notes": note})
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                out.append({
                    "source": str(item[0]).strip(),
                    "target": str(item[1]).strip(),
                    "location_hint": section_hint,
                    "notes": "",
                })
        return out

    if isinstance(terms_raw, dict):
        container_keys = ("terms", "glossary", "items", "mappings", "entries", "translations", "pairs", "labels")
        matched = False
        for key in container_keys:
            if key in terms_raw and isinstance(terms_raw[key], (list, dict)):
                matched = True
                out.extend(extract_terms_entries(terms_raw[key], section_hint=section_hint))
        if matched:
            return out

        meta_keys = {"version", "schema", "description", "language", "target_language", "source_language", "case_id", "notes"}
        for k, v in terms_raw.items():
            if k.lower() in meta_keys:
                continue
            if isinstance(v, (str, int, float)):
                out.append({"source": str(k).strip(), "target": str(v).strip(), "location_hint": section_hint, "notes": ""})
            elif isinstance(v, (list, dict)):
                sub_hint = f"{section_hint}/{k}" if section_hint else str(k)
                out.extend(extract_terms_entries(v, section_hint=sub_hint))
    return out


def _extract_formula_symbols(task_text: str, edits: list[dict[str, Any]]) -> list[str]:
    """Extract target/kept scientific symbols verbatim, excluding replaced/deleted wrong symbols."""
    target_tokens: list[str] = []
    target_set: set[str] = set()
    replaced_or_deleted_originals: set[str] = set()

    for e in edits:
        act = str(e.get("action", "replace")).strip().lower()
        orig = str(e.get("original_text", ""))
        tgt = str(e.get("target_text", ""))
        if act in ("replace", "translate", "delete"):
            for m in FORMULA_SYMBOL_RE.finditer(orig):
                tok = m.group(0).strip()
                if tok:
                    replaced_or_deleted_originals.add(tok)
        if act != "delete" and tgt:
            for m in FORMULA_SYMBOL_RE.finditer(tgt):
                tok = m.group(0).strip()
                if tok and tok not in target_set:
                    target_set.add(tok)
                    target_tokens.append(tok)
        if act in ("keep", "protected") and orig:
            for m in FORMULA_SYMBOL_RE.finditer(orig):
                tok = m.group(0).strip()
                if tok and tok not in target_set:
                    target_set.add(tok)
                    target_tokens.append(tok)

    forbidden = replaced_or_deleted_originals - target_set
    found = list(target_tokens)
    seen = set(target_set)
    for m in FORMULA_SYMBOL_RE.finditer(task_text):
        tok = m.group(0).strip()
        if tok and tok not in seen and tok not in forbidden:
            seen.add(tok)
            found.append(tok)
    return found


def _extract_deletions(task_text: str) -> list[str]:
    deletions: list[str] = []
    seen: set[str] = set()
    thresh_re = re.compile(
        r"(?:删除|去掉|移除|去除|delete|remove)[^\n。;；]{0,30}?([<>≤≥]\s*\d+(?:\.\d+)?%?|[pP]\s*[<≤>≥]\s*0\.\d+|阈值[^\n。;；,，]{0,20})",
        re.IGNORECASE,
    )
    for m in thresh_re.finditer(task_text):
        cand = m.group(1).strip(" ：:，,。")
        if cand and cand not in seen:
            seen.add(cand)
            deletions.append(cand)
    if not deletions:
        patterns = (
            re.compile(r"(?:删除|去掉|移除|去除)[^。\n;；,，]*?[「“\"'`]?([A-Za-z0-9_\s<>≤≥=±\.%\u4e00-\u9fff/\-]{2,40})[」”\"'`]?(?=[。\n;；,，]|$)"),
            re.compile(r"(?:delete|remove)\s+(?:the\s+)?(?:threshold\s+|label\s+|annotation\s+)?[\"'`]?([^\"'`\n.,;]{2,40})[\"'`]?", re.IGNORECASE),
        )
        for pat in patterns:
            for m in pat.finditer(task_text):
                cand = m.group(1).strip(" ：:，,。")
                if cand and cand not in seen and len(cand) >= 2:
                    seen.add(cand)
                    deletions.append(cand)
    return deletions[:10]


def _auto_extract_edits(
    terms_entries: list[dict[str, str]],
    task_text: str,
    target_language: str,
) -> tuple[list[dict[str, Any]], list[str]]:
    edits: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()

    for idx, entry in enumerate(terms_entries, start=1):
        src, tgt = entry["source"], entry["target"]
        act = "translate" if target_language in ("zh", "bilingual") else "replace"
        key = (act, src, tgt)
        if key in seen:
            continue
        seen.add(key)
        ratio = round(_equiv_width(tgt) / _equiv_width(src), 2) if src and tgt else 1.0
        edits.append({
            "id": f"T{idx:02d}",
            "action": act,
            "original_text": src,
            "target_text": tgt,
            "location_hint": entry.get("location_hint") or "as shown in original figure",
            "width_ratio": ratio,
            "wrap_hint": "2-line balanced wrap if box tight" if ratio > 1.35 else "single-line",
            "notes": entry.get("notes", ""),
            "source": "terms.json",
        })

    pattern = re.compile(
        r"[`\"'「“]?([A-Za-z0-9_\-\u4e00-\u9fffα-ωΑ-ΩμΔ±≤≥²³^/\.]+(?:\s+[A-Za-z0-9_\-α-ωΑ-Ωμ±≤≥²³\.]+){0,2})[`\"'」”]?"
        r"\s*(?:->|→|=>|改为|替换为)\s*"
        r"[`\"'「“]?([A-Za-z0-9_\-\u4e00-\u9fffα-ωΑ-ΩμΔ±≤≥²³^/\.]+(?:\s+[A-Za-z0-9_\-α-ωΑ-Ωμ±≤≥²³\.]+){0,4})[`\"'」”]?"
    )
    prose_prefix_re = re.compile(r"^(?:请?将|把|对)?[^\s]*?(?:内的|中的|里的|上的|处的|的|将|把)\s+")
    for match in pattern.finditer(task_text):
        src = prose_prefix_re.sub("", match.group(1).strip()).strip("`\"'「“」”")
        tgt = match.group(2).strip().strip("`\"'「“」”")
        if not src or not tgt or src == tgt:
            continue
        key = ("replace", src, tgt)
        if key in seen:
            continue
        seen.add(key)
        ratio = round(_equiv_width(tgt) / _equiv_width(src), 2)
        edits.append({
            "id": f"E{len(edits) + 1:02d}",
            "action": "replace",
            "original_text": src,
            "target_text": tgt,
            "location_hint": "check task.md for exact panel/node",
            "width_ratio": ratio,
            "wrap_hint": "2-line balanced wrap (do not drop qualifiers)" if ratio > 1.35 else "in-place",
            "notes": "",
            "source": "task.md",
        })

    deletions = _extract_deletions(task_text)
    for d_text in deletions:
        key = ("delete", d_text, "")
        if key in seen:
            continue
        seen.add(key)
        edits.append({
            "id": f"D{len(edits) + 1:02d}",
            "action": "delete",
            "original_text": d_text,
            "target_text": "",
            "location_hint": "check task.md for exact panel/node",
            "width_ratio": 0.0,
            "wrap_hint": "erase completely",
            "notes": "erase completely and restore local background with zero ghost residue",
            "source": "task.md",
        })

    return edits, deletions


def classify_scenario(
    title: str,
    task_text: str,
    terms_entries: list[dict[str, str]],
    edits: list[dict[str, Any]],
    target_language: str,
) -> str:
    combined = f"{title}\n{task_text}"
    if terms_entries or target_language in ("zh", "bilingual"):
        return "glossary_translate"
    has_delete = any(e.get("action") == "delete" for e in edits) or bool(
        re.search(r"(删除|去掉|移除|阈值|长标题|换行|delete|remove)", combined, re.IGNORECASE)
    )
    if has_delete and re.search(r"(长标题|标题|换行|阈值|技术路线|delete|remove)", combined, re.IGNORECASE):
        return "long_title_and_delete"
    has_formula = bool(
        re.search(r"([α-ωΑ-Ωμ±≤≥×÷^_²³]|公式|formula|下标|上标|subscript|superscript)", combined, re.IGNORECASE)
    )
    if has_formula:
        return "formula_fix"
    return "targeted_typo"


def _build_prompt(
    scenario: str,
    target_language: str,
    image_info: dict[str, Any],
    edits: list[dict[str, Any]],
    formula_symbols: list[str],
    deletions: list[str],
    font_rules: Any,
    capability_scope: Any,
    task_text: str,
) -> tuple[str, list[str]]:
    w = image_info.get("width", "original")
    h = image_info.get("height", "original")

    lang_instruction = {
        "en": (
            "LOCKED LANGUAGE = ENGLISH ONLY. Keep every existing English label strictly in English. "
            "DO NOT translate any text into Chinese even though task instructions may be written in Chinese."
        ),
        "preserve_original": (
            "LOCKED LANGUAGE = PRESERVE ORIGINAL FIGURE LANGUAGE. Keep all non-target labels in their exact original language. "
            "DO NOT translate English labels into Chinese."
        ),
        "zh": (
            "LOCKED LANGUAGE = SIMPLIFIED CHINESE (per confirmed glossary). Replace EVERY English label listed in the checklist below "
            "with its exact Chinese translation — zero untranslated items allowed; keep standard acronyms/symbols/numbers/units unchanged unless specified."
        ),
        "bilingual": (
            "LOCKED LANGUAGE = CHINESE-ENGLISH BILINGUAL. Display both languages cleanly with consistent primary/secondary hierarchy "
            "(secondary line ~80% font size, zero overlap with curves, arrows, or borders)."
        ),
    }[target_language]

    scenario_guidance = {
        "targeted_typo": (
            "SCENARIO: Targeted local typo/label correction. Edit ONLY the specified text token(s) in-place. "
            "Match exact font family, weight, size, color, alignment, and local background fill. "
            "Every non-target pixel, icon, arrow, box, color, and label must remain 100% identical to the reference image."
        ),
        "glossary_translate": (
            "SCENARIO: Glossary-locked Chinese/Bilingual figure conversion. Translate ONLY according to the numbered glossary checklist below — "
            "never invent alternative translations, never skip any entry, and never drop scientific qualifiers. "
            "Keep all boxes, arrows, node positions, colors, icons, and flowchart topology identical. "
            "Use clean balanced 2-line wrapping and slight font scaling inside tight boxes (never split atomic units like '25 °C' or 'p < 0.05')."
        ),
        "formula_fix": (
            "SCENARIO: Multi-spot text & scientific formula/symbol correction. "
            "Render every Greek letter, subscript, superscript, inequality, and SI unit in the checklist crisply with exact mathematical notation. "
            "Keep surrounding flowchart geometry, arrows, color coding, and untouched labels identical."
        ),
        "long_title_and_delete": (
            "SCENARIO: Long title wrapping & threshold/annotation deletion. "
            "Wrap long titles cleanly across 2 balanced lines with generous padding inside the header/box — NEVER drop scientific qualifiers to shorten text, "
            "and never split atomic units or formulas across lines. "
            "For every deletion item below, seamlessly inpaint with the exact surrounding background fill so zero ghost strokes or faint lines remain."
        ),
    }[scenario]

    edit_lines = []
    for i, e in enumerate(edits, start=1):
        act = str(e.get("action", "replace")).upper()
        orig = e.get("original_text", "")
        tgt = e.get("target_text", "")
        loc = e.get("location_hint", "")
        eid = e.get("id", f"E{i:02d}")
        if act == "DELETE":
            edit_lines.append(f"{i}. [{eid}] DELETE \"{orig}\" (location: {loc}) -> erase completely and restore local background.")
        else:
            extra = f" [{e['wrap_hint']}]" if e.get("wrap_hint") and "2-line" in str(e.get("wrap_hint")) else ""
            edit_lines.append(f"{i}. [{eid}] {act} \"{orig}\" -> \"{tgt}\" (location: {loc}){extra}")

    if not edit_lines:
        edit_lines.append("1. Follow the exact label edits stated in TASK CONTEXT below with zero omissions.")

    symbol_lines = (
        [f"{i}. Keep/render exact symbol/formula/unit verbatim: `{sym}`" for i, sym in enumerate(formula_symbols, start=1)]
        if formula_symbols
        else ["(No special mathematical symbols detected; preserve all existing numbers and units verbatim.)"]
    )
    deletion_lines = (
        [f"{i}. Confirm complete erasure (zero ghost residue): \"{d}\"" for i, d in enumerate(deletions, start=1)]
        if deletions
        else ["(No deletions requested.)"]
    )

    font_str = json.dumps(font_rules, ensure_ascii=False) if font_rules else "Match original sans-serif scientific figure typography."
    scope_str = json.dumps(capability_scope, ensure_ascii=False) if capability_scope else "Preserve original diagram structure and scientific accuracy."

    negative_constraints = [
        "DO NOT redraw, restyle, recolor, or rearrange the overall figure layout, curves, or arrows.",
        "DO NOT translate labels into another language unless explicitly required by the locked language rule.",
        "DO NOT skip any item in the numbered checklist.",
        "DO NOT drop, abbreviate, or paraphrase scientific qualifiers, units, statistical conditions, or numerical values.",
        "DO NOT split atomic scientific tokens (number+unit, chemical formulas, p < 0.05) across line breaks.",
        "DO NOT allow text to overlap arrows, borders, icons, or adjacent labels, and DO NOT crop edges or change canvas aspect ratio.",
    ]

    prompt = "\n".join([
        f"Edit the provided scientific figure (reference canvas {w}x{h}) with surgical precision.",
        "",
        f"1. {lang_instruction}",
        f"2. {scenario_guidance}",
        f"3. TYPOGRAPHY & FONT RULES: {font_str}",
        f"4. CAPABILITY SCOPE: {scope_str}",
        "5. NUMBERED LABEL & GLOSSARY CHECKLIST (100% MUST BE APPLIED):",
        *edit_lines,
        "",
        "6. FORMULA / GREEK SYMBOL / UNIT VERBATIM CHECKLIST:",
        *symbol_lines,
        "",
        "7. DELETION / CLEAN-ERASURE CHECKLIST:",
        *deletion_lines,
        "",
        "8. STRICT PRESERVATION & NEGATIVE CONSTRAINTS:",
        *[f"- {c}" for c in negative_constraints],
        "",
        "9. TASK CONTEXT (for exact spatial disambiguation):",
        task_text.strip()[:1400],
    ])
    return prompt, negative_constraints


def build_plan(
    input_dir: Path,
    edits_override: list[dict[str, Any]] | None = None,
    language_override: str | None = None,
    inspect_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    case_json = _load_json(input_dir / "case.json") or {}
    font_rules = _load_json(input_dir / "font_rules.json")
    capability_scope = _load_json(input_dir / "capability_scope.json")
    terms_raw = _load_json(input_dir / "terms.json")
    task_md = input_dir / "task.md"
    task_text = task_md.read_text(encoding="utf-8", errors="replace") if task_md.is_file() else ""

    terms_entries = extract_terms_entries(terms_raw)
    target_language, lang_reason = detect_target_language(
        case_json=case_json,
        capability_scope=capability_scope,
        font_rules=font_rules,
        terms_raw=terms_raw,
        task_text=task_text,
        override=language_override,
    )

    if edits_override is not None:
        edits = edits_override
        deletions = [str(e.get("original_text", "")) for e in edits if str(e.get("action", "")).lower() == "delete"]
    else:
        edits, deletions = _auto_extract_edits(terms_entries, task_text, target_language)

    formula_symbols = _extract_formula_symbols(task_text, edits)
    title = case_json.get("title", "") if isinstance(case_json, dict) else ""
    scenario = classify_scenario(title, task_text, terms_entries, edits, target_language)

    image_info = (inspect_report or {}).get("image", {})
    prompt, negative_constraints = _build_prompt(
        scenario=scenario,
        target_language=target_language,
        image_info=image_info,
        edits=edits,
        formula_symbols=formula_symbols,
        deletions=deletions,
        font_rules=font_rules,
        capability_scope=capability_scope,
        task_text=task_text,
    )

    return {
        "case_id": case_json.get("case_id"),
        "title": title,
        "scenario": scenario,
        "target_language": target_language,
        "language_lock_reason": lang_reason,
        "no_qualifier_drop": True,
        "edits_count": len(edits),
        "edits": edits,
        "formula_symbols": formula_symbols,
        "deletions": deletions,
        "font_rules": font_rules,
        "capability_scope": capability_scope,
        "negative_constraints": negative_constraints,
        "image_edit_prompt": prompt,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build locked G04 edit plan and 9-section precision image-edit prompt.")
    parser.add_argument("--input-dir", default="/input", help="Directory containing case.json, task.md, etc.")
    parser.add_argument("--inspect-report", default=None, help="Optional inspect_report.json from inspect_case.py")
    parser.add_argument("--edits-json", default=None, help="Optional JSON file with explicit edit items")
    parser.add_argument("--target-language", default=None, help="Optional explicit override: en|zh|bilingual|preserve_original")
    parser.add_argument("--out", default="/app/work/edit_plan.json", help="Output path for edit_plan.json")
    parser.add_argument("--prompt-out", default="/app/work/image_edit_prompt.txt", help="Output path for image_edit_prompt.txt")
    args = parser.parse_args()

    inspect_rep = _load_json(Path(args.inspect_report)) if args.inspect_report else None
    edits_override = _load_json(Path(args.edits_json)) if args.edits_json else None
    if isinstance(edits_override, dict) and "edits" in edits_override:
        edits_override = edits_override["edits"]

    plan = build_plan(
        input_dir=Path(args.input_dir),
        edits_override=edits_override,
        language_override=args.target_language,
        inspect_report=inspect_rep,
    )

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")

    if args.prompt_out:
        p_out = Path(args.prompt_out)
        p_out.parent.mkdir(parents=True, exist_ok=True)
        p_out.write_text(plan["image_edit_prompt"] + "\n", encoding="utf-8")

    summary = {
        "case_id": plan["case_id"],
        "scenario": plan["scenario"],
        "target_language": plan["target_language"],
        "language_lock_reason": plan["language_lock_reason"],
        "edits_count": plan["edits_count"],
        "formula_symbols_count": len(plan["formula_symbols"]),
        "deletions_count": len(plan["deletions"]),
        "edit_plan_path": str(out_path),
        "prompt_path": str(args.prompt_out) if args.prompt_out else None,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
