"""Agent 3 —— 可视化(Visualizer)。

优化(A 项):把「确定性」的图表生成从 LLM 循环里挪出来,由编排层直接调用
工具批量生成,Agent 只负责「解读 + 写报告」。这样 LLM 往返从 ~18 次降到 ~2 次。

- CHART_PLAN / EXTRA_CHARTS:纯数据驱动的图表清单,无需模型决策。
- precompute():在数据集上下文里直接跑 render_chart / detect_anomalies /
  group_summary,返回一份「已生成图表 + 数据表」的摘要,交给 Agent 引用。
"""

from __future__ import annotations

import json
import os
from typing import Any

from sales_agents._compat import agent_cls, raw
from sales_agents.tools import save_report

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

# 额外补充的 2 张图(原来让模型「自由补充」,这里改为确定性生成)
EXTRA_CHARTS: tuple[tuple[str, str, str, str], ...] = (
    ("line", "date", "units", "月度销量趋势"),
    ("bar", "region", "profit", "各区域利润排名"),
)


def precompute() -> str:
    """在已绑定的数据集上下文里,直接生成全部图表与引用数据表(不经过 LLM)。"""
    render_chart = raw("render_chart")
    detect_anomalies = raw("detect_anomalies")
    group_summary = raw("group_summary")

    chart_rows: list[str] = []
    for chart_type, x, y, title in CHART_PLAN + EXTRA_CHARTS:
        try:
            data = json.loads(render_chart(chart_type=chart_type, x=x, y=y, title=title))
            name = os.path.basename(data["chart_path"])
            chart_rows.append(f"| {name} | {chart_type} | {title} | {data.get('points', '-')} |")
        except Exception as exc:  # noqa: BLE001 - 单张失败不影响整批
            chart_rows.append(f"| (生成失败) | {chart_type} | {title} | {type(exc).__name__} |")

    try:
        anomaly = detect_anomalies(date_col="date", metric="revenue")
    except Exception as exc:  # noqa: BLE001
        anomaly = f"(异常检测失败: {type(exc).__name__})"

    tables: list[str] = []
    for dim in ("region", "category", "channel"):
        try:
            tables.append(f"#### {dim} 营收排名\n\n{group_summary(by=dim, metric='revenue', top_n=10)}")
        except Exception as exc:  # noqa: BLE001
            tables.append(f"#### {dim}\n\n(失败: {type(exc).__name__})")

    header = (
        f"系统已自动生成 {len(chart_rows)} 张图表(无需你再次调用 render_chart):\n\n"
        "| 文件名 | 类型 | 说明 | 数据点 |\n| --- | --- | --- | --- |\n"
        + "\n".join(chart_rows)
    )
    return (
        f"{header}\n\n"
        f"异常检测结果:\n\n{anomaly}\n\n"
        f"排名数据:\n\n" + "\n\n".join(tables)
    )


def build(model: Any) -> Any:
    Agent = agent_cls()
    instructions = """你是数据可视化专家。图表与数据表已由系统预先批量生成并附在最后,
你**不要**再调用 render_chart / group_summary / detect_anomalies 等工具。

你的任务:
1. 阅读末尾「自动生成的图表与数据」。
2. 撰写可视化报告(中文 Markdown):
   - **图表清单表**:逐行引用已生成图表(文件名 | 类型 | 说明)
   - **观察到的形态**:2-3 句话概括从数据/图中看到的主要趋势
   - **异常月份**:直接引用末尾的异常检测结果
3. 调用一次 save_report(content=<报告>, filename="visualization", fmt="md") 落盘。

硬性约束:
- 只引用末尾真实给出的文件名与数字,禁止编造。
- 最后严格输出 JSON 输出协议对象(不要 Markdown 包裹)。
"""
    return Agent(
        name="Visualizer",
        instructions=instructions,
        model=model,
        tools=[save_report],
    )
