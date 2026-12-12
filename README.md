# paper-to-academic-ppt — 论文转学术 PPT Skill

将真实科研论文转换为主线成立、页序可讲、逐页可回源、原生可编辑且严格适配给定模板的学术演示文稿（`deck.pptx`、`deck.pdf`、`result.json`、`slides.md`）。面向 Bohrium 科学空间「论文转学术 PPT」评测任务及科研组会、学术会议、开题/毕业答辩等真实科研汇报场景。

## 1. 核心优势与方法论闭环

- **Assertion-Evidence（断言-证据）学术设计范式**：彻底解决传统“标题名词化 + 大段文字堆砌”问题，强制“一页一主张、标题即结论、要点 2–4 条短语化、图文双栏分屏”。
- **双轨证据溯源闭环（Zero-Hallucination Grounding）**：每页主张、数值与图表均通过 `[E001]` 锚定论文物理页码、印刷页码、章节号、图表/公式编号与原文精确短引文，严格区分 `reported`（原文陈述）与 `inferred`（多证据归纳）。
- **全链路可执行工具链**：内置 `inspect_env.py`（环境探针）、`inspect_template.py`（模板母版/占位符坐标测绘）、`validate_result.py`（JSON 证据闭环校验）、`validate_notes.py`（Markdown 双向核验）与 `validate_pptx.py`（实体 PPTX 几何与防溢出校验），全部脚本支持纯 Python 3.9+ 标准库零依赖运行。
- **可复用量化评分标准**：内置 `references/scoring-rubric.md`（100 分制细粒度学术 PPT 量化评分表），既可用于 Agent 生成后的自我打分迭代，也可作为科研团队内部汇报质量评审标准。

## 2. 目录结构

```text
submission/
├── SKILL.md                          # 核心方法论、输入仲裁协议与八步可执行 SOP
├── README.md                         # 项目说明、方法论综述、目录结构与自测指南
├── GITHUB_URL.txt                    # GitHub 公开仓库链接（提交前需替换）
├── references/
│   ├── output-schema.md              # result.json 完整结构契约与字段字典
│   ├── pptx-layout-rules.md          # PPTX 字号下限、安全边距、图文比例与防溢出工程规范
│   ├── quality-checklist.md          # 四项验收标准（讲得通/分得清/找得回/用得上）自检表
│   ├── verification-protocol.md      # 严谨性终审协议（数值守恒/图表核对/限定词强度/金标准）
│   ├── scoring-rubric.md             # 可复用 100 分制学术 PPT 量化评分表（生态复用资产）
│   └── exception-handling.md         # 输入、模板、渲染与语义异常降级矩阵
├── templates/
│   └── slide-outline.md              # slides.md 页级大纲与三段式演讲备注标准模板
├── scripts/
│   ├── inspect_env.py                # 运行环境与外部工具（pptx/fitz/soffice）可用性探针
│   ├── inspect_template.py           # 模板 PPTX 母版/布局/占位符坐标测绘器
│   ├── build_pptx.py                 # result.json → 原生 deck.pptx 构建器（自适应字号/防重叠/表格/备注）
│   ├── extract_figures.py            # 论文 PDF 图注定位与高清图表裁切（PNG + figures_manifest.json）
│   ├── verify_render.py              # PPTX 几何碰撞 + PDF 导出 + 像素级溢出/空白巡检
│   ├── validate_result.py            # result.json 结构与双轨证据闭环校验器（纯标准库）
│   ├── validate_notes.py             # slides.md 与 result.json 页序及证据 ID 交叉核验器
│   ├── validate_pptx.py              # deck.pptx 实体文件页数、标题匹配与防溢出校验器
│   └── compare_gain.py               # 六维量化评分器（公平对照 / 增益可验证性）
└── assets/
    └── example/
        ├── example.md                # 端到端完整格式与映射示例（输入 + JSON + slides.md）
        └── real-paper-demo.md        # 真实论文演示（Attention Is All You Need，含冲突如实标注）
```

