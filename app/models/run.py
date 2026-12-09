"""运行记录模型(v3:Web 内线程池执行,无独立队列字段)。

状态机:
  pending → running → done / failed
  任意 pending → cancelled
  running → cancel_requested=1 → 执行线程在环节之间优雅中止 → cancelled
"""

from __future__ import annotations

from app.extensions import db
from app.models.user import now

KINDS = ("pipeline", "agent", "query")
STATUSES = ("pending", "running", "done", "failed", "cancelled")

# 每个 kind 的预期环节数(用于计算进度条百分比)
EXPECTED_STAGES = {
    "pipeline": 5,
    "agent": 1,
    "query": 1,
}


class PipelineRun(db.Model):
    __tablename__ = "pipeline_runs"
    __table_args__ = (
        db.Index("idx_run_kind_status", "kind", "status"),
        db.Index("idx_run_owner_created", "owner_id", "created_at"),
    )

    id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    owner_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    dataset_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey("datasets.id", ondelete="SET NULL"),
        nullable=True,
    )
    kind = db.Column(db.String(16), nullable=False, default="pipeline")
    status = db.Column(db.String(16), nullable=False, default="pending")
    group_id = db.Column(db.String(64), unique=True, nullable=False)
    stage_name = db.Column(db.String(32), nullable=False, default="")
    provider = db.Column(db.String(32), nullable=False, default="aliyun")
    model = db.Column(db.String(64), nullable=False, default="")
    payload_json = db.Column(db.JSON, nullable=False, default=dict)
    stages_json = db.Column(db.JSON, nullable=False, default=list)
    answer = db.Column(db.Text, nullable=True)
    result_json = db.Column(db.JSON, nullable=False, default=dict)
    summary_path = db.Column(db.String(512), nullable=False, default="")
    error = db.Column(db.Text, nullable=True)
    total_elapsed = db.Column(db.Float, nullable=True)

    # 协作式取消标记:执行线程在环节边界检查
    cancel_requested = db.Column(db.Boolean, nullable=False, default=False)

    created_at = db.Column(db.DateTime, nullable=False, default=now)
    started_at = db.Column(db.DateTime, nullable=True)
    finished_at = db.Column(db.DateTime, nullable=True)

    @property
    def expected_stages(self) -> int:
        payload = self.payload_json or {}
        if self.kind == "pipeline":
            stages = payload.get("stages")
            if isinstance(stages, list) and stages:
                return len(stages)
            return EXPECTED_STAGES["pipeline"]
        return EXPECTED_STAGES.get(self.kind, 1)

    def progress(self) -> dict:
        stages = list(self.stages_json or [])
        total = max(1, self.expected_stages)
        done = len(stages)
        percent = 100 if self.status == "done" else min(99, int(done * 100 / total))
        return {"done": done, "total": total, "percent": percent}

    def to_dict(self, detail: bool = False) -> dict:
        data = {
            "id": self.id,
            "kind": self.kind,
            "status": self.status,
            "group_id": self.group_id,
            "dataset_id": self.dataset_id,
            "stage_name": self.stage_name,
            "model": self.model,
            "progress": self.progress(),
            "error": self.error,
            "total_elapsed": self.total_elapsed,
            "created_at": self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else "",
            "started_at": self.started_at.strftime("%Y-%m-%d %H:%M:%S") if self.started_at else "",
            "finished_at": self.finished_at.strftime("%Y-%m-%d %H:%M:%S") if self.finished_at else "",
        }
        if detail:
            data.update(
                {
                    "stages": list(self.stages_json or []),
                    "answer": self.answer or "",
                    "result": dict(self.result_json or {}),
                    "summary_path": self.summary_path,
                    "payload": dict(self.payload_json or {}),
                    "cancel_requested": bool(self.cancel_requested),
                }
            )
        return data
