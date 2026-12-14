# 导出可编辑 PowerPoint

`export_editable_pptx.py` 基于纯 `lxml` + `zipfile` 直接生成原生 OOXML（`.pptx`），**无需安装 `python-pptx`**。文字可直接改写，矩形/圆角矩形/椭圆、虚线与箭头连接线（含 `arrow` / `flow-arrow` / `open` / `bar` 抑制端帽）、线性渐变、自由路径及内嵌 PNG/JPEG 插图均为独立可编辑对象。

## 使用方法

只需 Python 3.10+、`lxml` 和 `Pillow`：

```sh
python scripts/export_editable_pptx.py output/abstract.svg output/abstract.pptx --force
```

默认幻灯片宽 12 英寸，高度按 SVG 纵横比计算。用 `--width-inches 10` 可改为 10 英寸宽；`--force` 会在新文件通过 OOXML 结构自检后再原子替换目标文件。

## 原生可编辑映射

| SVG 内容 | PowerPoint 中的原生 OOXML 对象 |
| --- | --- |
| `<text>` 与 `<tspan>` | 原生文本框（`p:sp txBox="1"`），保留字号、字体（Latin/EA/CS）、颜色、粗斜体与水平对齐 |
| `<rect>` / `<circle>` / `<ellipse>` | 对应原生形状（`rect` / `roundRect` / `ellipse`） |
| `<line>` / `<polyline>` / `<polygon>` / `<path>` | 原生连接线（`p:cxnSp`）或自由形状（`a:custGeom`），保留 `stroke-dasharray` 虚线与 `marker-start`/`marker-end` 箭头/抑制端帽 |
| `linearGradient` | 原生 `a:gradFill`（含色标、透明度与物理角度换算） |
| 内嵌 PNG / JPEG（`data:image/...;base64`） | 独立 `p:pic` 图片对象 |
| 未覆盖的复杂 SVG 特性 | `run_pipeline.py` 自动降级为纯 `lxml` 生成的高分辨率 PNG 兜底幻灯片，不阻断交付 |
