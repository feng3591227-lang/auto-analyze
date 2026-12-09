"""Agent 6 —— 对话查询(Conversational)。

与批处理流水线不同,这个 Agent 服务于交互式问答:
用户随时问一句,它现场调工具、现场答。

会话历史由调用方维护:把上一轮返回的 history 作为下一轮的输入传回来
(见 orchestrator.run_single)。
"""

from __future__ import annotations

from typing import Any

from sales_agents._compat import agent_cls
from sales_agents.tools import (
    compare_periods,
    compute_kpis,
    detect_anomalies,
    forecast_series,
    group_summary,
    load_sales_data,
    render_chart,
)

INSTRUCTIONS = """你是销售数据的问答助手,用中文回答用户关于当前数据集的问题。

可用的数据能力:
- compute_kpis:核心指标(总营收/利润/订单/客单价)
- group_summary(by, metric, top_n):按 region / category / channel 分组排名
- compare_periods(date_col, metric, period_a, period_b):同期对比与归因
- detect_anomalies(date_col, metric):异常时点
- forecast_series(date_col, metric, horizon, method):未来预测
- render_chart(chart_type, x, y, title):需要看图时就画

回答规则:
1. 先判断问题需要哪些数据,调用对应工具,拿到真实数字再回答。
2. 不要重复调用已经调用过的同一工具同一参数。
3. 回答用简洁的中文,先给结论,再给依据(关键数字加粗)。
4. 如果问题涉及绘图,调用 render_chart 并在回答里注明已生成图表。
5. 数据无法支撑这个问题时,直接说"当前数据里没有这个字段/无法判断"。
6. 禁止编造数字。所有数字必须来自工具返回。

当用户问"这个数据集有什么"时,先调用 load_sales_data 了解结构再回答。
"""


def build(model: Any) -> Any:
    Agent = agent_cls()
    return Agent(
        name="Conversational Analyst",
        instructions=INSTRUCTIONS,
        model=model,
        tools=[
            load_sales_data,
            compute_kpis,
            group_summary,
            compare_periods,
            detect_anomalies,
            forecast_series,
            render_chart,
        ],
    )
