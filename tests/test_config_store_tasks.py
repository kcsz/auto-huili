import config_store


def test_list_task_instances_by_status_includes_params(tmp_path, monkeypatch):
    monkeypatch.setattr(config_store, "DB_PATH", str(tmp_path / "config.db"))
    config_store.init_config_tables()
    account = config_store.create_account(
        {
            "username": "demo_user",
            "password": "demo_password",
            "real_name": "Demo",
            "enabled": True,
        }
    )
    created = config_store.create_task_instance(
        {
            "task_type": "ipo_subscribe",
            "account_id": account["id"],
            "status": "queued",
            "params": {
                "stock_code": "1236",
                "target_qty": "max",
            },
        }
    )

    queued = config_store.list_task_instances_by_status("queued", limit=10)

    task = next(item for item in queued if item["id"] == created["id"])
    assert task["params"] == {"stock_code": "1236", "target_qty": "max"}
