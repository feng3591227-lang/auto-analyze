"""认证 / 数据集 / 运行队列的 API 行为测试(SQLite 内存库,不碰 MySQL 与模型)。"""

from __future__ import annotations

import io


def _upload(client, headers, content: bytes, name: str = "sales.csv"):
    response = client.post(
        "/api/datasets",
        headers=headers,
        data={"file": (io.BytesIO(content), name), "name": "测试数据"},
        content_type="multipart/form-data",
    )
    assert response.status_code == 201, response.get_json()
    return response.get_json()["dataset"]


def test_login_rejects_bad_password(client, user_factory):
    user_factory(username="bob", password="right-pass")
    response = client.post("/api/auth/login", json={"username": "bob", "password": "wrong"})
    assert response.status_code == 400
    assert "用户名或密码错误" in response.get_json()["detail"]


def test_login_and_me(client, auth_headers):
    headers = auth_headers()
    response = client.get("/api/auth/me", headers=headers)
    assert response.status_code == 200
    assert response.get_json()["user"]["username"] == "alice"


def test_requires_auth(client):
    assert client.get("/api/datasets").status_code == 401
    assert client.get("/api/runs").status_code == 401


def test_upload_and_preview(client, auth_headers, sample_csv_bytes):
    headers = auth_headers()
    dataset = _upload(client, headers, sample_csv_bytes)
    assert dataset["rows"] == 6
    assert dataset["data_version"].startswith("v1-")

    response = client.get(f"/api/datasets/{dataset['id']}/preview", headers=headers)
    assert response.status_code == 200
    body = response.get_json()
    assert body["rows"] == 6
    assert body["preview_limit"] == 50
    assert len(body["preview_rows"]) == 6


def test_dataset_isolation_between_users(client, auth_headers, sample_csv_bytes):
    alice = auth_headers("alice", "secret123")
    dataset = _upload(client, alice, sample_csv_bytes)

    bob = auth_headers("bob", "secret123")
    assert client.get(f"/api/datasets/{dataset['id']}/preview", headers=bob).status_code == 404
    run = client.post("/api/runs", headers=bob, json={"kind": "query", "dataset_id": dataset["id"], "question": "营收?"})
    assert run.status_code == 404


def test_create_run_pending_and_cancelled(client, auth_headers, sample_csv_bytes):
    headers = auth_headers()
    dataset = _upload(client, headers, sample_csv_bytes)

    response = client.post(
        "/api/runs",
        headers=headers,
        json={"kind": "pipeline", "dataset_id": dataset["id"], "stages": ["data_reviewer"]},
    )
    assert response.status_code == 201, response.get_json()
    run = response.get_json()["run"]
    assert run["status"] == "pending"
    assert run["progress"]["total"] == 1

    cancelled = client.post(f"/api/runs/{run['id']}/cancel", headers=headers)
    assert cancelled.status_code == 200
    assert cancelled.get_json()["run"]["status"] == "cancelled"


def test_run_validation_errors(client, auth_headers, sample_csv_bytes):
    headers = auth_headers()
    dataset = _upload(client, headers, sample_csv_bytes)

    bad_kind = client.post("/api/runs", headers=headers, json={"kind": "nope", "dataset_id": dataset["id"]})
    assert bad_kind.status_code == 400

    bad_stage = client.post(
        "/api/runs",
        headers=headers,
        json={"kind": "pipeline", "dataset_id": dataset["id"], "stages": ["not_exists"]},
    )
    assert bad_stage.status_code == 400

    empty_question = client.post(
        "/api/runs", headers=headers, json={"kind": "query", "dataset_id": dataset["id"], "question": ""}
    )
    assert empty_question.status_code == 400


def test_run_list_pagination(client, auth_headers, sample_csv_bytes):
    headers = auth_headers()
    dataset = _upload(client, headers, sample_csv_bytes)
    for _ in range(3):
        client.post(
            "/api/runs",
            headers=headers,
            json={"kind": "agent", "dataset_id": dataset["id"], "stage_name": "data_reviewer"},
        )
    response = client.get("/api/runs?page=1&page_size=2", headers=headers)
    body = response.get_json()
    assert body["total"] == 3
    assert len(body["items"]) == 2
