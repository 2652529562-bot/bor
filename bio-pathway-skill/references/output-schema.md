# result.json 结构契约（output-schema）

`result.json` 是每个案例返回的结构化结果。**`/input/case.json` 中的 `output_contract` 是唯一正式契约，优先级高于本文。** 本文仅提供推荐的科研图元数据结构；不得用本文结构覆盖、删减或改写案例契约。保留所有契约要求字段、类型、嵌套和命名。

## 顶层信封

```json
{
  "case_id": "case-01",
  "status": "success | partial | failed",
  "status_reason": "失败或降级原因；success 时可为空或写明范围限制",
  "result": { "...": "见下方 result 结构" },
  "evidence": [],
  "uncertainty": { "reported": [], "inferred": [], "missing": [], "conflicts": [] },
  "sources": [],
  "change_record": [],
  "debug": {}
}
```

## result 结构（核心）

| 字段 | 类型 | 说明 |
|-|-|-|
| `task_type` | string | 固定 `"scientific_diagram"` |
| `diagram_type` | string | `relationship_schematic`（关系示意图）/ `mechanism`（机制图）/ `flowchart`（流程图）/ `chart`（图表）；组织方实际案例类型 `editable_relationship_schematic` 按 `relationship_schematic` 处理（走 `build_svg.py`）|
| `title` | string | 图标题（含子图编号，如 `Figure 1. ...`）|
| `entities` | array | 见下表 |
| `relationships` | array | 见下表 |
| `legend_mapping` | array | 图例-数据映射（图表类必需，其他图型可选）|
| `chart` | object | 图表数据（`diagram_type=chart` 时必需，其他图型省略）|
| `layout` | object | 布局与层级说明（分区、方向、分组）|
| `source_files` | array | 可编辑源文件（SVG 等）|
| `export_files` | array | 导出件（PNG/PDF 等）|

### entities 元素

```json
{
  "entity_id": "N01",
  "label": "protein X",
  "type": "protein | gene | molecule | cell | step | condition | measurement | complex | organelle | other",
  "group": "模块/分区名（无分组填 null）",
  "role": "activator | inhibitor | substrate | product | receptor | ... 或 null",
  "source_ref": "S1.¶3 | S2.row5 | P1.p3",
  "evidence_refs": ["E01"],
  "species": "Homo sapiens",
  "compartment": "cytoplasm",
  "origin": "reported | inferred"
}
```

### relationships 元素

```json
{
  "rel_id": "R01",
  "from": "N01",
  "to": "N02",
  "rel_type": "activation | inhibition | binding | containment | parallel | upstream_downstream | causal | temporal",
  "direction": "A->B | A-|B | A--B | A<->B",
  "label": "箭头旁标注（可空）",
  "source_ref": "S1.¶5",
  "evidence_refs": ["E02"],
  "context": "刺激/细胞类型/实验条件（仅填来源支持的信息）",
  "origin": "reported | inferred"
}
```

方向约定：`A->B`=激活/流向（A 作用于 B）；`A-|B`=抑制；`A--B`=无向结合/并列；`A<->B`=双向。**方向必须与来源一致，抑制绝不画成激活。**

### legend_mapping 元素（图表类）

```json
{
  "legend_id": "L01",
  "label": "图例文字（分类名）",
  "data_key": "数据表列/分类字段",
  "color": "#hex",
  "shape": "circle | square | triangle | line | ...",
  "source_ref": "S2.col2"
}
```

约束：图例项数必须等于数据分类数；颜色/形状与分类一一对应。

### chart 对象（diagram_type=chart 时）

```json
{
  "chart_type": "bar | line | scatter",
  "x_axis": {"label": "浓度", "unit": "μM", "categories": ["0", "1", "10", "100"]},
  "y_axis": {"label": "细胞活力", "unit": "%"},
  "series": [
    {"series_id": "S1", "label": "对照组", "values": [100, 95, 80, 40], "color": "#3a6ea5", "shape": "circle", "source_ref": "S2.col2"}
  ]
}
```

- `chart_type`：`bar`（分组柱状）/ `line`（折线，带标记）/ `scatter`（散点）。
- `x_axis.categories`：柱/折线的共享分类；散点用 `points`（`[[x1,y1],[x2,y2],…]`），不用 `categories`。
- `series[].values`：柱/折线每个序列按分类对齐的数值；`series[].points`：散点坐标。
- 约束：`series` 非空；`values` 长度与分类数一致；`label`+`color`+`shape` 齐全；数值/单位与数据表一致。

### layout 对象

```json
{
  "hierarchy": ["上游模块", "核心通路", "下游模块"],
  "grouping": {"N01": "上游模块", "N02": "上游模块"},
  "direction_flow": "left_to_right | top_to_bottom | radial",
  "notes": "布局说明"
}
```

## evidence 元素

```json
{
  "evidence_id": "E01",
  "source_id": "S1",
  "claim": "A 激活 B",
  "kind": "reported | inferred",
  "anchor": "S1.¶5 原文定位",
  "quote": "来源原文或数值（可摘要，不伪造）"
}
```

## sources 元素

```json
{"source_id": "S1", "path": "/input/material1.txt", "kind": "text | table | sketch | pdf", "note": ""}
```

## uncertainty 元素

- `reported`：来源明确陈述的条目（evidence_id 列表）。
- `inferred`：Agent 归纳、需复核的条目。
- `missing`：材料缺失无法判断的条目（绝不补造）。
- `conflicts`：来源间矛盾，逐条写明矛盾点与处置。

## 运行时契约保留

- 原样保留 `case_id`。
- 逐项检查 `output_contract` 中的必需字段、类型和嵌套约束。
- 不认识的必需字段也必须保留；不要把未知字段丢弃后重新组装一个“更简洁”的 JSON。
- 若契约结构无法解析，保留原契约要求，记录无法自动校验的部分，不得自行猜测 schema。

## Evidence links

- `evidence_refs` is the preferred link from an entity/relationship to atomic `evidence[].evidence_id` records.
- `source_ref` remains the source-native locator (page/paragraph/table row/figure panel). It is not a substitute for evidence support.
- `species`, `compartment`, and relationship `context` are optional but should preserve source-supplied context.

## 铁律

1. **不凭空造元素**：`entities`/`relationships`/`legend_mapping` 中每个条目必须能在 `evidence` 或 `sources` 找到来源；`origin=inferred` 的条目必须在 `uncertainty.inferred` 登记。
2. **数值/单位守恒**：图中出现的每个数字与单位必须出现在来源中，且数值、精度、正负方向、成立条件与来源一致。
3. **status 如实**：部分完成/失败必须降级并在 `status_reason` 与 `change_record` 说明，不得伪报 success。
