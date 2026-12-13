---
name: graphical-abstract
description: >
  从科研材料（论文/实验记录/图表）生成单页可编辑、可溯源、可复现的图形摘要（Graphical Abstract），
  把研究问题、方法、核心结果、结论压缩成"问题→方法→结果→结论"四要素的自洽视觉语言。确定性排版
  （Sugiyama 层级 + 面板网格）、Okabe-Ito 色盲安全视觉通道编码、全图元 data-source 溯源、
  SVG/PNG/PDF 可编辑导出。用于 graphical_abstract 类任务：先抽取四要素与实体/关系/数据，
  冻结 abstract 规格，机器校验后确定性出图。不写正文、不算统计、不虚构来源。
---

# Graphical Abstract 生成与编辑 Skill（graphical-abstract）

## 0. Mission 与非目标

**使命**：把给定科研材料走通「源材料 → 四要素抽取 → abstract 规格 → 单页可编辑 SVG → PNG/PDF → 可复核 result.json」，保证三件事同时成立：

1. **可溯源**：图中每个实体、关系、数值、色块、面板都能回到来源材料的字段/段落（`data-source` + `source_ref` + evidence anchor），读者能逐项核对。
2. **可复现**：同样输入两次运行产出**结构一致**的图稿（确定性排版，无随机版式）。
3. **可编辑**：交付 SVG 保留可选中的 `<text>`，PNG/PDF 为实际渲染产物，不是位图截图。

**非目标**：不写论文正文、不替作者做统计分析、不选实验方案；不做海报式插画美化；不伪造分数/白板/来源锚点。

## 1. 运行时契约（必须先做）

1. 先读 `/input/case.json` 与 `/input/task.md`，再读 case/task 列出的**每个真实源文件**。不按文件名、领域标签或本 Skill 默认值臆造路径、字段或数据。
2. `case.json.output_contract` 是唯一正式契约，优先级高于本 Skill 的推荐封套；逐项保留其字段、类型、嵌套、命名。
3. 读 `environment/resources.yaml`（若存在）并实际探测工具（matplotlib、libreoffice、pdftoppm、lxml、CJK 字体）。未探测到不声明存在。
4. 中间产物放 `/app/work`，交付物放 `/app/output`；`case_id` 原样保留。
5. 预算：**64 请求 / 900 秒 / 单响应 16384 token / 3 案例**；不伪造 trace。

## 2. 完成度优先（硬约束，已实证：硬门槛会倒扣 10+ 分）

- 900s 硬墙钟、64 请求硬上限；规划 ≤36 请求留重试余量。
- **执行顺序固定**：先抽取 → 冻结 abstract 规格 → **build_abstract.py 出图 → 导出 PNG/PDF → 最后跑校验**。**绝不先校验再出图**：校验是 advisory（告警不阻断），出图/导出失败才算真失败。
- **早期落盘**：规格冻结后立刻写草稿 result.json + 保存可编辑源，随进度覆盖；不拖到最后一分钟。
- **P0/P1/P2**：P0=case_id/契约、四要素面板、可编辑 SVG、至少一个可打开导出件、result.json；P1=溯源登记、图例审计、视觉巡检、第二导出件；P2=可选 EPS/TIFF、美化。P2 永不挤占 P0。
- 脚本失败只换一次最简回退（如 export 引擎自动切换），记录回退与限制，不反复重试同一条失败路线。

## 3. 抽取四要素（研究问题/方法/结果/结论）

对 case/task 列出的每个真实源文件跑：

```bash
python scripts/extract_sources.py --input <源文件> -o /app/work/extracted
```

产出：PDF 锚定段落（`P1.pX.¶Y`）、裁剪图 PNG、矢量图拓扑（`fig_*_topology.json`）、表格 `chart_skeleton`。

四要素抽取规则（**每个断言都要有 `source_ref` 锚点**）：

- **问题（question）**：研究要回答的问题/空白，用 1–3 条 `bullets`，每条 `{text, source_ref}`。
- **方法（method）**：实验路线/机制，用 `diagram`（实体 + 关系，关系类型见 §5.3）；无机制时用 `bullets`。
- **结果（result）**：核心数值/发现，用 `chart`（迷你数据图）或 `encoding`（视觉通道编码）；数值必须来自来源，单位/量级不改动。
- **结论（conclusion）**：回答问题的结论，用 `bullets`；推测性结论标 `origin:"inferred"`。

**只把"必须上图"的信息放面板，其余进 `uncertainty`/图注**；不要把所有正文细节塞进摘要。

