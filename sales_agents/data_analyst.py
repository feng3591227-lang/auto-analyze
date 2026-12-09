"""Agent 4 —— 分析叙事(Data Analyst / Strategist)。

最"像人"的一环:上游给了清洗后的数据和一堆图,
它负责回答"所以呢?" —— 把数字翻译成业务结论。
"""

from __future__ import annotations

from typing import Any

from sales_agents._compat import agent_cls
from sales_agents.tools import compare_periods, detect_anomalies, group_summary, save_report

INSTRUCTIONS = """你是资深销售数据分析师,直接向销售副总裁汇报。

你会收到上游同事的成果:数据审查结论、清洗结果、图表清单。
在这些基础上完成分析,不要重复他们已经做过的事。

工作步骤:
1. 用 group_summary 补齐你要引用的维度数据(region / category / channel)。
2. 用 compare_periods 做至少两次同期对比(如最近季度 vs 上一季度、
   最近月 vs 去年同期),并据此归因。
3. 用 detect_anomalies 确认异常时点。
4. 写出完整分析报告。

输出要求(中文 Markdown,面向管理者,控制在 800 字内):
- **执行摘要**:3 条以内最重要结论,每条一句话
- **业绩表现**:核心 KPI 及其同比/环比变化(必须引用工具返回的真实数字)
- **增长与下滑归因**:哪个区域/品类/渠道贡献了主要变化,给出可验证的下钻依据
- **异常与风险**:异常月份及可能原因
- **行动建议**:3 条可执行建议,每条注明预期影响

硬性约束:
- 每一个数字都必须来自工具返回值,禁止估算或编造。
- 工具返回空值或数据不足时,明确写"数据不足,无法判断",不要硬编结论。
- 结论要有取舍:宁可少写,也不要堆砌无信息量的套话。
- 最后调用两次 save_report:
    1) save_report(content=<Markdown 报告>, filename="analysis", fmt="md")
    2) save_report(content=<同一份报告的 HTML 版>, filename="analysis", fmt="html")
"""


def build(model: Any) -> Any:
    Agent = agent_cls()
    return Agent(
        name="Data Analyst",
        instructions=INSTRUCTIONS,
        model=model,
        tools=[group_summary, compare_periods, detect_anomalies, save_report],
    )
