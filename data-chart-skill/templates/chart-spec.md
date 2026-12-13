# chart 规格模板（Agent 冻结图表规格时参照填写）

> 字段完整语义见 `SKILL.md` §5。本模板是补全骨架，正式以 `case.json.output_contract` 为准；
> 不确定的数值/单位/误差棒类型/显著性/样本量一律写「未报告/未核验」，绝不补造。

```json
{
  "chart_type": "bar | barh | stacked_bar | line | scatter | box | violin | heatmap | multi_panel",
  "palette": "okabe_ito | nature | science（可选，默认 okabe_ito 色盲安全色板）",
  "error_style": "bar | band（可选，line 图支持 band 阴影置信带）",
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
      "errors": "或 errors_sd / errors_sem / band（只填来源实际报告的一种）",
      "ci_low": "可选（与 ci_high 配对用于非对称置信带）",
      "ci_high": "可选",
      "trendline": false,
      "color": "#0072B2",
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
| bar / barh / stacked_bar / line | `x_axis.categories` + `series[].values` | values 与 categories 等长；`line` 支持 `error_style: "band"` 或 `band`/`ci_low`+`ci_high` |
| scatter | `series[].points` = `[[x1,y1],...]` | 不用 categories；支持 `trendline: true` 自动绘制 OLS 拟合线并标注 $R^2$ 与 $p$ 值 |
| box / violin | `series[].raw_groups`（原始数据）或 `summary`（五数概括，仅 `box`） | `violin` 自动渲染 KDE 核密度包络 + IQR 四分位箱线 + 确定性散点抖动（`rng=42`） |
| heatmap | `matrix` + `row_labels`/`col_labels` | 标签数与矩阵行/列数一致 |
| multi_panel | `panels`（子图数组） | 每 panel 是上述任一类型的子 chart，自动加粗大写子图标签（`A`、`B`、`C`...） |
