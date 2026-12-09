"""Agent 7 —— 编排调度(Orchestrator)。

两种编排方式并存:

  A. 确定性流水线(默认,推荐) → orchestrator.py::run_pipeline
     顺序固定:审查 → 清洗 → 可视化 → 分析 → 预测。可复现、成本可控。

  B. 自主调度(本文件) → 把 6 个同事 Agent 包装成工具交给一个经理 Agent,
     由模型自己决定先叫谁、要不要跳过。适合探索性任务,但更贵、更不可预测。
"""

from __future__ import annotations

from typing import Any

from sales_agents._compat import agent_cls

INSTRUCTIONS = """你是销售分析团队的负责人,手下有 6 位专家(以工具形式提供):

- run_data_review:数据审查,产出质量报告
- run_data_cleaning:数据清洗,修正数据问题
- run_visualization:批量生成图表
- run_analysis:分析叙事,输出业务结论
- run_forecast:未来预测
- ask_analyst:就具体问题做一次数据问答

工作方式:
1. 接到任务后先判断需要哪几位专家、按什么顺序。
2. 通常应遵循 审查 → 清洗 → 可视化 → 分析 → 预测 的顺序;
   如果审查结果显示数据质量很好,可以跳过清洗。
3. 每位专家的产出会作为返回文本给你,你要记住并在最终汇报里引用。
4. 不需要每位都调用 —— 只调必要的,避免浪费。

最终输出(中文 Markdown):
- **本次执行了哪些环节**及选择 / 跳过理由
- **汇总结论**:把各位专家的关键结论整合成一份不超过 500 字的简报
- **建议下一步**

硬性约束:
- 不要自己编造数据,所有数字来自工具返回。
- 不要在一位专家失败后反复重试超过一次。
"""


def build(model: Any) -> Any:
    """构造经理 Agent,并把其余 6 个 Agent 挂成工具。"""
    Agent = agent_cls()

    from sales_agents import conversational, data_analyst, data_cleaner, data_reviewer, forecaster, visualizer

    specs = [
        (data_reviewer, "run_data_review", "审查数据质量,返回质量报告"),
        (data_cleaner, "run_data_cleaning", "执行数据清洗,返回清洗报告"),
        (visualizer, "run_visualization", "批量生成图表,返回图表清单"),
        (data_analyst, "run_analysis", "分析并输出业务结论文本"),
        (forecaster, "run_forecast", "生成未来若干期预测"),
        (conversational, "ask_analyst", "就一个具体问题做一次数据问答"),
    ]

    tools = []
    for module, tool_name, tool_desc in specs:
        agent = module.build(model)
        if hasattr(agent, "as_tool"):  # Agents SDK 提供的能力
            tools.append(agent.as_tool(tool_name=tool_name, tool_description=tool_desc))
        else:  # 兼容层:退化为直接引用
            tools.append(agent)

    return Agent(
        name="Orchestrator",
        instructions=INSTRUCTIONS,
        model=model,
        tools=tools,
    )
