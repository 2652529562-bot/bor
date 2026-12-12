# scientific-diagram Skill：科研示意图生成与编辑

从科研材料（论文 PDF、数据表 CSV/XLSX、文字描述、已有 SVG 草稿）抽取科学实体与关系，生成或源码保留式编辑**可编辑的科研示意图/机制图/流程图/数据图表**（分层 SVG 源文件 + 300 DPI PNG + 矢量 PDF），严格保留实体-关系-来源锚点映射与图例-数据一致性。

## 1. 目录结构

```text
schematic-skill/
├── SKILL.md                        # Skill 本体（7 步可执行 SOP）
├── README.md                       # 本文件
├── GITHUB_URL.txt                  # GitHub 作品链接
├── references/
│   ├── output-schema.md            # result.json 结构契约
│   ├── quality-checklist.md        # 四项验收标准自检清单
│   ├── scoring-rubric.md           # 100 分制量化自检评分表
│   └── exception-handling.md       # 异常降级策略
├── templates/
│   └── diagram-spec.md             # 实体-关系清单与图面说明模板
├── scripts/
│   ├── inspect_env.py              # 运行环境与导出引擎探针
│   ├── extract_sources.py          # PDF（锚点文本+图注裁切）与 CSV/XLSX 解析器
│   ├── build_svg.py                # 期刊级分层 SVG 生成器（语义形状+跨列避让）
│   ├── build_chart.py              # 期刊级图表 SVG 生成器（bar/barh/stacked_bar/line/scatter+误差棒）
│   ├── edit_svg.py                 # 源码保留式 SVG 安全编辑工具
│   ├── export_diagram.py           # SVG 合规审计与 300 DPI PNG / 矢量 PDF 导出工具
│   ├── validate_result.py          # result.json 闭环与落盘校验器
│   └── self_audit.py               # 100 分制量化自检打分器
└── assets/
    └── example/
        └── example.md              # 最小合成示例（标明"示例"）
```

## 2. 本地自测命令（全链路闭环）

```bash
# 1. 环境探针
python scripts/inspect_env.py -o /app/work/env_report.json

# 2. 解析论文 PDF 或数据表（获取带锚点文本、图注裁切或 chart_skeleton）
python scripts/extract_sources.py --input /input/paper.pdf -o /app/work/extracted

# 3. 生成可编辑 SVG（机制/关系图用 build_svg.py，数据图表用 build_chart.py）
python scripts/build_svg.py --result /app/output/result.json -o /app/output/diagram.svg
# 或修改已有 SVG：
python scripts/edit_svg.py /input/starter.svg -o /app/output/diagram.svg --replace-text "旧标签=新标签"

# 4. 审计并导出 300 DPI PNG 与矢量 PDF
python scripts/export_diagram.py /app/output/diagram.svg --png /app/output/diagram.png --pdf /app/output/diagram.pdf --dpi 300 -o /app/work/export_report.json

# 5. 校验 result.json 与 100 分制量化自评
python scripts/validate_result.py /app/output/result.json --case /input/case.json --check-files
python scripts/self_audit.py --result /app/output/result.json --svg /app/output/diagram.svg --export-report /app/work/export_report.json
```

## 3. GitHub 链接

根目录 `GITHUB_URL.txt` 第一行填写公开可访问的 GitHub 仓库地址。
