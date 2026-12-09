"""上传存储(v3:明细行入 MySQL)。

流程:接收上传文件 -> 落一份原始文件备份(output/uploads)-> pandas 解析
-> 明细行批量写入 dataset_rows(每批 1000 行)-> 返回元数据。

分析/预览一律从 dataset_rows 读取(见 data_layer.load_dataset_frame),
原始文件仅作审计备份。
"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pandas as pd
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from app.extensions import db
from config import settings
from data_layer import (
    DATA_VERSION,
    RECORD_ID,
    SOURCE_VERSION,
    data_version_of,
    frame_to_payloads,
    read_frame,
)


def _save_raw(file: FileStorage, suffix: str) -> Path:
    settings.ensure_dirs()
    target = settings.uploads_dir / f"{uuid4().hex}{suffix}"
    file.save(target)
    return target


def parse_upload(file: FileStorage) -> tuple[pd.DataFrame, Path]:
    """校验并解析上传文件,返回 (DataFrame, 原始文件备份路径)。"""
    filename = secure_filename(file.filename or "") or "dataset.csv"
    suffix = Path(filename).suffix.lower()
    if suffix not in settings.allowed_extensions:
        raise ValueError(f"不支持的文件类型 {suffix},仅支持 {list(settings.allowed_extensions)}")

    raw_path = _save_raw(file, suffix)
    try:
        frame = read_frame(raw_path)
    except Exception as exc:  # noqa: BLE001
        raw_path.unlink(missing_ok=True)
        raise ValueError(f"文件解析失败:{exc}") from exc
    if frame.empty:
        raw_path.unlink(missing_ok=True)
        raise ValueError("文件中没有数据行")
    frame.columns = [str(col).strip() for col in frame.columns]
    return frame, raw_path


def insert_rows(dataset_id: int, frame: pd.DataFrame, batch_size: int = 1000) -> int:
    """把 DataFrame 明细行分批写入 dataset_rows,返回行数。"""
    from app.models import DatasetRow

    payloads = frame_to_payloads(frame)
    total = len(payloads)
    for start in range(0, total, batch_size):
        chunk = payloads[start : start + batch_size]
        db.session.bulk_insert_mappings(
            DatasetRow,
            [
                {"dataset_id": dataset_id, "row_index": start + offset, "payload_json": payload}
                for offset, payload in enumerate(chunk)
            ],
        )
        db.session.flush()
    return total


def preview_frame(frame: pd.DataFrame, limit: int = 50) -> dict:
    """字段画像 + 前 N 行(与 v2 前端响应结构保持一致)。"""
    view = frame.drop(columns=[RECORD_ID, DATA_VERSION, SOURCE_VERSION], errors="ignore")
    head = view.head(limit).copy()
    head = head.astype(object).where(pd.notna(head), None)
    preview_rows = head.to_dict(orient="records")
    for row in preview_rows:
        for key, value in row.items():
            if isinstance(value, pd.Timestamp):
                row[key] = value.isoformat()

    columns = []
    for name in view.columns:
        series = view[name]
        columns.append(
            {
                "name": str(name),
                "dtype": str(series.dtype),
                "missing": int(series.isna().sum()),
                "unique": int(series.nunique(dropna=True)),
            }
        )
    return {
        "rows": int(len(view)),
        "columns_count": int(len(view.columns)),
        "columns": columns,
        "preview_rows": preview_rows,
        "preview_limit": limit,
    }


def load_preview(dataset_id: int, limit: int = 50) -> dict:
    """从 MySQL 还原数据并生成预览。"""
    from data_layer import load_dataset_frame

    return preview_frame(load_dataset_frame(dataset_id), limit=limit)


def dataset_version(frame: pd.DataFrame) -> str:
    return data_version_of(frame)
