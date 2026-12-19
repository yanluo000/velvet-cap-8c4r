# Figure Text & Bilingual Layout Fixer (`figure-text-bilingual-fixer` v7.2.0)

面向 **G04 科研绘图·文字修正与中英双语排版** 的极轻量化、零幻觉双脚本引擎（纯标准库核心 `scripts/label_fix_guard.py` + 可选回退/局部合成工具 `scripts/typeset.py`）。

## 核心架构
- **`inspect` 前置探底与定量排版预算**：统一解析 `terms.json`/`terms.csv`/`.tsv`/`case.json` 内嵌表/`task.md` Markdown 表格、`capability_scope.json`、`font_rules.json` 与 `environment/resources.yaml`（保留 `api_key_env`/`${VAR}` 并隐去硬编码密钥）；输出每条标签的等效宽度比 `width_ratio`、三阶梯 `layout_tier`（`normal` / `wrap` / `callout_bilingual`）、原子防劈裂 `atomic_wrapped_text`、`LaTeX→Unicode` 转写提示与四通道路由（`G` / `V` / `P` / `D` + `agent_tool_override_hint`）。
- **`patch-svg` 可编辑 SVG 无损编辑通道（Channel V）**：支持按 `occurrence_index` / `panel` 消歧替换 `<text>`/`<tspan>`，自动按 `atomic_wrapped_text` 与 `layout_tier` 断行并分级缩字号（副行 80%），可选经 `rsvg-convert`/`resvg`/`cairosvg` 栅格化。
- **`audit` 等价折叠确定性审计**：自动识别 `json_schema`（含 `$defs`/`allOf`/`status.enum`）、`kv_dict`、`field_list` 与 `fallback_default`，严禁元关键字泄漏且不把 `0`/`False` 判空；折叠 `μ≡µ`、`℃≡°C`、`−≡-≡–` 校验数字+单位+核心科学符号+`p<0.05`/`n=6`/括号限定语，核验磁盘图片魔数/单色空白图与单一目标语种目录洁净，绝不清空已落盘有效图片路径。

## 离线验证
```bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```