## 4. abstract 规格（result.result.abstract 字段语义）

```json
{
  "title": "图形摘要标题",
  "panels": [
    {"role": "question", "header": "研究问题", "bullets": [{"text": "…", "source_ref": "S1.¶2"}], "source_ref": "S1"},
    {"role": "method", "header": "方法", "diagram": {"entities": [{"entity_id":"N01","label":"…","type":"protein","group":"…"}], "relationships": [{"rel_id":"R01","from":"N01","to":"N02","rel_type":"activation","direction":"A->B","label":"…"}]}, "source_ref": "S1"},
    {"role": "result", "header": "核心结果", "chart": {"chart_type":"bar","x_axis":{"label":"…","categories":["…"]},"y_axis":{"label":"…","unit":"…"},"series":[{"series_id":"S1","label":"…","values":[1.0,2.0],"errors_sd":[0.1,0.2],"color":"#0072B2","source_ref":"…","row_refs":["…"]}]}, "source_ref": "S2"},
    {"role": "conclusion", "header": "结论", "bullets": [{"text": "…", "source_ref": "S1.¶5"}], "source_ref": "S1"}
  ],
  "legend": [{"label": "…", "color": "#0072B2", "shape": "square"}],
  "layout": {"direction": "left_to_right", "columns": 4}
}
```

- `role` 决定面板顺序（question→method→result→conclusion）与阅读主线；`header` 是面板标题。
- `bullets[].source_ref` 与 `diagram` 内实体/关系、`chart.series[].source_ref/row_refs`、`encoding.items[].source_ref` 是**溯源锚点**，缺了会被校验标 FAIL。
- `encoding`（视觉通道编码，result 可用它替代 chart）：`{"channel":"color|length|area|size","items":[{"label":"…","value":1.5,"source_ref":"…"}],"unit":"…"}`；颜色/长度/面积按 Okabe-Ito 色盲安全调色板确定映射。
- `legend` 项数必须等于 `encoding.items` 数或 chart 序列数，颜色/标签一一对应。

## 5. 关系与视觉通道的正确性（对齐评分"正确性"）

### 5.1 科学实体与命名
- 基因/mRNA 用 `type:"gene"/"promoter"/"mrna"`（*斜体*），蛋白用 `type:"protein"/"kinase"/"receptor"`（直立）；物种前缀/亚型后缀/规范名保持一致，不同义词重复成多个节点。
- 实体层级（分子/细胞/组织/器件/样本）通过 `group` 与 `containment` 表达，不把层级错位。

### 5.2 关系方向与证据层级
- 关系类型：`activation/inhibition/binding/containment/causal/parallel/phosphorylation/translocation/transcription/degradation` 等；方向由语义 `from/to` 决定，**绝不从页面位置推断**。
- `origin:"reported"`（实线，已证实）vs `origin:"inferred"`/`evidence_strength:"proposed"`（虚线，推测）——**未知关系要明确标记**，不把"associated/correlated"画成直接机制。

### 5.3 视觉通道映射
- `encoding.channel`：color→Okabe-Ito 色块；length→柱长∝值；area/size→圆面积∝值。图例与编码项一一对应。
- 颜色不作为唯一信息通道（配合线型/形状/明度，照顾色觉差异与灰度打印）。

## 6. 出图、导出、校验（build-first，1 命令）

```bash
# 1 命令完成（Build-First 非阻断）：出图（可选期刊配色 1–11 或 ID）→ 300 DPI PNG/PDF（可选 --pptx）+ OpenCV 像素审计 → 后置建议式校验
python scripts/run_pipeline.py --mode build --result /app/output/result.json --out-dir /app/output --name abstract --dpi 300 --palette ehj-default --pptx

# 源码保留式编辑（不重绘，保留 data-source）
python scripts/run_pipeline.py --mode edit --svg /app/output/abstract.svg --out-dir /app/output --name abstract_edited \
  --rename-node "Old=New" --title "Updated Abstract Title"

# 纯换色修订（保护 #000000/#FFFFFF，100% 保留文字、排版与几何坐标）
python scripts/recolor_svg.py /app/output/abstract.svg /app/output/abstract_recolored.svg --mapping colors.json
```

