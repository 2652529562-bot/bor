# 实体-关系清单与图面说明模板（diagram-spec）

将本模板渲染为 `diagram.md` 交付。内容来自 `result.json`，供人工快速复核。

## 图标题

`{title}`（`diagram_type`：{diagram_type}，task_type：{task_type}）

## 一、实体清单

| entity_id | 标签 | 类型 | 所属模块 | 角色 | 来源 | 依据 |
|-|-|-|-|-|-|-|
| N01 | ... | protein | 上游 | activator | S1.¶3 | reported |
| N02 | ... | gene | 核心 | target | S1.¶5 | reported |

## 二、关系清单

| rel_id | from | to | 类型 | 方向 | 标注 | 来源 | 依据 |
|-|-|-|-|-|-|-|-|
| R01 | N01 | N02 | activation | A->B | 磷酸化 | S1.¶5 | reported |

## 三、图例-数据映射（图表类必填）

| legend_id | 图例文字 | 数据字段 | 颜色 | 形状 | 来源 |
|-|-|-|-|-|-|

## 四、布局与层级

- 方向：{direction_flow}
- 层级：{hierarchy}
- 分组：{grouping}
- 说明：{layout.notes}

## 五、交付文件

- 源文件：{source_files 列表}
- 导出件：{export_files 列表}

## 六、不确定性与改动记录

- reported：{...}
- inferred：{...}
- missing：{...}
- conflicts：{...}
- 改动：{change_record 列表}

> 本文件为 Agent 实际运行的产物说明；示例见 `assets/example/example.md`（标明"示例"）。
