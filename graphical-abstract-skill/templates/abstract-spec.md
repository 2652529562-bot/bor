# abstract 规格填充模板（result.result.abstract）

> 字段完整语义见 `SKILL.md` §4–§5。正式以 `case.json.output_contract` 为准；不确定的数值/单位/方向/来源一律写「未报告/未核验」，绝不补造。

```json
{
  "title": "图形摘要标题",
  "panels": [
    {
      "role": "question",
      "header": "研究问题",
      "bullets": [{"text": "要回答的问题/空白", "source_ref": "S1.¶2"}],
      "source_ref": "S1"
    },
    {
      "role": "method",
      "header": "方法",
      "diagram": {
        "entities": [
          {"entity_id": "N01", "label": "蛋白A", "type": "protein", "group": "细胞质", "source_ref": "S1.¶3"},
          {"entity_id": "N02", "label": "基因B", "type": "gene", "group": "细胞核", "source_ref": "S1.¶4"}
        ],
        "relationships": [
          {"rel_id": "R01", "from": "N01", "to": "N02", "rel_type": "activation", "direction": "A->B", "label": "激活", "source_ref": "S1.¶4", "origin": "reported"}
        ]
      },
      "source_ref": "S1"
    },
    {
      "role": "result",
      "header": "核心结果",
      "chart": {
        "chart_type": "bar",
        "x_axis": {"label": "组别", "categories": ["对照", "处理"]},
        "y_axis": {"label": "表达量", "unit": "a.u."},
        "series": [
          {"series_id": "S1", "label": "表达量", "values": [1.0, 2.3], "errors_sd": [0.1, 0.2],
           "color": "#0072B2", "source_ref": "S2.col2", "row_refs": ["S2.r1", "S2.r2"]}
        ]
      },
      "source_ref": "S2"
    },
    {
      "role": "conclusion",
      "header": "结论",
      "bullets": [{"text": "回答问题的结论", "source_ref": "S1.¶5"}],
      "source_ref": "S1"
    }
  ],
  "legend": [{"label": "表达量", "color": "#0072B2", "shape": "square"}],
  "layout": {"direction": "left_to_right", "columns": 4}
}
```

## 面板内容类型对照

| role | 必填 | 可选 | 说明 |
|-|-|-|-|
| question | `bullets` | — | 1–3 条文字要点 |
| method | `diagram`（实体+关系） | `bullets` | 无机制时用 bullets |
| result | `chart` 或 `encoding` | — | 数值来自来源，单位不改动 |
| conclusion | `bullets` | — | 推测性结论标 origin:"inferred" |

## 视觉通道编码（encoding，result 可替代 chart）

```json
{"channel": "color | length | area | size",
 "items": [{"label": "样本1", "value": 1.5, "source_ref": "S2.r1"}],
 "unit": "倍"}
```

- `color`→Okabe-Ito 色块；`length`→柱长∝值；`area/size`→圆面积∝值；图例与 items 一一对应。
