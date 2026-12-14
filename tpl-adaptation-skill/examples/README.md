# 最小调用示例

> 以下输入、调用与输出均为**示意示例**，用于说明接口与完整流程，不是正式测试案例结果。

## 1. 盘点模板与起始文稿

```bash
python3 scripts/adapter.py inspect /input/template.pptx --audit /app/work/template.json
python3 scripts/adapter.py inspect /input/starting.pptx --audit /app/work/starting.json
```

## 2. 作者 plan.json（见同目录 example_plan.json）

每页用 `layout_index`（从版式实例化）或 `source_slide`（克隆模板已有页）+ 可选 `from_slide`（从起始文稿迁移文本/备注）。

## 3. 单命令构建

```bash
python3 scripts/run_pipeline.py \
  --plan examples/example_plan.json \
  --out-dir /app/output \
  --case /input/case.json \
  --dpi 120
```

产出（示意）：

```text
/app/output/adapted.pptx          # 可编辑演示文件（母版/版式/主题字节保持）
/app/output/preview/adapted.pdf   # 导出件
/app/output/preview/slide-*.png   # 逐页 PNG
/app/output/preview/contact_sheet.png
/app/output/template-fidelity.json
/app/output/render-audit.json
/app/output/result.json           # sources + evidence_map + change_records + uncertainty
```
