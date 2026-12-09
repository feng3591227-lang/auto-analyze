"""受保护的文件下载:图表 / 报告 / 清洗数据。

安全措施:
  1. 必须登录(浏览器 <img src> 场景允许 ?token= 查询参数);
  2. 路径必须落在 output/<kind>/ 内,防目录穿越;
  3. 若文件出现在其他用户的运行产物中,仅管理员可下载(owner 校验)。
"""

from __future__ import annotations

from flask import Blueprint, send_from_directory
from flask_jwt_extended import jwt_required
from sqlalchemy import String, cast

from app.api.helpers import current_user, fail
from app.extensions import db
from app.models import PipelineRun
from config import settings

bp = Blueprint("files", __name__, url_prefix="/api/files")

KINDS = {"charts", "reports", "cleaned"}


@bp.get("/<kind>/<path:name>")
@jwt_required(locations=["headers", "query_string"])
def download(kind: str, name: str):
    if kind not in KINDS:
        return fail("文件类型不存在", 404)

    base = (settings.output_dir / kind).resolve()
    target = (base / name).resolve()
    if not target.is_file() or not target.is_relative_to(base):
        return fail("文件不存在", 404)

    user = current_user()
    rel = f"{kind}/{name}"
    # 归属校验:若该文件被别人的运行记录引用,则禁止(管理员除外)
    if not user.is_admin:
        others = (
            db.session.query(PipelineRun.id)
            .filter(
                PipelineRun.owner_id != user.id,
                cast(PipelineRun.result_json, String).like(f"%{rel}%"),
            )
            .first()
        )
        if others is not None:
            return fail("无权访问该文件", 403)

    return send_from_directory(base, name)
