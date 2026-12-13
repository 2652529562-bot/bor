---
name: scientific-data-chart
description: >
  从源数据表（CSV/TSV/XLSX/JSON）生成数值准确、可编辑、可回溯的科研数据图表（柱状/折线/散点/箱线/热图/多面板），
  交付可编辑 SVG 与可打开的 PNG/PDF 导出件，并回填严格符合 output_contract 的 result.json。用于 Bohrium
  source_value_chart 类任务：先读 /input/case.json 的 output_contract，抽取源数据并建立逐格来源锚点，冻结图表规格，
  机器校验数值↔图元映射、单位、误差棒、显著性、图例与溯源后再确定性出图与导出。不计算统计量、不虚构单位或显著性。
---

# 科研数据图表生成与编辑 Skill（scientific-data-chart）

## 0. Mission 与非目标

**使命**：把任务给出的真实源数据表（CSV/TSV/XLSX/JSON）走通「源数据 → 图表规格 → 可编辑 SVG → PNG/PDF 导出 → 可复核 result.json」，保证三件事同时成立：

1. **数值准确**：图中每个柱/点/箱/热图单元格的数值、单位、量级、误差棒含义、显著性标注都能回源到实际数据文件或 task.md，不出现源表里不存在的数字。
2. **可编辑**：交付 SVG 保留可选中的 `<text>`（文字不被转路径），PNG/PDF 为实际渲染产物。
3. **可回溯**：每个图元在 SVG 上带 `data-source` 属性，result.json 中每个 series 带 `source_ref` 与 `row_refs`，图元↔源数据字段可双向核对。

**非目标（明确不做）**：
- 不做统计推断、不替作者选择统计方法、不计算显著性；显著性标注只从来源/任务说明抄录。
- 不从原始数据自行计算 SD/SEM/CI 再冒充来源报告值；箱线图五分位数可由渲染器从 `raw_groups` 确定性计算（这是可视化约定，且原始数据被保留可复核）。
- 不写论文正文、不做海报/插画美化、不以牺牲正确性换美观。
- 不伪造分数、白板、运行日志、工具调用记录、benchmark 结果。

## 1. 运行时契约（必须先做）

1. 先读 `/input/case.json` 与 `/input/task.md`，再读 **case.json/task.md 中实际列出的每一个源数据文件**。不得按文件名、领域标签、历史案例或本 Skill 默认值臆造输入路径、字段或数据。
2. `case.json.output_contract` 是唯一正式输出契约，优先级高于本 Skill 推荐的封套。逐项保留其字段、类型、嵌套与命名；本 Skill 的封套字段只用于补足溯源/状态信息，不得覆盖或删减契约字段。
3. 读 `environment/resources.yaml`（若存在），并实际探测可执行文件/库（matplotlib、openpyxl、PIL、rsvg-convert、inkscape、cairosvg、libreoffice、chromium、pdffonts/pdfinfo）。未探测到就不声明存在。
4. 中间产物一律放 `/app/work/`；最终交付物一律放 `/app/output/`。`case_id` 原样保留。
5. 环境预算：**64 请求 / 900 秒 / 单响应 16384 token / 3 个固定案例**。平台记录真实 trace；不伪造。
6. `source_value_chart` 的默认判型是「从源数据表新建图表」（见 §3）。

## 2. 完成度优先执行策略（900s / 64 请求硬约束）

**先交付完整可检的产物，再谈可选严谨性。** 平台评的是实际产物与状态，不是推理篇幅或自述检查数。

### 2.1 硬预算

- 900 秒 = 硬墙钟截止；64 请求 = 硬上限；单次响应 16384 token。
- **规划 ≤ 36 请求**，其余留给重试、工具失败与最终契约修补。
- 把相关源文件盘点、数据抽取、规格冻结合并到尽量少的请求里；不要逐条汇报进度、反复复述任务、或在来源与契约已确定安全动作时请求确认。
- 不跑可选导出、不做广撒网检索、不做过度设计探索，除非 case 明确要求。

### 2.2 八个时间门（相对任务开始计时）

