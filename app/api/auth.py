"""认证 API:登录 / 当前用户。JWT 无状态,无需服务端会话表。"""

from __future__ import annotations

from flask import Blueprint, request
from flask_jwt_extended import create_access_token, jwt_required

from app.api.helpers import current_user, fail, ok
from app.extensions import db
from app.models import User
from app.models.user import now

bp = Blueprint("auth", __name__, url_prefix="/api/auth")


@bp.post("/login")
def login():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    if not username or not password:
        return fail("用户名和密码不能为空")

    user = db.session.query(User).filter_by(username=username).first()
    if user is None or not user.check_password(password):
        # 不区分"用户不存在"与"密码错误",避免账号枚举
        return fail("用户名或密码错误")
    if not user.is_active:
        return fail("账号已被禁用", 403)

    user.last_login_at = now()
    db.session.commit()

    token = create_access_token(
        identity=str(user.id),
        additional_claims={"username": user.username, "is_admin": bool(user.is_admin)},
    )
    return ok({"access_token": token, "user": user.to_dict()})


@bp.get("/me")
@jwt_required()
def me():
    return ok({"user": current_user().to_dict()})
