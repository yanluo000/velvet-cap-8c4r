# 科研绘图｜G04｜文字修正与中英双语排版 — 参赛 Skill 说明（v7.4.0）

## 一、好任务（解决什么真实问题）

- **适用场景与典型输入**：面向科研论文与学术汇报中的图片文字定点纠错（拼写/大小写/化学式与数学上下标）、科学单位与统计标注规范化、冗余阈值/标签干净删除、以及按确认词表进行中文/英文/中英双语重排；典型输入包括 `/input/case.json`、`/input/task.md`、原图（`.png`/`.jpg`/`.svg` 等）以及可选的 `/input/capability_scope.json`、`/input/font_rules.json` 与 `/input/terms.json`。
- **期望产出**：严格遵循 `output_contract` 的单一目标语言更新图（如 `/app/output/figure.png`）、完整逐条核对记录（内联 `label_checks` 或独立 `/app/output/labels_check.json`）及规范 `/app/output/result.json`。
- **能力边界（明确不处理）**：限定于给定准确文本、确认词表与指定目标语言范围内的文字修正与排版；不脱离词表自行创译专业术语，不删减实验/统计限定语（如 `p < 0.05`、`n = 6`、温湿度与对照条件），不伪造纯文本容器内的“肉眼视觉查图”操作。
- **为什么值得做**：在官方纯文本推理容器（DeepSeek Harness）中，无 Skill 基线模型极易因中文提问惯性把要求保持英文（`en`）的图稿误译为中文、在长标签替换或双语排版时劈裂 `数值+单位`/`p < 0.05` 导致遮挡、或遗漏 `kv_dict` 路径契约要求的独立核对文件 `labels_check.json`。

---

## 二、好作品（方案架构、文件分工与核心机制）

采用“**6 文件轻量化双脚本外骨骼**”架构（100% Python 3.9+ 标准库零强依赖，可选安全调用 `PIL`/矢量栅格化工具并平滑降级）：

- **`SKILL.md`**：YAML frontmatter 触发定义、三段式硬约束（交付要求 / 事实与保真边界 / 异常与预算护栏）与四步流水线（`inspect` → 必读契约与排版规范 → G/V/P/D 四通道单批执行与 AI 科学语义复核 → `audit`）。
- **`FORMAT.md`**：异构 `output_contract`（`json_schema` 含 `allOf`/`$defs`、`field_list`、`kv_dict` 含 `type: "path"` 必选文件、`fallback_default`）适配规范、多基准相对路径解析、`label_checks` / `labels_check.json` 最小 Schema、`status` 零清空铁律与第六节 AI 科学语义复核清单。
- **`references/typography-and-symbols.md`**：LaTeX→Unicode 科学符号转写对照表、等效视觉宽度比 `width_ratio` 与原子词元防劈裂锁（`数值+单位`、`p < 0.05`、化学式）、三阶布局阶梯（`normal` / `wrap` / `callout_bilingual`）、单语密集流程图原框换行护栏、指定删除项无缝去字规则与 CJK 安全字体栈。
- **`scripts/probe_lib.py`**：纯标准库只读探测模块——优先从 `capability_scope.json` 与 `case.json` 锁定目标语言；发现 `aux_input_files`（`terms.json`、`font_rules.json`、`capability_scope.json`）供模型原文通读而不误解析未知结构词表；解析异构契约与 `required_path_files`；探测光栅魔数/宽高/可选 `PIL` 单色死图与命名空间无关 SVG `<text>`/`<tspan>`；计算 `pre_budget` 宽度比与原子换行文本；安全解析 `environment/resources.yaml`（保留 `api_key_env` 与 `${VAR}` 指针，仅脱敏硬编码字面凭证）。
- **`scripts/figure_tool.py`**：双子命令 CLI 入口（`inspect` 与 `audit`）。`audit` 仅对契约违约、必选文件（含 `figure.png` 与 `labels_check.json`）缺失/损坏、语言硬冲突、数字/单位/科学限定语丢失及虚假成功返回 `rc=1`（上限 2 轮定向修复）；同形符号（`μ≡µ`、`℃≡°C`、`−≡-`）、无 OCR 位图提示与启发式溢出仅作 `[WARN]`（`rc=0`），防止无效返修消耗预算。
- **`SUBMISSION.md`** 与 **`GITHUB_URL.txt`**：参赛说明与公开仓库树链接。

