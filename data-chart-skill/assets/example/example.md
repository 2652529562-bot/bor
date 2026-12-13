# 最小调用示例（合成示例，非正式案例结果）

> 本目录内容全部为**合成示例**，用于说明接口与完整使用流程，不冒充平台正式案例结果。

## 输入

`example_data.csv`（本目录）：

```csv
剂量 (μM),存活率 (%),标准差
0.1,95.2,2.1
1,88.4,3.5
10,72.1,4.8
```

## 调用步骤（运行时中间产物在 /app/work，交付物在 /app/output）

```bash
# 1) 抽取源数据 → 逐格来源锚点 + 机械候选图
python scripts/extract_data.py --input /input/example_data.csv -o /app/work/extracted

# 2) Agent 依据 *_table.json 与 task.md 冻结图表规格，写 /app/output/result.json（示意见下）

# 3) 出图（可编辑 SVG + data-source 溯源；自动回写 source_ref/row_refs）
python scripts/build_chart.py --result /app/output/result.json -o /app/output/chart.svg

# 4) 导出 + 可编辑性审计
python scripts/export_diagram.py /app/output/chart.svg \
  --png /app/output/chart.png --pdf /app/output/chart.pdf --dpi 300 \
  -o /app/work/export_report.json

# 5) 九项校验（数值↔源数据闭环比对 + 文件存在性）
python scripts/validate_result.py /app/output/result.json \
  --data '/app/work/extracted/*_table.json' --check-files
```

## 示意 result.json（示例，正式字段以 case.json.output_contract 为准）

```json
{
  "case_id": "example_synthetic",
  "status": "success",
  "result": {
    "title": "剂量-存活率（合成示例）",
    "chart": {
      "chart_type": "bar",
      "x_axis": {"label": "剂量", "unit": "μM", "categories": ["0.1", "1", "10"]},
      "y_axis": {"label": "存活率", "unit": "%", "scale": "linear"},
      "series": [
        {
          "series_id": "S1", "label": "存活率",
          "values": [95.2, 88.4, 72.1],
          "errors_sd": [2.1, 3.5, 4.8],
          "color": "#3a6ea5",
          "source_ref": "example_data.csv.col2",
          "row_refs": ["example_data.csv.r1", "example_data.csv.r2", "example_data.csv.r3"]
        }
      ],
      "show_values": true,
      "annotations": [{"from_idx": 1, "to_idx": 2, "label": "**"}]
    },
    "source_files": [{"path": "/app/output/chart.svg", "kind": "svg", "role": "editable_source"}],
    "export_files": [
      {"path": "/app/output/chart.png", "kind": "png", "dpi": 300},
      {"path": "/app/output/chart.pdf", "kind": "pdf"}
    ]
  },
  "uncertainty": {"not_reported": [], "uncertain": [], "inferred": [], "conflicts": []},
  "change_record": []
}
```

## 示意输出（示例）

- `extract_data.py` → `example_data_table.json`：`row_count=3`，`detected_units={"剂量":"μM","存活率":"%"}`，`chart_skeleton` 含 `source_ref`/`row_refs`。
- `build_chart.py` → `chart.svg`：matplotlib 引擎，3 个柱各带 `data-source`（如 `example_data.csv.col2.r1`），`<text>` 保留可编辑（未转路径）。
- `export_diagram.py` → `chart.png`（300 DPI）+ `chart.pdf` + `export_report.json`（`editable_text_ok`）。
- `validate_result.py` → 数值↔源表逐格比对通过，图例/单位/误差棒/溯源/命名/结构九项无 FAIL。
