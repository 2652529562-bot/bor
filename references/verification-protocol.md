# 严谨性校验协议（Verification Protocol）

本协议是 SKILL.md Step 8「终审」的强化版，用于把"看起来对"升级为"逐条可复核"。目标：任何数字、图表编号、限定词、专有名词都能回溯到原文，且强度不漂移。

## 1. 数值与单位守恒（Number & Unit Conservation）

对 `result.json` 中每一条 `evidence` 及对应 `slides[*].key_points`，逐条检查：

| 检查项 | 通过标准 | 失败动作 |
|-|-|-|
| 数值存在 | 页面出现的每个数值，都能在 `anchor.quote` 原文短引文中找到同一数值 | 删除该数值，或回原文补 quote |
| 单位一致 | 页面单位与原文单位一致（GB/MB、% 、ms/s、BLEU/pt 等），换算需显式标注 | 保留原文单位，不擅自换算 |
| 精度一致 | 小数位数与原文一致（41.8 不写成 41.75、28.4 不写成 28） | 恢复原文精度 |
| 正负/方向 | 增减、快慢、高低方向与原文一致（-46.2% 不写成 +46.2%） | 修正方向 |
| 条件保留 | 数值成立的前提（batch_size、模型、精度、数据集）随数值保留 | 补条件，否则删除该结论 |

## 2. 图表编号交叉核对（Figure/Table Cross-check）

1. `slides[*].figures_tables_refs` 中的每个 `Fig. X` / `Table Y` / `Eq. Z`，必须在论文中**真实存在**。
2. 编号引用与内容一致：引 `Fig. 2` 说"精度曲线"，则 Fig. 2 确实是精度曲线，不是架构图。
3. 示意图（schematic）与实验数据图（data figure）严格区分：示意图不写成实验数据。
4. 表格数值与 `key_points` 中的数值一致（Table 1 的 15.3 GB 不写成 15.4 GB）。

## 3. 限定词强度守恒（Hedge Strength Conservation）

| 原文强度 | 页面表达 | 禁止 |
|-|-|-|
| 作者写 "suggests / may / 可能" | 保留 "可能/提示" | 升格为 "证明/证实" |
| 作者写 "shows / 表明" | 保留 "表明" | 降级为 "或可" |
| 作者写 "significantly / 显著" | 保留 "显著" + 原统计量 | 删去显著性 |

**规则**：页面结论的确定度 ≤ 原文结论的确定度；不确定处宁可弱化，不可强化。

## 4. 专有名词与方法名守恒

- 方法名、模型名、数据集名、评测基准名与原文拼写一致（Transformer、StreamingLLM、WMT14、BLEU 等）。
- 不把作者对他人方法的描述写成作者自己提出。
- 对比基线（Baseline）的结果明确标注"基线"，不写成本文贡献。

## 5. 金标准（Gold Standard）定义

- **页级金标准**：每页 `claim` 至少对应一条 `evidence`，且该 `evidence.anchor` 含 `page` 或 `section` + 原文 `quote`。
- **可复核性**：第三方拿到 `result.json` + 论文 PDF，能按 `anchor` 在 1 分钟内定位原文并确认引用无误。
- **完整性**：`uncertainty.not_reported / uncertain / inferred / conflicts` 四类必须如实填写；缺项、冲突、推断不得留空。

## 6. 独立复现检查清单（终审必过）

```text
□ 每个数字可回原文（数值/单位/精度/方向/条件五要素齐全）
□ 每个图/表编号在论文中真实存在，且引用内容一致
□ 每个限定词强度不高于原文
□ 每个专有名词拼写与原文一致
□ 基线结果与本文结果无张冠李戴
□ 每个 claim 有 anchor 金标准
□ uncertainty 四分类如实填写
□ deck.pptx 可打开、可编辑、渲染不崩版
```

以上检查全部通过后，`result.json` 的 `status` 才可标 `success`；任一项不通过且无法修复，降级为 `partial` 并在 `status_reason` 说明。
