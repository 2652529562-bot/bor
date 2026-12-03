# result.json 输出契约（论文转学术 PPT）

本文件是 `/app/output/result.json` 的权威结构定义。优先级：正式 `output_contract`（来自 `/input/case.json`）> 本默认结构。

## 1. 顶层封套

| 字段 | 必填 | 类型 | 说明 |
|-|-|-|-|
| `case_id` | 是 | string | 与 `/input/case.json` 的 case_id 一致 |
| `status` | 是 | enum | `success` / `partial` / `failed` / `stuck` |
| `status_reason` | 非 success 必填 | string | 缺失、失败原因、可人工接管位置 |
| `result` | 是 | object | 见 §2 |
| `evidence` | 是（可空数组） | array | 见 §3 |
| `uncertainty` | 是 | object | 四分类：not_reported / uncertain / inferred / conflicts |
| `sources` | 是 | array | 真实输入路径及读取状态 |
| `change_record` | 是 | array | 关键处理步骤、取舍及理由 |

## 2. result（task_type = paper_to_ppt）

```json
{
  "task_type": "paper_to_ppt",
  "narrative_outline": {
    "research_question": "",
    "background_gap": "",
    "methods": "",
    "key_evidence": [ ],
    "conclusions": "",
    "limitations": ""
  },
  "slides": [ ],
  "deck_file": "deck.pptx",
  "render_file": "deck.pdf"
}
```

### narrative_outline（主线）

| 字段 | 说明 |
|-|-|
| `research_question` | 论文实际回答的问题 |
| `background_gap` | 背景与缺口（区分作者原话与 Agent 归纳） |
| `methods` | 核心方法、关键条件/参数、对照/指标 |
| `key_evidence` | 支撑主结论的关键图/表/公式及对应结论，逐条回源 |
| `conclusions` | 作者结论（不拔高） |
| `limitations` | 作者声明局限 + Agent 识别的潜在局限（分开写） |

### slides（页级结构，一页一主张）

每项：

| 字段 | 说明 |
|-|-|
| `slide_id` | 稳定编号（如 S01） |
| `title` | 页标题（即主张） |
| `claim` | 本页唯一主张 |
| `key_points` | 2–4 条支撑要点（可讲述短语） |
| `figures_tables_refs` | 本页引用的图/表/公式编号 |
| `evidence_refs` | 证据 ID 列表（如 ["E003"]） |
| `speaker_notes` | 讲解备注（与页面文字分离） |
| `layout_ref` | 使用的模板布局名（如 "Title and Content"） |
| `role` | 主线位置：background / method / result / discussion / conclusion |

## 3. evidence 条目

```json
{
  "evidence_id": "E001",
  "source_id": "P1",
  "claim": "可独立核验的单一主张",
  "kind": "reported",
  "depends_on": null,
  "reasoning": null,
  "anchor": {
    "page": 5, "printed_page": "217", "section": "3.2 Results",
    "figure": "Fig. 2", "table": null, "equation": null,
    "quote": "原文精确短引文"
  },
  "interpretation": "此证据支持什么/不能支持什么"
}
```

- `kind` ∈ `reported` / `inferred`；`inferred` 必填 `depends_on`（证据 ID 数组）与 `reasoning`。
- `anchor` 至少含 `page` 或 `section`；图/表/公式尽量给编号。
- 每页主张的 `evidence_refs` 必须能在 `evidence` 数组中找到对应 ID。

## 4. uncertainty 四分类

- `not_reported`：原文未报告且无法可靠推出（"未报告"≠"不存在"）。
- `uncertain`：表述不清、提取不可靠、图表为图片无法读精确值等。
- `inferred`：汇总 `kind=inferred` 的证据 ID 及一句话推理。
- `conflicts`：论文内部、任务要求与原文、不同来源之间的实质冲突（含位置）。

## 5. sources 与 change_record

- `sources`：每条含 `source_id`、`path`、`type`（paper/supplement/template/deck/external）、`readable`、备注。
- `change_record`：每条含 `step`、`reason`；记录主线提取、页结构设计、模板适配、渲染等关键取舍。

## 6. 与 slides.md 的关系

`slides.md` 是页级大纲 + 讲解备注的人类可读视图，正文证据引用写 `[E001]`，必须与 `result.json` 的 `evidence` 数组一致。核验用 `scripts/validate_notes.py`。
