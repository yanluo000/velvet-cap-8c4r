# G04 Prompt Scenarios, Typography & Read-Back Schema Reference

## 1. Four Scenario Strategies (`plan_edits.py`)
- **`targeted_typo`**: Local 1–5 token corrections on an existing figure. Lock original language strictly; match exact font weight/size/color and background fill; zero redraw of curves, arrows, or boxes.
- **`glossary_translate`**: Full or multi-label conversion guided by `terms.json`. Every entry in the numbered glossary checklist must be applied verbatim (100% coverage, zero self-invented paraphrases); preserve scientific acronyms/numbers/units unchanged unless mapped.
- **`formula_fix`**: Multi-spot mathematical/chemical notation edits (`α, β, μ, Δ`, `CO₂`, `R²`, `10⁻⁶`, `≤, ≥, ±`, `°C`, `μm`). Only target/kept symbols appear in the verbatim symbol checklist (replaced wrong symbols are automatically excluded).
- **`long_title_and_delete`**: Expanded titles + threshold/annotation removals. Wrap long titles across 2 balanced lines with inner padding — never drop scientific qualifiers; erase deleted thresholds seamlessly into local background with zero faint ghost residue.

## 2. Atomic Wrapping & Bilingual Hierarchy
- Never split `number + unit` (`25 °C`, `15.2 mg/mL`, `10⁻⁶ cm⁻²`), `p < 0.05`, `n = 6`, or chemical formulas (`CO₂`, `H₂O₂`) across lines.
- For Chinese-English bilingual labels, place primary language on line 1 and secondary language on line 2 at ~80% font size (unless `font_rules.json` specifies otherwise).

## 3. `/app/work/labels_verified.json` Read-Back Format
```json
{
  "labels": [
    {
      "id": "E01",
      "action": "replace",
      "original_text": "MAPs",
      "target_text": "MMPs",
      "observed_text": "MMPs",
      "verification_method": "vlm_readback",
      "location_hint": "Top-left pathway box",
      "notes": "Verified sharp glyph and unchanged arrow"
    },
    {
      "id": "D02",
      "action": "delete",
      "original_text": "p < 0.05",
      "target_text": "",
      "erased": true,
      "observed_text": "",
      "verification_method": "vlm_readback",
      "location_hint": "Dashed threshold line",
      "notes": "Completely removed with clean background restoration"
    }
  ]
}
```
- `deliver_outputs.py` checks `observed_text` against `target_text` (folding only equivalent whitespace/Unicode micro/degree/minus forms, strictly rejecting any spelling/unit/symbol error) and requires `erased: true` or empty `observed_text` for deletions.