## 3. 标准调用方式

```text
请使用 paper-to-academic-ppt Skill 完成本次任务：
1. 读取 /input/case.json 与 /input/task.md，确认论文 PDF、模板/起始 deck、页数上限、受众与输出契约；
2. 运行 scripts/inspect_env.py 与 scripts/inspect_template.py 完成环境探测与模板布局测绘；
3. 提取论文五段式主线与关键图表，按“一页一主张”设计页序并建立 [E001] 双轨证据映射；
4. 生成 /app/output/deck.pptx、/app/output/result.json 与 /app/output/slides.md，导出 /app/output/deck.pdf 并逐页检查渲染；
5. 运行 scripts/validate_result.py、scripts/validate_notes.py 与 scripts/validate_pptx.py 完成全链路自检。
```

## 4. 环境依赖与优雅降级

- **Python 版本**：Python 3.9+（`scripts/*.py` 校验与探针工具支持仅使用 Python 标准库运行；`build_pptx.py` 需 `python-pptx`，插图等比缩放另需 `Pillow`）。
- **推荐运行工具**：`python-pptx`（生成/编辑 PPTX）、`pymupdf` / `pdfplumber` / `pypdf`（解析 PDF 文本与高分裁切插图）、`Pillow`（图像宽高比计算）、`LibreOffice`（无头导出 PDF）。
- **优雅降级**：若宿主环境缺少特定工具，严格按 `references/exception-handling.md` 降级并在 `status` / `uncertainty` / `change_record` 中如实披露，绝不伪造文件或日志。

## 5. 本地自测命令

```bash
# 1. 环境依赖探测
python scripts/inspect_env.py -o /app/work/env_report.json

# 2. 模板布局与占位符测绘
python scripts/inspect_template.py /input/template.pptx -o /app/work/template_map.json

# 3. 论文 PDF 高清图表提取（图注定位 + 裁切 + 清单）
python scripts/extract_figures.py /input/paper.pdf -o /app/work/figures

# 4. 从 result.json 确定性构建原生可编辑 deck.pptx（自适应字号/防重叠/表格/备注）
python scripts/build_pptx.py --result /app/output/result.json -o /app/output/deck.pptx --template /input/template.pptx

# 5. 渲染巡检闭环（几何碰撞 + PDF 导出 + 像素级溢出/空白）
python scripts/verify_render.py /app/output/deck.pptx -o /app/work/render_report.json --pdf-out /app/output/deck.pdf

# 6. 校验 result.json 结构与证据引用闭环
python scripts/validate_result.py /app/output/result.json --case /input/case.json

# 7. 校验 slides.md 与 result.json 页序及证据 ID 双向一致性
python scripts/validate_notes.py --notes /app/output/slides.md --result /app/output/result.json

# 8. 校验生成的 deck.pptx 实体文件与 result.json 匹配度及溢出风险
python scripts/validate_pptx.py /app/output/deck.pptx --result /app/output/result.json --case /input/case.json

# 9. 六维量化自评（增益可验证性：对基础 Agent 与 Skill 产物分别打分求差）
python scripts/compare_gain.py --result /app/output/result.json --pptx /app/output/deck.pptx --notes /app/output/slides.md
```

## 6. GitHub 仓库链接

提交压缩包前，请务必在根目录 `GITHUB_URL.txt` 第一行填写公开可访问的 GitHub 仓库地址。

## 7. v3.3 分模块优化说明

- **校验与防漏检升级**：`validate_pptx.py` 对齐 `14pt` 正文字号下限预警，`validate_notes.py` 扩充模板示例占位符与 `[E00X]` 检测。
- **生成闭环补齐**：新增 `scripts/build_pptx.py`，打通 `result.json` 到原生 `deck.pptx` 及演讲备注的构建路径。
