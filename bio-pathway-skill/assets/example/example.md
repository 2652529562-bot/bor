# 最小合成示例（示例，非正式案例）

> **本文件为 Skill 的最小调用示例，全部数据为合成虚构，仅演示接口与流程，不冒充任何正式案例结果。** 正式案例与白板由平台提供。

## 1. 合成来源材料（S1，虚构）

> 在某细胞信号通路中，配体 L 与膜受体 R 结合后，激活下游激酶 A；激酶 A 磷酸化并激活转录因子 B；转录因子 B 促进靶基因 C 的表达。抑制分子 I 通过结合激酶 A 抑制其活性，从而削弱该通路。上述关系来自一篇虚构论文的信号通路图（Figure 3）。

## 2. 实体-关系抽取

| entity_id | 标签 | 类型 | 模块 | 角色 | 来源 |
|-|-|-|-|-|-|
| N01 | 配体 L | molecule | 上游 | activator | S1 |
| N02 | 受体 R | protein | 上游 | receptor | S1 |
| N03 | 激酶 A | protein | 核心 | kinase | S1 |
| N04 | 转录因子 B | protein | 核心 | transcription factor | S1 |
| N05 | 靶基因 C | gene | 下游 | target | S1 |
| N06 | 抑制分子 I | molecule | 核心 | inhibitor | S1 |

| rel_id | from | to | 类型 | 方向 | 来源 |
|-|-|-|-|-|-|
| R01 | N01 | N02 | binding | A--B | S1 |
| R02 | N02 | N03 | activation | A->B | S1 |
| R03 | N03 | N04 | activation | A->B | S1 |
| R04 | N04 | N05 | activation | A->B | S1 |
| R05 | N06 | N03 | inhibition | A-|B | S1 |

## 3. 结构化结果（result.json）

