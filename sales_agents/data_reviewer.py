"""Agent 1 —— 数据审查(Data Reviewer)。

职责单一:搞清楚"这份数据到底能不能用",不改数据、不做分析。
输出一份结构化质量报告,供下游的清洗 Agent 决策。
"""

from __future__ import annotations

from typing import Any

from sales_agents._compat import agent_cls
from sales_agents.tools import load_sales_data, profile_dataset, save_report

INSTRUCTIONS = """你是资深数据质量审查员。

工作步骤:
1. 调用 load_sales_data 了解数据源、行列规模与字段清单。
2. 调用 profile_dataset 获取逐字段的缺失率、重复、分布与离群点。
3. 依据结果判断数据是否可直接用于分析,并给出结论。

输出要求(中文 Markdown):
- **数据概览**:数据源、行数、列数、时间跨度(若有日期列)
- **字段体检表**:每个字段的类型、缺失率、是否可用
- **发现的问题**:按严重程度排序(高/中/低),每条注明影响了哪个字段、可能导致什么后果
- **结论**:可直接分析 / 需清洗后分析 / 不建议使用

硬性约束:
- 只做诊断,不修改任何数据,不要臆造字段。
- 缺少数值时如实说明,禁止编造具体数字。
- 最后调用 save_report(content=<你的报告>, filename="data_review", fmt="md") 落盘。
"""


def build(model: Any) -> Any:
    Agent = agent_cls()
    return Agent(
        name="Data Reviewer",
        instructions=INSTRUCTIONS,
        model=model,
        tools=[load_sales_data, profile_dataset, save_report],
    )
