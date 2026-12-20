"""编排层 —— 确定性流水线。

核心设计(与原项目的两个关键工程决策一致):

1. **隔离上下文**:每个 Agent 都只拿到"自己的任务 + 上游的精简产物",
   而不是把整条对话历史堆给它,防止 token 随环节数线性膨胀。
2. **环节级容错**:单环节失败不炸整条流水线;支持超时、重试、协作式取消。

对外主入口:
    run_pipeline(provider, model)   —— 跑完整流水线
    run_single(name, prompt)        —— 跑单个 Agent / 交互式提问
"""

from __future__ import annotations

import asyncio
import contextvars
import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from dataclasses import asdict, dataclass, field
from datetime import datetime
from threading import BoundedSemaphore
from typing import Any, Callable

import pandas as pd

from config import settings
from sales_agents import tools as tool_mod
from sales_agents.llm_factory import AGENT_REGISTRY, PIPELINE_ORDER, build_agent, resolve
from sales_agents.structured import AgentOutput, parse_agent_output, render_markdown

_AGENT_LIMIT = BoundedSemaphore(max(1, settings.agent_max_concurrency))

# 每个环节接收上游产物时的截断上限(字符),防止上下文膨胀
UPSTREAM_CLIP = 4000

StageCallback = Callable[[str, str], None]
CancelCheck = Callable[[], bool]


class PipelineCancelled(RuntimeError):
    """用户取消或 worker 停机时抛出,由任务层捕获并落库为 cancelled。"""


@dataclass
class StageResult:
    name: str
    label: str
    output: str = ""
    structured: AgentOutput | None = None
    elapsed: float = 0.0
    ok: bool = True
    error: str = ""

    def to_record(self) -> dict:
        return {
            "name": self.name,
            "label": self.label,
            "ok": self.ok,
            "elapsed": self.elapsed,
            "error": self.error,
        }


@dataclass
class PipelineResult:
    group_id: str
    model: str
    stages: list[StageResult] = field(default_factory=list)
    started_at: str = ""
    finished_at: str = ""
    summary_path: str = ""

    @property
    def analysis(self) -> str:
        """取"分析叙事"环节的产出作为主报告。"""
        for stage in self.stages:
            if stage.name == "data_analyst" and stage.ok:
                return stage.output
        return ""

    @property
    def total_elapsed(self) -> float:
        return round(sum(s.elapsed for s in self.stages), 1)

    def to_markdown(self) -> str:
        lines = [
            "# 销售数据分析流水线报告",
            "",
            f"- 流水线 ID:`{self.group_id}`",
            f"- 模型:`{self.model}`",
            f"- 开始:{self.started_at} ｜ 结束:{self.finished_at} ｜ 总耗时:{self.total_elapsed}s",
            "",
            "## 环节概览",
            "",
            "| 环节 | 状态 | 耗时(s) |",
            "| --- | --- | --- |",
        ]
        for stage in self.stages:
            status = "成功" if stage.ok else f"失败:{stage.error[:40]}"
            lines.append(f"| {stage.label} | {status} | {stage.elapsed} |")
        lines.append("")
        outputs = [
            stage.structured or parse_agent_output(stage.label, stage.output)
            for stage in self.stages
            if stage.ok
        ]
        return render_markdown(outputs, self.group_id, self.model)


# --------------------------------------------------------------------------- #
# 单环节执行
# --------------------------------------------------------------------------- #


def _clip(text: str, limit: int = UPSTREAM_CLIP) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n...(已截断,原长 {len(text)} 字符)"


def _ensure_event_loop() -> asyncio.AbstractEventLoop:
    """同步 SDK 调用可能运行在没有默认事件循环的工作线程。"""
    try:
        return asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        return loop


