"""Agent 3 —— 可视化(Visualizer)。

给它一份"图表清单"(CHART_PLAN),让模型逐个调用 render_chart,
既能稳定覆盖所有图表,又保留让模型按需增补的自由度。
"""

from __future__ import annotations

from typing import Any

from sales_agents._compat import agent_cls
from sales_agents.tools import detect_anomalies, group_summary, render_chart, save_report

# 标准图表清单:(类型, 维度, 指标, 标题)
CHART_PLAN: tuple[tuple[str, str, str, str], ...] = (
    ("line", "date", "revenue", "月度营收趋势"),
    ("line", "date", "profit", "月度利润趋势"),
    ("bar", "region", "revenue", "各区域营收排名"),
    ("bar", "category", "revenue", "各品类营收排名"),
    ("bar", "channel", "revenue", "各渠道营收排名"),
    ("pie", "category", "revenue", "品类营收占比"),
    ("pie", "channel", "revenue", "渠道营收占比"),
    ("bar", "category", "profit", "各品类利润排名"),
    ("bar", "region", "units", "各区域销量排名"),
    ("scatter", "units", "revenue", "销量与营收关系"),
)

_PLAN_TEXT = "\n".join(
    f"{i + 1}. chart_type={t}, x={x}, y={y}, title={title}"
    for i, (t, x, y, title) in enumerate(CHART_PLAN)
)


def build(model: Any) -> Any:
    Agent = agent_cls()
    instructions = f"""你是数据可视化专家。你的任务是产出完整的图表集。

请严格按下面的图表清单,逐个调用 render_chart 生成图表(共 {len(CHART_PLAN)} 张):

{_PLAN_TEXT}

生成后,再调用 render_chart 补充 2-3 张你认为有价值的图
(例如按 region 拆分的营收趋势、按 category 的成本占比)。

另外调用 detect_anomalies(date_col="date", metric="revenue") 找出异常月份,
并调用 group_summary 为每张排名图补充对应数据表。

输出要求(中文 Markdown):
- **图表清单表**:每行 = 图表文件名 | 图表类型 | 说明,文件名取自 render_chart 返回值中的 chart_path
- **观察到的形态**:用 2-3 句话概括你从图上看到的趋势
- **异常月份**:引用 detect_anomalies 的结果

硬性约束:
- 必须对 CHART_PLAN 中每一张图都调用一次 render_chart,不得跳过。
- 只描述你实际生成过的图,禁止编造文件名。
- 最后调用 save_report(content=<你的报告>, filename="visualization", fmt="md") 落盘。
"""
    return Agent(
        name="Visualizer",
        instructions=instructions,
        model=model,
        tools=[render_chart, group_summary, detect_anomalies, save_report],
    )
