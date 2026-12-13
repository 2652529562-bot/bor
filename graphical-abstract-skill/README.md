# graphical-abstract Skill — README

从科研材料生成**单页可编辑、可溯源、可复现的图形摘要**：把研究问题、方法、核心结果、结论压缩成
"问题→方法→结果→结论"四要素的自洽视觉语言，交付可编辑 SVG 与可打开的 PNG/PDF。

## 目录结构

```text
graphical-abstract-skill/
├── SKILL.md                    # 执行策略、abstract 规格语义、完成度优先、最终序列
├── README.md                   # 本文件
├── scripts/
│   ├── build_abstract.py       # 确定性单页图形摘要合成器（Sugiyama+面板网格+Okabe-Ito+data-source）
│   ├── extract_sources.py      # PDF 锚定段落/矢量图拓扑/表格 chart_skeleton 抽取
│   ├── validate_abstract.py    # 四要素/溯源/图例/文件存在性校验（advisory）
│   ├── export_diagram.py       # SVG→PNG(300DPI)/PDF 多引擎导出 + 可编辑性审计
│   ├── edit_svg.py             # 源码保留式 SVG 编辑（lxml）
│   ├── svg_inventory.py        # SVG 图层/ID/溯源对比
│   └── inspect_env.py          # 环境/字体/渲染引擎探测
├── references/                 # 关系语法 + 异常处理
├── templates/abstract-spec.md  # abstract 规格填充模板
└── assets/example/             # 最小调用示例（合成，非正式案例答案）
```

## 依赖

必需：Python 3.9+（`build_abstract.py` 纯标准库，零第三方依赖）。
- 导出：`libreoffice` + `pdftoppm`（或 `ghostscript`/`inkscape` 之一，export_diagram 自动探测）。
- 可选：`lxml`（edit_svg 命名空间保留）、`matplotlib`（内嵌数据小图，缺则 stdlib 引擎）、`pypdf`/`openpyxl`（PDF/XLSX 抽取）。
- 中文字体：`Noto Sans CJK`/`Droid Sans Fallback`（环境通常已装）。

## 快速开始（build-first，校验不阻断）

```bash
# 1) 抽取源材料
python scripts/extract_sources.py --input /input/paper.pdf -o /app/work/extracted

# 2) Agent 冻结 abstract 规格，写 /app/output/result.json（模板见 templates/abstract-spec.md）

# 3) 确定性出图
python scripts/build_abstract.py --result /app/output/result.json -o /app/output/abstract.svg

# 4) 导出
python scripts/export_diagram.py /app/output/abstract.svg \
  --png /app/output/abstract.png --pdf /app/output/abstract.pdf --dpi 300 \
  -o /app/work/export_report.json

# 5) 校验（advisory，告警不阻断）
python scripts/validate_abstract.py /app/output/result.json --check-files
```

## 自查命令

```bash
# 溯源抽查：每个图元应带 data-source，面板带 data-panel
grep -o 'data-panel="[^"]*"' /app/output/abstract.svg | sort | uniq -c
grep -o 'data-source="[^"]*"' /app/output/abstract.svg | sort | uniq -c | head

# 可编辑性：<text> 保留
grep -c '<text' /app/output/abstract.svg

# 四要素/溯源/图例/文件校验
python scripts/validate_abstract.py /app/output/result.json --check-files

# 确定性：同输入两次运行应 byte-identical
python scripts/build_abstract.py --result r.json -o a.svg && python scripts/build_abstract.py --result r.json -o b.svg && cmp a.svg b.svg
```

## 限制与失败处理

- 校验退出码 1 只代表有 FAIL 硬伤，**不阻断已生成的交付物**（build-first）；修完再跑一次即可。
- 导出引擎全缺时 SVG 本身仍是可编辑交付物，result.json 如实写导出失败，不伪造 PNG/PDF。
- 来源冲突/歧义/缺失进 `uncertainty`/`change_record`，不确定的数值/单位/方向写「未报告/未核验」。
- 迷你机制图过宽会等比缩小，节点文字可能偏小——属单页版式的固有取舍，见渲染 PNG 复核。
- 图例项数必须等于 encoding 项数或 chart 序列数；缺失会被 validate 标 FAIL。
