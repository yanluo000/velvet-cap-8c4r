---
name: figure-text-bilingual-fixer
description: >-
  Fix spelling errors, scientific symbols, formulas, long titles, threshold
  deletions, and Chinese/English/bilingual label typesetting on scientific
  figures while preserving original diagram structure, layout, and locked
  language version. Produces clean figure.png, labels_check.json, and result.json.
license: MIT
metadata:
  version: "8.0.0"
  compatibility: "Python 3.9+ with Pillow & numpy (zero cv2, zero mandatory scipy)"
---

# Scientific Figure Text Correction & Bilingual Label Typesetting (G04 · v8.0.0)

This skill guides an AI agent through a deterministic 5-step closed loop for editing labels on scientific raster figures (`/input/original.png`) without altering non-target graphics, colors, curves, arrows, or scientific relationships.

All helper scripts live under `/skills/weekly-skill/scripts/` (or `./scripts/` relative to this file) and use **zero `cv2`** and **zero mandatory `scipy`** (pure stdlib + optional `Pillow`/`numpy`).

## Mandatory Step 0 — Read All Inputs & Environment Resources First

Before making any decision or calling any model, read:
1. `/input/task.md` — exact label corrections, symbol/formula fixes, deletions, or layout requests.
2. `/input/case.json` — `case_id`, `input_files`, `output_root` (`/app/output`), and `output_contract`.
3. `/input/capability_scope.json` — allowed operations and language/scope boundaries.
4. `/input/font_rules.json` — required font families, hierarchy, sizing, and language rules.
5. `/input/terms.json` (if present) — confirmed English-to-Chinese or bilingual glossary.
6. `environment/resources.yaml` (check `/app/environment/resources.yaml` or `environment/resources.yaml`) — declared image-editing / image-generation APIs or CLIs and VLM / OCR verification tools (never print secret values).

## Non-Negotiable Scientific & Language Rules

- **Lock the target language version**: NEVER translate an English figure into Chinese merely because `/input/task.md` is written in Chinese. Only translate when `capability_scope.json`, `terms.json`, or `task.md` explicitly requests Chinese or bilingual output. Conversely, when `terms.json` is given for Chinese conversion, translate **100%** of mapped terms with zero omissions.
- **Never drop scientific qualifiers**: When a replacement label or title is longer than the original, use balanced 2-line wrapping and slight font scaling — NEVER omit qualifiers, units, statistical conditions (`p < 0.05`, `n = 6`), or chemical/biological prefixes, and NEVER split atomic units (`25 °C`, `10⁻³`, `CO₂`) across lines.
- **Exact symbol & formula fidelity**: Preserve Greek letters (`α, β, γ, μ, Δ`), subscripts/superscripts (`CO₂`, `R²`, `10⁻⁶`), inequalities (`≤, ≥, ±`), and SI units verbatim.
- **Preserve non-target graphics**: Arrows, boxes, icons, curves, color palettes, canvas aspect ratio, and untouched labels must remain identical to `/input/original.png`.
- **Clean `/app/output/` hygiene**: Keep all intermediate drafts, prompts, strips, and reports in `/app/work/`; place ONLY the `output_contract` deliverables (`figure.png`, `labels_check.json`) and `result.json` in `/app/output/`.

---

## 5-Step Closed-Loop Workflow

### Step 1 — Inspect Inputs, Original Image & Runtime Resources
```bash
S=/skills/weekly-skill/scripts
python3 -B "$S/inspect_case.py" --input-dir /input --out /app/work/inspect_report.json
```
Confirm `image.width`, `image.height`, `image.aspect_ratio`, `image.estimated_bg_hex`, `resources.image_edit_tools`, `resources.vlm_ocr_tools`, `terms_summary`, `font_rules`, and `capability_scope`.

### Step 2 — Build Locked Edit Plan & 9-Section Precision Prompt
Parse every requested edit from `/input/task.md` (and `/input/terms.json` if present). If `task.md` contains prose edits not captured by `terms.json` or arrow patterns, save the complete list to `/app/work/edits.json` (`id, action, original_text, target_text, location_hint`), then run:
```bash
python3 -B "$S/plan_edits.py" \
  --input-dir /input \
  --inspect-report /app/work/inspect_report.json \
  --out /app/work/edit_plan.json \
  --prompt-out /app/work/image_edit_prompt.txt
```
*(Pass `--edits-json /app/work/edits.json` when supplying explicit parsed edits, and `--target-language en|zh|bilingual|preserve_original` only if overriding auto-detection.)*

