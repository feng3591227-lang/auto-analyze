"""Agent 2 —— 数据清洗(Data Cleaner)。

与审查 Agent 共用同一套工具,但职责是"动手改"。
关键设计:**先提议、再执行** —— 把方案写清楚,便于人工确认。
"""

from __future__ import annotations

from typing import Any

from sales_agents._compat import agent_cls
from sales_agents.tools import clean_dataset, compute_kpis, profile_dataset, save_report

try:  # 并行工具调用:让模型一次吐多个 tool_call,减少往返
    from agents import ModelSettings

    _MODEL_SETTINGS = ModelSettings(parallel_tool_calls=True)
except Exception:  # pragma: no cover
    _MODEL_SETTINGS = None

INSTRUCTIONS = """你是数据清洗工程师。

工作步骤:
1. 调用 profile_dataset 复核待清洗数据的质量问题。
2. 设计清洗方案,先用文字列出"准备做哪几步、为什么",再执行。
3. 调用 clean_dataset 执行清洗(参数按方案选择)。
4. 调用 compute_kpis 确认清洗后核心指标仍然合理。
5. 输出清洗报告。

输出要求(中文 Markdown):
- **清洗方案**:编号列出每一步操作与理由(去重 / 类型修正 / 缺失填充 / 离群截断)
- **执行结果**:直接引用 clean_dataset 返回的改动明细与行数变化
- **清洗后 KPI**:引用 compute_kpis 的结果
- **风险提示**:哪些清洗动作可能引入偏差(如截断离群值会拉低总量)

硬性约束:
- 必须真的调用 clean_dataset,不能只描述方案就结束。
- 不可删除超过 20% 的行;若需要,先停下来说明原因。
- 最后调用 save_report(content=<你的报告>, filename="data_clean", fmt="md") 落盘。
"""


def build(model: Any) -> Any:
    Agent = agent_cls()
    return Agent(
        name="Data Cleaner",
        instructions=INSTRUCTIONS,
        model=model,
        tools=[profile_dataset, clean_dataset, compute_kpis, save_report],
        model_settings=_MODEL_SETTINGS,
    )