| 门 | 时间 | 必须完成 |
|---|---|---|
| G1 契约盘点 | T+0–90s | 读 case.json/task.md/resources；列出全部源文件；识别 `output_contract` 必填字段与目标产物格式；判型「新建 vs 编辑」。工具探测只做一次。 |
| G2 数据抽取 | T+90–240s | 对每个真实数据文件跑 `extract_data.py`；读 `*_table.json` 的 headers/rows/column_types/detected_units/chart_skeleton；核对 task.md 指定的列/行/sheet；记录未决项，不为低影响细节耗预算。 |
| G3 冻结规格 | T+300s | 冻结最小可行图表规格（chart_type、轴、series、单位、误差棒、显著性、图例、溯源），只解决高影响歧义，其余显式标「未报告/未核验」。 |
| G4 第一张可编辑图 | T+480s | 产出第一张完整可编辑 SVG（全部面板/标签/图例/误差棒/显著性/溯源）。不因追求完美排版推迟此里程碑。 |
| G5 首次导出 + result.json | T+600s | 跑 `export_diagram.py` 产出主预览（PNG/PDF），写出含契约字段、case_id、真实文件路径、来源、状态与不确定性的 `/app/output/result.json`。 |
| G6 定点 QA | T+600–760s | 实际查看 PNG 预览（整体 + 局部）；只修高影响科学错误、缺必需元素、裁切、乱码、契约错误。 |
| G7 校验 | T+760–840s | 跑一次 `validate_result.py`（带 `--data` 与 `--check-files`）；确认所有被引用文件存在且可打开；用实际结果回填 result.json。 |
| G8 收口缓冲 | T+840–900s | 不启动新可选功能或大改。只重跑失败的必要导出/校验，确保 result.json 存在。 |

### 2.3 P0 / P1 / P2 优先级（时间不够时按此取舍）

- **P0**：精确 case_id 与 output_contract 字段；源数据→图元正确映射；可编辑源（chart.svg）；至少一个可打开导出件；result.json。
- **P1**：溯源登记（source_ref/row_refs/data-source）；图例审计；视觉巡检；第二个导出件；变更记录。
- **P2**：可选 EPS/TIFF、美化、字体/色彩深度审计、额外文档。**P2 永不挤占 P0。**

### 2.4 检查点与状态纪律

- 图表规格经机器校验后（G3 之后），**立刻**写草稿 result.json 并保存可编辑源，随进度覆盖更新；绝不拖到最后一分钟才建。
- 草稿也必须遵守 output_contract 形状；暂时满足不了就用允许的字段如实写 status/限制，不要发明新 schema 迁就草稿。
- 只有全部必需产物与科学内容齐备才写 `success`；任一必需产物/契约字段/关键映射缺失就写 `partial`；无法交付可辩护产物写 `failed`。缺材料、冲突、推断、未核验项必须显式登记。
- 机器校验**告警不阻断**：禁止「自评 <X 分必须重做」这类硬门槛；`validate_result.py` 的 [WARN] 只要不影响 P0 就继续前进，把告警写进 result.json。只有影响「数值↔图元映射、单位、图例↔系列、溯源、结构」的 [FAIL] 才修，且修完不再追求全绿。
- 脚本失败只换一次最简回退（例：matplotlib 缺失 → `--engine stdlib`；某渲染引擎失败 → export_diagram 已内置多引擎自动切换），记录回退与限制，不重复重试同一失败路线。

## 3. 判断「新建」vs「源码编辑」

按 `source_value_chart` 默认规则：

1. **从源数据新建（默认）**：输入是 CSV/TSV/XLSX/JSON 数据表，任务要求生成柱/折线/散点/箱线/热图/多面板 → 走「抽取 → 冻结规格 → build_chart.py 出图」。
2. **源码保留式编辑（仅当同时满足）**：输入给了**已有可编辑 SVG/PPTX** 且 task.md 明确要求**改**它。此时：复制源文件到输出、只改目标对象、保留全部未触及 ID/图层/defs/样式/几何/内嵌资源；绝不因为重建更省事就整图重画。
3. **混合**：保留原图为底，仅增/换被要求修改的元素，并记录「保留/新增/修改/删除」四类元素。
4. 目标对象无法无歧义映射到 SVG 元素/源区域时**不猜**：记录歧义、保留原样、返回 `partial` 并写明限制。

源码编辑路径的可编辑性审计可用 `export_diagram.py` 的 `<text>` 审计（`editable_text_ok`）做最低保障；更细的 ID/图层保留比对见 scientific-diagram 技能的 `svg_inventory.py`，本题图表类不强制。

## 4. 数据抽取与证据台账

对 case.json/task.md 列出的**每个真实数据文件**执行：

```bash
python scripts/extract_data.py --input <数据文件> -o /app/work/extracted
```

产出 `<stem>_table.json`，字段语义：

