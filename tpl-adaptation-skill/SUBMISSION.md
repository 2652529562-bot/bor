# 学术 PPT 模板与格式适配 Skill — 作品说明

## 好任务

科研汇报常需把论文或旧文稿套进单位/会议指定的 PPTX/POTX 模板。通用 Agent 的典型失败是：论文整段贴进默认模板、母版与版式没有真正继承、文本框溢出后压字号硬塞、图表拉伸变形、元素越界被静默裁切、只修封面和前三页、导出 PDF 后字体被替换。真正要稳定完成的是**模板真实套用（母版/版式/占位符继承可查）、页内内容与源论文/图表一致、整册版式与导出可复跑逐页核对**。

## 好作品

`academic-presentation-template-adaptation` 是一个零 `python-pptx` 依赖（纯 `lxml` + `zipfile`）、单命令构建的 Agent Skill：

1. **inspect**（`adapter.py inspect`）盘点模板/起始文稿的画布、母版、版式、占位符与形状；
2. **intake**（`intake.py`）提取论文文本与图注；对扫描页用 `pdftoppm` + Tesseract 回退 OCR，并逐页记录 `text_origin`、`ocr_applied_pages` 与仍不可读的 `needs_ocr_pages`，不把未识别的页当作已读；
3. **author plan.json**：按 `references/template.md` 的 schema，用 `layout_index`/`layout` 或 `source_slide` 组织每页，支持字段别名；所有新增元素必须落在真实画布内，越界坐标被拒绝而非静默裁切；
4. **one-command build**（`run_pipeline.py --plan … --out-dir … --case …`）：产出 `adapted.pptx`（母版/版式/主题字节 SHA-256 前后一致校验、CJK 自动适配、原生图表/表格/图片、互补备注）→ 渲染 PDF/PNG + contact sheet → OOXML/OpenCV/pdftotext 审计 → 统一 `result.json`（含 `sources`、`evidence_map`、`change_records`、`uncertainty`）。渲染为 `WARN`、缺 PDF/contact sheet 或存在未识别 OCR 页时如实返回 `partial`，不把零退出码当作视觉通过。

**适用条件**：论文 PDF/文本 + 目标模板（PPTX/POTX）→ 可编辑 PPTX + 导出件；不替代原论文统计计算或艺术插画设计。依赖 Python 3.10+ 及 `lxml`、`Pillow`（`pypdf` 为 PDF 文本回退后端）。

**客观环境限制**：PDF/PNG 渲染依赖 LibreOffice 与 pdftoppm，缺失时退化为 OOXML 审计 + `WARN`；OpenCV 缺失时像素审计跳过；Tesseract 缺失时扫描页 OCR 不执行并保留 `needs_ocr_pages`；Linux 容器无微软雅黑/Calibri 时字体回退可能导致临界字号下与桌面 PowerPoint 有细微行高差异。

## 好效果

离线合成验证套件（`scripts/self_test.py`，完全虚构的模板/文稿/论文，不涉及官方测试案例）与零信任红队终审（环境剥离、Schema 变异、逆向降级、像素+产物双重核验）实测通过：

- 母版/版式/主题字节 100% 与模板一致（SHA-256）；
- 中文超长标题、8 条密集要点、字段别名、跨 Run 替换均正确落入 OOXML；
- 缺失模板/损坏 PPTX/缺失图表源文件/越界坐标等异常均优雅降级或干净退出，无 Python 回溯；
- 渲染 PDF 文本与逐页 PNG 像素实测非空，OOXML 无悬空关系/无悬空 Content-Type、无孤儿 slide part；
- 扫描页 OCR 回退与 `needs_ocr_pages` 诚实上报已实测（本地环境 Tesseract 可用性见红队报告）。

*以上为可运行性与工程可核验结果；正式 3 个固定科研案例与基础 Agent 的公平对照由评测平台统一运行生成。*
