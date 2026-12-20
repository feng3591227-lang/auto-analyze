"""Agent 4 —— 分析叙事(Data Analyst / Strategist)。

优化(B 项):把分析所需的「批量取数」(KPI / 各维度排名 / 两期对比 / 异常)
从 LLM 循环里挪出来,由编排层用代码一次性批量算好,交给 Agent 解读。
LLM 往返从 ~10 次降到 ~2 次;并把 md+html 双写合并为单次落盘。

最"像人"的一环:上游给了清洗后的数据和一堆图,
它负责回答"所以呢?" —— 把数字翻译成业务结论。
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from sales_agents._compat import agent_cls, raw
from sales_agents.tools import get_dataset, save_report


def _derive_periods() -> dict[str, str] | None:
    """按数据集最新月份推导「季环比」与「月同比」两期。"""
    df = get_dataset()
    date_col = None
    for candidate in ("order_date", "date", "日期", "订单日期"):
        if candidate in df.columns:
            date_col = candidate
            break
    if date_col is None:
        return None
    parsed = pd.to_datetime(df[date_col], errors="coerce").dropna()
    if parsed.empty:
        return None
    mx = parsed.max()
    y, m = mx.year, mx.month
    q = (m - 1) // 3 + 1
    last_q = f"{y}Q{q}"
    py, pq = (y, q - 1) if q > 1 else (y - 1, 4)
    prev_q = f"{py}Q{pq}"
    return {
        "last_q": last_q,
        "prev_q": prev_q,
        "last_month": f"{y}-{m:02d}",
        "same_month_ly": f"{y - 1}-{m:02d}",
    }


def precompute() -> str:
    """批量执行分析取数(不经过 LLM),返回可直接引用的数据摘要。"""
    group_summary = raw("group_summary")
    compare_periods = raw("compare_periods")
    detect_anomalies = raw("detect_anomalies")
    compute_kpis = raw("compute_kpis")

    sections: list[str] = []
    try:
        sections.append("### 核心 KPI\n\n" + compute_kpis())
    except Exception as exc:  # noqa: BLE001
        sections.append(f"### 核心 KPI\n\n(失败: {type(exc).__name__})")

    for dim in ("region", "category", "channel"):
        try:
            sections.append(
                f"### {dim} 营收排名\n\n{group_summary(by=dim, metric='revenue', top_n=10)}"
            )
        except Exception as exc:  # noqa: BLE001
            sections.append(f"### {dim}\n\n(失败: {type(exc).__name__})")

    periods = _derive_periods()
    if periods:
        try:
            sections.append(
                "### 季环比(最近季度 vs 上一季度)\n\n"
                + compare_periods(
                    date_col="date",
                    metric="revenue",
                    period_a=periods["prev_q"],
                    period_b=periods["last_q"],
                )
            )
        except Exception as exc:  # noqa: BLE001
            sections.append(f"### 季环比\n\n(失败: {type(exc).__name__})")
        try:
            sections.append(
                "### 月同比(最近月 vs 去年同期)\n\n"
                + compare_periods(
                    date_col="date",
                    metric="revenue",
                    period_a=periods["same_month_ly"],
                    period_b=periods["last_month"],
                )
            )
        except Exception as exc:  # noqa: BLE001
            sections.append(f"### 月同比\n\n(失败: {type(exc).__name__})")

    try:
        sections.append("### 异常月份\n\n" + detect_anomalies(date_col="date", metric="revenue"))
    except Exception as exc:  # noqa: BLE001
        sections.append(f"### 异常月份\n\n(失败: {type(exc).__name__})")

    return "以下数据已由系统批量算好,请直接引用,无需再调用取数工具:\n\n" + "\n\n".join(sections)


INSTRUCTIONS = """你是资深销售数据分析师,直接向销售副总裁汇报。

你会收到上游同事的成果(数据审查、清洗结果、图表清单),
以及系统预先批量算好的分析数据(核心KPI、各维度排名、季环比、月同比、异常月份)。
请基于这些真实数字完成分析,不要重复计算、也不要调用取数工具。

输出要求(中文 Markdown,面向管理者,控制在 800 字内):
- **执行摘要**:3 条以内最重要结论,每条一句话
- **业绩表现**:核心 KPI 及其同比/环比变化(必须引用已给出的真实数字)
- **增长与下滑归因**:哪个区域/品类/渠道贡献了主要变化,给出可验证的下钻依据
- **异常与风险**:异常月份及可能原因
- **行动建议**:3 条可执行建议,每条注明预期影响

硬性约束:
- 每一个数字都必须来自已给出的数据,禁止估算或编造。
- 数据不足时明确写"数据不足,无法判断",不要硬编结论。
- 只在最后调用一次 save_report(content=<Markdown 报告>, filename="analysis", fmt="md") 落盘。
- 最后严格输出 JSON 输出协议对象(不要 Markdown 包裹)。
"""


def build(model: Any) -> Any:
    Agent = agent_cls()
    return Agent(
        name="Data Analyst",
        instructions=INSTRUCTIONS,
        model=model,
        tools=[save_report],
    )
