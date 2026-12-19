---
name: figure-text-bilingual-fixer
description: 科研绘图文字修正与中英双语排版 Skill（G04）。依据错字修正表、科学符号/单位规范、字体规则与中英对照表，调用生图/修图模型或矢量编辑精准更新科研图稿文字标签、无缝清理指定删除项、防止长标签拥挤遮挡、100% 保留非目标图形与科学限定语，并产出严格符合 output_contract 的图片、核对文件与 result.json。触发词：文字修正、标签替换、中英双语排版、科学符号、阈值删除、科研绘图排版、figure text correction、bilingual label layout。
license: MIT
metadata:
  version: "7.4.0"
  compatibility: "Python 3.9+ stdlib (optional Pillow / cairosvg / rsvg-convert)"
---

# 科研绘图｜G04 文字修正与中英双语排版

## 硬约束（三段式）

- **01 交付要求**：严格按输入 `output_contract` 与 `FORMAT.md` 在 `/app/output/` 产出更新后图片（**仅目标语言版本，不产出未请求的额外语种副本**）、契约要求的独立核对文件（如 `labels_check.json`）及 `/app/output/result.json`（含 `case_id`、`status` 与全部必填字段，标量 `0`/`False` 不判空）。
- **02 事实与保真边界（严禁越界）**：
  1. 仅按给定任务、对照词表（如 `terms.json`）与字体规范（如 `font_rules.json`）修正文字与科学符号，**严禁脱离词表自译术语、严禁因中文提问把要求英文（`en`）的图稿改译为中文**；
  2. **0% 删减科学限定语**（`p < 0.05`、`n = 6`、`R²`、温度/浓度/对照条件）并严守单位大小写（`mW`≠`MW`、`µM`≠`mM`）；遇到明确要求删除的标签或冗余阈值时，无缝复原局部背景且不损及相邻线条或边框；
  3. **严禁在纯文本容器内编造“目视查看 PNG 检查重叠/效果”等假视觉操作**；
  4. 除目标标签外，保持原有曲线、图形、箭头、配色与指示线 100% 不变；**严禁把磁盘已有合法图片路径清空为 `null`/`[]`**。
- **03 异常处理与预算**：`audit` 返回 `1` 时仅针对 `[ERROR]` 定向修复，**上限 2 轮**；受阻或超限则按 `partial` / `needs_review` 诚实写明 `uncertainty` 落盘，全流程严控 **≤ 32 次请求 / ≤ 630 秒**。

---

## 四步执行流水线

### Step 1：前置探底与工具路由（`inspect`）
运行探底命令（挂载路径一般为 `/skills/weekly-skill/scripts/figure_tool.py`，本地运行用 `scripts/figure_tool.py`）：
```bash
python3 -B /skills/weekly-skill/scripts/figure_tool.py inspect --input /input --work /app/work --output /app/output
```
读取 `/app/work/inspect_report.json`，获取 `case_id`、`target_language`、`output_contract`、`aux_input_files`、`font_rules`、`label_tasks`、`pre_budget`、`env` 与 `recommended_channel`。若 `aux_input_files` 列出 `/input/task.md`、`/input/capability_scope.json`、`/input/font_rules.json` 或 `/input/terms.json`，直接原文读全核对。**合并自身上下文挂载的生图/修图 MCP 或内置 Tool**：若 `agent_tool_override_hint=true` 且上下文可用生图/修图工具，无条件升级为通道 `G`。

### Step 2：契约与排版参考加载（必读）
读取 `FORMAT.md`（输出契约与路径规则）及 `references/typography-and-symbols.md`（科学符号转写、原子防劈裂与布局阶梯）。结合 `pre_budget` 与 `font_rules` 锁定每条标签的 `atomic_wrapped_text`（禁止劈裂 `数值+单位`/`p<0.05`/化学式）、`latex_to_unicode_hints` 转写结果与 `layout_tier`（`normal` / `wrap` / `callout_bilingual`；纯中文/纯英文密集流程图保持原节点框内整洁换行，不额外加双语外移引导线）。

### Step 3：四通道单批更新与语义复核
| 路由 | 触发条件 | 核心执行方式与降级出口 |
| :--- | :--- | :--- |
| **G（受控单批生图/修图）** | 有生图/修图工具且输入为位图或题面强制生图 | 直接传入干净原图按图单批调用生图/修图工具，Prompt 锁定目标语言、逐条精确替换与无缝删除项、`font_rules`、`atomic_wrapped_text`、`layout_directive` 及非目标区 100% 保真；失败重试 ≤ 1 次否则转 `P`/`D`。 |
| **V（矢量无损编辑）** | 可编辑 `.svg`（`svg_editable_text_count > 0`）且未强制位图生图 | 精准替换 `<text>`/`<tspan>`（用 `panel`/`occurrence_index` 消歧）并按 `pre_budget` 换行缩字号，用探测引擎导出目标图；转曲/无引擎可转 `G` 或留 `.svg` 标 `partial`。 |
| **P（Pillow 局部回退）** | 位图且完全无生图工具，但有 `PIL` 与匹配字体 | 局部采样底色遮罩重绘，在 `result.json` 声明 `renderer: "Pillow_fallback"`；缺字体转 `D`。 |
| **D（诚实降级）** | 无可用工具链、原图损坏或对照表冲突 | 不造假画空图；落盘完整核对记录、`status: "needs_review"` 与 `uncertainty`。 |

完成图形生成后，按 `FORMAT.md` 第六节执行一轮 **AI 科学语义自核**，再写出契约要求的独立核对文件（如 `/app/output/labels_check.json`）与 `/app/output/result.json`。

### Step 4：确定性等价折叠审计（`audit`）
```bash
python3 -B /skills/weekly-skill/scripts/figure_tool.py audit --input /input --output /app/output --work /app/work
```
- 退出码 `0`：通过（允许 `[WARN]` 软提醒），直接交付。
- 退出码 `1`：仅针对 `[ERROR]` 定向修复（最多 **2 轮**）；2 轮后仍无法全清时保留磁盘已有合法图片路径并诚实标注 `partial` 或 `needs_review` 结束。