- `headers`：原始表头（含内嵌单位，如 `浓度 (μM)`）；`header_labels`：清洗后标签。
- `rows`：`[{"row":"r1","values":[原始字符串...],"parsed":[数值/None/字符串...]}]`；缺失值保留 None/字符串，绝不静默填 0。
- `column_types`：`{列名:"numeric"|"string"}`。
- `detected_units`：`{列名:"μM"}`（来自 `(μM)`、`[单位]` 或独立单位行；`%` 只剥离符号，单位另检）。
- `chart_skeleton`：**机械候选图**（第 1 列作 x_axis.categories，其余 numeric 列作 series，每列带 `source_ref="<file>.col<N>"` 与 `row_refs=["<file>.r1",...]`）。它只是候选，**必须按 task.md 核对单位、分类、列选与缺失值后再生成图表**。
- `kind` 可能为 `table` / `table_collection`（多 sheet：每 sheet 内各有 chart_skeleton，按 task.md 选正确 sheet）/ `json_non_tabular`（非行对象 JSON，需人工判读）。

证据台账规则：

- 给每个实际来源文件分配稳定 ID（`S1`、`S2`…），记录 path、格式、sheet、行/列锚点。
- 图表中每个数值、单位、误差棒、显著性、分类名、序列名都要有一条 `evidence` 记录：`evidence_id`、`source_id`、`claim`、`kind`（`reported`/`inferred`）、`anchor`（如 `S1#Sheet1.r3.col2`）、短引文或精确值。引文必须真实存在于来源。
- 区分「原始数据」与「extract_data 解析中间产物」：前者是事实依据，后者是辅助。
- 无法从来源确定的项，一律登记为 `not_reported` / `uncertain`，不补造。

## 5. 图表规格字段语义（数值/单位/误差棒/显著性/图例/溯源）

result.json 的 `result.chart` 是 build_chart.py 的输入。以下字段语义必须遵守；不确定就写「未报告/未核验」。

### 5.1 图表类型 `chart_type`

`bar`（分组柱状）/ `barh`（横向柱状）/ `stacked_bar`（堆叠柱状）/ `line`（折线，带标记）/ `scatter`（散点）/ `box`（箱线）/ `heatmap`（热图）/ `multi_panel`（多面板）。选择依据 task.md 与数据形状，不凭偏好。

### 5.2 轴

- `x_axis.label` / `y_axis.label`：取源表表头/任务说明原文，**精确命名**，不缩写、不扩展、不翻译出歧义。
- `x_axis.unit` / `y_axis.unit`：有单位才写；单位来自 `detected_units` 或来源，**量级/前缀不得改动**（nM 不写成 M，μg 不写成 mg）。
- `x_axis.categories`：分类顺序与源表行顺序一致；柱/折线/箱线共用。
- `y_axis.scale="log"`：仅当来源明确为对数轴（或 `log_y:true`）才设；负值/零值时不要强开 log。

### 5.3 series 数据字段

每个 series：`series_id`（唯一）、`label`（序列名，取源表表头清洗标签或任务说明）、`values`（bar/barh/stacked_bar/line 用，与 categories 等长、顺序一致）、`color`、`shape`（`circle|square|triangle|diamond`，仅折线/散点图例用）。数值从源表 `parsed` 逐格复制，保留原精度；缺失值写 `null`（渲染器跳过该点/柱），不得填 0。

- `scatter` 用 `points`：`[[x1,y1],[x2,y2],…]`，不用 categories。
- `box` 优先用 `raw_groups`：`[[组1原始值...],[组2原始值...],...]`，渲染器确定性算 min/q1/median/q3/max/whisker/outlier 并保留原始数据；若来源只给汇总，才用 `summary`/`groups`/`summaries` 传 `{min,q1,median,q3,max}`（须 `min<=q1<=median<=q3<=max`）。
- `heatmap` 用 `matrix`（行数组）+ `row_labels`/`col_labels`（数量分别等于行/列数）+ 可选 `vmin/vmax/cmap/show_values` 与 `source_ref`。

### 5.4 误差棒（SD/SEM/CI 含义）

- 字段名即含义：`errors`（未指明类型）、`errors_sd`（SD）、`errors_sem`（SEM）、`sd`/`sem` 别名。**只填来源实际报告的那一种**，不要混用。
- 每个误差值与该 series 的 `values` 长度一致、逐点对应；渲染为对称 ±。来源写「±0.3」但未说明是 SD 还是 SEM → 用 `errors` 并在 `uncertainty` 写「误差类型未报告」。
- 来源报告的是 95% CI 上下界（非对称）→ 本渲染器按对称处理会失真，此时不硬画：记录「CI 非对称，需人工核对」或按来源明确给出的半宽填 `errors` 并在 change_record 说明口径。
- **绝不从原始数据自算 SD/SEM 冒充报告值**。样本量 n 来自来源或任务说明；没有就写「未报告」。