def _run_result_once(agent: Any, payload: Any, include_sensitive: bool) -> Any:
    from agents import Runner, RunConfig

    def invoke() -> Any:
        with _AGENT_LIMIT:
            _ensure_event_loop()
            try:
                config = RunConfig(
                    trace_include_sensitive_data=include_sensitive,
                    tracing_disabled=True,  # 百炼端点无 OpenAI tracing
                )
            except TypeError:  # 旧版 SDK 没有该字段
                config = RunConfig(trace_include_sensitive_data=include_sensitive)
            return Runner.run_sync(agent, payload, run_config=config)

    # 把当前上下文(含 ContextVar 里的数据集)复制到工作线程
    ctx = contextvars.copy_context()
    pool = ThreadPoolExecutor(max_workers=1)
    future = pool.submit(ctx.run, invoke)
    try:
        return future.result(timeout=settings.agent_timeout_seconds)
    except FutureTimeout as exc:
        future.cancel()
        raise TimeoutError(f"Agent 执行超过 {settings.agent_timeout_seconds}s") from exc
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def _run_agent_once(agent: Any, prompt: str, include_sensitive: bool) -> str:
    result = _run_result_once(agent, prompt, include_sensitive)
    return str(getattr(result, "final_output", result))


def _run_with_retry(agent: Any, prompt: str, include_sensitive: bool) -> str:
    attempts = max(0, settings.agent_max_retries) + 1
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            return _run_agent_once(agent, prompt, include_sensitive)
        except Exception as exc:  # noqa: BLE001 - 重试后交给阶段级错误处理
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(settings.agent_retry_backoff_seconds * (2**attempt))
    assert last_error is not None
    raise last_error


def _run_result_with_retry(agent: Any, payload: Any, include_sensitive: bool) -> Any:
    attempts = max(0, settings.agent_max_retries) + 1
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            return _run_result_once(agent, payload, include_sensitive)
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(settings.agent_retry_backoff_seconds * (2**attempt))
    assert last_error is not None
    raise last_error


def run_stage(
    name: str,
    model: Any,
    upstream: str,
    provider: str | None = None,
    lmodel: str | None = None,
    include_sensitive: bool = False,
) -> StageResult:
    """跑一个环节。上下文隔离:只把上游产物喂进来,不带历史。"""
    meta = AGENT_REGISTRY[name]
    prompt = upstream.strip() or "请开始你的工作。"
    started = time.perf_counter()
    try:
        agent = build_agent(name, provider, lmodel)
        output = _run_with_retry(agent, prompt, include_sensitive)
        structured = parse_agent_output(meta["label"], output)
        return StageResult(
            name=name,
            label=meta["label"],
            output=structured.to_json(),
            structured=structured,
            elapsed=round(time.perf_counter() - started, 1),
            ok=True,
        )
    except Exception as exc:  # noqa: BLE001 - 单环节失败不应炸掉整条流水线
        return StageResult(
            name=name,
            label=meta["label"],
            output="",
            elapsed=round(time.perf_counter() - started, 1),
            ok=False,
            error=f"{type(exc).__name__}: {exc}",
        )


# --------------------------------------------------------------------------- #
# 完整流水线
# --------------------------------------------------------------------------- #


