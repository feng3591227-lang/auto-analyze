"""模型入口(仅阿里百炼)。

百炼提供 OpenAI 兼容协议端点,因此不再需要 litellm:
直接构造 AsyncOpenAI(base_url=...)+ OpenAIChatCompletionsModel,
既减少一层依赖,也消除了 openai-agents / litellm / openai 之间的版本拉扯。

上层所有 Agent 都只接收一个已经构造好的 model 对象,
换模型/换端点只需要改 config 里的环境变量。
"""

from __future__ import annotations

import importlib
import os
from dataclasses import dataclass
from typing import Any

from config import settings

# 百炼提供 OpenAI 兼容协议,固定单供应商
PROVIDER = "aliyun"

# 百炼常用模型(仅作前端下拉候选)
MODEL_CANDIDATES: tuple[str, ...] = ("qwen-plus", "qwen-max", "qwen-turbo", "qwen-flash", "qwen-long")

# Agent 注册表:名称 -> (模块路径, 展示名, 说明)
AGENT_REGISTRY: dict[str, dict[str, str]] = {
    "data_reviewer": {
        "module": "sales_agents.data_reviewer",
        "label": "数据审查",
        "desc": "画像数据质量,产出审查报告",
    },
    "data_cleaner": {
        "module": "sales_agents.data_cleaner",
        "label": "数据清洗",
        "desc": "提出并执行清洗方案",
    },
    "visualizer": {
        "module": "sales_agents.visualizer",
        "label": "可视化",
        "desc": "生成整套图表",
    },
    "data_analyst": {
        "module": "sales_agents.data_analyst",
        "label": "分析叙事",
        "desc": "解读图表,写出分析报告",
    },
    "forecaster": {
        "module": "sales_agents.forecaster",
        "label": "预测",
        "desc": "ARIMA / Holt-Winters 预测",
    },
    "conversational": {
        "module": "sales_agents.conversational",
        "label": "对话查询",
        "desc": "自然语言问答数据集",
    },
    "orchestrator": {
        "module": "sales_agents.orchestrator_agent",
        "label": "编排调度",
        "desc": "协调上面 6 个 Agent",
    },
}

# 编排层默认串联的顺序(对话查询与编排自身不在流水线内)
PIPELINE_ORDER: tuple[str, ...] = (
    "data_reviewer",
    "data_cleaner",
    "visualizer",
    "data_analyst",
    "forecaster",
)

# 顾问型 Agent 默认提示词(保证空提示也能开工)
DEFAULT_PROMPT = "请开始你的工作。"


@dataclass
class ResolvedModel:
    provider: str
    model: str

    def __str__(self) -> str:  # 日志/UI 展示
        return f"{self.provider}:{self.model}"


def resolve(model: str | None = None) -> ResolvedModel:
    chosen = (model or settings.default_model or MODEL_CANDIDATES[0]).strip()
    return ResolvedModel(provider=PROVIDER, model=chosen)


def build_model(model: str | None = None) -> Any:
    """返回一个可直接交给 Agent(model=...) 的模型对象。"""
    resolved = resolve(model)
    if not settings.aliyun_api_key:
        raise RuntimeError(
            "缺少阿里百炼 API Key。请在 .env 中设置 ALIYUN_API_KEY,"
            "并确认 ALIYUN_BASE_URL 指向 DashScope 的 OpenAI 兼容端点。"
        )
    # 百炼端点不带 OpenAI 官方 tracing,显式关闭 SDK 的 trace 上报
    os.environ.setdefault("OPENAI_AGENTS_DISABLE_TRACING", "1")

    from openai import AsyncOpenAI

    from agents import OpenAIChatCompletionsModel

    client = AsyncOpenAI(base_url=settings.aliyun_base_url, api_key=settings.aliyun_api_key)
    return OpenAIChatCompletionsModel(model=resolved.model, openai_client=client)


OUTPUT_CONTRACT = """
输出协议（必须遵守）:
只返回一个合法 JSON 对象，不要 Markdown、代码围栏或额外解释。字段必须包含:
{"stage":字符串,"summary":字符串,"findings":字符串数组,"metrics":对象,"risks":字符串数组,"recommendations":字符串数组,"artifacts":字符串数组}
所有数字必须来自工具结果；没有数据时使用空数组或空对象。
"""


def build_agent(name: str, provider: str | None = None, model: str | None = None) -> Any:
    """按注册表构造指定 Agent。provider 参数保留以兼容旧调用方(固定阿里百炼)。"""
    if name not in AGENT_REGISTRY:
        raise KeyError(f"未知 Agent '{name}',可选:{list(AGENT_REGISTRY)}")
    module = importlib.import_module(AGENT_REGISTRY[name]["module"])
    agent = module.build(build_model(model))
    agent.instructions = f"{agent.instructions}\n\n{OUTPUT_CONTRACT}"
    return agent


def list_agents() -> list[dict[str, str]]:
    return [{"name": key, **meta} for key, meta in AGENT_REGISTRY.items()]
