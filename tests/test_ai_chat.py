import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.ai import chat


def test_compose_reply_unknown_uses_human_friendly_intent_labels():
    out = chat.compose_reply(
        base_reply="Desculpe, não entendi.",
        intent="unknown",
        summary={},
        planner={},
        alerts=[],
        tips=[],
        suggestions=[
            {
                "intent": "add_income",
                "example": "adicionar receita de 100 reais",
                "score": 0.9,
            }
        ],
    )
    assert "Registrar receita" in out
    assert "add_income" not in out


def test_compose_reply_does_not_inject_alerts_unless_user_requests():
    """Alerts should only surface when the user explicitly asks (intent=show_alerts).

    For any other intent, the response stays focused on the user's original request
    and does not push unsolicited 'Ponto de atenção' / 'Alerta crítico' lines.
    """
    out = chat.compose_reply(
        base_reply="Neste mes voce tem R$0,00 em entradas e R$60,00 em saidas.",
        intent="total_this_month",
        summary={},
        planner={},
        alerts=[
            {
                "level": "critical",
                "title": "Saldo projetado negativo",
                "message": "O planejamento indica saldo abaixo de zero no fim do mes.",
            }
        ],
        tips=["Revise as maiores despesas do mes e veja quais podem ser adiadas."],
    )
    assert "Alerta crítico" not in out
    assert "Ponto de atenção" not in out
    assert "Próximo passo sugerido" not in out
    assert "Uma sugestão prática para este momento" in out


def test_compose_tts_reply_does_not_inject_alerts_unless_user_requests():
    out = chat.compose_tts_reply(
        base_reply="Seu saldo é R$500,00.",
        intent="balance",
        alerts=[
            {
                "level": "critical",
                "title": "Saldo projetado negativo",
                "message": "Atencao ao mes.",
            }
        ],
        tips=["Reveja seus gastos."],
    )
    assert "Atenção:" not in out
    assert "Saldo projetado negativo" not in out
