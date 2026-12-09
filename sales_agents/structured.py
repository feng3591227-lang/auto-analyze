"""Agent 输出协议与最终报告渲染。"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class AgentOutput:
    stage: str = ""
    summary: str = ""
    findings: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    risks: list[str] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)
    artifacts: list[str] = field(default_factory=list)
    raw: str = ""

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2, default=str)


def parse_agent_output(stage: str, value: Any) -> AgentOutput:
    text = str(value).strip()
    candidate = text
    if "```" in candidate:
        candidate = candidate.replace("```json", "").replace("```", "").strip()
    try:
        data = json.loads(candidate)
        if isinstance(data, dict):
            return AgentOutput(
                stage=str(data.get("stage", stage)),
                summary=str(data.get("summary", "")),
                findings=[str(item) for item in data.get("findings", [])],
                metrics=dict(data.get("metrics", {})),
                risks=[str(item) for item in data.get("risks", [])],
                recommendations=[str(item) for item in data.get("recommendations", [])],
                artifacts=[str(item) for item in data.get("artifacts", [])],
                raw=text,
            )
    except (json.JSONDecodeError, TypeError, ValueError):
        pass
    return AgentOutput(stage=stage, summary=text, raw=text)


def render_markdown(outputs: list[AgentOutput], group_id: str, model: str) -> str:
    lines = [
        "# 销售数据分析流水线报告",
        "",
        f"- 流水线 ID: `{group_id}`",
        f"- 模型: `{model}`",
        "- 输出协议: `AgentOutput/v1`",
        "",
    ]
    for output in outputs:
        lines.extend([f"## {output.stage or '分析环节'}", ""])
        if output.summary:
            lines.extend([output.summary, ""])
        for title, items in (("发现", output.findings), ("风险", output.risks), ("建议", output.recommendations)):
            if items:
                lines.extend([f"### {title}", ""])
                lines.extend(f"- {item}" for item in items)
                lines.append("")
        if output.metrics:
            lines.extend(["### 指标", "", "| 指标 | 值 |", "| --- | --- |"])
            lines.extend(f"| {key} | {value} |" for key, value in output.metrics.items())
            lines.append("")
        if output.artifacts:
            lines.extend(["### 产物", ""])
            lines.extend(f"- `{item}`" for item in output.artifacts)
            lines.append("")
    return "\n".join(lines)
