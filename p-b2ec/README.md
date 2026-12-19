# Figure Text & Bilingual Layout Fixer (`v8.0.0`)

Deterministic 5-step closed-loop Skill for scientific figure label correction, mathematical/chemical symbol fidelity, long-title balanced wrapping, clean threshold deletion, and Chinese/English/bilingual typography (`G04`).

## Structure
- `SKILL.md`: 5-step closed-loop execution guide (zero `cv2`, zero mandatory `scipy`).
- `scripts/inspect_case.py`: Input contract, image geometry/palette, font & `resources.yaml` discovery.
- `scripts/plan_edits.py`: Strict target-language lock, 4-scenario classifier, and 9-section precision image-edit prompt builder.
- `scripts/patch_pil.py`: Deterministic local PIL patcher (fallback or surgical touch-up on already-edited `figure.png`).
- `scripts/audit_figure.py`: Quantitative structural/color/pixel-change auditor with pure-Python BFS fallback & 3x zoom `BEFORE | AFTER | DIFF` strips.
- `scripts/deliver_outputs.py`: Truthful VLM/OCR read-back verifier (`labels_check.json`) & contract-validated `result.json` writer.
- `references/prompt_and_typography.md`: Scenario templates, atomic wrapping rules, and read-back schema.
- `tests/test_g04_v8.py`: Offline unit & 4-scenario integration tests (`python3 -B -m unittest discover -s tests -v`).
