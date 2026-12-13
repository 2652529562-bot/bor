# scientific-data-chart Skill — README

从源数据表（CSV/TSV/XLSX/JSON）生成「数值准确、可编辑、可回溯」的科研数据图表
（柱状 / 折线 / 散点 / 箱线 / 热图 / 多面板），并交付可编辑 SVG 与可打开的 PNG/PDF。
执行策略与字段语义见 `SKILL.md`；本文件是安装、依赖、调用、自查与失败处理的说明。

## 1. 目录结构

```text
data-chart-skill/
├── SKILL.md                        # 执行策略、时间门、P0/P1/P2、字段语义、最终序列
├── README.md                       # 本文件
├── scripts/
│   ├── extract_data.py             # 源数据表 → *_table.json（含逐格来源锚点）
│   ├── build_chart.py              # result.json → 可编辑 chart.svg（双引擎 + data-source 溯源）
│   ├── validate_result.py          # result.json 九项确定性校验（数值/图例/单位/误差棒/溯源/…）
│   └── export_diagram.py           # SVG 可编辑性审计 + 多引擎 PNG/PDF 导出（含 EPS/TIFF 可选）
├── assets/example/                 # 最小调用示例（合成示例，非正式案例答案）
├── templates/chart_schema.json     # 图表规格 JSON 模板（Agent 填写的 schema）
├── templates/chart-spec.md         # 图表规格字段对照表（markdown 说明）
└── GITHUB_URL.txt                  # 作品 GitHub 公开链接
```

## 2. 脚本清单与用法

运行目录为 Skill 根（`scripts/` 在 Skill 包内）。运行时工作区约定：中间产物 `/app/work`，交付物 `/app/output`。

### 2.1 extract_data.py — 抽取源数据

```bash
python scripts/extract_data.py --input <数据文件> -o /app/work/extracted
```

- 支持 CSV / TSV / XLSX / JSON；输出 `<stem>_table.json`。
- 表对象字段：`headers`、`header_labels`、`rows`（`row`/`values`/`parsed`）、`column_types`、
  `detected_units`、`chart_skeleton`（机械候选图，含 `source_ref` 与 `row_refs`）。
- 多工作表 XLSX 输出 `kind=table_collection`（每个 sheet 内各有 chart_skeleton，按 task.md 选 sheet）。
- 非行对象 JSON 输出 `kind=json_non_tabular`（附 `parsed_path`，需人工判读）。
- 退出码：0=成功；1=降级（空表/缺 openpyxl/非行对象 JSON）；2=文件错误。

### 2.2 build_chart.py — 生成可编辑 SVG

```bash
python scripts/build_chart.py --result /app/output/result.json -o /app/output/chart.svg
python scripts/build_chart.py --result /app/output/result.json -o /app/output/chart.svg --engine stdlib   # 无 matplotlib 回退
```

- 支持 `bar / barh / stacked_bar / line / scatter / box / heatmap / multi_panel`。
- 双引擎：`auto` 优先 matplotlib（`svg.fonttype='none'` 保留全部 `<text>`，自动探测 CJK 字体）；缺失时降级纯标准库引擎。
- 每个图元 SVG 元素写 `data-source`（柱/线/箱 `<source_ref>.col<N>.<row_ref>`、散点 `.pt<N>.<row_ref>`、热图 `.r<行>.c<列>`）。
- 自动补齐并回写每个 series 的 `source_ref`/`row_refs` 到 result.json。
- 退出码：0=成功；1=数据/结构错误；2=文件错误。

### 2.3 validate_result.py — 九项确定性校验

```bash
python scripts/validate_result.py /app/output/result.json
python scripts/validate_result.py /app/output/result.json --data '/app/work/extracted/*_table.json'
python scripts/validate_result.py /app/output/result.json --data '/app/work/extracted/*_table.json' --check-files
```

- 九项：①信封+`result.chart` 结构；②数值↔源数据逐列逐行比对（需 `--data`）；③图例项数/标签/颜色；
  ④y_axis/单位存在与源表单位一致、量级异常；⑤误差棒声明缺字段/空/长度不符；⑥`source_ref`+`row_refs` 长度一致；
  ⑦占位/乱码；⑧中文 mojibake；⑨multi_panel/box 五分位数/heatmap 矩阵维度。
- `--data` 可给多次，**glob 需加引号**让 Python 自己展开；`--check-files` 校验 source_files/export_files 真实存在。
- `[WARN]` 不阻断（按 SKILL.md 记入 result.json 后继续）；`[FAIL]` 才需修 P0。
- 退出码：0=通过（可带警告）；1=校验失败；2=文件错误。

### 2.4 export_diagram.py — 导出与可编辑性审计

```bash
python scripts/export_diagram.py /app/output/chart.svg \
  --png /app/output/chart.png --pdf /app/output/chart.pdf --dpi 300 \
  -o /app/work/export_report.json
# 可选（契约/期刊要求时才用）：
#   --eps /app/output/chart.eps --tiff /app/output/chart.tiff
```

- 静态审计 SVG（`<text>` 可编辑性 `editable_text_ok`、线宽、width/height/viewBox、图层）。
- 自动探测渲染引擎：rsvg-convert → inkscape → cairosvg → libreoffice+pdftoppm → chromium，子进程带超时。
- 报告 PNG 实际尺寸/嵌入 DPI 元数据、PDF 页数/字号/字体嵌入检查；未核验项写 `not_verified`。
- 退出码：0=PASS/WARN；1=PARTIAL（请求的某导出件未生成）。

## 3. 依赖

必需：Python 3.9+（脚本均为纯标准库，可独立运行）。

