"""API 蓝图注册入口。"""

from __future__ import annotations


def register_blueprints(app) -> None:
    from app.api.auth import bp as auth_bp
    from app.api.datasets import bp as datasets_bp
    from app.api.files import bp as files_bp
    from app.api.meta import bp as meta_bp
    from app.api.runs import bp as runs_bp

    for bp in (auth_bp, meta_bp, datasets_bp, runs_bp, files_bp):
        app.register_blueprint(bp)
