# 四项验收标准自检清单（论文转学术 PPT）

对应 `SKILL.md` §0：**讲得通、分得清、找得回、用得上**。交付前必须逐项核验。

## 1. 讲得通（叙事主线与受众适配）

- [ ] 叙事骨架遵循“背景/问题 → 核心方法 → 关键证据 → 讨论/局限 → 结论”，非按论文段落机械搬运。
- [ ] 主结论与支撑细节分层；技术深度与页数符合 `case.json` 中的 `audience` 与 `duration_minutes`。
- [ ] `narrative_outline` 完整覆盖研究问题、背景缺口、方法、关键证据、结论与局限六大要素。
- [ ] 作者明确结论与 Agent 归纳推断严格区分，未擅自拔高实验结论。

## 2. 分得清（一页一主张与视觉克制）

- [ ] 每页有唯一明确的 `claim`；内容页 `title` 采用断言式标题（直接陈述结论而非笼统名词）。
- [ ] 每页 `key_points` 为 2–4 条短语/短句，无大段整句堆砌；正文字号 ≥ 14pt，未靠极限缩小字号硬塞内容。
- [ ] 图文页面采用双栏或上下分区，文字与图表互不重叠、不遮挡母版页脚/Logo。
- [ ] 总页数严格满足 `max_slides` 上限；超限内容已合并或下沉至 `speaker_notes`。

## 3. 找得回（证据映射与零幻觉）

- [ ] 每页主张与图表均通过 `evidence_refs`（`[E001]`）回链论文精确页码、章节、图/表/公式编号及短引文。
- [ ] 原始数值、单位、统计区间（CI/std）及实验前提条件保留准确，无篡改或张冠李戴。
- [ ] 严格区分方法示意图（Schematic）与实验数据图（Empirical Plot），严格区分本文结果与对比基线结果。
- [ ] `reported` 与 `inferred` 正确标注；所有 `inferred` 证据均填写了 `depends_on` 与 `reasoning`。
- [ ] `slides.md`、`result.json` 与 `deck.pptx` 三者的页序、标题与证据 ID 完全一致。

## 4. 用得上（可编辑、可渲染、可复现）

- [ ] `deck.pptx` 基于输入模板母版与布局占位符生成，保留母版配色、字体层级与页脚；起始 deck 为原页修改而非重建。
- [ ] `deck.pdf` 已成功导出，且经逐页视觉检查确认无文本溢出、无图片拉伸、无乱码/字体崩坏。
- [ ] `speaker_notes` 已写入 `deck.pptx` 每页备注栏（`slide.notes_slide`）与 `slides.md`，且为口语化讲解而非照念屏幕。
- [ ] 中间文件均隔离在 `/app/work/`，`/app/output/` 仅包含正式交付物。

## 5. 自动化机器校验（全部返回退出码 0）

- [ ] `python scripts/validate_result.py /app/output/result.json --case /input/case.json`
- [ ] `python scripts/validate_notes.py --notes /app/output/slides.md --result /app/output/result.json`
- [ ] `python scripts/validate_pptx.py /app/output/deck.pptx --result /app/output/result.json --case /input/case.json`