### 6.2 期刊配色库、证据台账与 PPTX 导出
- **11 套期刊配色（`references/palettes.json` & `references/palette-guide.md`）**：默认保持 Build-First 直接出图（不暂停询问用户），支持通过 `--palette <1-11|id>`（如 `1`/`ehj-default`、`2`/`blue-teal-jade`、`8`/`navy-brick`）或 `result.json` 的 `"palette"` 字段自动注入面板浅色底纹（85–95% 白）、高对比标题色与数据系列色。
- **证据台账与视觉规范（`references/evidence-and-content.md`、`references/visual-system.md`）**：数值必须锚定分母、单位、时间窗、对照方向与不确定度，不跨研究继承样本量或结论；正文字体保持常规字重（400），靠字号与留白建立层级。
- **可编辑 PPTX 导出（`--pptx` / `scripts/export_editable_pptx.py`，详见 `references/pptx-export.md`）**：优先导出原生可编辑幻灯片对象；若 SVG 含复杂矢量标记（如 `<marker>`），`run_pipeline.py` 自动降级为高分辨率 PNG 幻灯片，确保不阻断交付。

### 6.1 多模型模块适配（Multi-Model Adaptation）
1. **四要素抽取与溯源锚定 (`extract_sources.py` → `bullets`/`chart`/`diagram` 原始数据)**：
   - *适配模型*：高速结构化抽取模型（如 Gemini Flash / DeepSeek-V3 / GPT-4o-mini），严格拷贝 `source_ref` / `row_refs`，不补造数据。
2. **叙事结构浓缩与视觉通道规划 (`abstract` 规格设计)**：
   - *适配模型*：高推理能力模型（如 Gemini Pro / Claude Sonnet / DeepSeek-R1），提炼“问题 → 方法 → 结果 → 结论”四要素，合理选择 `chart` vs `encoding`（Okabe-Ito 色盲安全映射）与 `reported` vs `inferred`。
3. **像素级视觉红队审计 (`export_diagram.py` + `view_file` 查看 PNG)**：
   - *适配模型*：多模态视觉模型（Gemini Pro Vision / Claude Vision）+ OpenCV (`cv2`) 像素审计，核查图例不压 Y 轴刻度、面板间叙事流箭头、中文渲染无豆腐块、无边缘裁切。
4. **源码保留式局部微调 (`edit_svg.py`)**：
   - *适配模型*：轻量指令模型驱动 `lxml` DOM 原地替换，避免整图重绘丢失溯源属性。

- `build_abstract.py` 是**确定性**的：同输入两次运行 SVG byte-identical；画布自适应不溢出；字号层级 title>header>body>annotation；中文 CJK 回退。
- 出图后**必须**用 read 工具查看真实 PNG 预览，核对：四要素面板齐全、阅读顺序问题→方法→结果→结论、图例↔编码对应、实体/关系方向正确、中文无豆腐块、无溢出裁切。
- 只声称已核实属性：字体嵌入/色彩空间未核验就写 `not_verified`，不写 `pass`。

## 7. 输出契约与溯源

`/app/output/result.json`：含与输入一致的 `case_id` + `output_contract` 全部字段；`result.abstract`（§4）+ `source_files`（可编辑源）+ `export_files`（只列真实存在的文件）+ `evidence`/`uncertainty`/`change_record`。

溯源闭环：`bullets/diagram/chart/encoding` 的 `source_ref`（result.json）→ SVG 图元 `data-source`（同一套标签）→ `validate_abstract.py` 逐项核 → `export_report.json` 可编辑性审计。四者一致即可独立复核。

状态：脚本通过 ≠ 科学正确；只有四要素齐备、关键断言有来源、必需产物齐全才写 `success`；缺关键映射/产物写 `partial`；无可用产物写 `failed`。

## 8. 最终执行序列

1. 读 case/task/resources；盘点源文件；转 output_contract 为逐项验收清单（≤T+90s）。
2. 对每个源文件跑 `extract_sources.py`，抽取四要素 + 实体/关系/数据 + 锚点（T+90–240s）。
3. 冻结最小可行 `abstract` 规格（四面板 + 图例 + 布局），只解决高影响歧义（≤T+300s）。
4. 立刻写草稿 result.json（守契约形状）+ 保存规格。
5. `build_abstract.py` 出第一张完整单页 SVG；确认有 `data-source` 与 `<text>`（≤T+480s）。
6. `export_diagram.py` 出 PNG/PDF；写/更新 result.json（≤T+600s）。
7. 查看真实 PNG 预览，只修高影响错误/缺面板/溢出/乱码/契约字段（T+600–760s）。
8. 跑一次 `validate_abstract.py --check-files`，回填实际校验结果（T+760–840s）。
9. 收口缓冲：只重跑失败的必要步骤，确保 result.json 在场（T+840–900s）。

最终回复写清：实际完成了什么、哪些未核验、每个交付物路径、限制。不用计划/合成测试/自评分数替代实际执行。
