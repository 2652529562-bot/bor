---
name: paper-to-academic-ppt
description: >
  将真实科研论文转换为结构严谨、主线清晰、逐页可回源、原生可编辑且严格适配给定模板的学术 PPTX
  （同步交付 result.json 证据闭环映射、slides.md 演讲逐字大纲与 deck.pdf 渲染预览）。
  内置完整可执行流水线（环境探针、模板测绘、PDF 图表高清提取、PPTX 程序化生成、LibreOffice 渲染与三端自动化校验）。
  适用于 Bohrium 论文转学术 PPT 任务、学术会议汇报、组会文献精讲、开题/毕业答辩演示及起始 deck 改造。
---

# 论文转学术 PPT Skill（paper-to-academic-ppt）

## 0. 核心方法论与四项硬性交付标准

本 Skill 解决通用 LLM 在“论文转 PPT”任务中的四大典型失效模式：**① 段落搬运症**（把摘要/正文切碎塞进文本框，毫无演讲主线）、**② 幻觉与张冠李戴**（编造数据、改写单位、将对比基线当本文贡献）、**③ 排版崩坏**（字号被压到 <12pt、图文重叠、母版页脚被破坏）、**④ 无法核验**（缺少从幻灯片回到原文页码/图表的溯源机制）。

为此，本 Skill 确立了 **“Assertion-Evidence（断言-证据）+ 双轨溯源 + 程序化闭环校验”** 工程范式，所有交付物必须同时满足以下四项标准：

1. **讲得通（主线成立）**：按 `背景与缺口（Hook & Gap）→ 核心方法（Method）→ 关键证据（Evidence，一图/表一主张）→ 讨论与局限（Discussion & Limitations）→ 结论与展望（Conclusion）` 重构叙事骨架；根据受众与汇报时长动态分配页数预算与技术深度。
2. **分得清（版面克制）**：严格执行 **一页一主张（One Slide, One Claim）**。每页主标题即结论句；单页要点 2–4 条、每条 ≤ 25 字（英文 ≤ 15 词）的可讲述短语；正文字号下限 **14pt**；图文页强制双栏布局，严禁大段正文堆砌。
3. **找得回（证据闭环）**：每页主张、数值与图表均通过 `evidence_id`（`[E001]`）回链原文精确锚点（物理页码、印刷页码、章节号、图/表/公式编号、原文短引文）；明确区分 `reported`（作者明确陈述）与 `inferred`（多证据归纳），杜绝学术幻觉。
4. **用得上（可编辑+零崩版）**：基于输入模板母版与占位符生成原生可编辑 `deck.pptx`（支持高清插图等比嵌入、原生结构化表格、起始 deck 就地修改）；导出 `deck.pdf` 并转图逐页巡检，配合纯标准库校验脚本实现结构与引用 100% 闭环。

---

## 1. 输入契约读取与冲突仲裁协议

执行任务前，必须首先读取并核验真实输入文件（**一切以输入文件真实值为准，绝不臆造路径或参数**）：

1. **`/input/case.json`**（如存在）：提取 `case_id`、论文路径、补充材料路径、模板路径、起始 deck 路径、`output_contract`、`max_slides`（页数上限）、`audience`（受众：同行专家 / 跨学科 / 评审答辩）、`duration_minutes`（汇报时长）、`language`（输出语言：中/英/双语）。
2. **`/input/task.md`**（如存在）：提取具体任务指令、特殊格式约束、指定重点章节或禁止项。
3. **模板 PPTX（`template.pptx`）**：运行测绘脚本提取母版（Slide Master）、版式（Slide Layouts）及各版式占位符的 `idx`、`type`、`name`、几何坐标（`left, top, width, height`）。
4. **起始 Deck（`starter_deck.pptx`，如提供）**：盘点现有页数、锁定不可删除的固定页（如封面/致谢），确定需在原页修改或新增插入的位置。
5. **论文 PDF 及补充材料**：检查文本层、页数、图表/公式分布与可读性。

**优先级仲裁规则**：
`case.json` 中的 `output_contract` > `task.md` 显式指令 > `case.json` 通用参数 > 本 Skill 默认规范。若输入间存在冲突（如 `task.md` 要求 12 页而 `case.json` 限制 `max_slides=10`），以更严格/更具体的约束为准，并将冲突详情完整记录至 `result.json` 的 `uncertainty.conflicts` 与 `change_record`。

