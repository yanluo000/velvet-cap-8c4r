# 科研绘图·文字修正与中英双语排版（v7.2.0）

## 好任务

科研插图在投稿与双语展示中频繁面临错字、科学符号/上下标退化（`µM` 变 `uM`、`CO₂` 变 `CO2`、`cm⁻²` 变 `cm2`）、中文提示词导致英文图被误译、长双语标签拥挤遮挡曲线，以及纯文本评测沙盒编造“目视看图”或清空磁盘合法产物等痛点。本 Skill 通过极简四步闭环解决全链路稳定性与科学保真问题。

## 好作品

以精炼 [SKILL.md](SKILL.md) 为入口，核心纯标准库工具 `scripts/label_fix_guard.py` 配合可选 `scripts/typeset.py` 驱动：
1. **前置探底与定量排版预算（`inspect`）**：全格式解析对照表（`terms.json`/`terms.csv`/`.tsv`/`case.json` 内嵌表/`task.md` Markdown 表格），计算每条标签的等效视觉宽度比 `width_ratio`、`LaTeX→Unicode` 转写、原子防劈裂 `atomic_wrapped_text` 与三阶梯 `layout_tier`（`normal` / `wrap` / `callout_bilingual`），并输出四通道路由（`G` 受控单批生图 / `V` 可编辑 SVG 无损编辑 / `P` Pillow 回退 / `D` 诚实降级）及运行时工具升级提示 `agent_tool_override_hint`。
2. **零仪式摩擦执行与纯文本防幻觉**：严禁在纯文本容器编造假目视看图；对可编辑 `.svg` 提供原生 `patch-svg` 无损编辑与多子图消歧，对位图优先单批结构化生图 Prompt 直接锁定主副行字号与空白区引导线。
3. **等价折叠硬审计（`audit`）**：自适应异构 `output_contract`（含 `json_schema`/`$defs`/`allOf`/`status.enum`/`kv_dict`/`field_list`），折叠 `μ≡µ`、`℃≡°C`、`−≡-≡–` 严守数字/单位/科学符号/`p<0.05`/`n=6`/括号限定语与语种锁，不清空已落盘合法图片路径，位图无 OCR 仅作软告警防止死循环。

## 好效果

全部验证基于本地离线合成夹具（覆盖 4 通道 `G/V/P/D`、异构契约、SVG `<text>`/`<tspan>` 多子图消歧、原子防劈裂与 `LaTeX→Unicode`、中英文语种陷阱、等价折叠、诚实降级、可选 Pillow 回退/合成与 10 项对抗消融探针），0 失败、0 跳过、0 字节码残留。
- 边界声明：在无视觉能力的纯文本容器中，位图文字最终像素呈现依赖所调用的外部生图/修图模型能力，脚本已显式输出 `UNVERIFIABLE_BITMAP_OCR` 软告警而不虚构视觉检查结论。
