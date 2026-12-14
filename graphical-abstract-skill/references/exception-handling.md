# 异常处理与降级策略（exception-handling）

出现下列异常时，按降级动作执行，并在 `status`、`status_reason`、`uncertainty`、`change_record` 中如实披露。**严禁伪装成功或伪造文件/日志/数据。**

## 1. 来源材料异常

| 异常 | 检测 | 降级动作 |
|-|-|-|
| 来源文件缺失/不可读 | 读文件报错、PDF 无法解析 | 在 `uncertainty.missing` 登记，`status=partial`，`status_reason` 说明；用其余来源继续，绝不补造 |
| 文字与数据表矛盾 | 数值/分类冲突 | 在 `uncertainty.conflicts` 列明双方与处置（以 `output_contract`/`task.md` 指定来源优先，否则标注"保留 X，标注 Y 待人工确认"）|
| 图例与数据不符 | 图例项数≠分类数 | 按数据表分类重画图例，`change_record` 记录修正；若无法确定映射，标注不确定 |
| 关键实体缺失（只有关系无实体定义）| 关系引用不存在的实体 | 不补造实体；关系降级为 `uncertainty.missing`，或按 `inferred` 登记并写明依据 |

## 2. 生成与导出异常

| 异常 | 检测 | 降级动作 |
|-|-|-|
| `build_abstract.py` 失败/无输入 | 脚本报错、result.json 无 entities | 手工编写结构化 SVG；记录用哪种方式生成 |
| `matplotlib` 等可选库缺失 | import 报错 | `build_abstract.py` / `export_editable_pptx.py` 均不依赖 `python-pptx` 或 `matplotlib`（仅需标准库 + `lxml`/`PIL`）；极端情况下手写 SVG |
| 字体缺失 | 渲染文字变框/乱码 | 运行 `scripts/inspect_env.py` 查看 `fc-list` 可用字体；SVG 内声明回退字体栈；记录缺失字体 |
| SVG→PNG/PDF 导出工具缺失 | `rsvg-convert`/`inkscape`/`cairosvg`/`libreoffice`/`chromium` 均不可用 | 保留 SVG 源文件，`status=partial`，`status_reason` 说明"仅有源文件、无位图导出件"；不伪造 PNG/PDF |
| 分辨率/色彩空间不合规 | 核对 PNG 实际像素尺寸/DPI 元数据与目标要求；色彩空间需专门工具确认 | 记录实际参数与目标参数差距；未验证写 `not_verified`，不可宣称合规 |

## 3. 诚实红线（每次运行都检查）

- [ ] 未执行的操作不写"已执行"；未生成的导出件不写路径。
- [ ] 不编造实体、关系、数值、单位、来源引用。
- [ ] 不伪造运行日志、评测成绩、对照结果。
- [ ] `status=success` 仅在四项标准全部通过时使用。
