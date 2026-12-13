# 图形摘要期刊配色指南（11 套精选方案）

制图时可在 `result.json` 中设置 `"palette"` 字段，或在 `run_pipeline.py` / `build_abstract.py` 中传入 `--palette <编号或配色 ID>`；若需对已有 SVG 做**纯换色（不改动任何文字、字号与几何位置）**，使用 `scripts/recolor_svg.py`。

| 编号 | 配色名称 | 配色 ID | 适用场景 |
| ---: | --- | --- | --- |
| 1 | EHJ 紫—酒红—橙 | `ehj-default` | 临床医学、心血管、综合医学旗舰期刊（EHJ 风格） |
| 2 | 蓝—青—绿 | `blue-teal-jade` | 生物传感、分子诊断、生命科学、环境科学 |
| 3 | 靛蓝—紫 | `indigo-violet` | AI/计算生物学、神经网络、多组学机制 |
| 4 | 酒红—玫瑰—金 | `burgundy-rose-gold` | 肿瘤学、免疫治疗、转化医学 |
| 5 | 松针绿—鼠尾草 | `pine-sage` | 生态学、植物科学、可持续材料与碳中和 |
| 6 | 墨蓝—珊瑚 | `ink-coral` | 工程仪器、微流控芯片、高对比实验对比 |
| 7 | 桑葚—丁香 | `mulberry-lilac` | 化学生物学、蛋白结构、合成生物学 |
| 8 | 深海蓝 × 砖红 | `navy-brick` | 临床试验对比、队列研究（高权威稳重感） |
| 9 | 藏青 × 琥珀金棕 | `navy-amber` | 能源材料、催化机理、光电半导体 |
| 10 | 深铁灰 × 靛蓝 | `iron-steel` | 机械装置、硬件系统、工业级物理架构 |
| 11 | 深靛青 × 烟熏洋红 | `indigo-berry` | 细胞信号通路、基因编辑、前沿交叉学科 |

所有配色的完整渐变色标、浅色面板底色（`left-wash` / `mid-wash` / `right-wash`）、边框色（`panel-rule`）及数据系列色（`data_accents`）均定义于 `references/palettes.json`。
