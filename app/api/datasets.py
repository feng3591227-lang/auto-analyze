"""数据集 API(v3:上传后明细行入库 MySQL)。"""

from __future__ import annotations

from pathlib import Path

from flask import Blueprint, request
from flask_jwt_extended import jwt_required
from sqlalchemy import func

from app.api.helpers import current_user, fail, ok, owned_or_404
from app.extensions import db
from app.models import Dataset, DatasetRow
from app.storage import insert_rows, load_preview, parse_upload, preview_frame

bp = Blueprint("datasets", __name__, url_prefix="/api/datasets")


@bp.post("")
@jwt_required()
def upload():
    user = current_user()
    file = request.files.get("file")
    if file is None or not file.filename:
        return fail("缺少上传文件(字段名 file)")

    try:
        frame, raw_path = parse_upload(file)
    except ValueError as exc:
        return fail(str(exc))

    from data_layer import data_version_of

    name = (request.form.get("name") or Path(file.filename).stem or "dataset")[:128]
    dataset = Dataset(
        owner_id=user.id,
        name=name,
        filename=(file.filename or "")[:255],
        storage_path=str(raw_path),
        rows_count=int(len(frame)),
        columns_json=[str(col) for col in frame.columns],
        data_version=data_version_of(frame),
        status="ready",
    )
    db.session.add(dataset)
    db.session.commit()

    try:
        insert_rows(dataset.id, frame)
        db.session.commit()
    except Exception:  # noqa: BLE001 - 入库失败回滚,避免留下空数据集
        db.session.rollback()
        db.session.delete(dataset)
        db.session.commit()
        raw_path.unlink(missing_ok=True)
        return fail("明细行入库失败,请检查数据格式后重试", 500)

    profile = preview_frame(frame, limit=5)
    return ok(
        {
            "dataset": dataset.to_dict(),
            "profile": {
                "columns": profile["columns"],
                "preview_rows": profile["preview_rows"],
                "preview_limit": profile["preview_limit"],
            },
        },
        201,
    )


@bp.get("")
@jwt_required()
def list_datasets():
    user = current_user()
    rows = (
        db.session.query(Dataset)
        .filter(Dataset.owner_id == user.id)
        .order_by(Dataset.created_at.desc())
        .limit(200)
        .all()
    )
    return ok({"items": [row.to_dict() for row in rows]})


@bp.get("/<int:dataset_id>/preview")
@jwt_required()
def preview(dataset_id: int):
    user = current_user()
    dataset = owned_or_404(Dataset, dataset_id, user.id)
    try:
        data = load_preview(dataset_id, limit=50)
    except LookupError as exc:
        return fail(str(exc), 404)
    data["dataset"] = dataset.to_dict()
    return ok(data)


@bp.get("/<int:dataset_id>/rows")
@jwt_required()
def rows_page(dataset_id: int):
    """明细行分页读取(大数据量浏览用)。"""
    user = current_user()
    owned_or_404(Dataset, dataset_id, user.id)
    page = max(1, request.args.get("page", type=int, default=1))
    page_size = min(200, max(1, request.args.get("page_size", type=int, default=50)))
    query = db.session.query(DatasetRow).filter(DatasetRow.dataset_id == dataset_id)
    total = query.with_entities(func.count(DatasetRow.id)).scalar() or 0
    rows = (
        query.order_by(DatasetRow.row_index)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return ok(
        {
            "items": [{"row_index": row.row_index, "payload": row.payload_json} for row in rows],
            "total": int(total),
            "page": page,
            "page_size": page_size,
        }
    )