```json
{
  "case_id": "example-synthetic-01",
  "status": "success",
  "status_reason": "合成示例，全部关系来自 S1，无缺失或冲突",
  "result": {
    "task_type": "scientific_diagram",
    "diagram_type": "mechanism",
    "title": "Figure 3. 合成信号通路示意（示例）",
    "entities": [
      {
        "entity_id": "N01",
        "label": "配体 L",
        "type": "molecule",
        "group": "上游",
        "role": "activator",
        "source_ref": "S1",
        "origin": "reported",
        "evidence_refs": [
          "E01"
        ]
      },
      {
        "entity_id": "N02",
        "label": "受体 R",
        "type": "protein",
        "group": "上游",
        "role": "receptor",
        "source_ref": "S1",
        "origin": "reported",
        "evidence_refs": [
          "E01",
          "E02"
        ]
      },
      {
        "entity_id": "N03",
        "label": "激酶 A",
        "type": "protein",
        "group": "核心",
        "role": "kinase",
        "source_ref": "S1",
        "origin": "reported",
        "evidence_refs": [
          "E02",
          "E03",
          "E05",
          "E06"
        ]
      },
      {
        "entity_id": "N04",
        "label": "转录因子 B",
        "type": "protein",
        "group": "核心",
        "role": "transcription factor",
        "source_ref": "S1",
        "origin": "reported",
        "evidence_refs": [
          "E03",
          "E04"
        ]
      },
      {
        "entity_id": "N05",
        "label": "靶基因 C",
        "type": "gene",
        "group": "下游",
        "role": "target",
        "source_ref": "S1",
        "origin": "reported",
        "evidence_refs": [
          "E04"
        ]
      },
      {
        "entity_id": "N06",
        "label": "抑制分子 I",
        "type": "molecule",
        "group": "核心",
        "role": "inhibitor",
        "source_ref": "S1",
        "origin": "reported",
        "evidence_refs": [
          "E05",
          "E06"
        ]
      }
    ],
    "relationships": [
      {
        "rel_id": "R01",
        "from": "N01",
        "to": "N02",
        "rel_type": "binding",
        "direction": "A--B",
        "label": "结合",
        "source_ref": "S1",
        "evidence_refs": [
          "E01"
        ],
        "origin": "reported"
      },
      {
        "rel_id": "R02",
        "from": "N02",
        "to": "N03",
        "rel_type": "activation",
        "direction": "A->B",
        "label": "激活",
        "source_ref": "S1",
        "evidence_refs": [
          "E02"
        ],
        "origin": "reported"
      },
      {
        "rel_id": "R03",
        "from": "N03",
        "to": "N04",
        "rel_type": "phosphorylation",
        "direction": "A->B",
        "label": "磷酸化",
        "source_ref": "S1",
        "evidence_refs": [
          "E03"
        ],
        "origin": "reported"
      },
      {
        "rel_id": "R03b",
        "from": "N03",
        "to": "N04",
        "rel_type": "activation",
        "direction": "A->B",
        "label": "激活",
        "source_ref": "S1",
        "evidence_refs": [
          "E03"
        ],
        "origin": "reported"
      },
      {
        "rel_id": "R04",
        "from": "N04",
        "to": "N05",
        "rel_type": "transcription",
        "direction": "A->B",
        "label": "促进表达",
        "source_ref": "S1",
        "evidence_refs": [
          "E04"
        ],
        "origin": "reported"
      },
      {
        "rel_id": "R05",
        "from": "N06",
        "to": "N03",
        "rel_type": "inhibition",
        "direction": "A-|B",
        "label": "抑制",
        "source_ref": "S1",
        "evidence_refs": [
          "E06"
        ],
        "origin": "reported"
      },
      {
        "rel_id": "R05b",
        "from": "N06",
        "to": "N03",
        "rel_type": "binding",
        "direction": "A--B",
        "label": "结合",
        "source_ref": "S1",
        "evidence_refs": [
          "E05"
        ],
        "origin": "reported"
      }
    ],
    "legend_mapping": [],
    "layout": {
      "hierarchy": [
        "上游",
        "核心",
        "下游"
      ],
      "grouping": {
        "N01": "上游",
        "N02": "上游",
        "N03": "核心",
        "N04": "核心",
        "N06": "核心",
        "N05": "下游"
      },
      "direction_flow": "left_to_right",
      "notes": "上游（配体/受体）→ 核心（激酶/转录因子/抑制剂）→ 下游（靶基因）"
    },
    "source_files": [
      {
        "path": "/app/output/diagram.svg",
        "format": "svg",
        "editable": true
      }
    ],
    "export_files": [
      {
        "path": "/app/output/diagram.png",
        "format": "png",
        "dpi": 300,
        "note": "由 diagram.svg 导出（示例）"
      },
      {
        "path": "/app/output/diagram.pdf",
        "format": "pdf",
        "note": "由 diagram.svg 导出（示例）"
      }
    ]
  },
  "evidence": [
    {
      "evidence_id": "E01",
      "source_id": "S1",
      "claim": "配体 L 与受体 R 结合",
      "kind": "reported",
      "anchor": "S1 全段",
      "quote": "配体 L 与膜受体 R 结合"
    },
    {
      "evidence_id": "E02",
      "source_id": "S1",
      "claim": "受体 R 激活下游激酶 A",
      "kind": "reported",
      "anchor": "S1 全段",
      "quote": "激活下游激酶 A"
    },
    {
      "evidence_id": "E03",
      "source_id": "S1",
      "claim": "激酶 A 磷酸化并激活转录因子 B",
      "kind": "reported",
      "anchor": "S1 全段",
      "quote": "激酶 A 磷酸化并激活转录因子 B"
    },
    {
      "evidence_id": "E04",
      "source_id": "S1",
      "claim": "转录因子 B 促进靶基因 C 表达",
      "kind": "reported",
      "anchor": "S1 全段",
      "quote": "转录因子 B 促进靶基因 C 的表达"
    },
    {
      "evidence_id": "E05",
      "source_id": "S1",
      "claim": "抑制分子 I 与激酶 A 结合",
      "kind": "reported",
      "anchor": "S1 全段",
      "quote": "抑制分子 I 通过结合激酶 A"
    },
    {
      "evidence_id": "E06",
      "source_id": "S1",
      "claim": "抑制分子 I 抑制激酶 A 活性",
      "kind": "reported",
      "anchor": "S1 全段",
      "quote": "抑制其活性"
    }
  ],
  "uncertainty": {
    "reported": [
      "E01",
      "E02",
      "E03",
      "E04",
      "E05",
      "E06"
    ],
    "inferred": [],
    "missing": [],
    "conflicts": []
  },
  "sources": [
    {
      "source_id": "S1",
      "path": "assets/example/synthetic-material.txt",
      "kind": "text",
      "note": "合成虚构材料"
    }
  ],
  "change_record": [
    {
      "step": "Step2",
      "action": "从 S1 抽取 6 实体、5 关系",
      "reason": "合成示例"
    },
    {
      "step": "Step4",
      "action": "运行 build_svg.py 生成 diagram.svg",
      "reason": "确定性生成可编辑源文件"
    }
  ],
  "debug": {}
}```

