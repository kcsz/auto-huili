import sqlite3

import pytest

import server


@pytest.fixture()
def isolated_server_state(tmp_path, monkeypatch):
    db_path = tmp_path / "test_data.db"
    monkeypatch.setattr(server, "DB_PATH", str(db_path))
    server._store.clear()
    server.init_db()
    yield
    server._store.clear()


def test_resolve_storage_account_priority():
    payload = {"配置账户": "cfg", "登录账号": "login", "账户": "acct"}
    assert server.resolve_storage_account(payload) == "cfg"

    payload = {"配置账户": " ", "登录账号": "login", "账户": "acct"}
    assert server.resolve_storage_account(payload) == "login"

    payload = {"配置账户": "", "登录账号": "", "账户": "acct"}
    assert server.resolve_storage_account(payload) == "acct"

    assert server.resolve_storage_account({}) == "unknown"


def test_receive_data_rejects_invalid_json(isolated_server_state):
    client = server.app.test_client()
    resp = client.post("/api/data", data="not-json", content_type="text/plain")

    assert resp.status_code == 400
    body = resp.get_json()
    assert body["success"] is False
    assert body["error"] == "invalid JSON"


def test_receive_data_rejects_invalid_account(isolated_server_state):
    client = server.app.test_client()
    resp = client.post("/api/data", json={"采集时间": "2026-04-25 20:00:00"})

    assert resp.status_code == 400
    body = resp.get_json()
    assert body["success"] is False
    assert body["error"] == "invalid account"


def test_receive_data_persists_and_can_query(isolated_server_state):
    client = server.app.test_client()
    payload = {
        "配置账户": "demo_acct",
        "登录账号": "demo_login",
        "采集时间": "2026-04-25 20:00:00",
        "资产净值": "123.45",
        "总现金结余": "99.88",
        "证券市值": "20.00",
        "新股认购": [],
    }

    post_resp = client.post("/api/data", json=payload)
    assert post_resp.status_code == 200
    assert post_resp.get_json()["success"] is True

    all_resp = client.get("/api/data")
    assert all_resp.status_code == 200
    all_data = all_resp.get_json()["data"]
    assert "demo_acct" in all_data
    assert all_data["demo_acct"]["资产净值"] == "123.45"

    one_resp = client.get("/api/data/demo_acct")
    assert one_resp.status_code == 200
    one_data = one_resp.get_json()["data"]
    assert one_data["登录账号"] == "demo_login"

    hist_resp = client.get("/api/history/demo_acct?days=10")
    assert hist_resp.status_code == 200
    hist = hist_resp.get_json()
    assert hist["success"] is True
    assert hist["count"] == 1
    assert hist["records"][0]["net_asset"] == "123.45"

    with sqlite3.connect(server.DB_PATH) as conn:
        row = conn.execute("SELECT account, date, net_asset FROM records").fetchone()
    assert row[0] == "demo_acct"
    assert row[1] == "2026-04-25"
    assert row[2] == "123.45"


def test_get_account_returns_404_for_missing_account(isolated_server_state):
    client = server.app.test_client()
    resp = client.get("/api/data/not_found")

    assert resp.status_code == 404
    body = resp.get_json()
    assert body["success"] is False
    assert body["error"] == "账户不存在"


def test_load_latest_from_db_restores_memory_store(isolated_server_state):
    payload = {
        "配置账户": "acct_a",
        "登录账号": "acct_a_login",
        "采集时间": "2026-04-25 21:00:00",
        "投资组合总值": "2000.00",
        "可用现金": "300.00",
    }
    server.save_to_db(payload)
    server._store.clear()

    server.load_latest_from_db()

    assert "acct_a" in server._store
    assert server._store["acct_a"]["投资组合总值"] == "2000.00"
