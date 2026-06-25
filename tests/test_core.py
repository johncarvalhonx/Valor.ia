import pathlib
import sys
from datetime import datetime, timezone

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import core, db


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    db_path = tmp_path / "test_finance.db"
    monkeypatch.setattr(db, "DB_PATH", str(db_path))
    db.init_db()
    yield


def test_extract_slots_pt_words():
    slots = core.extract_slots("adicionar despesa de vinte e cinco reais em alimentacao")
    assert slots["amount"] == 25.0
    assert slots["category"] == "food"


def test_extract_slots_food_alias_comida():
    slots = core.extract_slots("adicionar mil reais em comida")
    assert slots["amount"] == 1000.0
    assert slots["category"] == "food"


def test_extract_slots_ignores_article_one_before_word_amount():
    slots = core.extract_slots("adicionar uma receita de dois mil reais")
    assert slots["amount"] == 2000.0
    assert all((c.get("text") or "").strip().lower() not in {"um", "uma"} for c in slots["amount_candidates"])


def test_rule_based_intent_portuguese():
    intent = core.rule_based_intent("mostrar ultimas despesas do mes")
    assert intent == "last_expenses"


def test_rule_based_intent_balance_mutation_maps_to_add_income():
    intent = core.rule_based_intent("adicione um saldo de vinte mil reais")
    assert intent == "add_income"


def test_handle_command_add_expense(temp_db):
    result = core.handle_command("adicionar despesa de 10 reais em comida", source="test", enable_tts=False)
    assert result["ok"]
    txs = db.get_recent_transactions(limit=1)
    assert txs[0]["amount"] == 10.0
    assert txs[0]["category"] == "food"


def test_handle_command_includes_critical_ai_alerts_in_payload(temp_db):
    db.add_plan("expense", 60.0, "general", "monthly")

    result = core.handle_command("mostrar saldo", source="test-alert-payload", enable_tts=False)

    assert result["ok"] is True
    alerts = result["ai"]["alerts"]
    assert alerts
    assert alerts[0]["level"] == "critical"
    assert alerts[0]["title"] == "Saldo projetado negativo"


def test_handle_command_plan_expense(temp_db):
    result = core.handle_command("planejar despesa mensal de 100 em mercado", source="test", enable_tts=False)
    assert result["ok"]
    plans = db.get_plans(active_only=False)
    assert any(p["kind"] == "expense" and p["amount"] == 100.0 for p in plans)


def test_handle_command_remove_goal_by_name(temp_db):
    db.add_goal("viagem lisboa", 5000.0)
    result = core.handle_command("remover meta viagem lisboa", source="test", enable_tts=False)
    assert result["ok"] is True
    assert result["intent"] == "remove_goal"
    assert db.get_goal_by_name("viagem lisboa") is None


def test_execute_intent_add_goal_rejects_duplicate_name(temp_db):
    first_reply, first_ok, first_id = core.execute_intent("add_goal", {"goal_name": "Viagem", "amount": 2000.0})
    second_reply, second_ok, second_id = core.execute_intent("add_goal", {"goal_name": "  viagem  ", "amount": 3500.0})

    assert first_ok is True
    assert first_id is not None
    assert second_ok is False
    assert second_id is None
    assert "Já existe uma meta" in second_reply
    assert len(db.get_goals()) == 1


def test_planner_summary_uses_plans(temp_db):
    db.add_plan("income", 1500, "general", "monthly")
    db.add_plan("expense", 400, "food", "monthly")
    summary = core.get_planner_summary()
    assert summary["planned_income_month"] == 1500.0
    assert summary["planned_expense_month"] == 400.0


def test_planner_summary_projected_balance_respects_horizon_months(temp_db):
    db.add_plan("income", 1000, "general", "monthly")
    db.add_plan("expense", 200, "food", "monthly")

    summary_1 = core.get_planner_summary(months=1, include_ai=False)
    summary_12 = core.get_planner_summary(months=12, include_ai=False)

    assert summary_1["projected_balance"] == 800.0
    assert summary_12["projected_balance"] == 9600.0
    assert len(summary_12["projection"]) == 12


def test_planner_summary_includes_ai(temp_db):
    summary = core.get_planner_summary()
    assert "alerts" in summary
    assert "profile" in summary
    assert isinstance(summary["alerts"], list)
    assert isinstance(summary["profile"], dict)


def test_summary_includes_debt_analysis_details(temp_db):
    now = datetime.now(timezone.utc).isoformat()
    db.add_transaction("expense", 120.0, "debt", ts=now)
    db.add_transaction("expense", 80.0, "food", ts=now)

    summary = core.get_summary()
    debt = summary.get("debt_analysis") or {}

    assert debt.get("debt_month") == 120.0
    assert debt.get("expense_month") == 200.0
    assert debt.get("debt_ratio") == pytest.approx(0.6, abs=1e-4)
    assert debt.get("canvas_value") >= 0.0
    assert any(item.get("category") == "debt" for item in debt.get("top_expense_categories", []))
    assert any(item.get("id") == "recorded_expenses" for item in debt.get("canvas_composition", []))
    assert debt.get("recent_debt_transactions")


def test_extract_slots_word_last_count():
    slots = core.extract_slots("mostrar ultimas dez despesas")
    assert slots["n"] == 10


def test_handle_command_does_not_swap_doze_mil(temp_db):
    result = core.handle_command(
        "adicionar despesa de doze mil reais em mercado",
        source="test-doze-mil",
        enable_tts=False,
        stt_confidence=0.95,
    )
    assert result["ok"] is True
    tx = db.get_recent_transactions(limit=1)[0]
    assert tx["amount"] == pytest.approx(12000.0, abs=1e-6)


