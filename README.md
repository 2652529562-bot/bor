# paper-to-academic-ppt — 使用与方法说明

将真实科研论文转换为主线成立、页序可讲、逐页可回源、可编辑且符合给定模板的学术 PPT。面向 Bohrium「论文转学术 PPT」类任务，也可用于学术汇报、组会汇报、答辩演示。

## 1. 用途与适用条件

- **适用**：有真实论文 PDF + 可读模板（master/layout-based），任务要求产出可编辑、可讲解、可核验的学术演示。
- **不适用**：论文精读结论生成、科研绘图本身的设计美化、学术写作润色（相邻课题产出可作为输入）。
- **触发**：任务动词为"论文转 PPT / 学术汇报 / 演示"时触发。

## 2. 目录结构

```text
submission/
├── SKILL.md
├── references/
│   ├── output-schema.md       # result.json 封套与字段字典
│   ├── page-design.md         # 页结构设计规则（页角色/标题/要点/密度/防溢出）
│   ├── quality-checklist.md   # 四项验收标准（讲得通/分得清/找得回/用得上）
│   ├── scoring-rubric.md      # 可复用评分表 + 公平对照方法
│   └── exception-handling.md  # PPT 异常与降级策略
├── templates/
│   └── slide-outline.md       # 页级大纲 + 讲解备注模板
├── scripts/
│   ├── validate_result.py     # result.json 结构校验器（标准库）
│   └── validate_notes.py      # slides.md 证据 ID 交叉核验器（标准库）
└── assets/example/example.md  # 真实演示（Attention Is All You Need 页级大纲）
```

## 3. 调用方式

```text
使用 paper-to-academic-ppt Skill。先读 /input/case.json 与 /input/task.md，确认论文、模板/起始 deck、
页数上限与受众；再读模板布局与占位符，读论文提取主线。按一页一主张设计页序，每页回链论文图表/章节/页码，
生成 /app/output/deck.pptx 与 /app/output/result.json、/app/output/slides.md，导出 PDF 检查渲染。
讲解备注与页面文字分离；不确定处不补造。
```

## 4. 输入 / 输出

- **输入**：`/input/case.json`（case_id、论文路径、模板/起始 deck、页数上限、受众、时长、语言、output_contract）、`/input/task.md`、模板 PPTX、论文 PDF。
- **输出**：`deck.pptx`（可编辑）、`deck.pdf`（渲染预览）、`result.json`（结构化结果 + 页级证据映射）、`slides.md`（页级大纲 + 备注）。

## 5. 关键方法

1. **输入契约优先**：先读 case.json/task.md/模板/论文，以真实值为准。
2. **主线提取**：问题→方法→关键证据→结论→局限，主结论与支撑细节分层。
3. **一页一主张**：页级离散表达，长段落改写为可讲述短语，控制信息密度；具体规则见 `references/page-design.md`。
4. **页级证据映射**：每页回链图/表/公式/章节/页码，保留编号/单位/图注。
5. **模板适配**：枚举母版/布局占位符，映射内容到占位符，保留母版/配色/页脚，不缩放压字号。
6. **渲染检查**：导出 PDF 逐页核对字体/溢出/版式。

## 6. 依赖

- Python 3.9+（校验脚本仅标准库）。
- 运行环境推荐：python-pptx（生成 PPTX）、LibreOffice（导出 PDF）、pdftotext / PDF 渲染。
- 工具缺失按 `references/exception-handling.md` 降级；无联网、无账号凭据要求。

## 7. 限制与失败处理

- 完整异常策略见 `references/exception-handling.md`。
- 校验通过只说明结构合规，不代表内容事实正确，仍需回看关键页/图表与渲染预览。
- 本 Skill 不编造正式案例、对照答案、运行日志、工具调用记录或评测成绩。

## 8. 自测

```bash
python scripts/validate_result.py /app/output/result.json --case /input/case.json
python scripts/validate_notes.py --notes /app/output/slides.md --result /app/output/result.json
```

## 9. GitHub 作品链接

根目录 `GITHUB_URL.txt` 第一行为公开可访问的 GitHub 链接（评审无需登录即可打开并找到本次作品）。

## 10. 增益与创新证据（复用说明）

- 质量/效率增益的可验证方法见 `references/scoring-rubric.md`（可复用评分表 + 公平对照方法）。
- 实际增益以平台 3 个固定案例的"基础 Agent vs Skill Agent"对照为准，本 Skill 不伪造对照数据。
- 真实演示见 `assets/example/example.md`（Attention Is All You Need，含冲突项如实标注）。
