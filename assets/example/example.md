# 最小结构示例（合成格式演示）

> ⚠️ 本文件是**合成格式演示**，仅说明 result.json / slides.md 字段形状，不是正式赛题案例、不是模型成绩、不是执行日志。所有数值与引用均为虚构。

## 假设输入

- `case_id`: `synth-ppt-0001`
- 论文：一篇虚构短文《A Synthetic Study of Example Effect》
- 模板：一个含 "Title Slide"、"Title and Content"、"Section Header" 三种布局的 PPTX
- 约束：页数上限 6、时长 5 分钟、受众为同行

## result.json（缩略）

```json
{
  "case_id": "synth-ppt-0001",
  "status": "success",
  "status_reason": "",
  "result": {
    "task_type": "paper_to_ppt",
    "narrative_outline": {
      "research_question": "示例效应是否存在剂量依赖？",
      "background_gap": "此前研究样本量小、缺乏剂量梯度。",
      "methods": "线性回归 + 分层分析；对照为无处理组；指标为效应量 d。",
      "key_evidence": [{"ref": "Fig. 2", "claim": "高剂量组 d=0.42"}],
      "conclusions": "示例效应存在且随剂量递增。",
      "limitations": "样本为合成数据，外推受限。"
    },
    "slides": [
      {
        "slide_id": "S01", "title": "示例效应随剂量递增",
        "claim": "高剂量组示例效应显著更强。",
        "key_points": ["高剂量组 d=0.42（95% CI 0.31–0.53）", "呈单调递增趋势"],
        "figures_tables_refs": ["Fig. 2"],
        "evidence_refs": ["E002"],
        "speaker_notes": "强调本页结论与 Fig. 2 对应；被问到时补充 CI 与样本量。",
        "layout_ref": "Title and Content",
        "role": "result"
      }
    ],
    "deck_file": "deck.pptx",
    "render_file": "deck.pdf"
  },
  "evidence": [
    {"evidence_id": "E002", "source_id": "P1", "claim": "高剂量组 d=0.42。", "kind": "reported",
     "depends_on": null, "reasoning": null,
     "anchor": {"page": 2, "section": "Results", "figure": "Fig. 2", "quote": "d = 0.42 (95% CI 0.31–0.53)"},
     "interpretation": "支撑 S01 主张"}
  ],
  "uncertainty": {"not_reported": [], "uncertain": [], "inferred": [], "conflicts": []},
  "sources": [{"source_id": "P1", "path": "/input/synth.pdf", "type": "paper", "readable": true}],
  "change_record": [{"step": "extract_mainline", "reason": "提取问题-方法-证据-结论主线"}]
}
```

## slides.md（缩略）

见 `templates/slide-outline.md`。正文证据引用写 `[E002]`，必须与 `result.json` 一致。
