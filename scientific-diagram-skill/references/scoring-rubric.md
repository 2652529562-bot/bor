# 科研示意图 100 分制自检评分表（scoring-rubric）

用于在提交 `/app/output/` 前对交付物执行可量化自评，对齐官方五大评分维度（总分 100 分 + GitHub 5 分）：

| 一级维度 | 分值 | 核心检查点 | 扣分触发条件 |
| :--- | :---: | :--- | :--- |
| **实际效果** | 40 | 走通「材料→可编辑SVG→PNG/PDF导出」；实体/关系/方向/数值/单位与来源一致；含图例、标注、单位与来源锚点 | 抑制画成激活、凭空造基因/浓度/单位、缺 SVG 或缺 PNG/PDF、无来源锚点 |
| **使用增益** | 25 | 图面清晰无穿心直线与文字溢出；显著减少人工返工；数据更新可同步重绘 | 直线穿过中间节点、图例侵入绘图区、图例项数≠序列数 |
| **创新增益** | 15 | 语义化图形语法（受体/基因/分子/激活/抑制区分）、源码保留式增量编辑、导出前线宽与可编辑性审计 | 全图同质化矩形、文字转路径导致不可编辑 |
| **可靠体验** | 10 | 校验脚本零错误通过；PNG/PDF 可正常打开；缺失或冲突如实记入 `uncertainty` 与 `change_record` | 脚本报错未修复、伪造不存在的导出件或数据 |
| **生态贡献** | 10 | 遵循 `output-schema.md`、保留完整 `diagram.md` 与 `evidence`/`sources` 溯源记录 | 字段缺失、无法独立复核 |

自检命令：`python scripts/self_audit.py --result /app/output/result.json --svg /app/output/diagram.svg --export-report /app/work/export_report.json`
