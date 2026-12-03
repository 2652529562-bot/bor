# 页级大纲与演讲备注（slides.md）

> 本文件与 `/app/output/result.json` 及 `/app/output/deck.pptx` 保持严格同步。所有证据引用 `[E001]` 均可在 `result.json` 的 `evidence` 数组中核验。

## 1. 论文五段式主线

- **研究问题（Research Question）**：{research_question}
- **背景与缺口（Background & Gap）**：{background_gap}
- **核心方法（Methods）**：{methods}
- **关键证据（Key Evidence）**：{key_evidence_summary}
- **核心结论（Conclusions）**：{conclusions}
- **研究局限（Limitations）**：{limitations}

---

## 2. 逐页大纲与演讲备注

### S01 {页标题（封面/断言式主张）}

- **叙事角色**：`{role}`（`title` / `background` / `method` / `result` / `discussion` / `conclusion`）
- **模板布局**：`{layout_ref}`
- **核心主张**：{claim}
- **页面要点（2–4 条短语）**：
  1. {要点一（保留关键指标、数值与单位）}
  2. {要点二}
- **图表/公式引用**：{Fig. 1 / Table 1 / Eq. (2) / 无}
- **证据映射**：[E001], [E002]
- **演讲备注（Speaker Notes）**：
  > **【衔接与开场】** {如何从上一页自然过渡到本页}
  > **【深度解读】** {用口语化学术表达解释图表/机制背后的原因，不照念上方要点}
  > **【Q&A 预判】** {针对边界条件、样本量或对比公平性的补充说明，关联 [E00X]}

<!-- 按实际页数逐页复制 S02, S03 ... SNN -->

---

## 3. 证据边界与不确定性披露

- **未报告项（Not Reported）**：{原文未提及的实验细节或边界}
- **不确定项（Uncertain）**：{低清位图、扫描件或表述模糊处}
- **归纳推断（Inferred）**：{基于多处原文综合归纳的结论及依据 [E00X]}
- **约束/文本冲突（Conflicts）**：{输入配置冲突或原文图表编号不一致处}

## 4. 模板适配、渲染与自检记录

- **输入来源**：{论文 PDF 路径与页数、模板/起始 deck 路径}
- **渲染验证**：{LibreOffice 导出命令、版本及逐页视觉检查结论；若未执行如实说明}
- **关键取舍**：{页数裁剪、布局降级或图表裁切说明}
