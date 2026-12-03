# 真实论文演示：Attention Is All You Need（数据可核验，含冲突如实标注）

> 本文件是**真实论文的补充演示**（Vaswani et al., 2017, arXiv:1706.03762v5），与 `example.md` 的合成格式示例互补：`example.md` 展示完整字段格式，本文件展示**真实数据回源与冲突处理**。
> 它不是本题 3 个固定案例的预制答案；数值、图表编号、页码均来自论文原文。

## 一、主线（narrative_outline 摘要）

| 字段 | 内容 |
|-|-|
| research_question | 能否用纯注意力机制替代循环/卷积，作为序列转导的骨干网络？ |
| background_gap | RNN 循环结构限制并行化；此前注意力多与 RNN 并用，无纯注意力 SOTA 证据 |
| methods | Transformer：多头自注意力 + 位置编码 + 残差 + 层归一化；Base/Big 两档；WMT14 英德/英法 |
| key_evidence | 英德 newstest2014 BLEU 28.4；英法 BLEU 41.8（摘要/Table 2）；训练 3.5 天（8×P100） |
| conclusions | 纯注意力架构可达 SOTA 且训练更快、更可并行 |
| limitations | 仅标准机器翻译任务；部分训练/推理细节正文未全报告 |

## 二、页级大纲（slides 摘要）

| 页 | role | 标题（主张） | 图/表 | 证据 |
|-|-|-|-|-|
| S01 | background | 循环结构限制了序列模型的并行化 | 无 | E001 |
| S02 | method | Transformer 用多头自注意力取代循环 | Fig. 1（架构） | E003 |
| S03 | result | 纯注意力在英德上达到 28.4 BLEU | Table 2 | E006 |
| S04 | result | 训练成本降至 3.5 天（8×P100） | Table 3 | E008 |
| S05 | conclusion | 纯注意力骨干可行且更快 | 无 | E010 |

## 三、真实冲突项（uncertainty.conflicts 示范）

这是合成示例未覆盖、但真实论文常见的场景——**同一指标在摘要/表格与正文出现不一致**：

- **EN-FR BLEU**：摘要与 Table 2 报 **41.8**，§6.1 正文记 **41.0**。
- 本 Skill 的处理原则（见 `references/exception-handling.md`）：**不擅自裁决、不悄悄选一个**。页内标注主值 41.8，并在 `speaker_notes` 与 `uncertainty.conflicts` 如实记录"正文 §6.1 记为 41.0，以图表为准"，供评审复核。

## 四、可核验性说明

- 每条 `evidence` 的 `anchor.quote` 保留原文数字与单位（如 "28.4"、"3.5 days on 8 P100 GPUs"）。
- `kind` 区分：数值引用为 `reported`；"纯注意力更快"这类跨图归纳为 `inferred` 且填写 `depends_on`。
- 本演示仅用于说明 Skill 的真实数据回源与冲突处理能力，不构成任何评测结果。
