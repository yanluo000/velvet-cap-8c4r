# Reviewer Guide — `figure-text-bilingual-fixer` (v7.2.0)

1. **轻量入口与红线**：检查 [SKILL.md](SKILL.md)（52 行零冗余）、[references/contract-schema.md](references/contract-schema.md) 与 [references/typography-layout-guide.md](references/typography-layout-guide.md)，确认明确禁止在纯文本容器内编造假视觉检查，且全流程收敛在 `inspect → 执行（G/V/P/D）→ audit`。
2. **零强依赖核心**：[scripts/label_fix_guard.py](scripts/label_fix_guard.py) 100% Python 3 标准库可运行（可选利用 Pillow 与 SVG 栅格引擎），[scripts/typeset.py](scripts/typeset.py) 仅作为可选 Channel-P 局部回退与局部合成工具。
3. **离线验证**：
   ```bash
   python3 -B -m unittest discover -s tests -v
   python3 -B benchmarks/run_ablation.py
   ```
