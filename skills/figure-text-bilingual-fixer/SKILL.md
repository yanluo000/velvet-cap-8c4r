---
name: figure-text-bilingual-fixer
description: Correct scientific figure labels, scientific symbols/units, and English/Chinese/bilingual typography under strict non-target preservation (G04). Uses a lightweight 4-channel pipeline (inspect -> G image-edit / V lossless SVG / P Pillow fallback / D honest degradation -> equivalence-folded audit) with quantitative visual-width pre-budgeting, atomic non-splitting line wrap, LaTeX-to-Unicode normalization, multi-panel disambiguation, and heterogeneous output_contract validation.
license: MIT
metadata:
  version: "7.2.0"
  compatibility: "Python 3.9+ stdlib (optional Pillow / rsvg-convert / resvg / cairosvg)"
---

# 科研绘图｜G04 文字修正与中英双语排版（v7.2）

## 三条硬红线

1. **严格对齐契约与单一目标语种**：严格按 `/input/case.json` 的 `output_contract` 在 `/app/output/` 交付目标语言版本图片、逐条 `label_checks` 与 `/app/output/result.json`（标量 `0`/`False` 绝不判空，严禁泄漏 Schema 元关键字，不输出未请求的额外语种副本）。
2. **科学保真与事实零越界**：
   - 仅按给定对照表修正标签与符号，**严禁因中文题面提示把要求 `en` 的图稿译为中文，严禁脱离对照表臆造术语**；
   - **0% 删减科学限定语**（`p < 0.05`、`n = 6`、`R²`、温度/浓度/对照条件）及单位大小写（`mW`≠`MW`、`µM`≠`mM`）；
   - 保持非目标曲线、坐标轴、图例与配色原样不变；**绝不把磁盘已有合法图片路径清空为 `null`/`[]`**。
3. **零假视觉操作与预算上限**：**严禁在纯文本容器内编造“已肉眼查看 PNG 检查重叠/效果”等假视觉检查**；`audit` 返回 `1` 时仅定向修复 `[ERROR]`（最多 **2 轮**），全流程严控 **≤ 32 请求 / ≤ 630 秒**。

---

## 四步执行流水线

### 第 1 步：前置探底、排版预预算与通道路由（`inspect`）
```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
python3 -B "$SKILL_DIR/scripts/label_fix_guard.py" inspect \
  --input /input --work /app/work --output /app/output
```
阅读 `/app/work/inspect_report.json`（及 `/app/work/inspect_summary.md`），锁定 `case_id`、`target_language`、`output_contract`（含 `required_fields`、`required_files`、`status_enum`）、`label_tasks`、`layout_budget` 与 `recommended_channel`。
- **合并运行时挂载工具**：若 `agent_tool_override_hint=true` 且上下文挂载了生图/修图 MCP 或内置 Tool，**无条件升级为通道 `G`**！

### 第 2 步：加载排版与契约参考
按需阅读 [references/contract-schema.md](references/contract-schema.md) 与 [references/typography-layout-guide.md](references/typography-layout-guide.md)。依据 `layout_budget` 锁定每条标签的 `atomic_wrapped_text`（防劈裂 `数值+单位`/`p<0.05`/化学式）、`latex_to_unicode_hints` 与 `layout_tier`（`normal` / `wrap` / `callout_bilingual`）。

### 第 3 步：四通道精准执行与产物落盘
| 通道 | 触发条件 | 核心执行方式与出口 |
| :--- | :--- | :--- |
| **G（受控单批生图/修图）** | 位图输入或题面强制生图，且存在生图/修图工具（`resources.yaml` 或运行时挂载 Tool） | 直接传入干净 `/input/<原图>`，在单批 Prompt 中锁死 `target_language`、每条 `atomic_wrapped_text`、`layout_directive`（`callout_bilingual` 主行 100% + 副行 80% + 空白区细引导线）、多子图 `panel`/`occurrence_index` 锚点及非目标图形像素保真。仅当局部微改出现非目标区漂移时可选调用 `scripts/typeset.py composite --auto-boxes` 锁定底图；生图失败重试 ≤ 1 次，否则转 `P`/`D`。 |
| **V（可编辑 SVG 无损编辑）** | `.svg` 含匹配 `<text>` 且未强制位图生图 | 用 `label_fix_guard.py patch-svg --input-svg ... --output-svg ... --edits ...`（或直接精准改 `<text>`/`<tspan>`）完成 `panel`/`occurrence_index` 消歧与原子断行缩字号，按探测引擎导出 PNG；无栅格引擎则保留 `.svg` 并如实标 `partial`。 |
| **P（Pillow 局部回退）** | 位图输入且完全无生图工具，但存在 `PIL` 与可用字体 | 调用 `scripts/typeset.py render` 采样底色与自适应文字反差重绘，并在 `result.json` 注明 `renderer: "pillow_fallback"`；缺字体转 `D`。 |
| **D（诚实降级）** | 无可用图形工具链、原图损坏或对照表冲突 | 严禁伪造空图；落盘完整 `label_checks`、`status: "needs_review"` 与具体 `uncertainty`。 |

完成图稿后，按 [references/contract-schema.md](references/contract-schema.md) 末尾清单做一轮科学语义自核，写出 `/app/output/result.json`（若 `output_contract.status_enum` 声明了合法状态值则严格匹配之，否则成功时写 `"completed"` 或 `"success"`）。

### 第 4 步：确定性等价折叠审计（`audit`）
```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
python3 -B "$SKILL_DIR/scripts/label_fix_guard.py" audit \
  --input /input --output /app/output --work /app/work
```
- 退出码 `0`：通过（`[WARN]` 为软提示，无需返修），直接简明汇报交付物、改动摘要与任何受限说明。
- 退出码 `1`：仅针对 `[ERROR]` 定向修复（上限 **2 轮**）；若 2 轮后仍受环境限制，保留磁盘合法图片路径并诚实标 `partial` / `needs_review` 收口。
