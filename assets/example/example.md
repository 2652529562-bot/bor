# 端到端完整格式与映射示例（End-to-End Reference Example）

> ⚠️ **声明**：本文件为**完整合成格式示例**，展示在真实论文转 PPT 场景中如何将一篇 8 页系统论文浓缩为 6 页 5 分钟学术汇报，并实现 `result.json`、`slides.md` 与 `deck.pptx` 的全链路闭环。非真实评测日志。

## 1. 输入契约（`/input/case.json`）

```json
{
  "case_id": "demo-hbra-2026",
  "paper_path": "/input/hbra_paper.pdf",
  "template_path": "/input/univ_academic.pptx",
  "max_slides": 6,
  "duration_minutes": 5,
  "audience": "同行专家",
  "language": "zh",
  "output_contract": {
    "task_type": "paper_to_ppt",
    "narrative_outline": "object",
    "slides": "array",
    "deck_file": "string",
    "render_file": "string"
  }
}
```

## 2. 结构化输出（`/app/output/result.json`）

```json
{
  "case_id": "demo-hbra-2026",
  "status": "success",
  "status_reason": "",
  "result": {
    "task_type": "paper_to_ppt",
    "audience": "同行专家",
    "duration_minutes": 5,
    "max_slides": 6,
    "narrative_outline": {
      "research_question": "动态块级路由稀疏注意力能否在 32k 长上下文推理中将显存降低 40% 以上且保持 99% 全注意力精度？",
      "background_gap": "标准全注意力在 32k 序列下 KV Cache 与激活显存呈二次增长（P1 §1）；现有固定窗口方法（如 StreamingLLM）会丢失跨段落全局检索能力。",
      "methods": "提出分层块路由注意力（HBRA）：先用池化锚点筛选 Top-k 语义块，再执行块内精确注意力；在 4 个长文本基准上对比 FlashAttention-2 与 StreamingLLM。",
      "key_evidence": [
        {
          "ref": "Table 1 & Fig. 2",
          "claim": "32k 长度下 HBRA 峰值显存从 28.4 GB 降至 15.3 GB（-46.2%），平均精度保留 99.4%。",
          "evidence_refs": ["E003", "E004"]
        },
        {
          "ref": "Fig. 4",
          "claim": "大海捞针检索任务中 HBRA 召回率达 98.5%，显著高于固定窗口基线（64.0%）。",
          "evidence_refs": ["E005"]
        }
      ],
      "conclusions": "HBRA 在 8k–32k 长序列推理中实现了显存减半与高精度长程检索的帕累托最优。",
      "limitations": "作者声明当前 CUDA 内核尚未针对 batch_size > 16 的高并发场景做算子融合优化（P1 §5）；Agent 补充：未测试 128k 极端长度表现。"
    },
    "slides": [
      {
        "slide_id": "S01",
        "role": "title",
        "title": "分层块路由注意力（HBRA）：面向 32k 长上下文的高效推理架构",
        "claim": "展示论文核心命题与 5 分钟组会汇报概览",
        "key_points": [
          "针对长序列推理显存瓶颈提出动态块路由稀疏注意力",
          "汇报人：科研组会精讲（5 分钟 / 6 页版）"
        ],
        "figures_tables_refs": [],
        "evidence_refs": ["E001"],
        "speaker_notes": "【衔接与开场】各位老师同学好，今天分享这篇聚焦 32k 长上下文高效推理的工作。在接下来 5 分钟里，我将重点剖析作者如何用分层块路由解决显存瓶颈，以及他们在 4 个基准上的实测收益。",
        "layout_ref": "Title Slide"
      },
      {
        "slide_id": "S02",
        "role": "background",
        "title": "现有稀疏注意力难以兼顾 32k 显存开销与跨段落全局检索",
        "claim": "全注意力显存受限于二次方复杂度，而固定窗口方法损失长程信息。",
        "key_points": [
          "全注意力在 32k 序列下单卡峰值显存高达 28.4 GB（P1 §1）",
          "固定窗口（StreamingLLM）虽省显存，但全局检索召回率骤降至 64.0%",
          "核心痛点：需按语义相关性动态选择历史块而非静态截断"
        ],
        "figures_tables_refs": ["Fig. 1"],
        "evidence_refs": ["E002", "E005"],
        "speaker_notes": "【衔接】为什么需要新架构？看左侧 Fig. 1 的对比。【深度解读】全注意力虽然准，但 32k 显存直接吃满 28.4 GB；而传统滑动窗口直接丢弃早期 token，导致大海捞针检索掉点严重。【Q&A】此处显存基准基于 LLaMA-2-7B 模型、FP16 精度测得 [E002]。",
        "layout_ref": "Two Content"
      },
      {
        "slide_id": "S03",
        "role": "method",
        "title": "HBRA 通过“粗粒度块路由 + 细粒度块内计算”降低复杂度",
        "claim": "两阶段注意力机制将二次方计算压缩为线性可控的 Top-k 块计算。",
        "key_points": [
          "阶段一：对每 64 个 token 均值池化生成块摘要，检索 Top-k 相关块",
          "阶段二：仅在选中语义块与局部滑动窗口内执行精确 Softmax 注意力",
          "无需重新预训练，支持即插即用微调适配现有大模型（P1 §3.2）"
        ],
        "figures_tables_refs": ["Fig. 1(b)", "Eq. (2)"],
        "evidence_refs": ["E001"],
        "speaker_notes": "【衔接】为了兼顾效率与全局视野，作者提出了图中的两阶段架构。【深度解读】注意 Fig. 1(b) 只是方法结构示意图而非实验曲线：它先用低维池化向量做粗筛，再把算力集中在真正相关的文本块上。【Q&A】默认块大小 B=64，选取块数 k=16 [E001]。",
        "layout_ref": "Two Content"
      },
      {
        "slide_id": "S04",
        "role": "result",
        "title": "32k 长度下 HBRA 降低 46.2% 峰值显存且保留 99.4% 精度",
        "claim": "HBRA 在显存开销与任务精度上显著优于现有主流基线。",
        "key_points": [
          "峰值显存从 28.4 GB 降至 15.3 GB（降幅 46.2%，Table 1）",
          "4 项长文本基准平均得分 68.7，达全注意力（69.1）的 99.4%（Fig. 2）",
          "较同显存预算的 StreamingLLM（61.2 分）提升 +7.5 pt"
        ],
        "figures_tables_refs": ["Table 1", "Fig. 2"],
        "evidence_refs": ["E003", "E004", "E006"],
        "speaker_notes": "【衔接】来看最核心的主实验结果。【深度解读】右侧 Fig. 2 展示了精度-显存帕累托前沿，HBRA 几乎贴齐全注意力上限，同时显存砍半。【Q&A】若被问及测试硬件，说明数据在单卡 A100-80G、batch_size=1 条件下测得 [E003]。",
        "layout_ref": "Two Content"
      },
      {
        "slide_id": "S05",
        "role": "result",
        "title": "大海捞针检索召回率达 98.5%，验证动态块路由长程有效性",
        "claim": "动态语义路由克服了固定窗口丢失远距离关键信息的缺陷。",
        "key_points": [
          "32k 深度区间平均检索召回率 98.5%，接近全注意力（99.2%，Fig. 4）",
          "远超固定窗口基线（64.0%），证明关键事实块被准确路由保留",
          "端到端首字延迟（TTFT）较全注意力加快 1.85 倍（Table 2）"
        ],
        "figures_tables_refs": ["Fig. 4", "Table 2"],
        "evidence_refs": ["E005"],
        "speaker_notes": "【衔接】除了综合榜单，长上下文最怕“中间迷失”。【深度解读】Fig. 4 的热力图显示，无论关键信息埋在 32k 的哪个深度，HBRA 都能稳定召回。【Q&A】消融实验表明若去掉局部滑动窗口仅用块路由，召回率会下降约 3.1% [E005]。",
        "layout_ref": "Two Content"
      },
      {
        "slide_id": "S06",
        "role": "conclusion",
        "title": "结论与局限：适用于单卡长文本推理，高并发批处理仍待优化",
        "claim": "总结 HBRA 的核心贡献及高并发场景下的工程边界。",
        "key_points": [
          "核心价值：在 8k–32k 推理中实现显存减半（-46.2%）与 99.4% 精度保留",
          "作者局限：当前 CUDA 内核未针对 batch_size > 16 做算子融合（P1 §5）",
          "后续方向：结合量化 KV Cache 探索 128k 超长序列部署"
        ],
        "figures_tables_refs": [],
        "evidence_refs": ["E006", "E007"],
        "speaker_notes": "【衔接】最后总结一下本工作的价值与适用边界。【深度解读】对于单卡长文档问答和推理部署，HBRA 是即插即用的优选方案；但如果是大吞吐量服务场景，需注意其高 batch 算子尚未完全融合 [E007]。谢谢大家，欢迎提问！",
        "layout_ref": "Title and Content"
      }
    ],
    "deck_file": "deck.pptx",
    "render_file": "deck.pdf"
  },
  "evidence": [
    {
      "evidence_id": "E001",
      "source_id": "P1",
      "claim": "HBRA 采用池化锚点筛选 Top-k（k=16, B=64）语义块并结合局部滑动窗口计算注意力。",
      "kind": "reported",
      "depends_on": null,
      "reasoning": null,
      "anchor": {
        "page": 3,
        "printed_page": "3",
        "section": "3.2 Hierarchical Block Routing",
        "figure": "Fig. 1(b)",
        "table": null,
        "equation": "Eq. (2)",
        "quote": "We partition context into blocks of size B=64 and route top-k (k=16) blocks via mean-pooled anchors."
      },
      "interpretation": "支撑 S01 与 S03 方法机制描述（注意 Fig. 1(b) 为架构示意图）。"
    },
    {
      "evidence_id": "E002",
      "source_id": "P1",
      "claim": "全注意力机制在 32k 序列下（LLaMA-2-7B, FP16）峰值显存占用 28.4 GB。",
      "kind": "reported",
      "depends_on": null,
      "reasoning": null,
      "anchor": {
        "page": 1,
        "printed_page": "1",
        "section": "1 Introduction",
        "figure": "Fig. 1",
        "table": null,
        "equation": null,
        "quote": "Standard full attention consumes 28.4 GB peak GPU memory at 32k sequence length on LLaMA-2-7B (FP16)."
      },
      "interpretation": "支撑 S02 研究背景痛点量化数据。"
    },
    {
      "evidence_id": "E003",
      "source_id": "P1",
      "claim": "在 32k 序列长度下，HBRA 峰值显存为 15.3 GB，较全注意力降低 46.2%。",
      "kind": "reported",
      "depends_on": null,
      "reasoning": null,
      "anchor": {
        "page": 5,
        "printed_page": "5",
        "section": "4.2 Main Results",
        "figure": null,
        "table": "Table 1",
        "equation": null,
        "quote": "At 32k context length, HBRA reduces peak GPU memory from 28.4 GB to 15.3 GB (-46.2%) on a single A100-80G (batch size = 1)."
      },
      "interpretation": "支撑 S04 显存降幅主张；前提为 batch_size=1。"
    },
    {
      "evidence_id": "E004",
      "source_id": "P1",
      "claim": "HBRA 在 4 项长文本基准平均得分 68.7，保留全注意力（69.1）99.4% 的精度，高于 StreamingLLM（61.2）。",
      "kind": "reported",
      "depends_on": null,
      "reasoning": null,
      "anchor": {
        "page": 6,
        "printed_page": "6",
        "section": "4.2 Main Results",
        "figure": "Fig. 2",
        "table": "Table 1",
        "equation": null,
        "quote": "HBRA achieves an average score of 68.7 across four benchmarks, retaining 99.4% of full attention (69.1) while outperforming StreamingLLM (61.2)."
      },
      "interpretation": "支撑 S04 精度对比主张。"
    },
    {
      "evidence_id": "E005",
      "source_id": "P1",
      "claim": "32k 大海捞针检索中 HBRA 召回率 98.5%（全注意力 99.2%，StreamingLLM 64.0%），且 TTFT 加速 1.85 倍。",
      "kind": "reported",
      "depends_on": null,
      "reasoning": null,
      "anchor": {
        "page": 7,
        "printed_page": "7",
        "section": "4.3 Retrieval & Latency",
        "figure": "Fig. 4",
        "table": "Table 2",
        "equation": null,
        "quote": "HBRA achieves 98.5% recall on 32k Needle-in-a-Haystack (vs. 64.0% for StreamingLLM) and 1.85x TTFT speedup."
      },
      "interpretation": "支撑 S02 与 S05 检索召回率与延迟加速结论。"
    },
    {
      "evidence_id": "E006",
      "source_id": "P1",
      "claim": "HBRA 在 32k 推理中实现了显存减半与高精度兼顾的帕累托优势。",
      "kind": "inferred",
      "depends_on": ["E003", "E004"],
      "reasoning": "结合 E003 的显存降幅（-46.2%）与 E004 的精度保留率（99.4%），可归纳出该综合权衡结论。",
      "anchor": {
        "page": 6,
        "printed_page": "6",
        "section": "4.2 Main Results",
        "figure": "Fig. 2",
        "table": null,
        "equation": null,
        "quote": null
      },
      "interpretation": "支撑 S04 标题断言与 S06 总结。"
    },
    {
      "evidence_id": "E007",
      "source_id": "P1",
      "claim": "当前实现未针对 batch_size > 16 的高并发训练/推理做专用 CUDA 算子融合。",
      "kind": "reported",
      "depends_on": null,
      "reasoning": null,
      "anchor": {
        "page": 8,
        "printed_page": "8",
        "section": "5 Limitations",
        "figure": null,
        "table": null,
        "equation": null,
        "quote": "Our current CUDA kernel is not yet fused for high-concurrency regimes with batch_size > 16."
      },
      "interpretation": "支撑 S06 局限性与适用边界说明。"
    }
  ],
  "uncertainty": {
    "not_reported": ["原文未报告 128k 超长序列下的延迟退化曲线（P1 §4）"],
    "uncertain": [],
    "inferred": ["[E006] 综合 E003 与 E004 归纳 HBRA 的显存-精度帕累托优势"],
    "conflicts": []
  },
  "sources": [
    {"source_id": "P1", "path": "/input/hbra_paper.pdf", "type": "paper", "readable": true, "notes": "8 页，文本与矢量图表完整"},
    {"source_id": "T1", "path": "/input/univ_academic.pptx", "type": "template", "readable": true, "notes": "16:9 模板，含 4 种标准布局"}
  ],
  "change_record": [
    {"step": "slide_budgeting", "reason": "受限于 5 分钟汇报与 max_slides=6，省略次要超参敏感性分析，聚焦主实验对比与检索验证"}
  ]
}
```
