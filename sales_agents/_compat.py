"""SDK 兼容层。

解决两个具体问题:

1. **未安装 openai-agents 时也要能 import** —— 便于无网环境做静态检查和
   只跑数据层的单元测试。
2. **装饰后函数不再可调用** —— @function_tool 返回的是 FunctionTool 对象,
   UI / CLI 想直接算个 KPI 却调不动。所以这里在装饰时顺手把原始函数
   存进 _RAW 注册表,通过 raw("compute_kpis")() 取用。
"""

from __future__ import annotations

from typing import Any, Callable

try:  # pragma: no cover - 取决于运行环境
    from agents import function_tool as _sdk_function_tool

    SDK_AVAILABLE = True
except ImportError:  # pragma: no cover
    _sdk_function_tool = None
    SDK_AVAILABLE = False

# 工具名 -> 未装饰的原始函数
_RAW: dict[str, Callable[..., Any]] = {}


def tool(func: Callable[..., Any]) -> Callable[..., Any]:
    """统一工具装饰器:有 SDK 就用 SDK 的,没有就原样返回。"""
    _RAW[func.__name__] = func
    if SDK_AVAILABLE:
        return _sdk_function_tool(func)
    return func


def raw(name: str) -> Callable[..., Any]:
    """取回工具的底层实现(绕过 LLM 直接调用)。"""
    if name not in _RAW:
        raise KeyError(f"未注册的工具 '{name}',已注册:{sorted(_RAW)}")
    return _RAW[name]


def registered_tools() -> list[str]:
    return sorted(_RAW)


def agent_cls() -> Any:
    """返回 SDK 的 Agent 类;未安装时抛错并提示安装。"""
    try:
        from agents import Agent

        return Agent
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "未安装 openai-agents。请先执行 `pip install -r requirements.txt`。"
        ) from exc