def test_handle_command_accepts_digit_mil_without_confirmation(temp_db):
    result = core.handle_command(
        "adicionar despesa de 10 mil reais em mercado",
        source="test-ten-mil",
        enable_tts=False,
        stt_confidence=0.95,
    )
    assert result["ok"] is True
    assert result["confirmation_required"] is False
    tx = db.get_recent_transactions(limit=1)[0]
    assert tx["amount"] == pytest.approx(10000.0, abs=1e-6)


def test_guardrail_blocks_ambiguous_amount_without_execution(temp_db):
    result = core.handle_command(
        "adicionar despesa de 1,200 reais em mercado",
        source="test-guardrail",
        enable_tts=False,
        stt_confidence=0.91,
    )
    assert result["ok"] is False
    assert result["confirmation_required"] is True
    assert "multiple_amount_candidates" in result["guardrail_reasons"]
    assert db.get_recent_transactions(limit=1) == []


def test_handle_command_outlier_only_does_not_block_clear_amount(temp_db):
    db.add_transaction("expense", 20.0, "food", ts="2026-01-01T10:00:00+00:00")
    result = core.handle_command(
        "Adicione mil reais em comida",
        source="test-outlier-only",
        enable_tts=False,
    )
    assert result["ok"] is True
    assert result["confirmation_required"] is False
    assert result["intent"] == "add_expense"
    tx = db.get_recent_transactions(limit=1)[0]
    assert tx["amount"] == pytest.approx(1000.0, abs=1e-6)
    assert tx["category"] == "food"


def test_guardrail_low_stt_allows_clear_single_amount(temp_db):
    result = core.handle_command(
        "adicionar mil reais",
        source="test-low-stt-clear",
        enable_tts=False,
        stt_confidence=0.2,
    )
    assert result["ok"] is True
    assert result["confirmation_required"] is False
    tx = db.get_recent_transactions(limit=1)[0]
    assert tx["amount"] == pytest.approx(1000.0, abs=1e-6)


def test_guardrail_low_stt_still_blocks_ambiguous_amount(temp_db):
    result = core.handle_command(
        "adicionar 1,200 reais",
        source="test-low-stt-ambiguous",
        enable_tts=False,
        stt_confidence=0.2,
    )
    assert result["ok"] is False
    assert result["confirmation_required"] is True
    assert "low_stt_confidence" in result["guardrail_reasons"]
    assert db.get_recent_transactions(limit=1) == []


def test_guardrail_confirmation_flow_executes_after_sim(temp_db):
    first = core.handle_command(
        "adicionar despesa de 1,200 reais em mercado",
        source="test-guardrail-flow",
        enable_tts=False,
        stt_confidence=0.92,
    )
    assert first["confirmation_required"] is True
    assert db.get_recent_transactions(limit=1) == []

    second = core.handle_command("sim", source="test-guardrail-flow", enable_tts=False)
    assert second["ok"] is True
    tx = db.get_recent_transactions(limit=1)[0]
    assert tx["amount"] == pytest.approx(1200.0, abs=1e-6)


def test_handle_command_overrides_balance_intent_when_action_with_amount(temp_db, monkeypatch):
    monkeypatch.setattr(core.nlu, "predict", lambda *_args, **_kwargs: ("balance", 0.93))
    result = core.handle_command(
        "adicione um saldo de vinte mil reais",
        source="test-balance-to-income",
        enable_tts=False,
        stt_confidence=0.95,
    )
    assert result["ok"] is True
    assert result["intent"] == "add_income"
    tx = db.get_recent_transactions(limit=1)[0]
    assert tx["amount"] == pytest.approx(20000.0, abs=1e-6)


def test_handle_command_vinte_e_cinco_mil_executes_without_ambiguous_prompt(temp_db):
    result = core.handle_command(
        "adicione vinte e cinco mil reais",
        source="test-vinte-e-cinco-mil",
        enable_tts=False,
        stt_confidence=0.95,
    )
    assert result["ok"] is True
    assert result["confirmation_required"] is False
    tx = db.get_recent_transactions(limit=1)[0]
    assert tx["amount"] == pytest.approx(25000.0, abs=1e-6)


def test_handle_command_overrides_income_intent_when_expense_context_present(temp_db, monkeypatch):
    monkeypatch.setattr(core.nlu, "predict", lambda *_args, **_kwargs: ("add_income", 0.98))
    result = core.handle_command(
        "adicionar mil reais em comida",
        source="test-income-to-expense-override",
        enable_tts=False,
        stt_confidence=0.95,
    )
    assert result["ok"] is True
    assert result["intent"] == "add_expense"
    tx = db.get_recent_transactions(limit=1)[0]
    assert tx["amount"] == pytest.approx(1000.0, abs=1e-6)
    assert tx["kind"] == "expense"


def test_handle_command_empty_includes_suggested_commands(temp_db):
    result = core.handle_command("", source="test-empty", enable_tts=False)
    assert result["ok"] is False
    assert isinstance(result.get("suggested_commands"), list)
    assert result["suggested_commands"]


def test_handle_command_unknown_includes_suggested_commands(temp_db):
    result = core.handle_command("xpto comando sem sentido", source="test-unknown", enable_tts=False)
    assert isinstance(result.get("suggested_commands"), list)
    assert result["suggested_commands"]