---

## 2. 交付物规范与目录隔离

- **工作目录**：`/app/work/`（存放环境探针报告、模板测绘 JSON、PDF 提取文本、高清裁切图表、渲染预览 PNG，**严禁混入最终交付目录**）。
- **交付目录**：`/app/output/`（实际路径以 `case.json` / `output_contract` 为准）：
  - `/app/output/deck.pptx`：原生可编辑学术演示文稿（主交付物）；
  - `/app/output/deck.pdf`：由 `deck.pptx` 导出的渲染预览 PDF；
  - `/app/output/result.json`：结构化元数据与页级证据映射（严格符合 `references/output-schema.md`）；
  - `/app/output/slides.md`：人类可读的页级大纲与演讲备注（符合 `templates/slide-outline.md`）。

---

## 3. 八步可执行标准作业程序（SOP）

必须严格按序执行，每一步均调用配套脚本或标准模式落地，留下可核验的中间产物。

### Step 1：环境探针与输入材料体检（可执行脚本优先）

1. **探测运行环境**：执行 `python scripts/inspect_env.py -o /app/work/env_report.json`，精确获取当前环境 `python-pptx`、`pymupdf`（`fitz`）、`pdfplumber`、`pypdf`、`Pillow`、`LibreOffice`（`soffice`）、`pdftoppm` 的可用状态与版本号。**绝不假设未探测的工具存在**。
2. **测绘模板结构**：执行 `python scripts/inspect_template.py <template.pptx> -o /app/work/template_map.json`，获取所有 Layout 的名称、索引、占位符 `idx` 与英寸坐标边界，杜绝盲写坐标导致的排版越界。
3. **PDF 体检与来源登记**：
   - 分配稳定来源 ID：主论文 `P1`，补充材料 `P1-SUPP`，模板 `T1`，起始 deck `D1`。
   - 检测 PDF 文本层是否可提取、是否存在扫描页、加密、缺页或公式/表格乱码。
   - 凡不可读或低分辨率部分，立即登记至 `sources` 与 `uncertainty.uncertain`（严守“提取失败 ≠ 原文未报告”）。

### Step 2：受众与时长驱动的论文主线提取

1. **五段式结构化抽取**：
   - `research_question`：论文实际回答的核心科学/工程问题；
   - `background_gap`：现有方法痛点与研究缺口（明确区分作者原话与 Agent 归纳）；
   - `methods`：核心机制、架构流程、实验设置、数据集、超参数与基线对照（Baselines）；
   - `key_evidence`：支撑主结论的关键定量/定性证据（绑定具体 `Fig. X`、`Table Y`、`Eq. Z`、原始数值、单位与对比基线）；
   - `conclusions` & `limitations`：作者明确得出的结论（严禁拔高边界）+ 作者声明局限与 Agent 识别的潜在边界条件。
2. **受众与时长预算矩阵**：
   - **短时汇报（≤ 5 分钟，约 5–7 页）**：1 页标题 + 1 页问题与动机 + 1 页核心方法 + 2–3 页最关键主实验对比 + 1 页结论与局限。裁剪次要消融与背景铺垫。
   - **标准汇报（10–15 分钟，约 10–14 页）**：增加方法模块拆解（1–2 页）、主实验对比、关键消融/机制分析、局限与未来工作。
   - **评审/答辩受众**：重点保留基线公平性、统计显著性（p-value / 95% CI / std）、失效案例（Failure Cases）与适用边界。

### Step 3：页级结构设计（Assertion-Evidence 范式）

1. **一页一主张（One Slide, One Claim）**：
   - 每页设定唯一 `claim`，且内容页 `title` 必须为**断言式结论句**（例如使用 *“引入分层块路由使 32k 长文本峰值显存降低 46.2%（Table 1）”*，禁止使用 *“实验结果”* 等空泛名词）。
2. **信息密度与版式约束**：
   - `key_points` 严格控制在 **2–4 条**；每条为可讲述短语（中文 12–28 字，英文 8–16 词），保留核心指标、数值、单位与对比基线。
   - 凡引用关键图表（`Fig.` / `Table`）的页面，优先匹配双栏布局（左文右图 / 上图下文），保证图文互不遮挡。
