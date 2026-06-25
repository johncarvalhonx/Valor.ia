import pathlib
import sys

import pytest
import datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import config, core, db, tts
from app.main import create_app


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    db_path = tmp_path / "test_finance.db"
    monkeypatch.setattr(db, "DB_PATH", str(db_path))
    db.init_db()
    yield


def _auth_headers():
    return {}


def test_last_expenses_filters_income(temp_db):
    db.add_transaction("expense", 20.0, "food", ts="2026-01-01T10:00:00+00:00")
    db.add_transaction("income", 500.0, "general", ts="2026-01-02T10:00:00+00:00")

    reply, ok, _ = core.execute_intent("last_expenses", {"n": 5})

    assert ok is True
    assert "despesas" in reply.lower()
    assert "+R$" not in reply
    assert "general" not in reply


def test_handle_command_survives_tts_failure(temp_db, monkeypatch):
    def _raise_tts(*_args, **_kwargs):
        raise RuntimeError("forced tts failure")

    monkeypatch.setattr(tts, "synthesize_to_wav", _raise_tts)
    result = core.handle_command("adicionar receita de 100 reais", source="test", enable_tts=True)

    assert result["ok"] is True
    assert result["tts"] is None
    assert result["tts_file_path"] is None


def test_api_rejects_invalid_query_params(temp_db):
    app = create_app()
    client = app.test_client()

    planner_resp = client.get("/api/planner?months=abc", headers=_auth_headers())
    assert planner_resp.status_code == 400
    assert planner_resp.get_json()["error"] == "invalid_months"

    logs_resp = client.get("/api/logs?limit=-1", headers=_auth_headers())
    assert logs_resp.status_code == 400
    assert logs_resp.get_json()["error"] == "invalid_limit"


def test_api_allows_requests_without_bearer_token(temp_db):
    app = create_app()
    client = app.test_client()

    resp = client.get("/api/summary")

    assert resp.status_code == 200
    assert "balance" in resp.get_json()


def test_api_rejects_overly_long_text(temp_db):
    app = create_app()
    client = app.test_client()
    too_long = "x" * (config.MAX_COMMAND_CHARS + 1)

    resp = client.post("/api/text", json={"text": too_long}, headers=_auth_headers())

    assert resp.status_code == 400
    assert resp.get_json()["error"] == "text_too_long"


def test_api_goals_validates_target_amount_and_date(temp_db):
    app = create_app()
    client = app.test_client()

    invalid_amount_payloads = [
        {"name": "Meta 1", "target_amount": "abc"},
        {"name": "Meta 2", "target_amount": "nan"},
        {"name": "Meta 3", "target_amount": 0},
        {"name": "Meta 4", "target_amount": -100},
    ]
    for payload in invalid_amount_payloads:
        resp = client.post("/api/goals", json=payload, headers=_auth_headers())
        assert resp.status_code == 400
        assert resp.get_json()["error"] == "invalid_target_amount"

    bad_date_resp = client.post(
        "/api/goals",
        json={"name": "Meta com data ruim", "target_amount": 1500, "target_date": "31/12/2026"},
        headers=_auth_headers(),
    )
    assert bad_date_resp.status_code == 400
    assert bad_date_resp.get_json()["error"] == "invalid_target_date"

    past_date = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    past_date_resp = client.post(
        "/api/goals",
        json={"name": "Meta com data passada", "target_amount": 1500, "target_date": past_date},
        headers=_auth_headers(),
    )
    assert past_date_resp.status_code == 400
    assert past_date_resp.get_json()["error"] == "invalid_target_date"

    future_date = (datetime.date.today() + datetime.timedelta(days=120)).isoformat()
    ok_resp = client.post(
        "/api/goals",
        json={"name": "Meta válida", "target_amount": 1500, "target_date": future_date},
        headers=_auth_headers(),
    )
    assert ok_resp.status_code == 200
    assert ok_resp.get_json()["ok"] is True


def test_api_goals_delete_by_id(temp_db):
    app = create_app()
    client = app.test_client()

    goal_id = db.add_goal("Meta para excluir", 1200.0)
    ok_resp = client.delete(f"/api/goals/{goal_id}", headers=_auth_headers())
    assert ok_resp.status_code == 200
    assert ok_resp.get_json()["ok"] is True
    assert db.get_goal_by_id(goal_id) is None

    missing_resp = client.delete("/api/goals/999999", headers=_auth_headers())
    assert missing_resp.status_code == 404
    assert missing_resp.get_json()["error"] == "goal_not_found"


def test_api_goals_rejects_duplicate_name(temp_db):
    app = create_app()
    client = app.test_client()

    first = client.post(
        "/api/goals",
        json={"name": "Meta Viagem", "target_amount": 1800},
        headers=_auth_headers(),
    )
    assert first.status_code == 200
    assert first.get_json()["ok"] is True

    second = client.post(
        "/api/goals",
        json={"name": "  meta viagem  ", "target_amount": 2500},
        headers=_auth_headers(),
    )
    assert second.status_code == 409
    assert second.get_json()["error"] == "goal_name_exists"


def test_mobile_route_is_exposed(temp_db):
    app = create_app()
    client = app.test_client()

    resp = client.get("/mobile")
    html = resp.get_data(as_text=True)

    assert resp.status_code == 200
    assert "chat-input" in html
    assert "window.__VALORIA_API_BASE__" in html


def test_api_tts_serves_mp3_mimetype(temp_db, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "TTS_OUTPUT_DIR", str(tmp_path))
    sample = tmp_path / "sample.mp3"
    sample.write_bytes(b"ID3\x03\x00\x00\x00\x00\x00\x00")

    app = create_app()
    client = app.test_client()
    resp = client.get("/api/tts/sample.mp3", headers=_auth_headers())

    assert resp.status_code == 200
    assert resp.headers.get("Content-Type", "").startswith("audio/mpeg")
