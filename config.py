"""全局配置层。

唯一的环境变量入口:上层(Web / worker / sales_agents / tools)一律不直接读
os.environ,只依赖这里的 settings 对象。换部署环境时只改 .env 或环境变量。

职责划分:
  - 本文件 = 业务参数 + Web 参数(项目小,合一处,避免两套配置漂移);
  - app/__init__.py = 把这里的值装进 Flask 的 app.config。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote_plus

try:  # .env 是可选依赖,未安装 dotenv 也能跑(直接用系统环境变量)
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass


PROJECT_ROOT = Path(__file__).resolve().parent


def _env(key: str, default: str = "") -> str:
    return (os.environ.get(key) or default).strip()


def _env_bool(key: str, default: bool = False) -> bool:
    raw = _env(key)
    if not raw:
        return default
    return raw.lower() in {"1", "true", "yes", "on"}


def _env_int(key: str, default: int) -> int:
    try:
        return int(_env(key)) if _env(key) else default
    except ValueError:
        return default


def _env_float(key: str, default: float) -> float:
    try:
        return float(_env(key)) if _env(key) else default
    except ValueError:
        return default


def _env_path(key: str, default: str) -> Path:
    path = Path(_env(key, default))
    return path if path.is_absolute() else (PROJECT_ROOT / path).resolve()


def _default_database_url() -> str:
    user = _env("MYSQL_USER", "root")
    password = _env("MYSQL_PASSWORD", "")
    host = _env("MYSQL_HOST", "127.0.0.1")
    port = _env("MYSQL_PORT", "3306")
    name = _env("MYSQL_DB", "auto_analyze")
    return (
        f"mysql+pymysql://{user}:{quote_plus(password)}@{host}:{port}/{name}"
        "?charset=utf8mb4"
    )


@dataclass
class Settings:
    # ---- Web ----
    secret_key: str = field(default_factory=lambda: _env("FLASK_SECRET_KEY", "dev-secret-change-me"))
    flask_env: str = field(default_factory=lambda: _env("FLASK_ENV", "development"))
    database_url: str = field(
        default_factory=lambda: _env("DATABASE_URL") or _default_database_url()
    )

    # ---- JWT ----
    jwt_secret_key: str = field(default_factory=lambda: _env("JWT_SECRET_KEY") or _env("FLASK_SECRET_KEY", "dev-secret-change-me"))
    jwt_expires_hours: int = field(default_factory=lambda: max(1, _env_int("JWT_EXPIRES_HOURS", 12)))

    # ---- 阿里百炼(唯一模型供应商,OpenAI 兼容协议) ----
    aliyun_api_key: str = field(default_factory=lambda: _env("ALIYUN_API_KEY"))
    aliyun_base_url: str = field(
        default_factory=lambda: _env("ALIYUN_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    )
    default_model: str = field(default_factory=lambda: _env("DEFAULT_LLM_MODEL", "qwen-plus"))

    # ---- Agent 运行控制 ----
    agent_max_retries: int = field(default_factory=lambda: max(0, _env_int("AGENT_MAX_RETRIES", 2)))
    agent_timeout_seconds: float = field(default_factory=lambda: max(1.0, _env_float("AGENT_TIMEOUT_SECONDS", 180.0)))
    agent_max_concurrency: int = field(default_factory=lambda: max(1, _env_int("AGENT_MAX_CONCURRENCY", 2)))
    agent_retry_backoff_seconds: float = field(
        default_factory=lambda: max(0.0, _env_float("AGENT_RETRY_BACKOFF_SECONDS", 1.0))
    )

    # ---- 任务执行(Web 内线程池,单进程部署) ----
    run_max_concurrency: int = field(default_factory=lambda: max(1, _env_int("RUN_MAX_CONCURRENCY", 2)))

    # ---- 上传 ----
    max_upload_mb: int = field(default_factory=lambda: max(1, _env_int("MAX_UPLOAD_MB", 50)))
    allowed_extensions: tuple[str, ...] = (".csv", ".xlsx", ".xls")

    # ---- 目录 ----
    data_dir: Path = field(default_factory=lambda: _env_path("DATA_DIR", "./data"))
    output_dir: Path = field(default_factory=lambda: _env_path("OUTPUT_DIR", "./output"))

    # ---- 初始管理员 ----
    admin_username: str = field(default_factory=lambda: _env("ADMIN_USERNAME", "admin"))
    admin_password: str = field(default_factory=lambda: _env("ADMIN_PASSWORD", "admin123"))

    # ---- 派生路径 ----
    @property
    def uploads_dir(self) -> Path:
        return self.output_dir / "uploads"

    @property
    def charts_dir(self) -> Path:
        return self.output_dir / "charts"

    @property
    def reports_dir(self) -> Path:
        return self.output_dir / "reports"

    @property
    def cleaned_dir(self) -> Path:
        return self.output_dir / "cleaned"

    @property
    def sample_data_path(self) -> Path:
        return self.data_dir / "sales.csv"

    @property
    def frontend_dist(self) -> Path:
        return PROJECT_ROOT / "frontend" / "dist"

    def ensure_dirs(self) -> None:
        for path in (
            self.data_dir,
            self.output_dir,
            self.uploads_dir,
            self.charts_dir,
            self.reports_dir,
            self.cleaned_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)

    @property
    def is_production(self) -> bool:
        return self.flask_env.strip().lower() in {"production", "prod"}

    def validate_for_production(self) -> None:
        """生产环境启动前校验:拒绝弱/缺失的密钥与口令,避免带病上线。"""
        if not self.is_production:
            return
        problems: list[str] = []
        if is_weak_secret(self.secret_key):
            problems.append("FLASK_SECRET_KEY")
        if is_weak_secret(self.jwt_secret_key):
            problems.append("JWT_SECRET_KEY")
        if is_weak_password(self.admin_password):
            problems.append("ADMIN_PASSWORD")
        if not self.aliyun_api_key:
            problems.append("ALIYUN_API_KEY")
        if problems:
            raise RuntimeError(
                "生产环境检测到弱/缺失配置,拒绝启动:"
                + ", ".join(problems)
                + "。请在 .env 中改为强随机值后再启动。"
            )


# 已知弱默认值:生产启动与创建管理员时禁止使用
_WEAK_SECRETS = {
    "dev-secret-change-me",
    "dev-secret-key-please-change-32bytes",
    "secret",
    "changeme",
}
_WEAK_PASSWORDS = {"", "admin", "admin123", "password", "123456", "12345678"}


def is_weak_secret(value: str) -> bool:
    """密钥是否过弱:为空、命中常见默认值,或长度不足 16。"""
    return (not value) or value in _WEAK_SECRETS or len(value) < 16


def is_weak_password(value: str) -> bool:
    """口令是否过弱:为空、命中常见弱口令,或长度不足 8。"""
    return (not value) or value in _WEAK_PASSWORDS or len(value) < 8


settings = Settings()
