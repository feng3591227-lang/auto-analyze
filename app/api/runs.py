"""运行 API:发起流水线/单 Agent/对话查询,查询历史与进度,取消任务。

v3:不再有独立 worker —— 创建成功后立即提交 Web 进程内线程池执行
(见 app/runner.py),HTTP 毫秒级返回;前端轮询同一套进度接口。
"""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from flask import Blueprint, request
from flask_jwt_extended import jwt_required

from app.api.helpers import current_user, fail, ok, owned_or_404
from app.extensions import db
from app.models import Dataset, PipelineRun
from app.models.run import KINDS
from app.models.user import now
from config import settings

bp = Blueprint("runs", __name__, url_prefix="/api/runs")

# 允许单跑的 Agent(编排型与对话型不通过 kind=agent 触发)
ALLOWED_AGENTS = ("data_reviewer", "data_cleaner", "visualizer", "data_analyst", "forecaster")


@bp.post("")
@jwt_required()
def create_run():
    user = current_user()
    data = request.get_json(silent=True) or {}

    kind = (data.get("kind") or "pipeline").strip()
    if kind not in KINDS:
        return fail(f"kind 必须是 {list(KINDS)} 之一")

    dataset_id = data.get("dataset_id")
    if dataset_id in (None, ""):
        return fail("必须指定 dataset_id")
    try:
        dataset = owned_or_404(Dataset, int(dataset_id), user.id)
    except (TypeError, ValueError):
        return fail("dataset_id 必须是整数")

    model = (data.get("model") or settings.default_model).strip()[:64]
    payload: dict = {}
    stage_name = ""

    if kind == "pipeline":
        from sales_agents.llm_factory import PIPELINE_ORDER

        stages = data.get("stages")
        if stages is None:
            stages = list(PIPELINE_ORDER)
        if not isinstance(stages, list) or not stages:
            return fail("stages 必须是非空数组")
        unknown = [item for item in stages if item not in PIPELINE_ORDER]
        if unknown:
            return fail(f"未知环节:{unknown},可选:{list(PIPELINE_ORDER)}")
        payload = {"stages": stages}
    elif kind == "agent":
        stage_name = (data.get("stage_name") or "").strip()
        if stage_name not in ALLOWED_AGENTS:
            return fail(f"stage_name 必须是 {list(ALLOWED_AGENTS)} 之一")
        payload = {
            "stage_name": stage_name,
            "question": (data.get("question") or "").strip(),
        }
    else:  # query
        question = (data.get("question") or "").strip()
        if not question:
            return fail("question 不能为空")
        payload = {"question": question, "history": data.get("history") or []}

    run = PipelineRun(
        owner_id=user.id,
        dataset_id=dataset.id,
        kind=kind,
        status="pending",
        group_id=f"sales-{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:6]}",
        stage_name=stage_name,
        provider="aliyun",
        model=model,
        payload_json=payload,
        stages_json=[],
        result_json={},
    )
    db.session.add(run)
    db.session.commit()

    from flask import current_app

    from app.runner import submit_run

    if current_app.config.get("RUN_EXECUTOR_ENABLED", True):
        submit_run(current_app._get_current_object(), run.id)

    return ok({"run": run.to_dict(detail=True)}, 201)


@bp.get("")
@jwt_required()
def list_runs():
    user = current_user()
    page = max(1, request.args.get("page", type=int, default=1))
    page_size = min(100, max(1, request.args.get("page_size", type=int, default=20)))

    query = db.session.query(PipelineRun).filter(PipelineRun.owner_id == user.id)
    kind = (request.args.get("kind") or "").strip()
    status = (request.args.get("status") or "").strip()
    if kind in KINDS:
        query = query.filter(PipelineRun.kind == kind)
    if status:
        query = query.filter(PipelineRun.status == status)

    total = query.count()
    rows = (
        query.order_by(PipelineRun.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return ok({"items": [row.to_dict() for row in rows], "total": total, "page": page, "page_size": page_size})


@bp.get("/<int:run_id>")
@jwt_required()
def run_detail(run_id: int):
    user = current_user()
    run = owned_or_404(PipelineRun, run_id, user.id)
    data = run.to_dict(detail=True)
    if run.dataset_id:
        dataset = db.session.get(Dataset, run.dataset_id)
        data["dataset"] = dataset.to_dict() if dataset else None
    return ok({"run": data})


@bp.post("/<int:run_id>/cancel")
@jwt_required()
def cancel_run(run_id: int):
    user = current_user()
    run = owned_or_404(PipelineRun, run_id, user.id)

    if run.status == "pending":
        run.status = "cancelled"
        run.finished_at = now()
        db.session.commit()
    elif run.status == "running":
        # 协作式取消:worker 在环节之间检查该标记后优雅中止
        run.cancel_requested = True
        db.session.commit()
    elif run.status in {"done", "failed", "cancelled"}:
        return fail("该任务已结束,无法取消", 409)
    return ok({"run": run.to_dict(detail=True)})
