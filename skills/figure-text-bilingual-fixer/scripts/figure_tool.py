#!/usr/bin/env python3
"""CLI entrypoint for scientific figure text correction & bilingual layout Skill (v7.4.0)."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import re
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import probe_lib as pl

ENGINE_VERSION = "7.4.0"


def _read_optional_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.exists() and path.is_file() else ""


def _write_json_lf(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2).replace("\r\n", "\n") + "\n"
    path.write_bytes(text.encode("utf-8"))


def _find_resources_yaml(input_dir: Path, res_arg: str | None) -> Path | None:
    if res_arg:
        p = Path(res_arg)
        return p if p.exists() else None
    for cand in (
        Path("/app/environment/resources.yaml"),
        Path("/environment/resources.yaml"),
        Path("environment/resources.yaml"),
        input_dir / "environment" / "resources.yaml",
        input_dir.parent / "environment" / "resources.yaml",
    ):
        if cand.exists():
            return cand
    return None


def _is_empty_val(val: Any) -> bool:
    return val is None or val == "" or val == [] or val == {}


def _run_inspect_core(input_arg: str, work_arg: str, output_arg: str, res_arg: str | None) -> tuple[dict[str, Any], int]:
    input_dir, case_json, _, _, _ = pl.resolve_io_paths(input_arg, output_arg, work_arg)
    if not input_dir.exists() and not case_json.exists():
        return {"error": f"input path does not exist: {input_arg}"}, 1
    case_data, case_err = pl.load_json_safe(case_json)
    cap_scope, _ = pl.load_json_safe(input_dir / "capability_scope.json")
    font_rules, _ = pl.load_json_safe(input_dir / "font_rules.json")
    task_md = _read_optional_text(input_dir / "task.md")
    if case_data is None and not task_md and not (input_dir.exists() and any(input_dir.iterdir())):
        return {"error": case_err or f"cannot read case input under {input_arg}"}, 1

    warnings = [f"CASE_JSON_WARNING: {case_err}"] if case_err else []
    case_id, id_missing = pl.extract_case_id(case_data)
    if id_missing:
        warnings.append("CASE_ID_MISSING")
    target_lang, raw_lang_hint = pl.detect_target_language(case_data, cap_scope, task_md)
    contract = pl.extract_output_contract(case_data)
    label_tasks = pl.extract_label_tasks(case_data, input_dir, task_md, target_lang)
    source_figures = [pl.probe_figure(p, label_tasks) for p in pl.extract_source_figure_paths(case_data, input_dir, task_md)]
    for fig in source_figures:
        if fig["ext"] == ".svg" and (fig["svg_editable_text_count"] == 0 or (label_tasks and not fig["svg_has_target_matches"])):
            if "SVG_NO_EDITABLE_TEXT" not in warnings:
                warnings.append("SVG_NO_EDITABLE_TEXT")
    pre_budget = pl.build_pre_budget(label_tasks, target_lang)
    env = pl.probe_environment(_find_resources_yaml(input_dir, res_arg))
    rec_ch, override_hint, ch_reason = pl.recommend_channel(source_figures, env, case_data, task_md)

    return {
        "engine_version": ENGINE_VERSION,
        "case_id": case_id,
        "target_language": target_lang,
        "raw_language_hint": raw_lang_hint,
        "font_rules": font_rules if isinstance(font_rules, dict) else {},
        "aux_input_files": pl.discover_aux_inputs(input_dir),
        "output_contract": contract,
        "source_figures": source_figures,
        "label_tasks": label_tasks,
        "pre_budget": pre_budget,
        "env": env,
        "recommended_channel": rec_ch,
        "agent_tool_override_hint": override_hint,
        "channel_reason": ch_reason,
        "warnings": warnings,
    }, 0


def cmd_inspect(args: argparse.Namespace) -> int:
    _, _, _, _, work_dir = pl.resolve_io_paths(args.input, args.output, args.work)
    report, rc = _run_inspect_core(args.input, args.work, args.output, args.resources)
    out_path = Path(args.out) if args.out else (work_dir / "inspect_report.json")
    _write_json_lf(out_path, report)
    if rc != 0:
        print(f"[ERROR] inspect failed: {report.get('error')}")
        return rc
    print(
        f"[OK] inspect -> {out_path} | case_id={report['case_id']} lang={report['target_language']} "
        f"labels={len(report['label_tasks'])} aux={len(report['aux_input_files'])} channel={report['recommended_channel']}"
    )
    return 0


def _collect_paths(val: Any) -> list[str]:
    out: list[str] = []
    if isinstance(val, str) and val.strip():
        out.append(val.strip())
    elif isinstance(val, list):
        for it in val:
            if isinstance(it, str) and it.strip():
                out.append(it.strip())
            elif isinstance(it, dict):
                p = it.get("path") or it.get("file") or it.get("image_path")
                if isinstance(p, str) and p.strip():
                    out.append(p.strip())
    elif isinstance(val, dict):
        p = val.get("path") or val.get("file") or val.get("image_path")
        if isinstance(p, str) and p.strip():
            out.append(p.strip())
    return out


def _extract_out_image_refs(result: dict[str, Any], contract: dict[str, Any]) -> list[str]:
    ordered = [contract.get("image_output_field", "output_image")] + [
        k for k in pl.IMG_OUT_CANDIDATES if k != contract.get("image_output_field")
    ]
    for k in ordered:
        if k in result:
            refs = _collect_paths(result[k])
            if refs:
                return list(dict.fromkeys(refs))
    skip = {"case_id", "status", "target_language", "uncertainty", "limitations", "reason", "notes", "renderer"}
    for k, val in result.items():
        if k in skip or pl.is_check_field_name(k):
            continue
        cands = _collect_paths(val)
        if cands and (pl.is_img_field_name(k) or any(c.lower().endswith(pl.IMG_EXTS) for c in cands)):
            return list(dict.fromkeys(cands))
    return []


def _norm_check_status(raw: Any) -> str:
    s = str(raw or "").strip().lower()
    if s in ("ok", "pass", "passed", "verified", "done", "true"):
        return "passed"
    if s in ("partial", "warn", "warning"):
        return "partial"
    if s in ("needs_review", "review", "pending", "待核"):
        return "needs_review"
    if s in ("fail", "failed", "error", "false"):
        return "failed"
    return s or "unknown"


def _extract_checks(result: dict[str, Any], contract: dict[str, Any]) -> list[dict[str, Any]]:
    ordered = [contract.get("label_check_field", "label_checks")] + [
        k for k in pl.LABEL_CHECK_CANDIDATES if k != contract.get("label_check_field")
    ]
    raw_list = next((result[k] for k in ordered if isinstance(result.get(k), list)), None)
    if raw_list is None:
        chk_keys = {"label_id", "id", "source_text", "source", "expected_text", "target_text", "actual_text", "rendered_text", "status"}
        for k, v in result.items():
            if isinstance(v, list) and v and isinstance(v[0], dict) and (pl.is_check_field_name(k) or len(chk_keys & set(v[0].keys())) >= 2):
                raw_list = v
                break
    raw_list = raw_list or []
    return [
        {
            "label_id": str(it.get("label_id") or it.get("id") or f"L{idx:02d}"),
            "source_text": str(it.get("source_text") or it.get("source") or it.get("old") or it.get("original_text") or ""),
            "expected_text": str(it.get("expected_text") or it.get("target_text") or it.get("target") or ""),
            "actual_text": str(it.get("actual_text") or it.get("rendered_text") or it.get("final_text") or it.get("actual") or ""),
            "language": str(it.get("language") or it.get("lang") or ""),
            "panel": it.get("panel"),
            "status": _norm_check_status(it.get("status")),
            "notes": str(it.get("notes") or ""),
        }
        for idx, it in enumerate(raw_list, 1)
        if isinstance(it, dict)
    ]


def _add_msg(bucket: list[dict[str, str]], code: str, msg: str) -> None:
    bucket.append({"code": code, "message": msg})


def _check_lang(text: str, expected_ref: str, target_lang: str) -> str | None:
    if not text or target_lang == "unspecified":
        return None
    has_cjk, has_en = bool(pl.CJK_RE.search(text)), bool(pl.LATIN_RE.search(text))
    if target_lang == "en" and has_cjk:
        return f"Chinese chars found under en mode: {text[:40]}"
    if target_lang == "zh" and pl.CJK_RE.search(expected_ref) and not has_cjk:
        return f"Expected Chinese text missing CJK chars: {text[:40]}"
    if target_lang == "bilingual":
        if pl.CJK_RE.search(expected_ref) and not has_cjk:
            return f"Bilingual text missing Chinese part: {text[:40]}"
        if pl.LATIN_RE.search(expected_ref) and not has_en:
            return f"Bilingual text missing English part: {text[:40]}"
    return None


def cmd_audit(args: argparse.Namespace) -> int:
    _, _, out_dir, result_json, work_dir = pl.resolve_io_paths(args.input, args.output, args.work)
    inspect_rep, irc = _run_inspect_core(args.input, args.work, args.output, None)
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    if irc != 0:
        _add_msg(errors, "CONTRACT_INVALID", inspect_rep.get("error", "invalid input"))
    res_data, res_err = pl.load_json_safe(result_json)
    if res_err or not isinstance(res_data, dict):
        _add_msg(errors, "CONTRACT_INVALID", res_err or "result.json root must be a JSON object")
        res_data = {}

    status = str(res_data.get("status", "")).strip().lower()
    is_success = status in ("success", "completed")
    uncertainty = str(res_data.get("uncertainty") or res_data.get("limitations") or res_data.get("reason") or "").strip()
    has_unc = bool(uncertainty)
    contract = inspect_rep.get("output_contract", {}) if irc == 0 else {
        "required_fields": ["case_id", "status"],
        "all_fields": {},
        "required_path_files": {},
        "image_output_field": "output_image",
        "label_check_field": "label_checks",
    }
    case_id = inspect_rep.get("case_id", "unknown")

    if res_data:
        if case_id != "unknown" and str(res_data.get("case_id", "")).strip() != case_id:
            _add_msg(errors, "CONTRACT_INVALID", f"case_id mismatch: expected {case_id}, got {res_data.get('case_id')}")
        polluted = [k for k in res_data if k in pl.SCHEMA_META_KEYS and k not in contract.get("all_fields", {})]
        if polluted:
            _add_msg(errors, "CONTRACT_INVALID", f"schema meta keys leaked into result.json: {polluted}")
        if status == "needs_review" and not has_unc:
            _add_msg(errors, "CONTRACT_INVALID", "status=needs_review requires non-empty uncertainty or limitations")
        img_alias = set(pl.IMG_OUT_CANDIDATES) | {contract.get("image_output_field", "")}
        chk_alias = set(pl.LABEL_CHECK_CANDIDATES) | {contract.get("label_check_field", "")}
        for req_k in contract.get("required_fields", []):
            if req_k not in res_data or _is_empty_val(res_data.get(req_k)):
                if status == "needs_review" and has_unc and (req_k in img_alias or req_k in chk_alias or pl.is_img_field_name(req_k) or pl.is_check_field_name(req_k)):
                    _add_msg(warnings, "CONTRACT_INVALID", f"exempted empty field under needs_review: {req_k}")
                elif status == "partial" and has_unc and req_k not in ("case_id", "status"):
                    _add_msg(warnings, "CONTRACT_INVALID", f"partial mode missing secondary field: {req_k}")
                else:
                    _add_msg(errors, "CONTRACT_INVALID", f"missing or empty required field: {req_k}")

    # Verify non-image path artifacts declared by kv_dict contract (e.g., labels_check.json) without enforcing internal schema
    for fld, expected_rel in (contract.get("required_path_files") or {}).items():
        if expected_rel.lower().endswith(pl.IMG_EXTS):
            continue
        if status == "needs_review" and has_unc:
            continue
        actual_ref = res_data.get(fld) if isinstance(res_data.get(fld), str) and res_data.get(fld).strip() else expected_rel
        p_aux = pl.resolve_output_ref(str(actual_ref), out_dir, work_dir)
        if not p_aux.is_file() or p_aux.stat().st_size == 0:
            _add_msg(errors, "ARTIFACT_MISSING_OR_CORRUPT", f"contract-required file missing or empty: {actual_ref}")
        elif p_aux.suffix.lower() == ".json":
            _, aux_err = pl.load_json_safe(p_aux)
            if aux_err:
                _add_msg(errors, "ARTIFACT_MISSING_OR_CORRUPT", f"contract-required JSON invalid ({actual_ref}): {aux_err}")

    img_refs = _extract_out_image_refs(res_data, contract)
    valid_figs: list[dict[str, Any]] = []
    label_tasks = inspect_rep.get("label_tasks", []) if irc == 0 else []
    for ref in img_refs:
        p = pl.resolve_output_ref(ref, out_dir, work_dir)
        fig = pl.probe_figure(p, label_tasks)
        if not p.exists() or fig["size_bytes"] == 0 or not fig["valid_header"] or fig["is_monochrome_suspect"]:
            reason = fig.get("pil_error") or ("monochrome blank" if fig["is_monochrome_suspect"] else "missing/0-byte/invalid header")
            _add_msg(errors, "ARTIFACT_MISSING_OR_CORRUPT", f"{ref} -> {p} ({reason})")
        else:
            valid_figs.append(fig)

    if not valid_figs and res_data:
        if status == "needs_review" and has_unc:
            _add_msg(warnings, "ARTIFACT_MISSING_OR_CORRUPT", "no output image under honest needs_review")
        else:
            _add_msg(errors, "ARTIFACT_MISSING_OR_CORRUPT", "no valid output image found on disk")

    checks = _extract_checks(res_data, contract)
    if is_success:
        if not valid_figs:
            _add_msg(errors, "DISHONEST_SUCCESS", f"status={status} without valid output image")
        bad_items = [c["label_id"] for c in checks if c["status"] in ("failed", "needs_review", "partial")]
        if bad_items:
            _add_msg(errors, "DISHONEST_SUCCESS", f"status={status} with non-passed checks: {bad_items}")
        if label_tasks and not checks:
            chk_field_val = res_data.get(contract.get("label_check_field", "label_checks"))
            if not (isinstance(chk_field_val, str) and chk_field_val.strip().lower().endswith(".json")):
                _add_msg(errors, "DISHONEST_SUCCESS", f"status={status} with empty label_checks")

    target_lang = inspect_rep.get("target_language", "unspecified")
    task_by_id = {t["label_id"]: t for t in label_tasks}
    task_by_src = {pl.fold_text(t["source_text"]): t for t in label_tasks if t.get("source_text")}
    matched_ids: set[str] = set()
    budget_map = {b["label_id"]: b for b in inspect_rep.get("pre_budget", [])}
    nr_ids = {c["label_id"] for c in checks if c["status"] == "needs_review"}

    for chk in checks:
        t = task_by_id.get(chk["label_id"]) or task_by_src.get(pl.fold_text(chk["source_text"]))
        if t:
            matched_ids.add(t["label_id"])
        if chk["status"] == "needs_review":
            continue
        exp = chk["expected_text"] or (t["target_text"] if t else "")
        act = chk["actual_text"]
        l_err = _check_lang(act, exp, target_lang)
        if l_err:
            _add_msg(errors, "LANGUAGE_VIOLATION", f"{chk['label_id']}: {l_err}")
        if exp and not act.strip() and (chk["status"] == "passed" or is_success):
            _add_msg(errors, "LABEL_OR_SYMBOL_MISMATCH", f"{chk['label_id']}: actual_text is empty for passed/success check")
        elif exp and act:
            if pl.has_equiv_char_diff(exp, act):
                _add_msg(warnings, "EQUIV_CHAR_NORMALIZED", f"{chk['label_id']}: equiv char diff folded")
            miss = (
                [x for x in pl.extract_num_units(exp) if x not in pl.extract_num_units(act)]
                + [s for s in pl.extract_core_symbols(exp) if s not in pl.extract_core_symbols(act)]
                + [q for q in pl.extract_qualifiers(exp) if q not in pl.fold_text(act)]
            )
            if miss:
                _add_msg(errors, "LABEL_OR_SYMBOL_MISMATCH", f"{chk['label_id']}: lost num/sym/qualifier {miss}")
        b = budget_map.get(t["label_id"] if t else chk["label_id"])
        if b and b["width_ratio"] > 1.25 and "\n" not in act:
            _add_msg(warnings, "LAYOUT_OVERFLOW_ADVISORY", f"{chk['label_id']}: width_ratio={b['width_ratio']} without newline")

    missing_tasks = [t["label_id"] for t in label_tasks if t["label_id"] not in matched_ids]
    if missing_tasks:
        chk_field_val = res_data.get(contract.get("label_check_field", "label_checks"))
        if isinstance(chk_field_val, str) and chk_field_val.strip().lower().endswith(".json"):
            _add_msg(warnings, "EXTERNAL_LABELS_CHECK_FILE", f"labels verified in external file: {chk_field_val}")
        elif status in ("needs_review", "partial") and has_unc:
            _add_msg(warnings, "LABEL_OR_SYMBOL_MISMATCH", f"unverified tasks under {status}: {missing_tasks}")
        else:
            _add_msg(errors, "LABEL_OR_SYMBOL_MISMATCH", f"label_checks omitted tasks: {missing_tasks}")

    editable_svgs = [f for f in valid_figs if f["ext"] == ".svg" and f["svg_editable_text_count"] > 0]
    active_tasks = [t for t in label_tasks if t["label_id"] not in nr_ids and t.get("target_text")]
    tgt_exp_cnt: dict[str, int] = {}
    seg_exp_cnt: dict[str, int] = {}
    for t in active_tasks:
        ft = pl.fold_text(t["target_text"])
        tgt_exp_cnt[ft] = tgt_exp_cnt.get(ft, 0) + 1
        for seg in t["target_text"].splitlines():
            fs = pl.fold_text(seg)
            if fs:
                seg_exp_cnt[fs] = seg_exp_cnt.get(fs, 0) + 1
    for fig in editable_svgs:
        svg_all = " ".join(n["text"] for n in fig["svg_text_nodes"])
        folded_svg = pl.fold_text(svg_all)
        if target_lang == "en" and pl.CJK_RE.search(svg_all):
            _add_msg(errors, "LANGUAGE_VIOLATION", f"SVG <text> contains Chinese under en mode: {fig['path']}")
        if target_lang == "bilingual" and label_tasks and (not pl.CJK_RE.search(svg_all) or not pl.LATIN_RE.search(svg_all)):
            _add_msg(errors, "LANGUAGE_VIOLATION", f"bilingual SVG <text> missing zh or en text: {fig['path']}")
        for t in active_tasks:
            tgt = t["target_text"]
            ftgt = pl.fold_text(tgt)
            ok = folded_svg.count(ftgt) >= tgt_exp_cnt[ftgt]
            if not ok and "\n" in tgt:
                segs = [pl.fold_text(s) for s in tgt.splitlines() if pl.fold_text(s)]
                ok = bool(segs) and all(folded_svg.count(seg) >= seg_exp_cnt[seg] for seg in segs)
            if not ok:
                _add_msg(errors, "LABEL_OR_SYMBOL_MISMATCH", f"SVG <text> missing/undercount target {t['label_id']}: {tgt[:30]}")

    if any(f["ext"] != ".svg" or f["svg_editable_text_count"] == 0 for f in valid_figs):
        _add_msg(warnings, "UNVERIFIABLE_BITMAP_OCR", "bitmap or outlined SVG present; text accuracy relies on generator/SVG source")
    src_figs = inspect_rep.get("source_figures", [])
    if src_figs and valid_figs and src_figs[0].get("aspect_ratio") and valid_figs[0].get("aspect_ratio"):
        r0, r1 = src_figs[0]["aspect_ratio"], valid_figs[0]["aspect_ratio"]
        if abs(r1 - r0) / max(r0, 1e-6) > 0.15:
            _add_msg(warnings, "ASPECT_OR_FONT_DRIFT", f"aspect ratio shifted: {r0} -> {r1}")
    if str(res_data.get("renderer") or "").lower() == "pillow_fallback" or (
        target_lang in ("zh", "bilingual") and not inspect_rep.get("env", {}).get("cjk_fonts")
    ):
        _add_msg(warnings, "ASPECT_OR_FONT_DRIFT", "Pillow_fallback used or no CJK font detected")
    if editable_svgs and any(f["ext"] == ".svg" and f["svg_editable_text_count"] > 0 for f in src_figs):
        src_texts = {pl.fold_text(n["text"]) for f in src_figs if f["ext"] == ".svg" for n in f["svg_text_nodes"]}
        tgt_srcs = {pl.fold_text(t["source_text"]) for t in label_tasks if t.get("source_text")}
        out_texts = {pl.fold_text(n["text"]) for f in editable_svgs for n in f["svg_text_nodes"]}
        changed = [s for s in src_texts if s and s not in tgt_srcs and s not in out_texts]
        if changed:
            _add_msg(warnings, "NON_TARGET_TEXT_CHANGED", f"non-target SVG text changed/missing: {changed[:5]}")

    if out_dir.is_dir() and target_lang in ("en", "zh", "bilingual"):
        wrong_pats = {
            "en": re.compile(r"(?:^|[_\-\s])(zh|cn|bilingual|zh_en|en_zh)(?:[_\-\s.]|$)", re.I),
            "zh": re.compile(r"(?:^|[_\-\s])(en|eng|bilingual|zh_en|en_zh)(?:[_\-\s.]|$)", re.I),
            "bilingual": re.compile(r"(?:^|[_\-\s])(en_only|zh_only)(?:[_\-\s.]|$)", re.I),
        }
        pat_w = wrong_pats[target_lang]
        for p in sorted(out_dir.iterdir()):
            if p.is_file() and p.suffix.lower() in pl.IMG_EXTS and pat_w.search(p.name):
                _add_msg(warnings, "EXTRA_LANGUAGE_ARTIFACT", f"unexpected language suffix in output dir for mode={target_lang}: {p.name}")

    exit_code = 1 if errors else 0
    report = {
        "engine_version": ENGINE_VERSION,
        "passed": exit_code == 0,
        "exit_code": exit_code,
        "case_id": case_id,
        "status": status,
        "errors": errors,
        "warnings": warnings,
        "checked_artifacts": [f["path"] for f in valid_figs],
    }
    rep_path = Path(args.report) if args.report else (work_dir / "audit_report.json")
    _write_json_lf(rep_path, report)
    print(f"[{'PASS' if exit_code == 0 else 'FAIL'}] audit -> {rep_path} | errors={len(errors)} warnings={len(warnings)}")
    for e in errors:
        print(f"  [ERROR] {e['code']}: {e['message']}")
    for w in warnings:
        print(f"  [WARN] {w['code']}: {w['message']}")
    return exit_code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=f"Scientific figure text & bilingual layout tool (v{ENGINE_VERSION})")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_ins = sub.add_parser("inspect", help="Inspect case input, contract, figures, env and pre-budget")
    for fl, df in (("--input", "/input"), ("--work", "/app/work"), ("--output", "/app/output")):
        p_ins.add_argument(fl, default=df)
    p_ins.add_argument("--resources", default=None)
    p_ins.add_argument("--out", default=None)
    p_aud = sub.add_parser("audit", help="Audit generated figures and result.json against contract")
    for fl, df in (("--input", "/input"), ("--output", "/app/output"), ("--work", "/app/work")):
        p_aud.add_argument(fl, default=df)
    p_aud.add_argument("--report", default=None)
    args = parser.parse_args(argv)
    return cmd_inspect(args) if args.cmd == "inspect" else cmd_audit(args)


if __name__ == "__main__":
    sys.exit(main())
