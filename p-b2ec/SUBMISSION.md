# 科研绘图文字修正与中英双语排版引擎（`figure-text-bilingual-fixer` v8.0.0）

## 好任务
科研人员在投稿与双语展示前，常需修正科研图稿中的错字、科学符号/公式（`α, μ, CO₂, R², 10⁻⁶, ≤, ±, °C`）、长标题换行、阈值/冗余标注删除及按确认词表进行中英/双语转换。通用 Agent 或粗糙脚本易出现四大失效：(1) 因中文题面误将要求保持英文的图稿改译中文；(2) 用粗暴自动裁框回贴破坏模型扩行标题或漏删浅灰阈值；(3) 跳过逐标签 VLM/OCR 实读直接盲标通过，遗漏单字拼写或下标错误；(4) `/app/output/` 混入中间草稿或字段偏离 `output_contract`。本 Skill 面向“文字零差错、语言版本硬锁定、非目标图形原样、逐标签实读可核验、洁净 3 件套交付”的科研图稿精准修正场景。

## 好作品
本 Skill 采用 `inspect_case.py → plan_edits.py → 原生模型改图/patch_pil.py 定点修补 → audit_figure.py + 强制 VLM/OCR 逐标签回读 → deliver_outputs.py` 确定性 5 步闭环（入口 [SKILL.md](SKILL.md)，排版与回读规范见 [references/prompt_and_typography.md](references/prompt_and_typography.md)），零 `cv2`、零强依赖 `scipy`：
1. **输入与资源全量探底（`inspect_case.py`）**：自动读取 `case.json`、`task.md`、`capability_scope.json`、`font_rules.json`、`terms.json`、原图几何/色板/字体及 `environment/resources.yaml`（自动归类生图编辑工具与 VLM/OCR 核验工具，保留环境变量名并脱敏字面密钥）。
2. **4 场景锁语与 9 段精准提示词编译（`plan_edits.py`）**：严格锁定 `en` / `zh` / `bilingual` / `preserve_original` 杜绝中文题面误译英文图；支持多种 `terms.json` 结构、箭头替换与删除项自动提取；区分 `targeted_typo`、`glossary_translate`、`formula_fix`、`long_title_and_delete` 四场景，并自动剔除已被替换的旧错符号、生成含编号清单、目标公式/单位清单、彻底擦除清单、6 条防漂移负向约束与 `task.md` 空间上下文的 9 段锁控 Prompt。
3. **原生模型直出 + 安全定点修补（`patch_pil.py`）**：主路径直接以干净 `/input/original.png` 调用运行时图像编辑模型产出 `/app/output/figure.png`（摒弃易裁切标题或漏删浅灰阈值的粗暴自动回贴）；无生图工具或需修补已改好成图上的 1–2 处微小残错时，由 `patch_pil.py` 采样周围中值底色与前景字色、按原子科学单位防劈裂换行做无损定点修补。
4. **定量像素结构审计 + 3× 放大条 + 诚实回读交付（`audit_figure.py` & `deliver_outputs.py`）**：无 `scipy` 时自动降级纯 Python BFS 连通域聚类，核查尺寸/纵横比、`64×64` 网格结构相关 `grid_corr`、`8³` RGB 色彩余弦 `color_hist_cosine`、变更占比与 2px 裁边，并向 `/app/work/zoom_strips/` 输出 3× `BEFORE | AFTER | DIFF` 放大条辅助 VLM/OCR 逐标签回读（失败即定向反馈重修最多 3 轮）；`deliver_outputs.py` 拒绝盲标通过，仅当像素审计全绿且 `labels_verified.json` 逐条实读匹配全部计划项后才置 `all_verified: true`，并在 `/app/output/` 严格落盘 `figure.png`、`labels_check.json` 与契约验真后的 `result.json`。

### 与基础 Agent / 通用工具的能力对照
| 维度 | 基础 Agent / 裸脚本 | `figure-text-bilingual-fixer` v8.0.0 |
|---|---|---|
| 语言锁与词表完整性 | 易被中文提问带偏误译英文图或漏翻词表 | 4 级语言锁 + 编号全量词表清单 + 9 段精准 Prompt |
| 删阈值与长标题排版 | 粗暴自动裁框易漏删浅灰字或切坏扩行标题 | 原生模型直出 + 2 行均衡防劈裂指令 + 已改图安全定点修补 |
| 核验真实性 | 易口头宣称“已目检通过”或盲标 `--all` | 定量 `grid_corr`/色彩余弦/2px 裁边 + 3× 放大条 + 强制 `observed_text` 逐项比对 |
| 依赖与交付洁净度 | 易缺 `cv2`/`scipy` 报错或污染 `/app/output/` | 零 `cv2`/零强依赖 `scipy`，`/app/output/` 严守洁净契约交付 |

## 好效果
- **本地离线单元与四场景集成验证**：在本目录执行 `python -B -m unittest discover -s tests -v`（覆盖 G04 四大场景：`targeted_typo` 中文题面锁英文、`glossary_translate` 多结构词表、`formula_fix` 剔除旧错符号保留目标公式、`long_title_and_delete` 长标题与删除提取、纯 Python BFS 连通域无 `scipy` 回退与 3× 放大条生成、`patch_pil.py` 在已改图上二次定点修补不抹前功、`deliver_outputs.py` 拒绝盲标/拦截拼写错误/放行换行等价匹配及 `kv_dict`/`json_schema` 异构契约验证），全部实测通过且零 `__pycache__` 泄漏。
- **适用边界与已知限制**：本 Skill 不负责脱离确认词表的开放式专业术语翻译；容器若完全缺少图像编辑模型与 VLM/OCR 工具，将自动走 `patch_pil.py` 局部修补并在 `labels_check.json` 中如实标记 `verification_method: "pixel_audit_only"` 与 `all_verified: false`；本地测试仅验证工程逻辑，平台隐藏考题与白板对照由组织方独立评测。
