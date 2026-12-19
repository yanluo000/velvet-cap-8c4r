# Reviewer Guide — `figure-text-bilingual-fixer` v8.0.0

1. **Quick Offline Verification** (pure stdlib + optional Pillow/numpy, zero network):
   ```bash
   python3 -B -m unittest discover -s tests -v
   ```
2. **Core Guarantees Audited**:
   - **Language Lock**: Chinese task prose cannot leak Chinese text onto English-locked figures (`plan_edits.py`).
   - **No Destructive Auto-Box Clipping**: Platform image-edit model produces `/app/output/figure.png` directly; `patch_pil.py` supports surgical touch-up on already-edited outputs without wiping prior edits.
   - **Quantitative Fidelity + Mandatory Real Read-Back**: `audit_figure.py` checks aspect ratio, `64x64` `grid_corr`, `8^3` RGB `color_hist_cosine`, changed regions (with pure-Python BFS fallback if `scipy` is absent), 2px edge clipping, and generates 3x zoomed strips; `deliver_outputs.py` never marks `all_verified: true` without real per-label `observed_text` / `erased` read-back.
   - **Spotless `/app/output/`**: Contains only the `output_contract` artifacts (`figure.png`, `labels_check.json`) and `result.json`.
