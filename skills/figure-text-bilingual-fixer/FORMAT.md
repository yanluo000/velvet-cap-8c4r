# FORMAT.md — 输出契约与核对规范

本文档定义 `/app/output/result.json`、独立核对文件（如 `labels_check.json`）与输出图片路径的适配规则，供 Step 2 规划与 Step 4 审计遵循。

---

## 一、异构 `output_contract` 适配规则

执行前必须先以 `/app/work/inspect_report.json` 中的 `output_contract` 为准：

1. **模式识别**：
   - `json_schema`：当 `required` 数组存在时，仅以 `required`（支持顶层、嵌套 `object.required` 与 `allOf`/`$defs` 浅层展开）作为必填字段；仅在完全无 `required` 声明时过滤 Schema 元关键字（`$schema`、`type`、`properties`、`required`、`additionalProperties`、`items`、`description`、`enum`、`default`）后取业务键。
   - `field_list` / `kv_dict`：提取非元关键字业务字段；若 `kv_dict` 字段声明 `{"type": "path", "required": true, "value": "<filename>"}`（例如 `"figure": {"type": "path", "value": "figure.png"}` 与 `"labels_check": {"type": "path", "value": "labels_check.json"}`），必须同时满足：
     - 在 `/app/output/` 下真实落盘对应文件（如 `figure.png` 与合法 JSON 格式的 `labels_check.json`）；
     - 在 `/app/output/result.json` 中填写对应字段值（如 `"figure": "figure.png"`, `"labels_check": "labels_check.json"`）。
   - `fallback_default`：输入未声明契约时默认必填 `case_id`、`status`、`output_image`、`label_checks`。
2. **严禁污染**：任何情况下均不得将 Schema 元关键字写入 `result.json` 顶层。
3. **标量零值判空规则**：仅 `None`、`""`、`[]`、`{}` 视为缺失/空值；合法标量 `0` 与 `False` 严禁判空。

---

## 二、相对路径解析基准

- **输入引用**（原图、外部 `.csv`/`.tsv`/`.json` 对照表）：优先相对 `input_dir`（`case.json` 所在目录）解析，回退 `CWD`。
- **输出产物路径**（图片与独立 JSON 文件）：支持字符串或列表，按以下顺序探测磁盘真实存在性：
  `out_dir / p` → `out_dir.parent / p`（兼容 `"output/figure.png"`）→ `work_dir / p` → `CWD / p`。
- **兼容图片字段别名**：优先使用 `output_contract.image_output_field`，同时兼容 `figure`、`output_image`、`updated_image`、`output_images`、`image_path`、`images`、`edited_image`、`result_image`、`artifacts`。

---

## 三、标签核对记录（`label_checks` / `labels_check.json`）最小标准 Schema

每条待处理标签（含错字修正、符号规范化、词表转译、双语重排及删除项）均应在契约指定位置（内联 `label_checks` 数组或独立文件 `labels_check.json`）逐条记录：

| 字段 | 类型 | 必填 | 兼容别名与说明 |
| :--- | :--- | :---: | :--- |
| `label_id` | `str` | 是 | 兼容 `id`；与任务标签序号对齐 |
| `source_text` | `str` | 是 | 兼容 `source`、`original_text`、`old`；原图待修改或待删除文本 |
| `expected_text` | `str` | 是 | 兼容 `target_text`、`target`；锁定目标文本（删除项填 `""` 并注明 `action: "delete"`） |
| `actual_text` | `str` | 是 | 兼容 `rendered_text`、`final_text`；实际写入/绘制文本（删除项填 `""`） |
| `language` | `str` | 是 | `"zh"` / `"en"` / `"bilingual"` / `"symbol"` |
| `panel` | `str \| null` | 否 | 多子图同名标签消歧标识（如 `"A"`、`"B"`） |
| `status` | `str` | 是 | `"passed"` / `"partial"` / `"needs_review"` / `"failed"`（兼容 `"ok"`/`"pass"`/`"verified"`） |
| `notes` | `str` | 否 | 换行方式、删除去字说明、未出现在原图说明或阻断原因 |

