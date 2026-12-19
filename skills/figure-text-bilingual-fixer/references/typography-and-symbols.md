# 科研绘图科学符号、双语层级与防重叠排版参考

本手册用于 Step 2 规划与 Step 3 组装生图/修图 Prompt 或 SVG `<text>` 编辑指令时必读加载。

---

## 一、科学符号、单位与上下标保真铁律

1. **Unicode 优先**：生图模型与 SVG 渲染通常不解析原始 LaTeX 源码，必须先将常见 LaTeX 片段转写为规范 Unicode（`inspect_report.json` 的 `pre_budget[*].latex_to_unicode_hints` 已自动提示）：

| 常见原始/LaTeX 写法 | 规范 Unicode 目标 | 说明 |
| :--- | :--- | :--- |
| `\Delta`, `\alpha`, `\beta`, `\gamma` | `Δ`, `α`, `β`, `γ` | 希腊字母严格区分大小写，禁止写成拼音或普通拉丁字母 |
| `\mu`, `\um`, `\uM`, `ug/mL` | `µ`, `µm`, `µM`, `µg/mL` | 微号优先 `µ`(U+00B5) 或 `μ`(U+03BC)，严禁丢失变 `uM` |
| `^{\circ}C`, `^\circ C`, `oC` | `℃` 或 `°C` | 禁止写为数字 `0C` 或普通字母 `C` |
| `CO_2`, `H_2O`, `Fe_2O_3` | `CO₂`, `H₂O`, `Fe₂O₃` | 化学式使用下标字符或 SVG `<tspan dy="0.3em" font-size="75%">` |
| `m^2`, `cm^{-2}`, `L^{-1}`, `^{-1}` | `m²`, `cm⁻²`, `L⁻¹`, `⁻¹` | 幂次使用上标字符，负号使用 `⁻` 或 `-`，严禁坍塌成 `cm2` |
| `\pm`, `\times`, `\leq`, `\geq`, `\Omega` | `±`, `×`, `≤`, `≥`, `Ω` | 误差、乘号与物理单位严禁退化为 `+/-` 或 `x` |

2. **科学限定语 0% 删减**：严禁为压缩长度删去 `p < 0.05`、`n = 6`、`R² = 0.99`、`(25 ℃, 24 h)`、`vs. Control`、`wt%` 等实验与统计限定语；严守大小写（`mW`≠`MW`、`mg`≠`Mg`）。
3. **指定删除项干净去字**：遇到任务明确要求删除的冗余标签、旧标题副注或阈值文字时，必须彻底移除目标文字并无缝复原当地纯色/渐变底纹，不得留下重影、涂抹块或切断邻近箭头/边框。

---

## 二、等效宽度比 `width_ratio` 与原子词元防劈裂规则

`figure_tool.py inspect` 对可解析标签按视觉等效宽度预计算：
- **字符权重**：CJK/全角字符 `1.0`；ASCII 大写与宽科学符号 `0.72`；ASCII 小写/数字/半角标点 `0.55`；空格 `0.30`。
- **膨胀比**：`width_ratio = equiv_width_target / max(equiv_width_source, 1.0)`。
- **原子词元禁止劈裂（Atomic Token Lock）**：换行时严禁在以下组合中间断行：
  - 数值 + 单位：`15.2 mg/mL`、`25 ℃`、`85%`、`100 µM`、`1.2×10⁻⁶ cm⁻²`
  - 统计与样本标记：`p < 0.05`、`n = 6`、`R² = 0.99`
  - 化学式与带连字符术语：`α-Fe₂O₃`、`CO₂`、`UV-Vis`、`IL-1β`

---

## 三、三阶布局降级阶梯与单语/双语策略

依据 `pre_budget[*].layout_tier` 与 `target_language` 执行确定性布局控制：

| 阶梯 `layout_tier` | 触发条件 | 排版与空间策略 |
| :--- | :--- | :--- |
| **`normal`** | `width_ratio <= 1.20`（单语 ≤ 1.25）且非双语长文 | 原位等宽替换，保持原锚点、对齐方式与字号，0 移位。 |
| **`wrap`** | `1.20 < width_ratio <= 2.20` 或单语长文本 | 严格按 `atomic_wrapped_text` 在原子词元边界断行；微缩字号至原字号 **85%–90%**，收紧行距，避免压线或碰触边框/曲线。 |
| **`callout_bilingual`** | 双语模式且 `width_ratio > 2.20` 或长双语标签 | **双行主副层级**：第一行放主语言（默认中文或题目指定主语种，100% 主字号），第二行放副语言（约主行 **80% 字号**，保持清晰可读）；若原位置拥挤，向邻近空白区外移并添加细引导线（callout leader line）指向原锚点。 |

- **单语密集流程图护栏（`zh` / `en`）**：全中文或全英文算法流程图/技术路线图替换节点文字时，严禁擅自改成双语或添加未要求的外移引导线；长节点文在原框内优雅两行换行并适度微缩字号（不低于 `font_rules.json` 下限），确保所有箭头连接关系与底框色块 100% 保持原样。
- **多子图同名标签消歧**：同一图存在多处相同源文本（如 Panel A 与 Panel B 均含 `"Control"`）时，结合 `panel`、`location_hint` 与 `occurrence_index` 显式锁定修改范围，防止漏改或错改。

---

## 四、跨平台 CJK 与科学符号安全字体栈

1. **矢量 / 本地渲染推荐字体栈**：
   - 中文/双语优先：`Noto Sans CJK SC, WenQuanYi Micro Hei, Source Han Sans SC, Microsoft YaHei, SimHei, DejaVu Sans, sans-serif`
   - 英文/数学符号优先：`DejaVu Sans, Arial, Helvetica, STIXGeneral, sans-serif`
2. **缺失中文字体防御**：若 `inspect_report.json` 中 `env.cjk_fonts` 为空，优先走生图模型通道 `G`；若仅能本地矢量渲染或 `Pillow_fallback`，须在 `result.json` 如实标注 `status: "partial"` 与字体受限说明，禁止静默产出乱码/豆腐块（□）却谎报 `"success"`。
