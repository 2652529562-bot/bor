# chart 规格模板（Agent 冻结图表规格时参照填写）

> 字段完整语义见 `SKILL.md` §5。本模板是补全骨架，正式以 `case.json.output_contract` 为准；
> 不确定的数值/单位/误差棒类型/显著性/样本量一律写「未报告/未核验」，绝不补造。

```json
{
  "chart_type": "bar | barh | stacked_bar | line | scatter | box | heatmap | multi_panel",
  "x_axis": {
    "label": "取源表表头/任务原文，精确命名",
    "unit": "有单位才写，量级前缀不改动",
    "categories": ["与源表行顺序一致"]
  },
  "y_axis": {
    "label": "取源表表头/任务原文",
    "unit": "有单位才写",
    "scale": "linear | log（仅来源明确对数轴时）"
  },
  "series": [
    {
      "series_id": "S1（唯一）",
      "label": "序列名",
      "values": [2.1, 3.4, 2.9],
      "errors": "或 errors_sd / errors_sem（只填来源实际报告的一种）",
      "color": "#3a6ea5",
      "shape": "circle|square|triangle|diamond（仅折线/散点图例）",
      "source_ref": "data.csv.col2",
      "row_refs": ["data.csv.r1", "data.csv.r2", "data.csv.r3"]
    }
  ],
  "annotations": [{"from_idx": 0, "to_idx": 1, "label": "* | ns | p<0.05"}],
  "show_values": true,
  "legend_mapping": [],
  "points": [],
  "matrix": [],
  "row_labels": [],
  "col_labels": [],
  "raw_groups": []
}
```

## 图表类型与数据字段对照

| chart_type | 必需字段 | 说明 |
|---|---|---|
| bar / barh / stacked_bar / line | `x_axis.categories` + `series[].values` | values 与 categories 等长 |
| scatter | `series[].points` = `[[x1,y1],...]` | 不用 categories |
| box | `series[].raw_groups`（原始数据）或 `summary`（五数概括） | 五数须 `min<=q1<=median<=q3<=max` |
| heatmap | `matrix` + `row_labels`/`col_labels` | 标签数与矩阵行/列数一致 |
| multi_panel | `panels`（子图数组） | 每 panel 是上述任一类型的子 chart |