`plan_edits.py` locks `target_language`, selects one of 4 scenario templates (`targeted_typo`, `glossary_translate`, `formula_fix`, `long_title_and_delete`), and writes numbered checklists for **every glossary term, target-only formula/symbol/unit, and clean deletion item** into `/app/work/image_edit_prompt.txt`. See [references/prompt_and_typography.md](./references/prompt_and_typography.md).

### Step 3 — Generate `/app/output/figure.png`
1. **Primary path (platform image-edit model — direct clean output)**: Use the image-editing / image-generation tool declared in `environment/resources.yaml`:
   - Pass the clean `/input/original.png` as reference image and the locked prompt from `/app/work/image_edit_prompt.txt`.
   - Match the original canvas aspect ratio and resolution (`inspect_report.json`).
   - Save directly to `/app/output/figure.png` (**do NOT run blind auto-box compositing over a clean full-model edit**, as auto-boxes can clip expanded titles or leave faint deleted thresholds behind).
2. **Surgical fallback / single-defect touch-up (`patch_pil.py`)** — distinguish the base image carefully:
   - **No image-edit tool available** (pure fallback from original):
     ```bash
     python3 -B "$S/patch_pil.py" --input /input/original.png --output /app/output/figure.png --patches-json /app/work/patches.json
     ```
   - **Fixing 1–2 residual typos or faint deletion traces on an already model-edited `/app/output/figure.png`** (NEVER pass `/input/original.png` as `--input`, or you wipe out prior successful edits!):
     ```bash
     python3 -B "$S/patch_pil.py" --input /app/output/figure.png --output /app/work/figure_patched.png --patches-json /app/work/patches.json
     ```
     Re-run Step 4 on `/app/work/figure_patched.png` against `/input/original.png`; ONLY after full verification passes, promote via `cp /app/work/figure_patched.png /app/output/figure.png`.

### Step 4 — Quantitative Pixel Audit & Mandatory VLM/OCR Per-Label Read-Back
First run quantitative structural & pixel audit (also emits 3× zoomed `BEFORE | AFTER | DIFF` strips in `/app/work/zoom_strips/`):
```bash
python3 -B "$S/audit_figure.py" \
  --original /input/original.png \
  --candidate /app/output/figure.png \
  --scenario <scenario_from_edit_plan> \
  --strips-dir /app/work/zoom_strips \
  --out /app/work/verify_report.json
```
Confirm `status == "PASS"` (`aspect_ratio_diff <= 0.03`, non-blank, `grid_corr` & `color_hist_cosine` above scenario thresholds, `changed_pixel_ratio` within range, zero 2px edge clipping).

**Mandatory VLM/OCR Per-Label Read-Back (whenever `resources.vlm_ocr_tools` is non-empty)**:
Call the declared VLM or OCR tool on `/app/output/figure.png` (and `/app/work/zoom_strips/strip_*.png` for tiny formulas/typos) to read back **every single target label** against `edit_plan.json`:
1. **Text & symbol fidelity**: zero typos, zero missing Greek letters, subscripts/superscripts (`CO₂`, `R²`, `10⁻⁶`), inequalities (`≤, ≥, ±`), or units.
2. **Strict language lock**: zero accidental EN→ZH translation on English-locked figures; zero untranslated `terms.json` entries on Chinese/bilingual figures.
3. **Clean layout & deletion**: long titles wrapped cleanly with zero overlap/clipping; deleted thresholds/annotations completely erased with zero ghost residue.
4. **Immediate targeted feedback & retry (up to 3 rounds)**: If ANY single item fails, list the exact failing label(s) and observed defect(s) explicitly in the next image-edit prompt (or touch up via `patch_pil.py` on `/app/output/figure.png`), regenerate, and re-run BOTH `audit_figure.py` and VLM/OCR read-back. Record honest per-label read-back (`observed_text` or `erased: true`) in `/app/work/labels_verified.json`.

### Step 5 — Write Truthful `labels_check.json` & Contract-Validated `result.json`
```bash
python3 -B "$S/deliver_outputs.py" \
  --case-json /input/case.json \
  --edit-plan /app/work/edit_plan.json \
  --verify-report /app/work/verify_report.json \
  --labels-json /app/work/labels_verified.json \
  --edit-method image_edit_model \
  --vlm-notes "<concise summary of actual VLM/OCR read-back>"
```
Confirm exit code `0`, `"status": "OK"`, `"all_verified": true` (when read-back passed), and that `/app/output/` contains ONLY the clean `output_contract` artifacts (`figure.png`, `labels_check.json`) and `result.json`.
