"""数据集模型(v3:明细行全部入 MySQL,dataset_rows 为分析数据源)。

datasets      —— 元数据(名称/行列数/版本哈希等);
dataset_rows  —— 明细行,每行一条 JSON(列名 -> 值),按 row_index 稳定排序。
"""

from __future__ import annotations

from app.extensions import db
from app.models.user import now


class Dataset(db.Model):
    __tablename__ = "datasets"

    id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    owner_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = db.Column(db.String(128), nullable=False, default="")
    filename = db.Column(db.String(255), nullable=False, default="")
    storage_path = db.Column(db.String(512), nullable=False, default="")
    rows_count = db.Column(db.Integer, nullable=False, default=0)
    columns_json = db.Column(db.JSON, nullable=False, default=list)
    data_version = db.Column(db.String(40), nullable=False, default="")
    status = db.Column(db.String(16), nullable=False, default="ready")
    created_at = db.Column(db.DateTime, nullable=False, default=now)

    rows = db.relationship(
        "DatasetRow",
        backref="dataset",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "filename": self.filename,
            "rows": self.rows_count,
            "columns": list(self.columns_json or []),
            "data_version": self.data_version,
            "status": self.status,
            "created_at": self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else "",
        }


class DatasetRow(db.Model):
    __tablename__ = "dataset_rows"
    __table_args__ = (db.Index("idx_rows_dataset", "dataset_id", "row_index"),)

    id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    dataset_id = db.Column(
        db.BigInteger().with_variant(db.Integer, "sqlite"),
        db.ForeignKey("datasets.id", ondelete="CASCADE"),
        nullable=False,
    )
    row_index = db.Column(db.Integer, nullable=False)
    payload_json = db.Column(db.JSON, nullable=False, default=dict)
