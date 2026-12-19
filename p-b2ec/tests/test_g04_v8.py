import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True

SKILL_ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import audit_figure
import deliver_outputs
import inspect_case
import patch_pil
import plan_edits


def _make_sample_figure(path: pathlib.Path, size=(640, 400)) -> None:
    try:
        from PIL import Image, ImageDraw
    except ImportError as exc:
        raise unittest.SkipTest(f"Pillow unavailable: {exc}")
    im = Image.new("RGB", size, (250, 250, 252))
    draw = ImageDraw.Draw(im)
    # Draw scientific panel boxes, arrows, and labels
    draw.rectangle([30, 30, 610, 85], fill=(230, 238, 248), outline=(50, 90, 150), width=2)
    draw.rectangle([40, 120, 280, 240], fill=(242, 246, 250), outline=(40, 110, 140), width=2)
    draw.rectangle([360, 120, 600, 240], fill=(248, 242, 236), outline=(170, 90, 40), width=2)
    draw.line([280, 180, 360, 180], fill=(30, 30, 30), width=3)
    draw.rectangle([40, 280, 600, 365], fill=(238, 248, 240), outline=(40, 130, 70), width=2)
    draw.text((55, 50), "Original Title", fill=(20, 20, 20))
    draw.text((70, 165), "MAPs (10 um)", fill=(20, 20, 20))
    draw.text((390, 165), "p < 0.05", fill=(140, 140, 140))
    im.save(path, format="PNG")


