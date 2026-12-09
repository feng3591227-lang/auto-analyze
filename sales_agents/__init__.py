"""销售数据分析 Agent 包。

分层:
  tools.py            —— 共享函数工具(纯 pandas 实现,不依赖 LLM)
  _compat.py          —— SDK 兼容层(未装 openai-agents 时也能 import)
  llm_factory.py      —— 阿里百炼(OpenAI 兼容协议)模型入口 + Agent 注册表
  <agent>.py          —— 7 个专职 Agent,每个只声明"我是谁 + 我能用哪些工具"
  orchestrator.py     —— 把 Agent 串成确定性流水线

请从具体子模块导入,例如:
    from sales_agents.llm_factory import build_agent
    from sales_agents.orchestrator import run_pipeline
"""

__all__: list[str] = []
