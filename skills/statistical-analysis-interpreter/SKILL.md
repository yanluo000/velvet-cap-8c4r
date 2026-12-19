---
name: statistical-analysis-interpreter
description: >-
  Deterministic scientific statistical analysis, distribution-matched 300-DPI
  diagnostic plotting, and evidence-bound interpretation engine for CSV/TSV/JSON
  and read-only SQLite inputs. Automates 7-pillar quality & assumption audits
  (missingness, outliers, duplicates, Shapiro-Wilk, Levene, Breusch-Pagan, Cook's D,
  Simpson's Paradox), parametric/non-parametric/paired/binary/regression analyses
  with effect sizes, 95% CIs, Holm/BH adjustment, executive narrative, and
  output_contract verification.
license: MIT
metadata:
  version: "7.5.0"
  compatibility: "Python 3.9+ stdlib + sqlite3; optional NumPy, SciPy, Matplotlib"
---

# 科研统计分析与结果解读引擎（v7.5.0）

先将任务拆解为可核验的统计问题，明确**独立观测单位**、变量物理单位、研究设计（随机实验 vs 观察性数据）及口径不明项；严禁将置信区间误读为个体取值范围，严禁编造外部背书或脱离数据下因果结论。

## 一、初始化与 7 类质量盘点（`init`）

保持 `/input` 只读，预算内完成 3 步闭环（64 req / 900s）：
```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
INPUT="${INPUT:-/input}"; CASE="${CASE:-$INPUT/case.json}"
WORK="${WORK:-/app/work}"; OUT="${OUT:-/app/output}"
ENGINE="$SKILL_DIR/scripts/stats_engine.py"; SPEC="$WORK/stats-spec.json"
python3 -B "$ENGINE" init --case "$CASE" --input "$INPUT" --work "$WORK" --output "$OUT"
cp "$WORK/stats-spec.starter.json" "$SPEC"
```
阅读 `$CASE`（锁定 `case_id`、`output_contract` 与 `status` 枚举）、`$WORK/corpus-digest.md` 与 `$WORK/data-profile.json`，核对：CSV/SQLite 逐行一致性与 `PRAGMA table_info` 字段类型、缺失码、精确/去主键重复行、零膨胀比例、整型编码分组列（如 `class`/`cultivar` = `1,2,3`）及异常值。

## 二、分析规划与前提检验决策树

按任务问题在 `$SPEC` 组合最恰当的分析类型（详见 [references/domain-rules.md](references/domain-rules.md) 与 [assets/stats-spec-template.json](assets/stats-spec-template.json)）：
1. **全表描述与关联总览**：
   - `descriptive_table`：一表汇总全量数值/分类列（缺失、零值占比、均值±SD、中位数[IQR]、偏度、Shapiro-Wilk $p$、异常值与单位）。
   - `corr_matrix`：全变量对 Pearson $r$ + Spearman $\rho$（Holm/BH 校正）；有分组列时务必加 `"group_col"` 做**分层相关性检查**，自动识别 **Simpson's Paradox**（总体与组内方向反转）。
2. **组间/配对/分类/回归推断**（默认 `"primary_test": "auto"` 按前提自动匹配，并同报效应量 + 95% CI + Holm/BH + IQR/留一敏感性）：
   - `two_group_comparison`：Shapiro-Wilk 正态选 Welch $t$（Hedges $g$），偏态/小样本选精确 Mann-Whitney $U$（rank-biserial $r$ + 中位差自助 CI）。
   - `multi_group_comparison`：正态且 Levene $p \ge 0.05$ 选 `one_way_anova`，异方差选 `welch_anova`，非正态选 `kruskal_wallis`，自动附 Welch/MWU/**Dunn Holm 事后比较**与 $\eta^2/\varepsilon^2$ 95% CI。
   - `paired_t` / `paired_sign`：自动同报配对 $t$、**Wilcoxon 符号秩**与精确 **Clopper-Pearson 符号检验**。
   - `categorical_chi2` / `binary_comparison`：自动 2×2 Fisher 精确检验、Newcombe-Wilson 风险差 CI 与 Woolf/Haldane OR 95% CI。
   - `ols_regression`：系数/HC3 稳健 SE/VIF/Breusch-Pagan/残差 Shapiro-Wilk/**Cook's $D > 4/n$ 影响点重拟合敏感性**与 $R^2$ 95% CI。
3. **子集筛选、非线性变换与去重敏感性**：支持安全 `"where"`（如 `"Age == 28"`）与 `"derive"`（如 `[{"name":"log_age","expr":"log(Age)"}]`），遇到精确重复行时可增设 `"deduplicate_exact": true` 对照组验证结论稳健性。

## 三、深度科学解读与人工确认清单（关键增益）

- **必写实质性 `executive_summary`（或 `--answer-file`）**：用与任务一致的语言直接回答核心科研问题，给出关键效应方向、物理单位量级、95% CI 与局限，**切勿留空退回模板句**。
- **必写实质性 `interpretations[]`**：每条绑定 `analysis_id`，结合实际问题解释**统计显著性 vs 实际/科学意义**（切勿只填裸 `{computed_summary}`），明确区分总体参数 CI 与个体离散度。
- **必写 `manual_confirmation_items[]`**：主动列出未声明物理单位的列、重复观测去留、非线性/共线性/Simpson's Paradox 与非因果边界，口径不明时如实提示人工确认而不硬下武断结论。

## 四、执行构建、图表生成与独立终验（`build` + `verify`）

```bash
python3 -B "$ENGINE" build --case "$CASE" --input "$INPUT" --work "$WORK" --output "$OUT" \
  --spec "$SPEC" --index "$WORK/material-index.json"
python3 -B "$OUT/verify_delivery.py" --input-dir "$INPUT" --with-domain --report "$WORK/delivery-review.json"
```
引擎自动输出与分布匹配的 **300-DPI PNG + SVG 诊断图**（非正态/秩检验出箱线+散点，正态参数检验出均值±95% CI+散点，绝不用误导性 `y=0` 柱状图；另含直方+Q-Q、热图、OLS 残差+Cook's $D$ 与总览拼图 `diagnostic_overview.png`）、完整 CSV 账本、`data-provenance-audit.json`（含真实环境版本与随机种子）、`reproduce_stats.py` 及契约对齐的 `result.json`。终验 `validation.json`（`passed=true`）与 `VERIFY PASS` 后交付。
