---
name: scientific-diagram
description: >
  从科研材料（论文 PDF、数据表 CSV/XLSX、文字描述、已有 SVG 草稿）抽取科学实体与关系，
  生成或源码保留式编辑可编辑科研示意图/机制图/流程图/数据图表（分层 SVG 源文件 + 300 DPI PNG + 矢量 PDF），
  严格保留实体-关系-来源锚点映射、图例-数据一致性与期刊导出合规性。
  适用于 Bohrium「科研示意图生成与编辑」任务、论文机制图（如 Figure 3）、数据图表与通路图。
---

# 科研示意图生成与编辑 Skill（scientific-diagram）

## 0. 核心方法论与四项硬性验收标准

本 Skill 解决通用 LLM 在“科研示意图”任务中的四大典型失效：**① 实体与关系画错**（抑制画成激活、上下游颠倒、包含画成并列）、**② 凭空造元素**（出现来源中不存在的基因/浓度/时间点/单位）、**③ 图例与数据脱节**（颜色映射与分类数不一致、改动数据未重绘）、**④ 不可编辑或排版碰撞**（只给位图、直线穿心、文字溢出、图例压绘图区）。

所有交付物必须同时满足四项标准：

1. **画得对（科学实体-关系闭环）**：每个实体、关系、方向（激活实心箭头 / 抑制红色钝端 `-|` / 结合无线头 / 双向 `A<->B`）、翻译后修饰徽标（`badge`/`ptm`，如 `P`、`Ub`、`Ac`）、数值与单位均回溯到来源锚点（`P1.pX.¶Y` / `S2.colN`），绝不凭空补造。
2. **分得清（语义形状、Sugiyama 分层与避让路由）**：区分 `molecule`（胶囊）、`receptor`（膜受体双线框）、`gene`（切角盒）、`protein`（圆角框）、`step/condition`（六边形）、`measurement`（虚线框）；组内采用 **Sugiyama 拓扑分层 + Barycenter 交叉最小化**横向展开，跨列/碰撞连线自动弧形绕行，包含关系用分组框与亚细胞分区样式。
3. **对得上（图例-数据一致）**：图例项数、配色、标记形状与数据表分类和数值逐项对应；数据更新后通过确定性脚本同步重绘。
4. **改得动（源码可编辑 + 合规导出）**：交付分层 `<g>` + 可选 `<text>` 的 SVG 源文件（图表优先采用 Matplotlib `svg.fonttype='none'`，自动降级纯标准库）、≥300 DPI PNG 与可选文本矢量 PDF；修改已有 SVG 时保留原图层与样式做增量编辑。

## 1. 输入契约读取（必须先做）

- `/input/case.json`：`case_id`、材料路径、`output_contract`、图型（`diagram_type` / `editable_relationship_schematic` 等）、画布与导出参数。
- `/input/task.md`：具体任务要求、重点图号（如 `figure03`）、源 SVG 编辑要求或禁止项。
- **仲裁优先级**：`output_contract` > `task.md` 显式指令 > `case.json` 通用参数 > 本 Skill 默认规范；冲突如实记入 `uncertainty.conflicts` 与 `change_record`。

## 2. 目录隔离与交付清单

- 工作目录 `/app/work/`（环境报告、PDF 文本与精确边界裁切原图、数据表解析 JSON、导出审计报告，不混入 `/app/output/`）。
- 交付目录 `/app/output/`（以 `output_contract` 为准）：
  - `diagram.svg`：可编辑分层源文件（文字全用 `<text>`、图层用 `<g id="...">` 组织）；
  - `diagram.png` / `diagram.pdf`：300 DPI PNG 与矢量 PDF 导出件；
  - `result.json`：结构化结果与来源/证据/不确定性映射（严格符合 `references/output-schema.md`）；
  - `diagram.md`：人类可读的实体-关系清单与图面说明（使用 `templates/diagram-spec.md`）。

## 3. 七步可执行标准作业程序（SOP）

### Step 1：环境探针与科研材料确定性解析（绝不盲猜材料）
1. 运行 `python scripts/inspect_env.py -o /app/work/env_report.json`，确认当前容器可用库与导出引擎。若探针显示 `pdfplumber` / `matplotlib` 缺失，先按需 `pip install pdfplumber matplotlib`（确保 Figure 精确裁切走 pdfplumber 主路径、数据图表走 matplotlib 出版级主引擎）；安装失败时按 `references/exception-handling.md` 走 pypdf / 纯标准库降级，不阻断。
2. 对每份输入材料（PDF / CSV / TSV / XLSX / TXT）运行：
   `python scripts/extract_sources.py --input <材料路径> -o /app/work/extracted`
   - **PDF 材料**：获取带 `P1.pX.¶Y` 锚点的全文段落及基于图像/矢量框+正文边界精确裁切的 `figures/fig_*.png` 原图（如 `Figure 3`），如有视觉工具务必核对原图中的抑制/激活箭头、PTM 修饰徽标与亚细胞分区。
   - **数据表材料**：直接读取生成的 `*_table.json` 中的 `headers`、`preview_rows` 与 `chart_skeleton`，严禁凭记忆手抄数值。
3. 若输入包含已有 SVG 源文件（编辑类任务），先检查其 `<g>` 图层与 `<text>`/`id` 结构。

