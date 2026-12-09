"""API 公共辅助函数。"""

from __future__ import annotations

from typing import TypeVar

from flask import abort
from flask_jwt_extended import get_jwt_identity

from app.extensions import db
from app.models import User

T = TypeVar("T")


def current_user() -> User:
    """从 JWT identity 取当前用户;用户不存在或被禁用则 401。"""
    identity = get_jwt_identity()
    user = db.session.get(User, int(identity)) if identity else None
    if user is None or not user.is_active:
        abort(401)
    return user


def owned_or_404(model: type[T], obj_id: int, owner_id: int) -> T:
    """按 id 取对象并校验归属,不存在与无权限统一 404(避免枚举)。"""
    obj = db.session.get(model, obj_id)
    if obj is None or getattr(obj, "owner_id", None) != owner_id:
        abort(404)
    return obj


def ok(data=None, status: int = 200):
    from flask import jsonify

    return jsonify(data if data is not None else {"ok": True}), status


def fail(detail: str, status: int = 400):
    from flask import jsonify

    return jsonify({"detail": detail}), status