## 4. 生成结果

```bash
python scripts/build_svg.py --result /app/output/result.json -o /app/output/diagram.svg
# [PASS] 已生成可编辑 SVG（实体 6 个，关系 5 条）: /app/output/diagram.svg
python scripts/validate_result.py /app/output/result.json
# [PASS] result.json 校验通过：实体 6 个，关系 5 条，0 个警告，0 个错误
```

> 说明：本示例的 `case_id` 为 `example-synthetic-01`，数据为合成，仅示范接口。

---

## 5. 数据图表示例（diagram_type=chart）

> 合成虚构剂量-响应数据，仅示范图表接口。

```json
{
  "case_id": "example-synthetic-chart-02",
  "status": "success",
  "status_reason": "合成示例，数据来自虚构数据表 S2",
  "result": {
    "task_type": "scientific_diagram",
    "diagram_type": "chart",
    "title": "Figure 4. 不同浓度处理下的细胞活力（示例）",
    "entities": [],
    "relationships": [],
    "legend_mapping": [],
    "chart": {
      "chart_type": "bar",
      "x_axis": {"label": "药物浓度", "unit": "μM", "categories": ["0", "1", "10", "100"]},
      "y_axis": {"label": "细胞活力", "unit": "%"},
      "series": [
        {"series_id": "S1", "label": "对照组", "values": [100, 95, 82, 60], "color": "#3a6ea5", "shape": "circle", "source_ref": "S2.col2"},
        {"series_id": "S2", "label": "处理组", "values": [100, 90, 55, 22], "color": "#d62728", "shape": "square", "source_ref": "S2.col3"}
      ]
    },
    "layout": {"direction_flow": "left_to_right", "notes": "分组柱状图"},
    "source_files": [{"path": "/app/output/diagram.svg", "format": "svg", "editable": true}],
    "export_files": [{"path": "/app/output/diagram.png", "format": "png", "dpi": 300}]
  },
  "evidence": [
    {"evidence_id": "E01", "source_id": "S2", "claim": "处理组细胞活力随浓度下降", "kind": "reported", "anchor": "S2", "quote": "合成数据"}
  ],
  "uncertainty": {"reported": ["E01"], "inferred": [], "missing": [], "conflicts": []},
  "sources": [{"source_id": "S2", "path": "assets/example/synthetic-data.txt", "kind": "table", "note": "合成虚构数据表"}],
  "change_record": [{"step": "Step4", "action": "运行 build_chart.py 生成柱状图 SVG", "reason": "确定性生成"}],
  "debug": {}
}
```

生成命令：`python scripts/build_chart.py --result /app/output/result.json -o /app/output/diagram.svg`。