### 5.5 显著性标注 `annotations`

数组元素 `{"from_idx":i,"to_idx":j,"label":"*"|"ns"|"p<0.05"|...}`；`from_idx/to_idx` 是 categories 下标，`label` 只抄来源/任务说明的显著性结论（星号、ns、p 值文字）。来源未给显著性 → 不画，不自行判定；有 p 值但无分组信息 → 不画并在 `uncertainty` 登记。

### 5.6 图例 `legend_mapping`

`result.legend_mapping`（或面板级 `legend_mapping`）是 `[{label|data_key|series_id,color,shape}]`，必须与 series 一一对应：**图例项数 == 序列数**，label 能映射到某个 series，颜色集合与 series 颜色集合一致。来源无颜色映射时，把调色板声明为「视觉约定，非来源定义」，不要伪装成来源含义。

### 5.7 溯源字段（双向映射的核心）

- series 级：`source_ref` 形如 `data.csv.col2` 或 `data.xlsx#Sheet1.col2`（列锚点）；`row_refs` 形如 `["data.csv.r1","data.csv.r2",...]`，**与数据点一一对应、长度一致**。
- 热图级：`chart.source_ref` 为矩阵锚点；单元格 SVG 标签 `matrix.r1.c2`。
- build_chart.py 会在每个图元 SVG 元素写 `data-source`：柱/线/箱=`<source_ref>.col<N>.<row_ref>`，散点=`<source_ref>.pt<N>.<row_ref>`，热图=`<source_ref>.r<行>.c<列>`。
- 溯源是「图元 ↔ 源数据字段」双向核对依据：validate_result.py 用它做逐格数值闭环比对（§6）。

## 6. 生成图表

冻结规格后、出图前，先机器校验（**告警不阻断**）：

```bash
python scripts/validate_result.py /app/output/result.json \
  --data '/app/work/extracted/*_table.json'
```

九项校验：①信封+`result.chart` 结构；②数值↔源数据逐列逐行比对；③图例项数/标签/颜色；④y_axis 与单位存在、单位与源表一致、量级异常；⑤误差棒声明但缺字段/空/类型/长度不符；⑥`source_ref` 存在且 `row_refs` 长度等于数据长度；⑦占位/乱码（`□`、连续 `?`、U+FFFD、`{占位符}`、TODO）；⑧中文 mojibake；⑨multi_panel/box 五分位数/heatmap 矩阵维度自洽。

处理原则：
- `[WARN]`（缺 `case_id` 前的草稿、单位缺失、量级、mojibake 等）→ 能低成本修就修，否则记入 result.json 后继续。
- `[FAIL]` 涉及 P0（数值不一致、图例错配、单位错、溯源缺失、结构非法）→ 修一次再出图；修不完也先出图并保留 `partial` 证据，绝不因追求全绿丢掉 P0。
- 出图后再跑一次带 `--check-files` 的校验（文件真实存在性）。

出图（双引擎，auto 优先 matplotlib，缺失自动降级 stdlib）：

```bash
python scripts/build_chart.py --result /app/output/result.json \
  -o /app/output/chart.svg
# 降级回退（无 matplotlib 时）：
python scripts/build_chart.py --result /app/output/result.json \
  -o /app/output/chart.svg --engine stdlib
```

说明：
- matplotlib 主引擎用 `svg.fonttype='none'` 保留全部 `<text>` 可选可编辑，自动探测 CJK 字体防中文乱码，提供误差棒/显著性括号/对数轴/去顶右边框。
- stdlib 引擎零第三方依赖；但其字体族较窄，**中文场景优先 matplotlib 引擎**；若只能 stdlib 且含中文，必须额外巡检渲染 PNG 是否出现豆腐块（§7）。
- build_chart.py 会自动补齐并回写每个 series 的 `source_ref`/`row_refs` 到 result.json（回写失败只告警不阻断）。

## 7. 导出与视觉 QA

读 output_contract/task.md 的目标格式；未指定时以「SVG + PNG(300 DPI) + PDF」为默认并标注为默认。

```bash
python scripts/export_diagram.py /app/output/chart.svg \
  --png /app/output/chart.png --pdf /app/output/chart.pdf --dpi 300 \
  -o /app/work/export_report.json
# P2 可选（契约/期刊要求时才做，绝不挤占 P0）：
#   --eps /app/output/chart.eps --tiff /app/output/chart.tiff
```

