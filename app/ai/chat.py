import re
from typing import Dict, Iterable, List


INTENT_LABELS_PT = {
    "add_expense": "Registrar despesa",
    "add_income": "Registrar receita",
    "balance": "Consultar saldo",
    "last_expenses": "Listar despesas recentes",
    "financial_tip": "Receber dica financeira",
    "total_this_month": "Ver total do mês",
    "set_budget": "Definir orçamento",
    "plan_expense": "Planejar despesa recorrente",
    "plan_income": "Planejar receita recorrente",
    "add_goal": "Criar meta",
    "remove_goal": "Remover meta",
    "list_goals": "Listar metas",
    "contribute_goal": "Registrar aporte em meta",
    "predict_spending_month": "Prever gastos do mês",
    "planner_overview": "Mostrar planejamento",
    "explain_stack": "Explicar funcionamento da IA",
    "simulate_scenario": "Simular cenário",
    "undo_last": "Desfazer último lançamento",
    "invert_last": "Inverter último lançamento",
    "show_alerts": "Mostrar alertas",
    "show_profile": "Mostrar perfil financeiro",
    "explain_forecast": "Explicar previsão",
    "help": "Mostrar comandos disponíveis",
}


def _format_confidence(conf: float | None) -> str:
    if conf is None:
        return "-"
    try:
        return f"{float(conf) * 100:.0f}%"
    except (TypeError, ValueError):
        return "-"


def _alert_summary(level: str | None, title: object, message: object) -> str:
    title_text = str(title or "").strip()
    message_text = str(message or "").strip()
    if not title_text or not message_text:
        return ""

    key = str(level or "info").strip().lower()
    if key == "critical":
        lead = "Alerta crítico"
    elif key == "warning":
        lead = "Ponto de atenção"
    else:
        lead = "Observação importante"
    return f"{lead}: {title_text}. {message_text}"


def _intent_label(intent: str | None) -> str:
    key = str(intent or "").strip().lower()
    if not key:
        return "Comando"
    return INTENT_LABELS_PT.get(key, key.replace("_", " "))


def compose_reply(
    base_reply: str,
    intent: str,
    summary: Dict[str, object],
    planner: Dict[str, object],
    alerts: Iterable[Dict[str, object]] | None,
    tips: List[str] | None = None,
    forecast_meta: Dict[str, object] | None = None,
    suggestions: List[Dict[str, object]] | None = None,
) -> str:
    """Compose the visual reply.

    Rule: only answer what was asked.
    - No unsolicited tips appended to unrelated intents.
    - Forecast transparency only for predict_spending_month.
    - Unknown intent gets suggested alternatives.
    """
    base = str(base_reply or "").strip()
    parts = [base] if base else []

    if intent == "unknown" and suggestions:
        hints = []
        for suggestion in suggestions[:3]:
            label = _intent_label(suggestion.get("intent"))
            example = str(suggestion.get("example") or "").strip()
            if example:
                hints.append(f"{label} — ex.: \"{example}\"")
        if hints:
            parts.append("Não entendi bem. Talvez você quis dizer:\n" + "\n".join(f"• {h}" for h in hints))

    return "\n".join(part for part in parts if part)


# ---------------------------------------------------------------------------
# TTS-optimised reply: concise, conversational, speech-friendly
# ---------------------------------------------------------------------------

_CURRENCY_RE = re.compile(r"R\$\s*([\d.,]+)")
_PERCENT_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")


def _speak_currency(m: re.Match) -> str:
    """R$ 1.250,00 → '1250 reais' (simplified for speech clarity)."""
    raw = m.group(1).replace(".", "").replace(",", ".")
    try:
        val = float(raw)
    except ValueError:
        return m.group(0)
    if val == int(val):
        intval = int(val)
        return f"{intval} {'real' if intval == 1 else 'reais'}"
    return f"{val:.2f} reais".replace(".", ",")


def _speak_percent(m: re.Match) -> str:
    """42% → 'quarenta e dois por cento' — keeps numeric for brevity."""
    return f"{m.group(1)} por cento"


def _humanize_for_speech(text: str) -> str:
    """Light transformations that make written Portuguese sound natural when read aloud."""
    text = _CURRENCY_RE.sub(_speak_currency, text)
    text = _PERCENT_RE.sub(_speak_percent, text)
    text = text.replace(" - ", ", ").replace(" — ", ", ")
    text = re.sub(r"\(ex\.?:.*?\)", "", text)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip()


def _shorten_base_reply(text: str, max_sentences: int = 3) -> str:
    """Keep only the first *max_sentences* sentences of a potentially long reply."""
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    if len(sentences) <= max_sentences:
        return text.strip()
    shortened = " ".join(sentences[:max_sentences])
    if not shortened.endswith((".", "!", "?")):
        shortened += "."
    return shortened


def compose_tts_reply(
    base_reply: str,
    intent: str,
    alerts: Iterable[Dict[str, object]] | None,
    tips: List[str] | None = None,
    forecast_meta: Dict[str, object] | None = None,
    suggestions: List[Dict[str, object]] | None = None,
) -> str:
    """Build a short, natural-sounding version of the reply for TTS.

    Design rules
    ─────────────
    • Only answer what was asked — never add unsolicited tips.
    • Visual-only intents (lists, tables, stack) get a single summary sentence.
    • Transaction confirmations: first sentence only (already concise).
    • Financial tip: read the tip directly, no prefix.
    • Unknown intent: brief "não entendi" without reading the full suggestion list.
    """
    base = str(base_reply or "").strip()

    # Intents whose full reply is a visual list — TTS only needs a brief intro.
    _LIST_INTENTS = {
        "last_expenses", "list_goals", "planner_overview",
        "show_alerts", "help", "explain_stack", "explain_forecast",
        "simulate_scenario",
    }

    if intent in _LIST_INTENTS:
        first_line = base.split("\n")[0].strip() if "\n" in base else base
        return _humanize_for_speech(_shorten_base_reply(first_line, max_sentences=1))

    if intent == "financial_tip":
        # Tip is the full answer — read it (up to 2 sentences)
        return _humanize_for_speech(_shorten_base_reply(base, max_sentences=2))

    if intent == "show_profile":
        # Profile is prose — first sentence is enough
        return _humanize_for_speech(_shorten_base_reply(base, max_sentences=1))

    if intent == "unknown":
        return "Não entendi bem esse pedido. Veja as sugestões no chat."

    # All other intents: first sentence of the base reply (the core action/answer)
    first_sentence = _shorten_base_reply(base, max_sentences=1)
    return _humanize_for_speech(first_sentence)
