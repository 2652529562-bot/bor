# 最小调用示例（合成示例，非正式案例结果）

> 本目录内容全部为**合成示例**，用于说明接口与完整使用流程，不冒充平台正式案例结果。

## 输入

`example_material.txt`（本目录，合成虚构材料）：一段研究描述 + 一个数据表。

## 调用步骤

```bash
# 1) 抽取源材料
python scripts/extract_sources.py --input /input/example_material.txt -o /app/work/extracted

# 2) Agent 依据抽取结果 + task.md 冻结 abstract 规格，写 /app/output/result.json（见下）

# 3) 确定性出图（单页可编辑 SVG）
python scripts/build_abstract.py --result /app/output/result.json -o /app/output/abstract.svg

# 4) 导出
python scripts/export_diagram.py /app/output/abstract.svg \
  --png /app/output/abstract.png --pdf /app/output/abstract.pdf --dpi 300 \
  -o /app/work/export_report.json

# 5) 校验（advisory）
python scripts/validate_abstract.py /app/output/result.json --check-files
```

## 示意 result.json（示例）

```json
{
  "case_id": "example_synthetic",
  "status": "success",
  "result": {
    "title": "蛋白 A 通过激活基因 B 抑制肿瘤生长（合成示例）",
    "abstract": {
      "title": "蛋白 A→基因 B 抗肿瘤机制（合成示例）",
      "panels": [
        {"role": "question", "header": "研究问题", "bullets": [{"text": "蛋白 A 是否通过基因 B 抑制肿瘤？", "source_ref": "S1"}], "source_ref": "S1"},
        {"role": "method", "header": "方法", "diagram": {
          "entities": [
            {"entity_id": "N01", "label": "蛋白A", "type": "protein", "group": "细胞质", "source_ref": "S1"},
            {"entity_id": "N02", "label": "基因B", "type": "gene", "group": "细胞核", "source_ref": "S1"}
          ],
          "relationships": [{"rel_id": "R01", "from": "N01", "to": "N02", "rel_type": "activation", "direction": "A->B", "label": "激活", "source_ref": "S1", "origin": "reported"}]
        }, "source_ref": "S1"},
        {"role": "result", "header": "核心结果", "chart": {
          "chart_type": "bar",
          "x_axis": {"label": "组别", "categories": ["对照", "过表达A"]},
          "y_axis": {"label": "肿瘤体积", "unit": "mm³"},
          "series": [{"series_id": "S1", "label": "肿瘤体积", "values": [120, 45], "errors_sd": [12, 8], "color": "#0072B2", "source_ref": "S1.tab.col2", "row_refs": ["S1.tab.r1", "S1.tab.r2"]}]
        }, "source_ref": "S1"},
        {"role": "conclusion", "header": "结论", "bullets": [{"text": "蛋白 A 激活基因 B 并抑制肿瘤生长", "source_ref": "S1"}], "source_ref": "S1"}
      ],
      "legend": [{"label": "肿瘤体积", "color": "#0072B2", "shape": "square"}],
      "layout": {"direction": "left_to_right", "columns": 4}
    },
    "source_files": [{"path": "/app/output/abstract.svg", "format": "svg", "editable": true}],
    "export_files": [
      {"path": "/app/output/abstract.png", "format": "png", "dpi": 300},
      {"path": "/app/output/abstract.pdf", "format": "pdf"}
    ]
  },
  "uncertainty": {"reported": [], "inferred": [], "missing": [], "conflicts": []},
  "sources": [{"source_id": "S1", "path": "assets/example/example_material.txt", "kind": "text", "note": "合成虚构材料"}],
  "change_record": []
}
```

## 示意输出（示例）

- `build_abstract.py` → `abstract.svg`：四面板横排（问题→方法→结果→结论），每面板带 `data-panel` + `data-source`，柱带 `S1.tab.col2.rN` 溯源，`<text>` 可编辑。
- 两次运行同 result.json 输出 **byte-identical**（确定性）。
- `export_diagram.py` → `abstract.png`（300 DPI）+ `abstract.pdf` + `export_report.json`。
- `validate_abstract.py` → 四要素/溯源/图例/文件校验通过。
