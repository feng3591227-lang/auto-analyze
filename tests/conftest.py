"""pytest 公共夹具:内存 SQLite + 临时输出目录,不依赖 MySQL / 百炼。"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import create_app  # noqa: E402
from app.extensions import db as _db  # noqa: E402


@pytest.fixture()
def app(tmp_path, monkeypatch):
    from config import settings

    # 文件产物隔离到临时目录
    monkeypatch.setattr(settings, "output_dir", tmp_path / "output")
    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")

    application = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "JWT_SECRET_KEY": "test-secret",
            "MAX_CONTENT_LENGTH": 10 * 1024 * 1024,
        }
    )
    with application.app_context():
        import app.models  # noqa: F401 - 注册模型

        _db.create_all()
        yield application
        _db.session.remove()
        _db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def user_factory(app):
    from app.models import User

    def create(username: str = "alice", password: str = "secret123", admin: bool = False) -> User:
        user = User(username=username, display_name=username, is_admin=admin)
        user.set_password(password)
        _db.session.add(user)
        _db.session.commit()
        return user

    return create


@pytest.fixture()
def auth_headers(client, user_factory):
    def login(username: str = "alice", password: str = "secret123") -> dict:
        user_factory(username=username, password=password)
        response = client.post("/api/auth/login", json={"username": username, "password": password})
        assert response.status_code == 200, response.get_json()
        token = response.get_json()["access_token"]
        return {"Authorization": f"Bearer {token}"}

    return login


SAMPLE_CSV = """order_date,region,category,channel,units_sold,revenue,cost
2025-01-05,华东,手机,线上自营,2,8400.00,5600.00
2025-01-18,华北,耳机,线下门店,3,1800.00,1200.00
2025-02-02,华东,手机,线上自营,1,4200.00,2900.00
2025-02-15,华南,平板,第三方平台,2,5200.00,3600.00
2025-03-08,华北,笔记本,线下门店,1,6500.00,5000.00
2025-03-21,华东,耳机,线上自营,4,2400.00,1500.00
"""


@pytest.fixture()
def sample_csv_bytes() -> bytes:
    return SAMPLE_CSV.encode("utf-8")
