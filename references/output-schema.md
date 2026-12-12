# result.json 输出契约规范（论文转学术 PPT）

本文件是 `/app/output/result.json` 的权威 Schema 定义。优先级仲裁：`case.json` 中的 `output_contract` > `task.md` 显式要求 > 本默认结构。

## 1. 顶层封套（Top-Level Envelope）

| 字段 | 必填 | 类型 | 校验约束与说明 |
|-|-|-|-|
| `case_id` | 是 | `string` | 非空字符串，必须与 `/input/case.json` 中的 `case_id` 完全一致 |
| `status` | 是 | `enum` | 仅限 `"success"` / `"partial"` / `"failed"` / `"stuck"` |
| `status_reason` | 非 success 必填 | `string` | 当 `status != "success"` 时必须非空，写明缺失项、降级原因及人工接管建议 |
| `result` | 是 | `object` | 任务核心输出对象，见 §2 |
| `evidence` | 是 | `array` | 证据条目数组（仅当完全失败时可为空数组 `[]`），见 §3 |
| `uncertainty` | 是 | `object` | 必须包含 `not_reported`、`uncertain`、`inferred`、`conflicts` 四个数组字段，见 §4 |
| `sources` | 是 | `array` | 实际读取的输入文件清单及可读性状态，见 §5 |
| `change_record` | 是 | `array` | 关键决策、页数裁剪、模板降级与渲染验证记录，见 §5 |

## 2. `result` 核心对象（`task_type = "paper_to_ppt"`）

```json
{
  "task_type": "paper_to_ppt",
  "audience": "学术同行",
  "duration_minutes": 10,
  "max_slides": 10,
  "narrative_outline": {
    "research_question": "论文核心科学问题",
    "background_gap": "现有研究不足与切入点（区分作者原话与归纳）",
    "methods": "核心方法架构、实验设置、数据集与基线对照",
    "key_evidence": [
      {
        "ref": "Fig. 2 / Table 1",
        "claim": "该图表支撑的核心定量/定性结论",
        "evidence_refs": ["E003"]
      }
    ],
    "conclusions": "作者明确得出的核心结论（不擅自拔高）",
    "limitations": "作者声明局限 + Agent 识别的潜在边界条件"
  },
  "slides": [],
  "deck_file": "deck.pptx",
  "render_file": "deck.pdf"
}
```

### `slides` 数组项（每项对应一页幻灯片，严格一页一主张）

| 字段 | 必填 | 类型 | 说明 |
|-|-|-|-|
| `slide_id` | 是 | `string` | 唯一递增编号，如 `"S01"`, `"S02"` |
| `role` | 是 | `enum` | 叙事角色：`"title"` / `"background"` / `"method"` / `"result"` / `"discussion"` / `"conclusion"` |
| `title` | 是 | `string` | 幻灯片主标题（内容页必须采用主张式标题，直接点明本页结论） |
| `claim` | 是 | `string` | 本页唯一核心主张（与 `title` 语义一致，可更完整） |
| `key_points` | 是 | `array[string]` | 2–4 条支撑要点，短语化表达（封面/致谢页可为副标题信息） |
| `figures_tables_refs` | 是 | `array[string]` | 本页引用的原论文图表/公式编号，如 `["Fig. 2", "Eq. (3)"]`，无则 `[]` |
| `figure_files` | 否 | `array[object]` | 本页需嵌入的论文图表文件，形如 `[{"ref": "Fig. 2", "path": "/app/work/figures/fig2.png", "caption": "…"}]`；`ref` 必须 ∈ `figures_tables_refs`，无图则 `[]`。`build_pptx.py` 读取 `figure_files[0].path`（兼容旧字段 `image_path`），文件缺失则跳过并打印 `[WARN]` |
| `evidence_refs` | 是 | `array[string]` | 支撑本页主张的证据 ID 列表，如 `["E003", "E004"]`，封面页可为 `["E001"]` |
| `speaker_notes` | 是 | `string` | 演讲者口头备注（包含过渡语、深度解读与 Q&A 备选，不照念 `key_points`） |
| `layout_ref` | 是 | `string` | 实际使用的模板 Layout 名称（如 `"Title and Content"` 或 `"Two Content"`） |

## 3. `evidence` 数组项（双轨证据链）

```json
{
  "evidence_id": "E001",
  "source_id": "P1",
  "claim": "可独立核验的单一原子陈述",
  "kind": "reported",
  "depends_on": null,
  "reasoning": null,
  "anchor": {
    "page": 5,
    "printed_page": "1024",
    "section": "3.2 Main Results",
    "figure": "Fig. 2",
    "table": null,
    "equation": null,
    "quote": "原文精确短引文（保留原始数字与单位）"
  },
  "interpretation": "说明该证据直接支持哪一页的主张，以及其适用前提/不能外推的边界"
}
```

**强校验约束**：
1. `evidence_id` 全局唯一（推荐 `E001`, `E002`...），所有 `slides[*].evidence_refs` 与 `narrative_outline.key_evidence[*].evidence_refs` 中的 ID 必须在此数组中存在定义。
2. `kind` 仅限 `"reported"` 或 `"inferred"`：
   - `"reported"`：论文原文明确陈述的事实、数据或结论；
   - `"inferred"`：Agent 综合多处原文信息归纳得出的对比或趋势，此时 `depends_on`（非空 `evidence_id` 数组）与 `reasoning`（非空推理说明）**均必填**。
3. `anchor` 必须为对象，且 `page`（PDF 物理页码，整数）或 `section`（章节号/名称）至少有一项非空。

## 4. `uncertainty` 四分类（诚实披露边界）

```json
"uncertainty": {
  "not_reported": ["原文未报告超参数 X 的敏感性分析（P1 §4）"],
  "uncertain": ["Fig. 3(b) 为低分辨率位图，仅能读取上升趋势，无法确认精确数值"],
  "inferred": ["[E007] 综合 Table 1 与 Table 3 推断该方法在低资源场景下延迟降低约 35%"],
  "conflicts": ["task.md 要求 12 页，case.json max_slides=10，已按 case.json 收敛为 10 页"]
}
```

## 5. `sources` 与 `change_record`

- **`sources` 条目**：`{"source_id": "P1", "path": "/input/paper.pdf", "type": "paper", "readable": true, "notes": "共 12 页，文本层完整"}`（`type` 可选 `paper` / `supplement` / `template` / `deck` / `external`）。
- **`change_record` 条目**：`{"step": "slide_budgeting", "reason": "因时长限制 8 分钟，将次要消融表 Table 4 合并入 S07 演讲备注"}`。