def iter_pipeline(
    provider: str | None = None,
    lmodel: str | None = None,
    dataset: pd.DataFrame | None = None,
    stages: tuple[str, ...] = PIPELINE_ORDER,
    cancel_check: CancelCheck | None = None,
) -> Any:
    """流水线的生成器版本,每完成一个环节 yield 一次当前进度。

    yield 的内容:(已完成的 StageResult, 累计的 PipelineResult)
    """
    resolved = resolve(lmodel)
    group_id = f"sales-{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}"

    if dataset is not None:
        base_df, source = dataset, "用户上传"
    else:
        from data_layer import get_repository

        repo = get_repository()
        base_df, source = repo.load(), repo.describe()

    result = PipelineResult(
        group_id=group_id,
        model=str(resolved),
        started_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    )

    # A/B 优化:把确定性取数/绘图从 LLM 循环里挪到编排层批量执行
    from sales_agents import data_analyst as _analyst_mod
    from sales_agents import visualizer as _viz_mod

    precompute_map = {
        "visualizer": _viz_mod.precompute,
        "data_analyst": _analyst_mod.precompute,
    }

    upstream = "请开始你的工作。"
    for name in stages:
        # 每个环节开始前重新绑定数据集(生成器 next() 可能切换 Context)
        tool_mod.set_dataset(base_df, source)
        # 协作式取消:环节边界是安全的终止点
        if cancel_check is not None and cancel_check():
            raise PipelineCancelled("任务已被取消")

        label = AGENT_REGISTRY[name]["label"]
        stage_prompt = upstream
        builder = precompute_map.get(name)
        if builder is not None:
            try:
                digest = builder()
                stage_prompt = (
                    f"{upstream}\n\n"
                    f"【系统已自动生成的数据(直接引用,无需再调用取数/绘图工具)】\n{digest}"
                )
            except Exception as exc:  # noqa: BLE001 - 预计算失败则退回让 Agent 尽力完成
                stage_prompt = f"{upstream}\n\n(注:系统预计算失败:{type(exc).__name__}: {exc})"
        stage = run_stage(
            name,
            resolved,
            stage_prompt,
            provider=provider,
            lmodel=lmodel,
            include_sensitive=False,
        )
        result.stages.append(stage)
        upstream = (
            f"以下是上游同事「{label}」的产物,请在此基础上继续你的工作:\n\n"
            f"{_clip(stage.output)}"
            if stage.ok
            else f"上游「{label}」执行失败({stage.error[:80]}),"
            f"请基于现有信息尽力完成你的工作。"
        )
        yield stage, result

    result.finished_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    settings.ensure_dirs()
    summary_path = settings.reports_dir / f"pipeline_{group_id}.md"
    summary_path.write_text(result.to_markdown(), encoding="utf-8")
    result.summary_path = str(summary_path)

def run_pipeline(
    provider: str | None = None,
    lmodel: str | None = None,
    dataset: pd.DataFrame | None = None,
    stages: tuple[str, ...] = PIPELINE_ORDER,
    on_stage: StageCallback | None = None,
) -> PipelineResult:
    """顺序执行流水线(阻塞式封装)。"""
    result: PipelineResult | None = None
    for stage, current in iter_pipeline(provider, lmodel, dataset, stages):
        result = current
        if on_stage and stage.name:
            on_stage(
                "done" if stage.ok else "error",
                f"[{stage.label}] {'完成' if stage.ok else '失败'} · {stage.elapsed}s"
                + ("" if stage.ok else f" · {stage.error[:60]}"),
            )
    assert result is not None
    return result


# --------------------------------------------------------------------------- #
# 单 Agent / 交互式
# --------------------------------------------------------------------------- #


def run_single(
    name: str,
    prompt: str,
    provider: str | None = None,
    lmodel: str | None = None,
    history: list[Any] | None = None,
    dataset: pd.DataFrame | None = None,
) -> tuple[str, list[Any]]:
    """跑单个 Agent。返回 (回答 JSON 文本, 新的会话历史)。

    交互式问答需要保留历史:把上一轮返回的 history 再传回来即可延续上下文。
    """
    if dataset is not None:
        tool_mod.set_dataset(dataset, source="用户上传")

    agent = build_agent(name, provider, lmodel)
    payload: Any = prompt
    if history:
        payload = history + [{"role": "user", "content": prompt}]
    result = _run_result_with_retry(agent, payload, False)
    new_history = result.to_input_list() if hasattr(result, "to_input_list") else []
    structured = parse_agent_output(
        AGENT_REGISTRY[name]["label"], getattr(result, "final_output", result)
    )
    return structured.to_json(), new_history


def pipeline_to_json(result: PipelineResult) -> str:
    """给前端 / 日志用的结构化输出。"""
    return json.dumps(
        {
            "group_id": result.group_id,
            "model": result.model,
            "total_elapsed": result.total_elapsed,
            "stages": [asdict(stage) for stage in result.stages],
        },
        ensure_ascii=False,
        indent=2,
    )
