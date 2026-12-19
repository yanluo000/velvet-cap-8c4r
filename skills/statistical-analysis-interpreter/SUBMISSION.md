# 数据分析｜统计分析与结果解读 — 参赛 Skill 说明（v7.5.0）

## 一、好任务（解决什么真实问题）

- **适用场景与典型输入**：面向科研表格数据（CSV/TSV/JSON 与只读 SQLite 数据库，覆盖连续回归、多组表型比较、整型编码分组、配对前后测与二分类列联表），在一次可复现流水线中完成 7 类数据质量盘点（缺失值、异常值、重复记录、统计假设、图表选择、代码运行与数据库字段类型）、前提匹配推断统计、效应量与 95% 置信区间估计、多重比较校正及面向科研问题的深度结果解读。
- **期望产出**：结构化 `result.json`（含 `summary`、`ci_interpretation_note`、`manual_confirmation_items`、`chart_selection_rationale` 与契约全部必填字段）、`statistical-results.csv`、`sample-accounting.csv`、`statistical-assumptions-and-sensitivity.csv`、图文并茂的 `statistical-report.md`、与分布匹配的 **300-DPI PNG + SVG 诊断图及总览拼图 `diagnostic_overview.png`**、`data-provenance-audit.json` 与一键复现脚本 `reproduce_stats.py`。
- **能力边界**：严禁篡改 `/input`、严禁在观察性数据上作无限定因果断言、严禁将总体参数 95% CI 误读为个体取值范围、严禁对口径/单位不明的字段臆断编造（自动列入人工确认清单）。

---

## 二、好作品（方案架构与核心升级）

在 `v5.0.0` 高精度统计引擎（平移不变 Decimal 枢轴、精确条件秩检验、Newcombe-Wilson 风险差 CI、Clopper-Pearson 配对符号检验与非阻断留一敏感性）基础上，模块化扩展 `scripts/v75_extensions.py` 与 `scripts/diag_plots.py`：
1. **分布匹配的 300-DPI PNG + SVG 诊断图套件**：彻底摒弃对偏态/非零起点数据画 `y=0` 均值±SD 柱状图的统计误用——非参数组比较自动出箱线图+原始散点，正态参数比较出均值±95% CI+原始散点，描述分析出直方+正态 Q-Q 图，相关矩阵出标注热图，OLS 出双联残差+Q-Q 图（高亮 Cook's $D > 4/n$ 影响点），配对分析出前后斜率图，并合成 `diagnostic_overview.png` 附 `chart_selection_rationale`。
2. **全表分析、分层相关性与安全变换**：新增 `descriptive_table`（Table 1 全列汇总含零膨胀占比与 Shapiro-Wilk $p$）、`corr_matrix`（全变量对 Holm/BH 校正 + `group_col` 分层自动检出 **Simpson's Paradox** 方向反转）、安全 AST 白名单 `where` 筛选与 `derive` 变换（如 `log(Age)` 非线性敏感性），自动识别整型编码分组列（如 `cultivar=1,2,3`）、审计 SQLite `PRAGMA table_info` 字段类型与去代理主键后的特征重复行。
3. **完备前提检验与效应量区间**：全路径启用真实 Shapiro-Wilk 正态检验并导出至假设账本；修复多组自动选检验（正态且 Levene $p\ge 0.05$ 选 `one_way_anova`，异方差选 `welch_anova`，非正态选 `kruskal_wallis`）；补齐 **Dunn Holm 事后比较**、**Wilcoxon 符号秩**、**Olkin-Finn $\eta^2/\varepsilon^2/R^2$ 95% CI**、**Woolf/Haldane OR 95% CI** 及 **OLS Cook's $D > 4/n$ 剔除重拟合敏感性**。
4. **深度科研解读与真实溯源**：置顶 `Executive Summary & Scientific Conclusions`、强制写入 CI 语义护栏与自动生成的 `manual_confirmation_items`；报告全部 4 位有效数字洁净排版（彻底消除裸 Python 字典与 16 位浮点噪声）；`data-provenance-audit.json` 记录真实 Python/SciPy/NumPy/Matplotlib 版本与实际随机种子。

---

## 三、好效果（本地验证与消融证据）

> **客观验证边界声明**：以下数据均基于本地自动化单元测试、合成 UCI 风格对照夹具（Concrete 非线性与重复行、Iris 辛普森悖论、Wine 整型分组与 SQLite schema）及 6 项护栏消融实测，非线上隐藏评测分数。

- **全量回归与新能力测试（`tests/test_*.py`）**：覆盖 68 项既有高精度/契约/不变性测试 + 新增 `test_v75_upgrades.py`（验证 300-DPI PNG/SVG 与总览拼图、`descriptive_table`、`corr_matrix` 辛普森悖论检出、`where`/`derive` `log(Age)` 敏感性、整型分组与 SQLite `PRAGMA table_info`、Dunn/Wilcoxon/Olkin-Finn/Woolf/Cook's $D$ 重拟合、CI 语义护栏与人工确认清单），全部通过。
- **6 项护栏消融（`benchmarks/run_ablation.py`）**：**`6/6 PASS`**（含行数失配拦截、因果/溯源越界非阻断告警、SQL 写操作拦截、缺清洗规则拦截、未绑定结论拦截），`preflight_skill.py --smoke-help` 0 报错通过。
- **已知局限**：若运行容器未安装 `matplotlib`，图表模块自动平滑降级为纯标准库可编辑 SVG 箱线/散点图而不中断交付；若未安装 `scipy`，正态性检验自动回退至内置 Jarque-Bera 检验。