export_diagram.py 自动探测渲染引擎（rsvg-convert → inkscape → cairosvg → libreoffice+pdftoppm → chromium），全部子进程带超时；产出 `export_report.json`：`audit.editable_text_ok`（`<text>` 可编辑性）、`text_count`、PNG 实际尺寸与 DPI 元数据、PDF 字号/页数与字体嵌入检查结果。

视觉 QA（用 read 工具查看真实 PNG 预览，整体 + 局部）逐项核对：

1. 图元↔数值：柱高/点位置/箱位置/热图色阶与 result.json 及源表逐项一致。
2. 轴单位与量级；误差棒长度/方向；显著性括号连接正确的组。
3. 图例项数==序列数、标签/颜色/形状与 series 一致。
4. 中文无乱码/豆腐块（`□`）；标签无溢出、无裁切；多面板对齐、子图顺序与来源一致。
5. SVG 存在可选 `<text>`；PNG 实际尺寸与 DPI 元数据；PDF 能打开。
6. 只声称已核实属性：字体嵌入、CMYK/色彩空间未核验就写 `not_verified`，不写 `pass`。

每次改源/规格后必须重导出，绝不允许只改 PNG 而 SVG 过期。

## 8. 输出契约与溯源

`/app/output/result.json` 必须：
- 含与输入一致的 `case_id`；含 `output_contract` 声明的全部字段，嵌套与命名原样保留。
- 推荐封套（补充字段，不替代契约）：`case_id`、`status`（`success|partial|failed`）、`status_reason`、`result`、`evidence`、`uncertainty`、`sources`、`change_record`。
- `result` 至少含：`title`、`chart`（§5）、可选 `legend_mapping`、`source_files`（可编辑源，如 `[{"path":"/app/output/chart.svg","kind":"svg","role":"editable_source"}]`）、`export_files`（`[{"path":"/app/output/chart.png",...},{"path":"/app/output/chart.pdf",...}]`）。只列**真实存在**的文件。
- `uncertainty` 记录 `not_reported`（未报告）、`uncertain`（歧义）、`inferred`（推断条目）、`conflicts`（来源冲突）。
- `change_record` 记录关键步骤、回退/降级、误差棒口径、单位取舍与理由。

溯源闭环（可核验性的落点）：
- series 级 `source_ref`+`row_refs`（result.json）→ SVG 图元 `data-source`（同一套标签）→ validate_result.py `--data` 逐格数值闭环比对 → export_report.json 可编辑性审计。四者路径一致即可被独立复核。

状态语义：脚本通过只说明结构/数值闭环比对通过，不等于科学正确性；科学正确性靠来源回看。不要用自评分数或校验通过冒充官方得分。

## 9. 最终执行序列（按时间门执行）

1. **G1（T+0–90）**：读 case.json/task.md/resources.yaml；盘点全部源文件；转 output_contract 为逐项验收清单；判型新建/编辑；一次探测工具。
2. **G2（T+90–240）**：对每个真实数据文件跑 `extract_data.py`，读 `*_table.json`；核对 task.md 的列/行/sheet；建立 S1..Sn 证据台账；登记未决项。
3. **G3（≤T+300）**：冻结最小可行 `result.chart` 规格（类型/轴/序列/单位/误差棒/显著性/图例/溯源）；只解决高影响歧义，其余标「未报告/未核验」。
4. **落地**：规格通过后立刻写草稿 result.json（遵守 output_contract 形状）+ 保存 chart 规格到 /app/work；随后覆盖更新。
5. **G4（≤T+480）**：`build_chart.py` 出第一张完整可编辑 chart.svg；确认 SVG 有 `data-source` 与 `<text>`。
6. **G5（≤T+600）**：`export_diagram.py` 出 PNG/PDF；写/更新 result.json（真实路径、evidence、sources、uncertainty、change_record、status）。
7. **G6（T+600–760）**：查看真实 PNG 预览；只修 P0 高影响错误、缺元素、裁切、乱码、契约字段错误。
8. **G7（T+760–840）**：跑一次 `validate_result.py --data '<extracted>/*_table.json' --check-files`；确认被引用文件存在可打开；回填实际校验结果。
9. **G8（T+840–900）**：只重跑失败的必要导出/校验；确保 result.json 在场；停止一切可选工作。

最终回复必须写清：实际完成了什么、哪些未核验、每个交付物路径、以及限制。绝不用计划、合成测试、自评结果或声称的分数替代实际案例执行。
