"""元数据 API:Agent 注册表与可用模型。"""

from __future__ import annotations

from flask import Blueprint
from flask_jwt_extended import jwt_required

from app.api.helpers import ok
from config import settings

bp = Blueprint("meta", __name__, url_prefix="/api/meta")

# 百炼常用模型(仅作前端下拉候选,实际以账号开通为准)
MODEL_CANDIDATES = ("qwen-plus", "qwen-max", "qwen-turbo", "qwen-flash", "qwen-long")


@bp.get("/agents")
@jwt_required()
def agents():
    from sales_agents.llm_factory import PIPELINE_ORDER, list_agents

    return ok({"agents": list_agents(), "pipeline_order": list(PIPELINE_ORDER)})


@bp.get("/models")
@jwt_required()
def models():
    candidates = list(MODEL_CANDIDATES)
    if settings.default_model not in candidates:
        candidates.insert(0, settings.default_model)
    return ok(
        {
            "provider": "aliyun",
            "default_model": settings.default_model,
            "models": candidates,
        }
    )
