import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import nlu


def test_is_ptbr_text_accepts_portuguese_and_blocks_english():
    assert nlu.is_ptbr_text("adicione vinte e cinco mil reais")
    assert nlu.is_ptbr_text("adicionar despesa de 1200 reais em mercado")
    assert not nlu.is_ptbr_text("add income of 100 dollars")
    assert not nlu.is_ptbr_text("show my balance")


def test_prepare_samples_filters_non_pt_unknown_and_caps_per_intent():
    raw = []
    for idx in range(nlu.MAX_SAMPLES_PER_INTENT + 40):
        raw.append((f"adicionar receita de {idx + 1} reais", "add_income"))
    raw.extend(
        [
            ("add income of 100 dollars", "add_income"),
            ("adicionar receita de 100 reais", "unknown"),
            ("adicionar receita de 100 reais", "add_income"),
        ]
    )

    prepared = nlu._prepare_samples(raw)
    income_count = sum(1 for _, intent in prepared if intent == "add_income")

    assert income_count == nlu.MAX_SAMPLES_PER_INTENT
    assert all(nlu.is_ptbr_text(text) for text, _ in prepared)
    assert all(intent != "unknown" for _, intent in prepared)


def test_balanced_limit_keeps_coverage_from_start_middle_and_end():
    phrases = list(nlu._iter_income_phrases())
    selected = nlu._balanced_limit(phrases, limit=60)

    assert len(selected) == 60
    joined = " ".join(selected).lower()
    assert "adicionar" in joined
    assert "coloque" in joined
    assert any(token in joined for token in ("recebi", "entrada de", "credito de", "caiu"))
    assert "vinte e cinco mil reais" in joined


@pytest.mark.parametrize(
    ("text", "expected_intent"),
    [
        ("adicione vinte e cinco mil reais", "add_income"),
        ("adicione um saldo de vinte mil reais", "add_income"),
        ("adicionar vinte e cinco mil reais em comida", "add_expense"),
        ("mostrar ultimas despesas", "last_expenses"),
        ("simular 6 meses", "simulate_scenario"),
        ("mostrar alertas", "show_alerts"),
    ],
)
def test_predict_handles_critical_voice_commands(text, expected_intent):
    intent, confidence = nlu.predict(text)
    assert intent == expected_intent
    assert confidence >= 0.35


def test_training_quality_report_minimum_accuracy():
    report = nlu.training_quality_report(nlu._model)
    assert report["total"] >= 20
    assert report["accuracy"] >= 0.9
    assert report["hits"] >= int(report["total"] * 0.9)
