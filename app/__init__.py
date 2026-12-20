"""Flask 应用工厂。

职责:
  - 装载配置(来自 config.settings,测试时可用 test_config 覆盖);
  - 初始化扩展(db / migrate / jwt);
  - 初始化进程内任务执行器(v3:线程池,替代独立 worker);
  - 注册 API 蓝图与 CLI;
  - 托管前端构建产物(frontend/dist),实现单进程部署。
"""

from __future__ import annotations

from datetime import timedelta

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS

from config import settings


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, static_folder=None)

    app.config.update(
        SECRET_KEY=settings.secret_key,
        SQLALCHEMY_DATABASE_URI=settings.database_url,
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True, "pool_recycle": 3600},
        MAX_CONTENT_LENGTH=settings.max_upload_mb * 1024 * 1024,
        JWT_SECRET_KEY=settings.jwt_secret_key,
        JWT_ACCESS_TOKEN_EXPIRES=timedelta(hours=settings.jwt_expires_hours),
        # 浏览器 <img src> 无法带 Authorization 头,因此文件下载额外允许
        # query 方式传 token(?token=xxx),见 app/api/files.py。
        JWT_TOKEN_LOCATION=["headers", "query_string"],
        JWT_QUERY_STRING_NAME="token",
        PROPAGATE_EXCEPTIONS=test_config is not None,
    )
    if test_config:
        app.config.update(test_config)
    app.json.ensure_ascii = False

    settings.ensure_dirs()

    # 生产环境启动前校验弱/缺失配置(测试环境跳过)
    if not app.config.get("TESTING"):
        settings.validate_for_production()

    # 开发期分离部署:Vite 走 proxy,这里兜底放开 /api 跨域
    CORS(app, resources={r"/api/*": {"origins": "*"}})

    from app.extensions import db, jwt, migrate

    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)

    # ---- v3:进程内任务执行器(单进程部署,无独立 worker) ----
    app.config.setdefault("RUN_EXECUTOR_ENABLED", not app.config.get("TESTING", False))

    from app.runner import cleanup_stale_runs, init_executor

    init_executor(app)
    cleanup_stale_runs(app)

    @jwt.unauthorized_loader
    def _missing_token(reason: str):
        return jsonify({"detail": "未登录或凭证缺失"}), 401

    @jwt.invalid_token_loader
    def _invalid_token(reason: str):
        return jsonify({"detail": "无效的登录凭证"}), 401

    @jwt.expired_token_loader
    def _expired_token(header: dict, payload: dict):
        return jsonify({"detail": "登录已过期,请重新登录"}), 401

    from app.api import register_blueprints

    register_blueprints(app)

    from app.cli import register_cli

    register_cli(app)

    @app.get("/api/health")
    def health():
        return jsonify({"status": "ok", "model": settings.default_model})

    # ---- 错误处理:API 一律 JSON ----
    @app.errorhandler(404)
    def _not_found(err):
        if request.path.startswith("/api/"):
            return jsonify({"detail": "接口不存在"}), 404
        return _spa(""), 404

    @app.errorhandler(413)
    def _too_large(err):
        return jsonify({"detail": f"上传文件超过 {settings.max_upload_mb}MB 限制"}), 413

    @app.errorhandler(500)
    def _server_error(err):
        return jsonify({"detail": "服务器内部错误"}), 500

    # ---- SPA 托管 ----
    dist = settings.frontend_dist

    def _spa(path: str):
        if path:
            candidate = (dist / path).resolve()
            if candidate.is_file() and candidate.is_relative_to(dist.resolve()):
                return send_from_directory(dist, path)
        index = dist / "index.html"
        if index.is_file():
            return send_from_directory(dist, "index.html")
        return jsonify(
            {
                "detail": "前端尚未构建。请执行: cd frontend && npm install && npm run build,"
                "或开发模式启动 npm run dev (端口 5173,已配置 /api 代理)"
            }
        )

    @app.route("/", defaults={"path": ""})
    @app.route("/<path:path>")
    def spa(path: str):
        if path.startswith("api/"):
            return jsonify({"detail": "接口不存在"}), 404
        return _spa(path), 200

    return app
