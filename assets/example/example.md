# 真实演示：Attention Is All You Need → 学术 PPT（页级大纲）

> 本文件是**真实论文的完整演示**（Vaswani et al., 2017, arXiv:1706.03762v5），说明本 Skill 从论文到页级大纲的完整输出形态。
> 它是**方法演示，不是本题 3 个固定案例的预制答案**。证据 ID、图表编号、页码、数值均来自论文原文；冲突项（EN-FR BLEU）如实标注，不做取舍。

## 一、主线（narrative_outline）

- **research_question**：能否用纯注意力机制替代循环/卷积，作为序列转导的骨干网络？
- **background_gap**：RNN 的循环结构限制并行化；注意力多与 RNN 并用，未见纯注意力架构的 SOTA 证据。
- **methods**：Transformer——多头自注意力 + 位置编码 + 残差 + 层归一化；Base/Big 两档；WMT14 英德/英法任务。
- **key_evidence**：英德 newstest2014 BLEU 28.4；英法 BLEU 41.8（摘要/表 2）；训练 3.5 天（8×P100）；注意力可视化的对齐结构。
- **conclusions**：纯注意力架构可达 SOTA 且训练更快、更可并行。
- **limitations**：仅标准机器翻译任务；训练数据与推理细节在文中部分未全报告。

## 二、页级大纲（slides，缩略）

| 页 | 角色 | 标题（主张） | 关键图/表 | 证据 |
|-|-|-|-|-|
| S01 | background | 循环结构限制了序列模型的并行化 | 无 | E001 |
| S02 | method | Transformer 用多头自注意力取代循环 | Fig. 1（架构） | E003 |
| S03 | result | 纯注意力在英德上达到 28.4 BLEU | Table 2 | E006 |
| S04 | result | 训练成本降至 3.5 天（8×P100） | Table 3 | E008 |
| S05 | conclusion | 纯注意力骨干可行且更快 | 无 | E010 |

### S03 讲解备注示例

> 讲什么：英德 28.4 BLEU 证明纯注意力可达 SOTA。过渡：上一页讲了架构，这一页给最直接的结果证据。补充证据：若被问参数量差异，见 [E005]（Base 65M / Big 213M）。

### S04 证据细节

- claim：训练成本 3.5 天、8 块 P100。
- anchor：Table 3（训练成本行）。
- 注意：不同配置（Base/Big）训练资源不同，不把单一数字当成全部配置。

## 三、冲突项（uncertainty.conflicts）

- **EN-FR BLEU**：摘要与 Table 2 报 **41.8**，§6.1 正文报 **41.0**。
- 处理：页内标注主值 41.8，备注注明"正文 §6.1 记为 41.0，以图表为准"；不擅自裁决。
