"""任务执行器(v3:Web 进程内线程池)。

- POST /api/runs 入队后立即提交线程池执行,HTTP 毫秒级返回;
- 并发上限 RUN_MAX_CONCURRENCY(默认 2),超出的任务在线程池中等待(状态保持 pending);
- 前端仍通过 GET /api/runs/<id> 轮询进度,接口语义与 v2 完全一致;
- 取消:执行线程在环节边界检查 cancel_requested,优雅中止;
- 服务重启会中断在跑任务,启动时统一把残留 pending/running 标记为 failed。
"""

from __future__ import annotations

import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from app.extensions import db
from app.models import PipelineRun
from app.models.user import now
from config import settings

ARTIFACT_DIRS = ("charts", "reports", "cleaned")


def log(message: str) -> None:
    print(f"[runner {datetime.now():%H:%M:%S}] {message}", flush=True)


def snapshot_artifacts() -> set[str]:
    """记录 output/ 下产物快照(相对路径),用于运行前后 diff 出本次产物。"""
    files: set[str] = set()
    for kind in ARTIFACT_DIRS:
        base = settings.output_dir / kind
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if path.is_file():
                files.add(str(path.relative_to(settings.output_dir)).replace("\\", "/"))
    return files


def _cancel_requested(run_id: int) -> bool:
    try:
        flag = (
            db.session.query(PipelineRun.cancel_requested)
            .filter(PipelineRun.id == run_id)
            .scalar()
        )
        return bool(flag)
    except Exception:  # noqa: BLE001 - 读取消标记失败不应中断任务
        return False


def _execute(run: PipelineRun) -> None:
    """执行一条任务,进度/结果直接写回 pipeline_runs。"""
    from data_layer import load_dataset_frame

    payload = dict(run.payload_json or {})
    model = run.model or settings.default_model
    run_id = run.id

    if run.dataset_id is None:
        raise RuntimeError("任务缺少数据集")
    try:
        frame = load_dataset_frame(run.dataset_id)
    except LookupError as exc:
        raise RuntimeError("数据集不存在或已被删除") from exc
    if frame.empty:
        raise RuntimeError("数据集没有可用明细行")

    if run.kind == "pipeline":
        from sales_agents.llm_factory import PIPELINE_ORDER
        from sales_agents.orchestrator import iter_pipeline

        stages = tuple(payload.get("stages") or PIPELINE_ORDER)
        records: list[dict] = []
        pipeline_result = None
        for stage, current in iter_pipeline(
            lmodel=model,
            dataset=frame,
            stages=stages,
            cancel_check=lambda: _cancel_requested(run_id),
        ):
            records.append(stage.to_record())
            run.stages_json = records
            run.stage_name = stage.name
            db.session.commit()
            pipeline_result = current

        run.stage_name = ""
        run.status = "done"
        run.finished_at = now()
        if pipeline_result is not None:
            run.total_elapsed = pipeline_result.total_elapsed
            run.answer = pipeline_result.analysis
            run.summary_path = pipeline_result.summary_path
            run.result_json = {
                "group_id": pipeline_result.group_id,
                "model": pipeline_result.model,
                "stages": [stage.to_record() for stage in pipeline_result.stages],
            }
        db.session.commit()
        return

    # agent / query:单 Agent 调用
    from sales_agents.llm_factory import AGENT_REGISTRY
    from sales_agents.orchestrator import run_single

    if run.kind == "agent":
        agent_name = payload.get("stage_name") or "data_reviewer"
        question = (payload.get("question") or "").strip() or "请开始你的工作。"
        history = None
    else:  # query
        agent_name = "conversational"
        question = payload.get("question") or ""
        history = payload.get("history") or None

    started = time.perf_counter()
    answer, new_history = run_single(
        agent_name, question, lmodel=model, history=history, dataset=frame
    )
    elapsed = round(time.perf_counter() - started, 1)

    label = AGENT_REGISTRY.get(agent_name, {}).get("label", agent_name)
    run.stages_json = [
        {"name": agent_name, "label": label, "ok": True, "elapsed": elapsed, "error": ""}
    ]
    run.answer = answer
    run.result_json = {"history": new_history, "stage_name": agent_name}
    run.total_elapsed = elapsed
    run.status = "done"
    run.finished_at = now()
    db.session.commit()


def execute_run(app, run_id: int) -> None:
    """单条任务全生命周期:状态置 running -> 执行 -> 成功/失败/取消 -> 产物归档。"""
    with app.app_context():
        run = db.session.get(PipelineRun, run_id)
        if run is None or run.status != "pending":
            return  # 排队期间被取消,或已被处理

        run.status = "running"
        run.started_at = now()
        db.session.commit()

        before = snapshot_artifacts()
        try:
            _execute(run)
            log(f"run #{run_id} 完成")
        except Exception as exc:  # noqa: BLE001 - 全量兜底
            from sales_agents.orchestrator import PipelineCancelled

            db.session.rollback()
            run = db.session.get(PipelineRun, run_id)
            if run is None:
                return
            if isinstance(exc, PipelineCancelled):
                run.status = "cancelled"
                run.finished_at = now()
                db.session.commit()
                log(f"run #{run_id} 已取消")
            else:
                detail = "".join(traceback.format_exception_only(type(exc), exc)).strip()
                run.status = "failed"
                run.error = detail[:2000]
                run.finished_at = now()
                db.session.commit()
                log(f"run #{run_id} 失败:{detail[:160]}")
        finally:
            # 归档本次运行新产生的文件(供前端画廊/下载)
            try:
                new_files = sorted(snapshot_artifacts() - before)
                run = db.session.get(PipelineRun, run_id)
                if run is not None and new_files:
                    result = dict(run.result_json or {})
                    artifacts = set(result.get("artifacts") or [])
                    artifacts.update(new_files)
                    result["artifacts"] = sorted(artifacts)
                    run.result_json = result
                    db.session.commit()
            except Exception:  # noqa: BLE001
                db.session.rollback()


def init_executor(app) -> ThreadPoolExecutor:
    executor = ThreadPoolExecutor(
        max_workers=settings.run_max_concurrency, thread_name_prefix="run"
    )
    app.extensions["run_executor"] = executor
    return executor


def submit_run(app, run_id: int) -> bool:
    executor: ThreadPoolExecutor | None = app.extensions.get("run_executor")
    if executor is None:
        return False
    executor.submit(execute_run, app, run_id)
    return True


def cleanup_stale_runs(app) -> int:
    """服务重启后,把上一个进程遗留的 pending/running 任务标记为 failed。"""
    try:
        with app.app_context():
            stale = (
                db.session.query(PipelineRun)
                .filter(PipelineRun.status.in_(("pending", "running")))
                .all()
            )
            stamp = now()
            for run in stale:
                run.status = "failed"
                run.error = "服务重启,任务中断(进程内执行模式不支持跨进程恢复)"
                run.finished_at = stamp
            if stale:
                db.session.commit()
            return len(stale)
    except Exception:  # noqa: BLE001 - 数据库未就绪时不影响启动
        try:
            db.session.rollback()
        except Exception:  # noqa: BLE001
            pass
        return 0