### 复用与调用方式
```bash
python3 -B /skills/weekly-skill/scripts/figure_tool.py inspect --input /input --work /app/work --output /app/output
# 按 inspect_report.json、FORMAT.md 与 references/typography-and-symbols.md 执行对应通道生成图稿与核对文件
python3 -B /skills/weekly-skill/scripts/figure_tool.py audit --input /input --output /app/output --work /app/work
```

---

## 三、好效果（本地验证证据与客观局限）

> **验证边界声明**：以下数据均来自本地自动化黑盒/单元测试与公开 `G04-R01 ~ G04-R04` 契约结构夹具实测，非隐藏线上评分结果；本地测试仅验证契约解析、语言锁、符号/限定语守恒、排版预预算、路径与产物审计及 SVG/PNG 魔数校验，不替代线上外部生图模型的真实像素级视觉渲染效果。

### 1. 自动化测试与消融验证（`round_v7.4.0/tests/test_v740_figure_fixer.py`）
- **运行命令**：`python -B -m unittest discover -s tests -p "test_*.py" -v`
- **实测结果**：**9 / 9 全部通过（`OK`，耗时 `7.045s`）**，包内 `__pycache__` / `.pyc` / 二进制文件数为 **`0`**。
- **关键实测覆盖项**：
  1. **4 组公开 `G04-R01 ~ G04-R04` 真实 `case.json` 契约回归**：验证 `kv_dict` 路径契约（`figure.png` + `labels_check.json`）、`capability_scope.json` 目标语种识别、`font_rules.json` 透传、以及 `G04-R02` 多分区 `terms.json`（含非标准键 `keep_as_english` / `confirmed_translations`）零误解析且 `inspect + audit` 一次通过（兼容 `status: "success"` 与 `"completed"`）。
  2. **必选文件防漏消融**：缺失或损坏 `/app/output/labels_check.json` 时 `audit` 确定性拦截（`rc=1`），合法 JSON（任意合理内部键名）零摩擦通过（`rc=0`）。
  3. **中文提问英文图陷阱消融**：中文 `task.md` 搭配 `capability_scope.json` 的 `en` 模式准确锁定 `en`，当核对表混入中文译文时 `LANGUAGE_VIOLATION`（`rc=1`）精准拦截。
  4. **等价符号折叠与科学限定语守恒**：验证 `μ≡µ`、`℃≡°C`、`−≡-` 正常折叠放行（`rc=0`），删除 `p < 0.05` 时 `LABEL_OR_SYMBOL_MISMATCH`（`rc=1`）精准拦截。
  5. **排版预预算与防误判**：验证 `15.2 mg/mL`、`1.2×10⁻⁶ cm⁻²`、`p < 0.05`、`10 Ω` 原子不劈裂；单语 `zh`/`en` 不触发 `callout_bilingual`；双语 >2.2x 准确触发 `callout_bilingual` 双行排版。
  6. **异构契约与安全边界**：验证 `json_schema`（`allOf`/`$defs`/`$ref`）、标量 `0`/`False` 不判空、Schema 元关键字泄漏拦截、`needs_review` 必须带 `uncertainty`、`resources.yaml` 保留 `api_key_env`/`${VAR}` 且脱敏字面凭证、SVG `<tspan>` 校验与 `PIL` 单色空白图拦截。

### 2. 已知局限
- 纯文本容器无内建视觉 OCR 引擎，对位图成图仅能完成文件存在性、魔数/解码完整性、非单色空白图、宽高比漂移提示与结构化核对表审计（显式输出 `UNVERIFIABLE_BITMAP_OCR` 软提醒），最终位图渲染清晰度仍取决于平台挂载的生图/修图模型能力。
- 若沙盒无生图/修图工具且缺失中文字体，将按 `partial` 或 `needs_review` 诚实降级并写入 `uncertainty`，不强行产出乱码图。
