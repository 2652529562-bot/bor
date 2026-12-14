# 导出可编辑 PowerPoint

`export_editable_pptx.py` 基于纯 `lxml` + `zipfile`（**零 `python-pptx` 依赖**）把静态 SVG 转为一页原生可编辑 PowerPoint（`.pptx`）。文字可以直接改写，线条、箭头、虚线、置信区间、数据点、标题形状和渐变可在 PowerPoint 中分别选中、移动和改色。SVG 中的 PNG 或 JPEG 插图会成为独立的图片对象。

## 使用方法

在 Skill 根目录运行，仅需 Python 3.10+、`lxml` 和 `Pillow`：

```sh
python scripts/export_editable_pptx.py output/abstract.svg output/abstract.pptx --force
```

默认幻灯片宽 12 英寸，高度按 SVG 的纵横比计算。用 `--width-inches 10` 可改为 10 英寸宽。导出程序会创建输出目录，并重新读取成品校验页数。指定 `--force` 后，只有新文件成功生成并校验通过才会替换旧文件。

## 哪些内容可以编辑

| SVG 内容 | PowerPoint 中的结果 |
| --- | --- |
| `<text>` 及多行 `<tspan>` 标签 | 独立的原生可编辑文本框，保留字号、字体、CJK 回退、颜色、粗斜体与水平对齐 |
| 矩形、圆角矩形、圆和椭圆 | 对应的 PowerPoint 原生形状 |
| 线、折线、多边形及贝塞尔路径 | 线条或自由形状，原生支持 `marker-start`/`marker-end` 箭头与 `stroke-dasharray` 虚线 |
| 线性渐变 | 原生渐变，含色标、透明度和方向 |
| 内嵌 PNG、JPEG | 可单独移动或替换的图片；图片内部的文字和像素随原图保留 |

如遇极少数未支持的高级 SVG 特性（如 `<filter>`、`<clipPath>`、复杂 CSS 类），`run_pipeline.py --pptx` 会自动使用纯 `lxml` 降级为高分辨率 PNG 幻灯片，确保不阻断交付。
