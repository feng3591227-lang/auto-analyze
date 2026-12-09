"""数据访问层(v3:明细行存 MySQL dataset_rows 表)。

对外统一接口:
  - load_dataset_frame(dataset_id) —— 从 MySQL 还原分析用 DataFrame(Web/执行器共用);
  - frame_to_payloads / rows_to_frame —— DataFrame 与行 payload 的编解码;
  - Repository 抽象保留文件型实现,供命令行示例与测试直接读 CSV。

所有 Agent 只拿到 DataFrame,不关心数据存在哪 —— 换存储方式不影响 Agent 代码。
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
from typing import Any, Iterable, Sequence

import pandas as pd

from config import settings


RECORD_ID = "record_id"
DATA_VERSION = "data_version"
SOURCE_VERSION = "source_version"


def _content_version(df: pd.DataFrame) -> str:
    payload = df.drop(columns=[RECORD_ID, DATA_VERSION, SOURCE_VERSION], errors="ignore")
    csv = payload.to_csv(index=False, date_format="%Y-%m-%dT%H:%M:%S").encode("utf-8")
    return "v1-" + sha256(csv).hexdigest()[:16]


def data_version_of(df: pd.DataFrame) -> str:
    """内容哈希版本(与元数据列无关,同一份数据永远得到同一版本号)。"""
    return _content_version(df)


def ensure_dataset_metadata(df: pd.DataFrame, version: str | None = None) -> pd.DataFrame:
    """为数据集补齐稳定行主键和内容版本,且不修改调用方 DataFrame。"""
    from uuid import NAMESPACE_URL, uuid5

    result = df.copy()
    current_version = version or _content_version(result)
    if (
        RECORD_ID not in result.columns
        or result[RECORD_ID].isna().any()
        or not result[RECORD_ID].is_unique
    ):
        result[RECORD_ID] = [
            str(uuid5(NAMESPACE_URL, f"sales:{current_version}:{index}:{row_hash}"))
            for index, row_hash in enumerate(
                result.drop(columns=[RECORD_ID], errors="ignore")
                .astype(str)
                .apply(lambda row: sha256("|".join(row.tolist()).encode("utf-8")).hexdigest(), axis=1)
            )
        ]
    result[DATA_VERSION] = current_version
    return result


def read_frame(path: Path) -> pd.DataFrame:
    suffix = Path(path).suffix.lower()
    if suffix in {".xlsx", ".xls"}:
        return pd.read_excel(path)
    for encoding in ("utf-8-sig", "utf-8", "gbk", "gb18030"):
        try:
            return pd.read_csv(path, encoding=encoding)
        except UnicodeDecodeError:
            continue
    return pd.read_csv(path, encoding="utf-8", errors="replace")


# --------------------------------------------------------------------------- #
# DataFrame <-> MySQL 行 payload
# --------------------------------------------------------------------------- #


def _clean_json_value(value: Any) -> Any:
    """pandas/numpy 标量 -> JSON 可序列化的 Python 标量(NaN -> None)。"""
    if value is None:
        return None
    if isinstance(value, (pd.Timestamp, datetime, date)):
        return value.isoformat() if hasattr(value, "isoformat") else str(value)
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        value = value.item()
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def frame_to_payloads(df: pd.DataFrame) -> list[dict[str, Any]]:
    """DataFrame -> 每行一个 {列名: 值} 字典列表。"""
    columns = [str(col) for col in df.columns]
    return [
        {col: _clean_json_value(value) for col, value in zip(columns, row)}
        for row in df.itertuples(index=False, name=None)
    ]


def rows_to_frame(
    payloads: Iterable[dict[str, Any]], columns: Sequence[str] | None = None
) -> pd.DataFrame:
    """按行序还原 DataFrame,列顺序以元数据为准。"""
    records = list(payloads)
    if not records:
        return pd.DataFrame(columns=list(columns or []))
    frame = pd.DataFrame.from_records(records)
    if columns:
        frame = frame.reindex(columns=list(columns))
    return frame


def load_dataset_frame(dataset_id: int, session=None) -> pd.DataFrame:
    """从 MySQL 读取数据集全部明细行,还原为带元数据的 DataFrame。"""
    from app.extensions import db
    from app.models import Dataset, DatasetRow

    session = session or db.session
    dataset = session.get(Dataset, dataset_id)
    if dataset is None:
        raise LookupError(f"数据集 {dataset_id} 不存在")
    rows = (
        session.query(DatasetRow)
        .filter(DatasetRow.dataset_id == dataset_id)
        .order_by(DatasetRow.row_index)
        .all()
    )
    frame = rows_to_frame([row.payload_json for row in rows], dataset.columns_json)
    frame = ensure_dataset_metadata(frame)
    if dataset.data_version and len(frame) and DATA_VERSION in frame.columns:
        frame[DATA_VERSION] = dataset.data_version
    return frame


# --------------------------------------------------------------------------- #
# 文件仓库(命令行示例 / 测试用的直接 CSV 通道)
# --------------------------------------------------------------------------- #


class Repository(ABC):
    """统一数据仓储接口。"""

    @abstractmethod
    def load(self) -> pd.DataFrame:
        """读取原始销售数据。"""

    @abstractmethod
    def save_cleaned(self, df: pd.DataFrame, stem: str = "dataset") -> str:
        """回写清洗后的数据,返回写入路径。"""

    def describe(self) -> str:
        return self.__class__.__name__


class FileRepository(Repository):
    """基于本地文件的实现。"""

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else settings.sample_data_path

    def load(self) -> pd.DataFrame:
        if not self.path.exists():
            raise FileNotFoundError(
                f"未找到数据文件 {self.path}。请先上传数据集,或运行 "
                f"`python -m sales_agents.generate_sample_data` 生成示例数据。"
            )
        return ensure_dataset_metadata(read_frame(self.path))

    def save_cleaned(self, df: pd.DataFrame, stem: str = "dataset") -> str:
        settings.ensure_dirs()
        frame = ensure_dataset_metadata(df)
        version = frame[DATA_VERSION].iloc[0]
        target = settings.cleaned_dir / f"{stem}_cleaned_{version}.csv"
        frame.to_csv(target, index=False, encoding="utf-8-sig")
        return str(target)

    def describe(self) -> str:
        return f"CSV 文件 ({self.path})"


def get_repository(path: Path | None = None) -> Repository:
    return FileRepository(path)