---

## 四、`status` 判定规范与零清空铁律

> 注意：内部 `result.json` 的 `status`（`"success"` / `"partial"` / `"needs_review"`，亦兼容契约指定的 `"completed"`）反映当前案例交付完整度，与外部平台评测汇总字段独立。

| `status` | 触发条件 | 磁盘图片路径处理 | `uncertainty` / `limitations` |
| :--- | :--- | :--- | :--- |
| `"success"` | `audit` 返回 `0`、契约必填字段与必选文件齐备、至少 1 张目标语言合法图片存在磁盘、全部标签核对通过 | 填写真实存在的输出路径 | 可选 |
| `"partial"` | 磁盘已有至少 1 张合法输出图片，但存在受限条件（如 `Pillow_fallback`、缺栅格引擎留存 `.svg`、缺中文字体警告、或 2 轮修复后余次要告警） | **严禁清空为 `null` 或 `[]`**，必须保留真实磁盘路径 | **必填**，说明受限原因与受影响标签 |
| `"needs_review"` | 无可用图形工具链、原图损坏、对照表严重冲突、或 2 轮修复仍存在硬错误 | 若无图则可置 `null` / `""` / `[]`；若已生成局部合法图则保留真实路径 | **必填**，写明阻断原因、待核标签与复核建议 |

---

## 五、`result.json` 最小合法样例

### 1. 路径契约交付样例（如 `figure.png` + `labels_check.json`）

```json
{
  "case_id": "G04-R01",
  "status": "success",
  "target_language": "en",
  "figure": "figure.png",
  "labels_check": "labels_check.json"
}
```

### 2. 内联核对交付样例（`output_image` + `label_checks`）

```json
{
  "case_id": "G04-demo-01",
  "status": "success",
  "target_language": "bilingual",
  "output_image": "fig1_bilingual.png",
  "label_checks": [
    {
      "label_id": "L01",
      "source_text": "Temp (25 C)",
      "expected_text": "反应温度\nTemperature (25 ℃, p < 0.05)",
      "actual_text": "反应温度\nTemperature (25 ℃, p < 0.05)",
      "language": "bilingual",
      "panel": "A",
      "status": "passed",
      "notes": "callout_bilingual: 外移空白区并加细引导线"
    }
  ]
}
```

### 3. 诚实降级样例（`status = "needs_review"`）

```json
{
  "case_id": "G04-demo-blocked",
  "status": "needs_review",
  "target_language": "en",
  "output_image": null,
  "label_checks": [
    {
      "label_id": "L01",
      "source_text": "Ctrl",
      "expected_text": "Control (n = 6)",
      "actual_text": "",
      "language": "en",
      "panel": null,
      "status": "needs_review",
      "notes": "容器未挂载生图/修图工具且缺少可用位图字体"
    }
  ],
  "uncertainty": "纯文本沙盒未挂载生图/修图工具且缺少位图渲染依赖，无法生成有效修改图，已如实留空并待人工或生图管线复核。"
}
```

---

## 六、交付前 AI 科学语义复核清单（纯脚本无法替代）

在完成图形生成并落盘前，必须逐条自核：
1. **语言版本锁与目录洁净**：`en` 案例未因中文题面提示被误译为中文；`zh` 案例严格按确认词表转写并保留规定英文缩写/符号，且 `/app/output/` 不残留未要求的额外语言副本。
2. **科学内容守恒与干净删除**：对照组（`Control` vs `Treated`）、坐标轴物理量、大小写单位（`mW`/`MW`、`µM`/`mM`）及 `p < 0.05` / `n = 6` / `R²` / 温湿度括号限定语 **0% 删减**、未错配 `panel`；明确要求删除的阈值或多余文字已彻底清除、无残影且不伤及邻近图形。
3. **非目标保真与排版可读**：除目标标签外的曲线、柱状、箭头、节点框、色标、图例色块及非目标文字标签保持原样，长标签与双语文本清晰换行无重叠截断。
