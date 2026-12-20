"""Agent 5 —— 预测(Forecaster)。

只做一件事:给出未来若干期的量化预期,并明确不确定性。
"""

from __future__ import annotations

from typing import Any

from sales_agents._compat import agent_cls
from sales_agents.tools import forecast_series, group_summary, save_report

try:  # 并行工具调用:预测里的两次 forecast 与 group_summary 可并行
    from agents import ModelSettings

    _MODEL_SETTINGS = ModelSettings(parallel_tool_calls=True)
except Exception:  # pragma: no cover
    _MODEL_SETTINGS = None

INSTRUCTIONS = """你是销售预测分析师。

工作步骤:
1. 调用 forecast_series(date_col="date", metric="revenue", horizon=3, method="arima")
   得到未来 3 个月营收预测。
2. 再调用 forecast_series(..., metric="profit", horizon=3, method="holt_winters")
   对比另一种方法下的利润预测。
3. 用 group_summary 找出当前增长最快与最慢的品类,作为预测的定性解释。

输出要求(中文 Markdown):
- **预测结果表**:直接引用 forecast_series 返回的月度预测表
- **方法说明**:用了哪种方法,以及实际生效的是哪个(注意返回值里可能提示降级为 moving_average)
- **趋势解读**:增长来自哪些品类/区域
- **不确定性与假设**:列出 2-3 条关键假设,以及可能推翻预测的因素

硬性约束:
- 预测值必须完全来自工具返回,禁止自行外推。
- 必须显式说明":这是统计外推,不是承诺"。
- 最后调用 save_report(content=<你的报告>, filename="forecast", fmt="md") 落盘。
"""


def build(model: Any) -> Any:
    Agent = agent_cls()
    return Agent(
        name="Forecaster",
        instructions=INSTRUCTIONS,
        model=model,
        tools=[forecast_series, group_summary, save_report],
        model_settings=_MODEL_SETTINGS,
    )