3. **页数上限硬收敛**：
   - 若规划页数超过 `max_slides`，按贡献度合并次要消融/辅助分析页，或下沉至对应主实验页的 `speaker_notes` 作为 Q&A 备选，**绝不超页**。

### Step 4：双轨证据映射与高保真图表提取

1. **构建证据库（`evidence` 数组）**：
   - 为每条支撑论点分配唯一 ID（`E001`, `E002`…）；必填 `source_id`、`claim`、`kind`（`reported` / `inferred`）、`anchor`（含 `page`、`section`、`figure`/`table`/`equation` 及原文精确短引文 `quote`）与 `interpretation`。
   - 凡 `kind == "inferred"`（跨图表/跨段落综合归纳），必须填写 `depends_on`（引用的 `reported` 证据 ID 列表）与 `reasoning`。
2. **高保真图表提取（当 `fitz`/`pdfplumber`/`Pillow` 可用时）**：
   - 从论文 PDF 中按需截取/渲染关键 `Fig.`（200–300 DPI PNG 存入 `/app/work/figures/`），记录原始像素宽高以便 Step 6 等比缩放嵌入。
   - **严格区分**：方法架构示意图（Schematic）绝不写成实验性能数据；对比基线（Baseline）指标绝不张冠李戴为本文贡献。

### Step 5：演讲备注编写（口语化、与页面文字分离）

1. 每页 `speaker_notes` 必须写给演讲者现场口头表达，包含三段结构（参考 `templates/slide-outline.md`）：
   - **【衔接与开场】**：如何承接上一页逻辑自然引出本页核心主张；
   - **【深度解读】**：用口语化学术语言解释图表/公式背后的因果机制（**严禁逐字照念 PPT 屏幕上的 `key_points`**）；
   - **【Q&A 预判】**：受众/评委最可能追问的实验前提、样本量或局限，并标注关联证据 `[E00X]`。

### Step 6：模板适配与 `deck.pptx` 程序化生成

0. **首选构建方式**：运行确定性构建脚本 `python scripts/build_pptx.py --result /app/output/result.json -o /app/output/deck.pptx [--template /input/template.pptx]`，脚本自动完成布局匹配、正文字号下限（16pt）、图片等比缩放与演讲备注写入；仅在脚本无法满足的特殊版式需求（如复杂表格、起始 deck 就地修改）时，才手工补充 python-pptx 代码。

1. **母版与占位符严格绑定**：
   - 使用 `template_map.json` 中查得的真实 `layout_index` 与 `placeholder.idx` 填充标题、正文、图片与页脚；同步将 `speaker_notes` 写入 `slide.notes_slide.notes_text_frame`。
   - **禁止破坏模板视觉基因**：不覆盖母版背景、单位 Logo、页码占位符与主题配色；仅当模板无合适双栏布局时，基于通用内容布局按安全边距（左右 ≥ 0.6 in，上下 ≥ 0.55 in，参考 `references/pptx-layout-rules.md`）绘制双栏文本框与图片区。
2. **字号下限与图表等比缩放**：
   - 显式设置 `text_frame.word_wrap = True`；正文一级要点字号保持 **15–18pt**，**最低不低于 14pt**。
   - 插图嵌入必须锁定原始宽高比：`scale = min(box_w / img_w, box_h / img_h)`，居中放置，**严禁拉伸变形**。
   - 表格数据超过 6 行 × 5 列时，提炼核心对比行生成原生 `python-pptx` 表格，完整数据标注原论文 `Table X`。
   - **起始 Deck 就地编辑**：若输入包含 `starter_deck.pptx`，直接加载原对象修改指定页占位符，严禁新建空白演示文稿重建导致原有版式丢失。

### Step 7：PDF 导出与视觉渲染闭环巡检

1. **无头导出 PDF**：
   - 若 `soffice` 可用，执行 `soffice --headless --convert-to pdf /app/output/deck.pptx --outdir /app/work/`，确认生成成功后移至 `/app/output/deck.pdf`。