class TestG04FigureFixerV8(unittest.TestCase):
    def test_scenario1_english_lock_under_chinese_prompt(self):
        with tempfile.TemporaryDirectory() as td:
            inp = pathlib.Path(td) / "in"
            inp.mkdir()
            _make_sample_figure(inp / "original.png")
            (inp / "case.json").write_text(
                json.dumps({"case_id": "G04-R01", "title": "英文图错字修正", "output_contract": {"figure": "figure.png", "labels_check": "labels_check.json"}}),
                encoding="utf-8",
            )
            (inp / "capability_scope.json").write_text(json.dumps({"keep_english": True}), encoding="utf-8")
            (inp / "font_rules.json").write_text(json.dumps({"latin_font": "Arial"}), encoding="utf-8")
            (inp / "task.md").write_text("请将图中左上角框内的 MAPs 改为 MMPs，保持英文，不要翻译其他标签。\n", encoding="utf-8")
            (inp / "resources.yaml").write_text(
                "models:\n  - name: gpt-image-1\n    api_key_env: IMAGE_API_KEY\n  - name: gpt-4o-vision\n    kind: vlm\n",
                encoding="utf-8",
            )

            rep = inspect_case.inspect_case(inp)
            self.assertEqual(rep["case_id"], "G04-R01")
            self.assertTrue(rep["resources"]["found"])
            self.assertEqual(len(rep["resources"]["image_edit_tools"]), 1)
            self.assertEqual(len(rep["resources"]["vlm_ocr_tools"]), 1)
            self.assertEqual(rep["resources"]["image_edit_tools"][0]["api_key_env"], "IMAGE_API_KEY")

            plan = plan_edits.build_plan(inp, inspect_report=rep)
            self.assertEqual(plan["target_language"], "en")
            self.assertEqual(plan["scenario"], "targeted_typo")
            self.assertIn("LOCKED LANGUAGE = ENGLISH ONLY", plan["image_edit_prompt"])
            self.assertTrue(any(e["original_text"] == "MAPs" and e["target_text"] == "MMPs" for e in plan["edits"]))

    def test_scenario2_glossary_translate_nested_terms(self):
        with tempfile.TemporaryDirectory() as td:
            inp = pathlib.Path(td) / "in"
            inp.mkdir()
            _make_sample_figure(inp / "original.png")
            (inp / "case.json").write_text(json.dumps({"case_id": "G04-R02", "title": "流程图转中文"}), encoding="utf-8")
            (inp / "terms.json").write_text(
                json.dumps({"nodes": {"Raw Data": "原始数据", "Feature Extraction (n = 6)": "特征提取（n = 6）"}}, ensure_ascii=False),
                encoding="utf-8",
            )
            (inp / "task.md").write_text("按 terms.json 将全部节点转为中文版，保留公式与限定语。\n", encoding="utf-8")

            plan = plan_edits.build_plan(inp)
            self.assertEqual(plan["target_language"], "zh")
            self.assertEqual(plan["scenario"], "glossary_translate")
            self.assertEqual(plan["edits_count"], 2)
            self.assertIn("原始数据", plan["image_edit_prompt"])
            self.assertIn("特征提取（n = 6）", plan["image_edit_prompt"])

    def test_scenario3_formula_fix_excludes_deprecated_wrong_symbols(self):
        with tempfile.TemporaryDirectory() as td:
            inp = pathlib.Path(td) / "in"
            inp.mkdir()
            _make_sample_figure(inp / "original.png")
            (inp / "case.json").write_text(json.dumps({"case_id": "G04-R03", "title": "公式与单位修正"}), encoding="utf-8")
            (inp / "task.md").write_text("将 10 um -> 10 μm，将 CO2 改为 CO₂，保持英文。\n", encoding="utf-8")

            plan = plan_edits.build_plan(inp)
            self.assertEqual(plan["target_language"], "en")
            self.assertEqual(plan["scenario"], "formula_fix")
            self.assertIn("10 μm", plan["formula_symbols"])
            self.assertIn("CO₂", plan["formula_symbols"])
            self.assertNotIn("10 um", plan["formula_symbols"])

    def test_scenario4_long_title_delete_pil_touchup_audit_and_truthful_delivery(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            work.mkdir()
            out.mkdir()

            _make_sample_figure(inp / "original.png")
            (inp / "case.json").write_text(
                json.dumps({
                    "case_id": "G04-R04",
                    "title": "长标题换行与删除阈值",
                    "output_root": str(out),
                    "output_contract": {"figure": "figure.png", "labels_check": "labels_check.json"},
                }),
                encoding="utf-8",
            )
            (inp / "task.md").write_text(
                "将标题改为 Comprehensive Catalytic Reaction Mechanism at 25 °C (n = 6)，并删除右侧阈值 p < 0.05，保持英文。\n",
                encoding="utf-8",
            )

            rep = inspect_case.inspect_case(inp)
            explicit_edits = [
                {"id": "E01", "action": "replace", "original_text": "Original Title", "target_text": "Comprehensive Catalytic Reaction Mechanism at 25 °C (n = 6)", "location_hint": "Top banner"},
                {"id": "D01", "action": "delete", "original_text": "p < 0.05", "target_text": "", "location_hint": "Right panel"},
            ]
            plan = plan_edits.build_plan(inp, edits_override=explicit_edits, inspect_report=rep)
            self.assertEqual(plan["scenario"], "long_title_and_delete")
            self.assertEqual(plan["target_language"], "en")
            (work / "edit_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

            # Patch 1: replace title on original -> out/figure.png
            patch_pil.apply_patches(
                inp / "original.png",
                out / "figure.png",
                [{"id": "E01", "action": "replace", "bbox": [45, 36, 595, 78], "text": "Comprehensive Catalytic Reaction Mechanism at 25 °C (n = 6)"}],
            )
            # Patch 2: surgical touch-up on ALREADY-EDITED out/figure.png to delete threshold
            patch_pil.apply_patches(
                out / "figure.png",
                work / "figure_patched.png",
                [{"id": "D01", "action": "delete", "bbox": [375, 145, 520, 200]}],
            )
            (out / "figure.png").write_bytes((work / "figure_patched.png").read_bytes())

            # Audit with 3x zoom strips
            vrep = audit_figure.verify_figures(
                inp / "original.png",
                out / "figure.png",
                scenario=plan["scenario"],
                strips_dir=work / "zoom_strips",
            )
            self.assertEqual(vrep["status"], "PASS", vrep)
            self.assertGreaterEqual(len(vrep["changed_regions"]), 1)
            self.assertGreaterEqual(len(vrep["zoom_strips"]), 1)
            self.assertTrue(pathlib.Path(vrep["zoom_strips"][0]).is_file())
            (work / "verify_report.json").write_text(json.dumps(vrep, ensure_ascii=False, indent=2), encoding="utf-8")

            # 1) Without VLM read-back -> MUST NOT falsely claim all_verified=True
            s_no_vlm = deliver_outputs.write_outputs(
                case_json_path=inp / "case.json",
                output_dir=out,
                edit_plan_path=work / "edit_plan.json",
                verify_report_path=work / "verify_report.json",
            )
            self.assertFalse(s_no_vlm["all_verified"])

            # 2) With a typo in observed_text -> MUST reject!
            bad_vlm = [
                {"id": "E01", "action": "replace", "original_text": "Original Title", "target_text": "Comprehensive Catalytic Reaction Mechanism at 25 °C (n = 6)", "observed_text": "Comprehensive Catlytic Reaction Mechanism at 25 °C (n = 6)"},
                {"id": "D01", "action": "delete", "original_text": "p < 0.05", "target_text": "", "erased": True, "observed_text": ""},
            ]
            (work / "bad_vlm.json").write_text(json.dumps(bad_vlm, ensure_ascii=False), encoding="utf-8")
            s_bad = deliver_outputs.write_outputs(
                case_json_path=inp / "case.json",
                output_dir=out,
                edit_plan_path=work / "edit_plan.json",
                verify_report_path=work / "verify_report.json",
                labels_override_path=work / "bad_vlm.json",
            )
            self.assertFalse(s_bad["all_verified"])
            self.assertEqual(s_bad["verified_count"], 1)

            # 3) With valid 2-line wrapped observed_text (newline equivalent to space, ℃≡°C) & erased=True -> PASS!
            good_vlm = [
                {"id": "E01", "action": "replace", "original_text": "Original Title", "target_text": "Comprehensive Catalytic Reaction Mechanism at 25 °C (n = 6)", "observed_text": "Comprehensive Catalytic Reaction\nMechanism at 25 ℃ (n = 6)", "verification_method": "vlm_readback"},
                {"id": "D01", "action": "delete", "original_text": "p < 0.05", "target_text": "", "erased": True, "observed_text": "", "verification_method": "vlm_readback"},
            ]
            (work / "labels_verified.json").write_text(json.dumps(good_vlm, ensure_ascii=False), encoding="utf-8")
            s_ok = deliver_outputs.write_outputs(
                case_json_path=inp / "case.json",
                output_dir=out,
                edit_plan_path=work / "edit_plan.json",
                verify_report_path=work / "verify_report.json",
                labels_override_path=work / "labels_verified.json",
                vlm_notes="All labels and erasure verified on 3x zoom strips.",
            )
            self.assertTrue(s_ok["all_verified"], s_ok)
            self.assertEqual(s_ok["verified_count"], 2)
            self.assertEqual(s_ok["missing_plan_ids"], [])

            # /app/output/ hygiene: ONLY figure.png, labels_check.json, result.json!
            out_files = sorted(p.name for p in out.iterdir() if p.is_file())
            self.assertEqual(out_files, ["figure.png", "labels_check.json", "result.json"])
            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res, {"case_id": "G04-R04", "figure": "figure.png", "labels_check": "labels_check.json"})

    def test_cli_help_all_five_scripts_zero_error(self):
        for name in ("inspect_case.py", "plan_edits.py", "patch_pil.py", "audit_figure.py", "deliver_outputs.py"):
            p = subprocess.run([sys.executable, "-B", str(SCRIPTS / name), "--help"], capture_output=True, text=True, check=False)
            self.assertEqual(p.returncode, 0, f"{name}: {p.stderr}")

    def test_bfs_fallback_bilingual_and_json_schema_contract(self):
        try:
            import numpy as np
        except ImportError as exc:
            self.skipTest(f"numpy unavailable: {exc}")
        mask = np.zeros((32, 32), dtype=bool)
        mask[4:8, 5:10] = True
        mask[20:25, 18:24] = True
        boxes = audit_figure._bfs_clusters(mask, pad_iters=1)
        self.assertEqual(len(boxes), 2)

        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir(); work.mkdir(); out.mkdir()
            _make_sample_figure(inp / "original.png")
            (out / "figure.png").write_bytes((inp / "original.png").read_bytes())
            schema_case = {
                "case_id": "G04-BI",
                "output_contract": {
                    "type": "object",
                    "required": ["case_id", "figure", "labels_check", "status"],
                    "properties": {
                        "case_id": {"type": "string"},
                        "figure": {"type": "path", "const": "figure.png"},
                        "labels_check": {"type": "path", "const": "labels_check.json"},
                        "status": {"type": "string"},
                    },
                },
            }
            (inp / "case.json").write_text(json.dumps(schema_case), encoding="utf-8")
            (inp / "task.md").write_text("制作中英双语版图稿：Catalyst -> 催化剂 / Catalyst。\n", encoding="utf-8")
            plan = plan_edits.build_plan(inp)
            self.assertEqual(plan["target_language"], "bilingual")
            (work / "edit_plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
            (work / "verify_report.json").write_text(json.dumps({"status": "PASS", "metrics": {}}), encoding="utf-8")
            vlm = [{"id": plan["edits"][0]["id"], "action": "translate", "original_text": "Catalyst", "target_text": "催化剂 / Catalyst", "observed_text": "催化剂 / Catalyst"}]
            (work / "labels_verified.json").write_text(json.dumps(vlm, ensure_ascii=False), encoding="utf-8")
            s = deliver_outputs.write_outputs(
                case_json_path=inp / "case.json",
                output_dir=out,
                edit_plan_path=work / "edit_plan.json",
                verify_report_path=work / "verify_report.json",
                labels_override_path=work / "labels_verified.json",
            )
            self.assertTrue(s["all_verified"])
            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["status"], "completed")
            self.assertEqual(res["figure"], "figure.png")


if __name__ == "__main__":
    unittest.main()