- `matplotlib`：build_chart 主引擎（出版级排版、CJK 字体探测、误差棒/显著性/对数轴）。缺失时 `--engine stdlib` 零依赖降级（中文场景建议优先 matplotlib）。
- `openpyxl`：仅 XLSX 抽取需要；缺失时 `extract_data.py` 对该文件降级报错，CSV/TSV/JSON 不受影响。
- 导出引擎（任一即可，export_diagram 自动回退）：`rsvg-convert` / `inkscape` / `cairosvg` / `libreoffice`+`pdftoppm` / `chromium`。
- 可选：`Pillow`（TIFF 封装、PNG DPI 元数据读取、裁边）；`pdffonts`/`pdfinfo`（PDF 字体嵌入与页数审计）；`ghostscript`（无 Inkscape 时的 EPS 回退）。

## 4. result.json 最小结构（示例，正式以 case.json.output_contract 为准）

```json
{
  "case_id": "<与输入一致>",
  "status": "success",
  "status_reason": "",
  "result": {
    "title": "分组柱状图（误差棒+显著性）",
    "chart": {
      "chart_type": "bar",
      "x_axis": {"label": "组别", "categories": ["对照组", "处理A", "处理B"]},
      "y_axis": {"label": "表达量", "unit": "a.u."},
      "series": [
        {
          "series_id": "S1", "label": "第1天",
          "values": [2.1, 3.4, 2.9], "errors": [0.2, 0.3, 0.25],
          "source_ref": "data.csv.col2", "row_refs": ["data.csv.r1", "data.csv.r2", "data.csv.r3"]
        }
      ],
      "annotations": [{"from_idx": 0, "to_idx": 1, "label": "*"}]
    },
    "legend_mapping": [],
    "source_files": [{"path": "/app/output/chart.svg", "kind": "svg", "role": "editable_source"}],
    "export_files": [
      {"path": "/app/output/chart.png", "kind": "png", "dpi": 300},
      {"path": "/app/output/chart.pdf", "kind": "pdf"}
    ]
  },
  "evidence": [],
  "uncertainty": {"not_reported": [], "uncertain": [], "inferred": [], "conflicts": []},
  "sources": [],
  "change_record": []
}
```

说明：`errors`/`errors_sd`/`errors_sem`/`sd`/`sem` 选来源实际报告的一种；散点用 `points`，箱线用 `raw_groups` 或 `summary`，热图用 `matrix`+`row_labels`/`col_labels`。完整字段语义见 `SKILL.md` §5。

## 5. 最小调用示例（端到端）

```bash
# 1) 抽取（对每个真实数据文件）
python scripts/extract_data.py --input /input/data.csv -o /app/work/extracted

# 2) 写 /app/output/result.json（Agent 依据 *_table.json + task.md 冻结图表规格后写入）

# 3) 出图（自动补齐/回写 source_ref、row_refs）
python scripts/build_chart.py --result /app/output/result.json -o /app/output/chart.svg

# 4) 导出 + 可编辑性审计
python scripts/export_diagram.py /app/output/chart.svg \
  --png /app/output/chart.png --pdf /app/output/chart.pdf --dpi 300 \
  -o /app/work/export_report.json

# 5) 校验（数值闭环比对 + 文件存在性）
python scripts/validate_result.py /app/output/result.json \
  --data '/app/work/extracted/*_table.json' --check-files
```

## 6. 自查命令

```bash
# 结构/数值/图例/单位/误差棒/溯源/命名/结构九项校验
python scripts/validate_result.py /app/output/result.json \
  --data '/app/work/extracted/*_table.json' --check-files

# 可编辑性 + 导出件审计
python scripts/export_diagram.py /app/output/chart.svg \
  --png /app/output/chart.png --pdf /app/output/chart.pdf --dpi 300 \
  -o /app/work/export_report.json

# 溯源抽查：SVG 中每个图元应带 data-source，且与 result.json 的 source_ref/row_refs 同源
grep -o 'data-source="[^"]*"' /app/output/chart.svg | sort | uniq -c | head

# 交付文件清单（只应包含真实存在的文件）
ls -la /app/output/
```

判断口径：`validate_result.py` 退出码 0 只证明结构与闭环比对通过，不证明科学正确；需人工回看源表与 PNG 预览。

## 7. 限制与失败处理

- **契约未知时**：本 Skill 不硬编码 output_contract；运行时必须读 `/input/case.json`，逐项保留其字段。契约无法解析时保留原契约要求并记录无法自动校验的部分，不自行猜 schema。
- **XLSX 缺 openpyxl**：该文件降级为错误并记录；改用 CSV/TSV 转存或安装 openpyxl，不伪装解析成功。
- **matplotlib 缺失且含中文**：`--engine stdlib` 出图后必须巡检 PNG 是否豆腐块（`□`）；出现则记录「CJK 字形不可核验」并降级 status，不谎报中文正常。
- **导出引擎全缺**：SVG 本身仍是可编辑交付物；result.json 如实写导出失败与原因，`status` 按 P0 是否齐备定，不伪造 PNG/PDF。
- **来源冲突/歧义/缺失**：一律进 `uncertainty`/`change_record`；不确定的数值、单位、误差棒类型、显著性、样本量写「未报告/未核验」，绝不补造。
- **机器告警**：不设「自评 <X 分必须重做」硬门槛；告警记入 result.json 后继续，P0 优先。
- **脚本失败**：只换一次最简回退，记录回退路径与限制，不反复重试同一失败路线。
- **可编辑源与导出同步**：每次改规格/源后重导出；不单独改 PNG 而让 SVG 过期。

## 8. GitHub 链接

提交目录根 `GITHUB_URL.txt` 第一行写公开仓库链接（可第二行写本 Skill 相对路径）；提交前用未登录浏览器确认可打开。