2. **逐页视觉巡检**：
   - 若 `pdftoppm` / `fitz` 可用，将 `deck.pdf` 逐页渲染为 150 DPI PNG 至 `/app/work/preview/`，逐页核查：
     - 文本是否超出文本框边界或遮挡母版页脚/Logo；
     - 图片是否缺失、拉伸或覆盖文字；
     - 字体缺失导致的异常换行或乱码（记录至 `change_record`）。
   - 发现任何溢出或重叠，立即精简文本或微调框体坐标后重新生成并导出验证。

### Step 8：严谨性终审与三端自动化机器校验

1. **严谨性终审（先于脚本）**：按 `references/verification-protocol.md` 逐条执行六类守恒检查：
   - 数值/单位/精度/正负方向/成立条件五要素守恒（每个数字可回溯到 `anchor.quote`）；
   - 图表编号在论文中真实存在且引用内容一致，示意图不写成实验数据；
   - 限定词强度不高于原文（"可能"不得升格为"证明"）；
   - 专有名词/方法名/数据集名拼写一致，基线结果不写成本文贡献；
   - 每页 `claim` 有页级金标准（`evidence` 的 `anchor` + `quote`）；
   - `uncertainty` 四分类如实填写，缺项/冲突/推断不留空。
   任一项不通过且无法修复，`status` 降级为 `partial` 并在 `status_reason` 说明。

2. **三端自动化校验**：依次运行全套校验脚本，确保全部返回退出码 `0`：

```bash
python scripts/validate_result.py /app/output/result.json --case /input/case.json
python scripts/validate_notes.py --notes /app/output/slides.md --result /app/output/result.json
python scripts/validate_pptx.py /app/output/deck.pptx --result /app/output/result.json --case /input/case.json
```

3. **量化自评**：运行 `python scripts/compare_gain.py --result /app/output/result.json --pptx /app/output/deck.pptx --notes /app/output/slides.md`，确认六维评分无明显短板（主线/一页一主张/证据/备注/模板/渲染）。

4. 校验通过后，对照 `references/quality-checklist.md` 与 `references/scoring-rubric.md` 完成最终质量复核，确保 `/app/output/` 仅包含正式交付物。

---

## 4. 异常处理与诚实红线

详细降级矩阵见 `references/exception-handling.md`。核心铁律：

- **异常可见，不用猜测补平**：遇到扫描件无文本层、低清位图公式、环境缺少 `python-pptx` 或 `LibreOffice` 时，按标准降级动作执行，并在 `status`（`partial` / `failed`）、`status_reason`、`uncertainty` 与 `change_record` 中如实披露。
- **严禁任何形式造假**：绝不编造不存在的论文数据、引文、运行日志、软件版本或评测成绩；未实际执行的渲染检查如实记录“未执行渲染”。

---

## 5. 配套文档与脚本索引

- `references/output-schema.md`：`result.json` 权威结构契约与字段字典。
- `references/pptx-layout-rules.md`：PPTX 排版尺寸、字号阈值、图文双栏与防溢出工程规范。
- `references/quality-checklist.md`：四项验收标准自检清单。
- `references/verification-protocol.md`：严谨性终审协议（数值守恒/图表核对/限定词强度/金标准）。
- `references/scoring-rubric.md`：可复用学术 PPT 量化评分表（自评/互评通用标准）。
- `references/exception-handling.md`：输入、模板、渲染与语义异常降级策略。
- `templates/slide-outline.md`：`slides.md` 页级大纲与三段式演讲备注模板。
- `scripts/inspect_env.py`：运行环境依赖与工具可用性探针（零第三方依赖）。
- `scripts/inspect_template.py`：模板 PPTX 母版、布局与占位符坐标测绘工具。
- `scripts/build_pptx.py`：从 `result.json` 确定性构建原生可编辑 `deck.pptx`（布局匹配/字号下限/图片等比缩放/备注写入）。
- `scripts/validate_result.py`：`result.json` 深度结构与双轨证据闭环校验器。
- `scripts/validate_notes.py`：`slides.md` 与 `result.json` 双向引用交叉核验器。
- `scripts/validate_pptx.py`：`deck.pptx` 实体文件页数、标题匹配、占位符文本与防溢出校验器。
- `scripts/compare_gain.py`：六维量化评分器（增益可验证性/公平对照工具）。