### Step 2：科学实体、关系与数据映射抽取
1. 抽取实体（`N01`…）：标注 `label`、`type`、`group`（如亚细胞分区 `Extracellular` / `Membrane` / `Cytoplasm` / `Nucleus`）、`role`、可选 `badge`/`ptm`（如 `"P"` 磷酸化、`"Ub"` 泛素化、`"Ac"` 乙酰化）与 `source_ref`。
2. 抽取关系（`R01`…）：标注 `from`→`to`、`rel_type`、`direction`（**抑制 `inhibition` 必须配 `A-|B`，激活 `activation` 必须配 `A->B`**）、`label` 与 `source_ref`。
3. 严格区分 `reported`（原文陈述）与 `inferred`（归纳推理，须同步登记至 `uncertainty.inferred`）。

### Step 3：生成或源码保留式编辑 SVG 源文件
- **新建/重绘关系图/机制图/流程图**（`diagram_type` ∈ `relationship_schematic` / `editable_relationship_schematic` / `mechanism` / `flowchart`）：
  运行 `python scripts/build_svg.py --result /app/output/result.json -o /app/output/diagram.svg`
  （内置语义化节点形状、组内 Sugiyama 拓扑分层+Barycenter 交叉最小化、碰撞感知弧形避让、PTM 徽标、亚细胞分区样式、`containment` 自动归组与 `legend_mapping` 着色）。若复杂机制图需要额外子图/膜结构，可在生成的分层 SVG 上继续增量完善，严禁把文字转为路径。
- **新建/重绘数据图表**（`diagram_type=chart`）：
  运行 `python scripts/build_chart.py --result /app/output/result.json -o /app/output/diagram.svg`
  （双引擎：`matplotlib` `svg.fonttype='none'` 主引擎 + 纯标准库 SVG 自动降级；支持 `bar` / `barh` / `stacked_bar` / `line` / `scatter`、误差棒 `errors`、显著性标注 `annotations`、对数坐标 `log_y`、柱顶数值 `show_values` 与 `legend_mapping` 联动）。
- **源码保留式编辑已有 SVG**（任务要求在原图基础上修改而不重画）：
  运行 `python scripts/edit_svg.py <in.svg> -o /app/output/diagram.svg --rename-node ... --replace-text ... --recolor-node ... --relabel-edge ...`，完整保留原 `<g>` 图层与 `<defs>`，并将每项修改写入 `change_record`。

### Step 4：合规审计与高分导出（PNG + 矢量 PDF）
运行：
`python scripts/export_diagram.py /app/output/diagram.svg --png /app/output/diagram.png --pdf /app/output/diagram.pdf --dpi 300 -o /app/work/export_report.json`
自动完成 `<text>` 可编辑性检查、线宽（≥0.5）检查，并经最优可用引擎导出 300 DPI PNG 与矢量 PDF。

### Step 5：渲染图面视觉巡检
查看生成的 `/app/output/diagram.png`（若环境支持图像查看），核对：
- 是否有文字溢出节点框或相互压叠；
- 抑制钝端（`-|`）与激活箭头（`->`）是否清晰停在节点边缘外且方向正确；
- 图例项数、配色与数据序列/分组是否完全一致。发现问题立即修正并重新导出。

### Step 6：双向闭环校验与 100 分制自评
1. 运行结构与文件落盘校验：
   `python scripts/validate_result.py /app/output/result.json --case /input/case.json --check-files`
2. 运行 100 分制自评打分器（对照 `references/scoring-rubric.md`，**仅作参考告警，不设硬门槛，退出码恒为 0**）：
   `python scripts/self_audit.py --result /app/output/result.json --svg /app/output/diagram.svg --export-report /app/work/export_report.json`
   按扣分项核查可真实补齐的内容（如遗漏的导出件或图层）；受限于材料缺失确实补不了的，**绝不凑分或补假 `source_ref`**，如实记入 `uncertainty.missing` 后直接收口。

### Step 7：诚实披露与交付收口
写入人类可读清单 `/app/output/diagram.md`（参考 `templates/diagram-spec.md`）。材料缺失、数据矛盾或工具缺失按 `references/exception-handling.md` 降级并在 `status`、`status_reason`、`uncertainty`、`change_record` 如实披露，绝不伪造文件或科研数据。

## 4. 配套文档与脚本索引

- `references/output-schema.md`：`result.json` 结构契约与字段字典。
- `references/quality-checklist.md`：四项验收标准自检清单。
- `references/scoring-rubric.md`：100 分制量化自检评分表。
- `references/exception-handling.md`：来源、图例、字体、导出异常降级策略。
- `templates/diagram-spec.md`：实体-关系清单与图面说明模板。
- `scripts/inspect_env.py`：运行环境与导出引擎探针。
- `scripts/extract_sources.py`：PDF（锚点文本+精确图注裁切）与 CSV/TSV/XLSX 图表骨架解析器。
- `scripts/build_svg.py`：期刊级可编辑分层 SVG 生成器（Sugiyama 分层+Barycenter 排序+碰撞避让+PTM 徽标+亚细胞分区）。
- `scripts/build_chart.py`：期刊级双引擎数据图表 SVG 生成器（Matplotlib `svg.fonttype='none'` + 纯标准库降级）。
- `scripts/edit_svg.py`：源码保留式 SVG 安全编辑工具。
- `scripts/export_diagram.py`：SVG 可编辑性合规审计与多引擎 300 DPI PNG / 矢量 PDF 导出工具。
- `scripts/validate_result.py`：`result.json` 闭环与文件落盘校验器。
- `scripts/self_audit.py`：100 分制量化自评打分器（仅出告警，不阻断收口）。
- `assets/example/example.md`：最小合成示例（标明“示例”，不冒充正式案例）。
