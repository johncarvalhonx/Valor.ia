import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import api, config, db
from app.main import create_app


@pytest.fixture()
def temp_env(tmp_path, monkeypatch):
    db_path = tmp_path / "test_finance.db"
    dataset_path = tmp_path / "nlu_dataset.jsonl"
    monkeypatch.setattr(db, "DB_PATH", str(db_path))
    monkeypatch.setattr(api, "DATASET_PATH", str(dataset_path))
    monkeypatch.setattr(config, "ENABLE_NLU_ADMIN_ENDPOINTS", True)
    monkeypatch.setattr(config, "API_ADMIN_TOKEN", "admin-token")
    db.init_db()
    yield


def _admin_headers():
    return {"Authorization": "Bearer admin-token"}


def test_compact_dataset_filters_noise_and_corrects_intent(temp_env):
    examples = [
        {"text": "add income of 100 dollars", "intent": "add_income", "success": True},
        {"text": "adicione um saldo de vinte mil reais", "intent": "balance", "success": True},
        {"text": "adicionar receita de 100 reais", "intent": "add_income", "success": True},
        {"text": "adicionar receita de 100 reais", "intent": "add_income", "success": True},
        {"text": "adicionar receita de 100 reais", "intent": "unknown", "success": True},
        {"text": "adicionar receita de 100 reais", "intent": "add_income", "success": False},
    ]

    compacted = api._compact_dataset_examples(examples)

    assert len(compacted) == 2
    assert all(item["intent"] == "add_income" for item in compacted)
    assert any("saldo de vinte mil" in item["text"].lower() for item in compacted)
    assert all("add income" not in item["text"].lower() for item in compacted)


def test_append_nlu_example_rejects_english_and_accepts_ptbr(temp_env):
    stored_en = api._append_nlu_example("add income of 100 dollars", "add_income", True)
    stored_pt = api._append_nlu_example("adicionar receita de 100 reais", "add_income", True)

    data = api._read_dataset_examples()

    assert stored_en is False
    assert stored_pt is True
    assert len(data) == 1
    assert data[0]["text"] == "adicionar receita de 100 reais"


def test_api_nlu_dataset_endpoint_returns_storage_flag(temp_env):
    app = create_app()
    client = app.test_client()

    resp_en = client.post(
        "/api/nlu/dataset",
        json={"text": "show my balance", "intent": "balance", "success": True},
        headers=_admin_headers(),
    )
    resp_pt = client.post(
        "/api/nlu/dataset",
        json={"text": "qual meu saldo", "intent": "balance", "success": True},
        headers=_admin_headers(),
    )
    resp_get = client.get("/api/nlu/dataset", headers=_admin_headers())

    assert resp_en.status_code == 200
    assert resp_en.get_json()["stored"] is False
    assert resp_pt.status_code == 200
    assert resp_pt.get_json()["stored"] is True

    body = resp_get.get_json()
    assert body["ok"] is True
    assert len(body["examples"]) == 1
    assert body["examples"][0]["text"] == "qual meu saldo"


def test_api_nlu_retrain_uses_compacted_dataset(temp_env):
    assert api._append_nlu_example("adicionar receita de 300 reais", "add_income", True) is True
    assert api._append_nlu_example("adicionar despesa de 120 reais em mercado", "add_expense", True) is True

    app = create_app()
    client = app.test_client()
    resp = client.post("/api/nlu/retrain", headers=_admin_headers())

    assert resp.status_code == 200
    body = resp.get_json()
    assert body["ok"] is True
    assert body["dataset_count"] >= 2
    assert body["count"] >= body["dataset_count"]


def test_api_nlu_admin_endpoints_can_be_disabled(temp_env, monkeypatch):
    monkeypatch.setattr(config, "ENABLE_NLU_ADMIN_ENDPOINTS", False)

    app = create_app()
    client = app.test_client()
    resp = client.post("/api/nlu/retrain", headers=_admin_headers())

    assert resp.status_code == 403
    assert resp.get_json()["error"] == "admin_endpoint_disabled"
