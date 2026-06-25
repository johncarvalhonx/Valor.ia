import json
import logging
import math
import os
import re
import threading
import time
import unicodedata
import random
import statistics
import uuid
from datetime import datetime, timedelta, timezone

from . import db, nlu, tts
from .ai import alerts as ai_alerts
from .ai import chat as ai_chat
from .ai import forecast as ai_forecast
from .ai import profile as ai_profile
from .ai import tips as ai_tips
from .config import (
    BASE_DIR,
    AI_ALERT_LIMIT,
    AI_TIPS_LIMIT,
    CONFIRMATION_TTL_SECONDS,
    ENABLE_NUMERIC_GUARDRAIL,
    NUMERIC_MAX_CANDIDATES,
    NUMERIC_PARSE_CONFIDENCE_THRESHOLD,
    STT_CONFIDENCE_THRESHOLD,
)
from .number_normalizer_ptbr import (
    number_to_words_ptbr,
    parse_ptbr_number,
)

logger = logging.getLogger("voice_finance.core")

CATEGORIES = [
    "food",
    "transport",
    "health",
    "entertainment",
    "bills",
    "market",
    "housing",
    "education",
    "savings",
    "investment",
    "debt",
    "travel",
    "pharmacy",
    "clothing",
    "beauty",
    "pets",
    "subscriptions",
    "telecom",
    "fuel",
    "maintenance",
    "donations",
    "gifts",
    "gym",
    "insurance",
    "delivery",
    "kids",
    "electronics",
    "parking",
    "taxes",
    "personal_care",
    "snacks",
    "furniture",
    "gambling",
    "other",
    "general",
]

PT_CATEGORY_ALIASES = {
    # food
    "comida": "food",
    "refeicao": "food",
    "refeicoes": "food",
    "lanche": "food",
    "restaurante": "food",
    "alimentacao": "food",
    "almoco": "food",
    "janta": "food",
    "jantar": "food",
    # transport
    "transporte": "transport",
    "onibus": "transport",
    "metro": "transport",
    "trem": "transport",
    "passagem": "transport",
    "pedagio": "transport",
    # health
    "saude": "health",
    "medico": "health",
    "consulta": "health",
    "exame": "health",
    "hospital": "health",
    "plano de saude": "health",
    # entertainment
    "entretenimento": "entertainment",
    "lazer": "entertainment",
    "cinema": "entertainment",
    "show": "entertainment",
    "teatro": "entertainment",
    "festa": "entertainment",
    "balada": "entertainment",
    "bar": "entertainment",
    "happy hour": "entertainment",
    # bills
    "contas": "bills",
    "boletos": "bills",
    "boleto": "bills",
    "luz": "bills",
    "energia": "bills",
    "agua": "bills",
    "gas": "bills",
    # market
    "mercado": "market",
    "supermercado": "market",
    "feira": "market",
    "hortifruti": "market",
    "sacolao": "market",
    "acougue": "market",
    "compras do mes": "market",
    # housing
    "moradia": "housing",
    "aluguel": "housing",
    "casa": "housing",
    "condominio": "housing",
    "iptu": "housing",
    # education
    "educacao": "education",
    "escola": "education",
    "faculdade": "education",
    "curso": "education",
    "livro": "education",
    "livros": "education",
    "mensalidade escolar": "education",
    "material escolar": "education",
    # savings
    "poupanca": "savings",
    "economia": "savings",
    "reserva": "savings",
    # investment
    "investimento": "investment",
    "investimentos": "investment",
    "aplicacao": "investment",
    "acoes": "investment",
    "renda fixa": "investment",
    "tesouro": "investment",
    "cdb": "investment",
    "fundo": "investment",
    # debt
    "divida": "debt",
    "dividas": "debt",
    "emprestimo": "debt",
    "financiamento": "debt",
    "parcela": "debt",
    "cartao de credito": "debt",
    "juros": "debt",
    # travel
    "viagem": "travel",
    "viagens": "travel",
    "ferias": "travel",
    "hotel": "travel",
    "hospedagem": "travel",
    "passagem aerea": "travel",
    "aereo": "travel",
    "mala": "travel",
    # pharmacy
    "farmacia": "pharmacy",
    "drogaria": "pharmacy",
    "medicamento": "pharmacy",
    "medicamentos": "pharmacy",
    "remedio": "pharmacy",
    "remedios": "pharmacy",
    # clothing
    "roupa": "clothing",
    "roupas": "clothing",
    "vestuario": "clothing",
    "calcado": "clothing",
    "calcados": "clothing",
    "sapato": "clothing",
    "tenis": "clothing",
    "camisa": "clothing",
    "calca": "clothing",
    "blusa": "clothing",
    "jaqueta": "clothing",
    # beauty
    "beleza": "beauty",
    "estetica": "beauty",
    "salao": "beauty",
    "barbearia": "beauty",
    "cabelo": "beauty",
    "manicure": "beauty",
    "maquiagem": "beauty",
    "cosmetico": "beauty",
    "cosmeticos": "beauty",
    "cabeleireiro": "beauty",
    "sobrancelha": "beauty",
    # pets
    "pet": "pets",
    "pets": "pets",
    "petshop": "pets",
    "veterinario": "pets",
    "racao": "pets",
    "animal": "pets",
    "cachorro": "pets",
    "gato": "pets",
    "banho e tosa": "pets",
    # subscriptions
    "assinatura": "subscriptions",
    "assinaturas": "subscriptions",
    "streaming": "subscriptions",
    "netflix": "subscriptions",
    "spotify": "subscriptions",
    "disney": "subscriptions",
    "amazon prime": "subscriptions",
    "hbo": "subscriptions",
    "youtube premium": "subscriptions",
    "globoplay": "subscriptions",
    "deezer": "subscriptions",
    # telecom
    "telefone": "telecom",
    "celular": "telecom",
    "internet": "telecom",
    "wifi": "telecom",
    "plano de celular": "telecom",
    "operadora": "telecom",
    "recarga": "telecom",
    # fuel
    "combustivel": "fuel",
    "gasolina": "fuel",
    "etanol": "fuel",
    "alcool": "fuel",
    "diesel": "fuel",
    "posto": "fuel",
    "abastecimento": "fuel",
    "abastecer": "fuel",
    # maintenance
    "manutencao": "maintenance",
    "conserto": "maintenance",
    "reparo": "maintenance",
    "mecanico": "maintenance",
    "oficina": "maintenance",
    "borracheiro": "maintenance",
    "eletricista": "maintenance",
    "encanador": "maintenance",
    "pedreiro": "maintenance",
    # donations
    "doacao": "donations",
    "doacoes": "donations",
    "caridade": "donations",
    "dizimo": "donations",
    "oferta": "donations",
    "igreja": "donations",
    "esmola": "donations",
    # gifts
    "presente": "gifts",
    "presentes": "gifts",
    "lembranca": "gifts",
    "mimo": "gifts",
    "aniversario": "gifts",
    # gym
    "academia": "gym",
    "esporte": "gym",
    "fitness": "gym",
    "musculacao": "gym",
    "crossfit": "gym",
    "pilates": "gym",
    "yoga": "gym",
    "natacao": "gym",
    "luta": "gym",
    "corrida": "gym",
    # insurance
    "seguro": "insurance",
    "seguros": "insurance",
    "seguro auto": "insurance",
    "seguro carro": "insurance",
    "seguro vida": "insurance",
    "seguro residencial": "insurance",
    "protecao veicular": "insurance",
    # delivery
    "delivery": "delivery",
    "ifood": "delivery",
    "rappi": "delivery",
    "uber eats": "delivery",
    "entrega": "delivery",
    "app de comida": "delivery",
    "pedido": "delivery",
    "marmita": "delivery",
    # kids
    "filho": "kids",
    "filhos": "kids",
    "crianca": "kids",
    "bebe": "kids",
    "creche": "kids",
    "fralda": "kids",
    "fraldas": "kids",
    "brinquedo": "kids",
    "brinquedos": "kids",
    "escola infantil": "kids",
    "pediatra": "kids",
    "pensao": "kids",
    # electronics
    "eletronico": "electronics",
    "eletronicos": "electronics",
    "notebook": "electronics",
    "computador": "electronics",
    "tecnologia": "electronics",
    "fone": "electronics",
    "fone de ouvido": "electronics",
    "carregador": "electronics",
    "celular novo": "electronics",
    "tablet": "electronics",
    "videogame": "electronics",
    "console": "electronics",
    # parking
    "estacionamento": "parking",
    "valet": "parking",
    "zona azul": "parking",
    "garagem": "parking",
    # taxes
    "imposto": "taxes",
    "impostos": "taxes",
    "taxa": "taxes",
    "taxas": "taxes",
    "tributo": "taxes",
    "ipva": "taxes",
    "ir": "taxes",
    "irpf": "taxes",
    "inss": "taxes",
    "darf": "taxes",
    "mei": "taxes",
    "das": "taxes",
    # personal_care
    "higiene": "personal_care",
    "cuidado pessoal": "personal_care",
    "cuidados pessoais": "personal_care",
    "shampoo": "personal_care",
    "sabonete": "personal_care",
    "desodorante": "personal_care",
    "perfume": "personal_care",
    "protetor solar": "personal_care",
    "escova de dente": "personal_care",
    "pasta de dente": "personal_care",
    # snacks
    "cafezinho": "snacks",
    "padaria": "snacks",
    "lanchonete": "snacks",
    "cafe": "snacks",
    "salgado": "snacks",
    "doceria": "snacks",
    "sorveteria": "snacks",
    "sorvete": "snacks",
    "acai": "snacks",
    "bomboniere": "snacks",
    "pastel": "snacks",
    # furniture
    "movel": "furniture",
    "moveis": "furniture",
    "decoracao": "furniture",
    "colchao": "furniture",
    "sofa": "furniture",
    "mesa": "furniture",
    "cadeira": "furniture",
    "estante": "furniture",
    "cama": "furniture",
    # gambling
    "aposta": "gambling",
    "apostas": "gambling",
    "loteria": "gambling",
    "jogo": "gambling",
    "bet": "gambling",
    "cassino": "gambling",
    "bingo": "gambling",
    "rifa": "gambling",
    # other / general
    "outros": "other",
    "geral": "general",
}

CATEGORY_LABELS_PT = {
    "food": "alimentação",
    "transport": "transporte",
    "health": "saúde",
    "entertainment": "lazer",
    "bills": "contas",
    "market": "mercado",
    "housing": "moradia",
    "education": "educação",
    "savings": "poupança",
    "investment": "investimentos",
    "debt": "dívidas",
    "travel": "viagens",
    "pharmacy": "farmácia",
    "clothing": "vestuário",
    "beauty": "beleza",
    "pets": "pets",
    "subscriptions": "assinaturas",
    "telecom": "telefone/internet",
    "fuel": "combustível",
    "maintenance": "manutenção",
    "donations": "doações",
    "gifts": "presentes",
    "gym": "academia",
    "insurance": "seguros",
    "delivery": "delivery",
    "kids": "filhos",
    "electronics": "eletrônicos",
    "parking": "estacionamento",
    "taxes": "impostos",
    "personal_care": "cuidados pessoais",
    "snacks": "cafeteria/lanches",
    "furniture": "móveis/decoração",
    "gambling": "apostas",
    "other": "outros",
    "general": "geral",
}

ALERT_LEVEL_LABELS_PT = {
    "critical": "CRÍTICO",
    "warning": "ATENÇÃO",
    "info": "INFORMATIVO",
}

FINANCIAL_TIPS = [
    "Separe 10% da renda mensal para reservas antes de gastar com lazer.",
    "Orçamentos por categoria evitam surpresas; revise semanalmente o uso.",
    "Planeje despesas recorrentes (aluguel, internet) antes das variáveis.",
    "Evite parcelar compras de curto prazo; prefira pagar à vista com desconto.",
    "Construa uma reserva de emergência entre 3 e 6 meses das despesas.",
    "Classifique gastos como necessidade, conforto ou luxo para priorizar cortes.",
    "Negocie tarifas e serviços anuais uma vez por ano para reduzir custos fixos.",
]

SUPPORTED_CURRENCIES = {"brl", "real", "reais"}

CADENCE_FACTORS = {
    "once": 1.0,
    "daily": 30.0,
    "weekly": 4.33,
    "biweekly": 2.17,
    "monthly": 1.0,
    "quarterly": 1.0 / 3.0,
    "yearly": 1.0 / 12.0,
}

CADENCE_LABELS_PT = {
    "once": "pontual",
    "daily": "diária",
    "weekly": "semanal",
    "biweekly": "quinzenal",
    "monthly": "mensal",
    "quarterly": "trimestral",
    "yearly": "anual",
}

CRITICAL_AMOUNT_INTENTS = {
    "add_expense",
    "add_income",
    "set_budget",
    "plan_expense",
    "plan_income",
    "add_goal",
    "contribute_goal",
}

DEFAULT_COMMAND_SUGGESTIONS = [
    "qual meu saldo",
    "mostrar planejamento financeiro",
    "simular 6 meses",
    "mostrar alertas",
    "criar meta viagem de 5000",
]

FOLLOW_UP_SUGGESTIONS_BY_INTENT = {
    "add_expense": [
        "quanto gastei neste mes",
        "mostrar alertas",
        "desfazer ultima transacao",
    ],
    "add_income": [
        "qual meu saldo",
        "mostrar planejamento financeiro",
        "simular 6 meses",
    ],
    "balance": [
        "quanto gastei neste mes",
        "mostrar alertas",
        "me de uma dica financeira",
    ],
    "total_this_month": [
        "mostrar ultimas despesas",
        "mostrar alertas",
        "mostrar planejamento financeiro",
    ],
    "last_expenses": [
        "quanto gastei neste mes",
        "mostrar alertas",
        "desfazer ultima transacao",
    ],
    "financial_tip": [
        "mostrar perfil financeiro",
        "mostrar alertas",
        "mostrar planejamento financeiro",
    ],
    "show_alerts": [
        "mostrar perfil financeiro",
        "mostrar planejamento financeiro",
        "me de uma dica financeira",
    ],
    "show_profile": [
        "mostrar alertas",
        "me de uma dica financeira",
        "simular 6 meses",
    ],
    "planner_overview": [
        "simular 6 meses",
        "mostrar alertas",
        "explicar previsao do mes",
    ],
    "predict_spending_month": [
        "mostrar planejamento financeiro",
        "mostrar alertas",
        "simular 6 meses",
    ],
    "explain_forecast": [
        "prever gastos deste mes",
        "mostrar planejamento financeiro",
        "simular 6 meses",
    ],
    "simulate_scenario": [
        "mostrar alertas",
        "mostrar perfil financeiro",
        "mostrar planejamento financeiro",
    ],
    "set_budget": [
        "mostrar planejamento financeiro",
        "mostrar alertas",
        "quanto gastei neste mes",
    ],
    "plan_expense": [
        "mostrar planejamento financeiro",
        "simular 6 meses",
        "mostrar alertas",
    ],
    "plan_income": [
        "mostrar planejamento financeiro",
        "simular 6 meses",
        "qual meu saldo",
    ],
    "add_goal": [
        "mostrar minhas metas",
        "mostrar planejamento financeiro",
        "simular 6 meses",
    ],
    "list_goals": [
        "criar meta viagem de 5000",
        "mostrar planejamento financeiro",
        "simular 6 meses",
    ],
    "contribute_goal": [
        "mostrar minhas metas",
        "qual meu saldo",
        "mostrar planejamento financeiro",
    ],
    "remove_goal": [
        "mostrar minhas metas",
        "criar meta viagem de 5000",
        "qual meu saldo",
    ],
    "undo_last": [
        "qual meu saldo",
        "mostrar ultimas despesas",
        "quanto gastei neste mes",
    ],
    "invert_last": [
        "qual meu saldo",
        "mostrar ultimas despesas",
    ],
    "help": [
        "qual meu saldo",
        "me de uma dica financeira",
        "mostrar alertas",
    ],
    "explain_stack": [
        "mostrar perfil financeiro",
        "mostrar planejamento financeiro",
    ],
}

_PENDING_CONFIRMATIONS: dict[str, dict] = {}

_voicelog_lock = threading.Lock()
VOICELOG_PATH = os.path.join(BASE_DIR, "voicelog.txt")
_voicelog_sequence = 0
_voicelog_session_started_iso: str | None = None
_voicelog_global = {
    "total": 0,
    "ok": 0,
    "latency_sum_ms": 0.0,
    "latency_min_ms": None,
    "latency_max_ms": None,
}
_voicelog_by_intent: dict[str, dict] = {}


def _voicelog_enabled() -> bool:
    merged = (
        os.getenv("VALORIA_VOICELOG") or os.getenv("VALORIA_SESSION_STATS") or ""
    ).strip().lower()
    if merged in {"0", "false", "no", "off"}:
        return False
    if merged in {"1", "true", "yes", "on", "force"}:
        return True
    import sys

    return "pytest" not in sys.modules


def _fmt_latency_ms_display(value):
    try:
        if value is None:
            return "—"
        return f"{float(value):.2f}"
    except (TypeError, ValueError):
        return "—"


def _voicelog_bump_globals(lat_ms: float, ok: bool) -> None:
    g = _voicelog_global
    g["total"] += 1
    if ok:
        g["ok"] += 1
    g["latency_sum_ms"] += lat_ms
    if g["latency_min_ms"] is None or lat_ms < g["latency_min_ms"]:
        g["latency_min_ms"] = lat_ms
    if g["latency_max_ms"] is None or lat_ms > g["latency_max_ms"]:
        g["latency_max_ms"] = lat_ms


def _voicelog_bump_intent(intent: str, lat_ms: float, ok: bool) -> None:
    b = _voicelog_by_intent.setdefault(
        intent,
        {
            "total": 0,
            "ok": 0,
            "latency_sum_ms": 0.0,
            "latency_min_ms": None,
            "latency_max_ms": None,
        },
    )
    b["total"] += 1
    if ok:
        b["ok"] += 1
    b["latency_sum_ms"] += lat_ms
    if b["latency_min_ms"] is None or lat_ms < b["latency_min_ms"]:
        b["latency_min_ms"] = lat_ms
    if b["latency_max_ms"] is None or lat_ms > b["latency_max_ms"]:
        b["latency_max_ms"] = lat_ms


def _voicelog_summary_lines_after_current_command() -> list[str]:
    g = _voicelog_global
    n = g["total"]
    ok_n = g["ok"]
    rate_pct = round(100.0 * ok_n / n, 2) if n else 0.0
    avg_ms = round(g["latency_sum_ms"] / n, 3) if n else None

    lines = [
        "──────────────────────────────────────────────────────────────────────────────",
        "Resumo acumulado neste processo (até este comando inclusive)",
        f"  Comandos · sucessos · taxa de acerto .................: {n} · {ok_n} · {rate_pct}%",
        "  Tempo de resposta (ms) média · mín · máx .............:"
        f" {_fmt_latency_ms_display(avg_ms)} · {_fmt_latency_ms_display(g['latency_min_ms'])} ·"
        f" {_fmt_latency_ms_display(g['latency_max_ms'])}",
    ]
    lines.append("  Por intenção:")
    for intent_key in sorted(_voicelog_by_intent):
        bi = _voicelog_by_intent[intent_key]
        nt = bi["total"]
        okt = bi["ok"]
        rt = round(100.0 * okt / nt, 2) if nt else 0.0
        avgi = round(bi["latency_sum_ms"] / nt, 3) if nt else None
        lines.append(
            f"    [{intent_key}] {nt}x · OK {okt} ({rt}%) ·"
            f" média {_fmt_latency_ms_display(avgi)} ·"
            f" {_fmt_latency_ms_display(bi['latency_min_ms'])}/"
            f"{_fmt_latency_ms_display(bi['latency_max_ms'])}",
        )
    lines.append("")
    return lines


def _append_voicelog_entry(row: dict) -> None:
    """Acrescenta um bloco textual em voicelog.txt e atualiza acumulados na memória."""
    if not _voicelog_enabled():
        return

    global _voicelog_sequence, _voicelog_session_started_iso

    try:
        lat_ms = float(row.get("latencia_ms") or 0.0)
    except (TypeError, ValueError):
        lat_ms = 0.0

    intent = row.get("intencao") or "unknown"
    ok = bool(row.get("sucesso"))

    with _voicelog_lock:
        if _voicelog_session_started_iso is None:
            _voicelog_session_started_iso = datetime.now(timezone.utc).isoformat(
                timespec="seconds",
            )

        try:
            needs_banner = (
                not os.path.exists(VOICELOG_PATH)
                or os.path.getsize(VOICELOG_PATH) == 0
            )
        except OSError:
            needs_banner = True

        _voicelog_sequence += 1
        seq_n = _voicelog_sequence
        _voicelog_bump_globals(lat_ms, ok)
        _voicelog_bump_intent(intent, lat_ms, ok)

        try:
            with open(VOICELOG_PATH, "a", encoding="utf-8", newline="\n") as fh:
                if needs_banner:
                    fh.write(
                        "\n".join(
                            (
                                "=" * 78,
                                "VALOR.IA · Registro de comandos (voicelog.txt)",
                                f"PID: {os.getpid()} · arquivo iniciado neste momento (UTC)",
                                _voicelog_session_started_iso,
                                "Cada bloco é escrito assim que um comando termina neste processo.",
                                "=" * 78,
                                "",
                            )
                        ),
                    )

                entrada = (
                    "",
                    "*" * 78,
                    f"COMANDO #{seq_n} · {row.get('horario_utc', '')}",
                    "*" * 78,
                    f"  Origem / fonte ........: {row.get('origem', '')}",
                    f"  ID de correlação ......: {row.get('correlation_id') or '—'}",
                    f"  Texto recebido ........: {row.get('comando_texto', '')}",
                    f"  Intenção detectada ....: {intent}",
                    f"  Sucesso (execução) ....: {'SIM' if ok else 'NÃO'}",
                    f"  Tempo de resposta .....: {_fmt_latency_ms_display(lat_ms)} ms",
                )

                fh.write("\n".join(entrada) + "\n")
                fh.write("\n".join(_voicelog_summary_lines_after_current_command()))
        except OSError:
            logger.exception("Não foi possível gravar o voicelog em %s", VOICELOG_PATH)


def _record_session_command(
    *,
    source: str,
    intent: str,
    texto_bruto: str,
    sucesso: bool,
    latency_ms: float,
    correlation_id: str | None,
) -> None:
    row = {
        "horario_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "origem": source,
        "intencao": intent,
        "comando_texto": _safe_log_text(texto_bruto or ""),
        "sucesso": bool(sucesso),
        "latencia_ms": round(float(latency_ms), 3),
        "correlation_id": correlation_id,
    }
    _append_voicelog_entry(row)

def _extract_word_number(text: str):
    """
    Converte um trecho textual de numero em valor numerico.
    Returns None when nothing can be parsed.
    """
    if not text:
        return None
    parsed = parse_ptbr_number(text)
    return parsed.value if parsed.value is not None else None

def _normalize(text: str) -> str:
    if not text:
        return ""
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(ch)
    ).lower()


def _format_money(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return "R$0,00"
    formatted = f"{value:,.2f}"
    formatted = formatted.replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R${formatted}"


def _format_percent(value):
    if value is None:
        return "-"
    try:
        return f"{float(value):.1f}%"
    except (TypeError, ValueError):
        return "-"


def _alert_level_label(level: str | None) -> str:
    key = str(level or "info").strip().lower()
    return ALERT_LEVEL_LABELS_PT.get(key, ALERT_LEVEL_LABELS_PT["info"])


def _alert_reply_text(alert: dict | None) -> str:
    if not isinstance(alert, dict):
        return ""
    title = str(alert.get("title") or "").strip()
    message = str(alert.get("message") or "").strip()
    if not title or not message:
        return ""

    key = str(alert.get("level") or "info").strip().lower()
    if key == "critical":
        lead = "Alerta crítico"
    elif key == "warning":
        lead = "Ponto de atenção"
    else:
        lead = "Observação"
    return f"{lead}: {title}. {message}"


def _format_month_horizon(months: int | float | None) -> str:
    try:
        value = max(1, int(round(float(months or 1))))
    except (TypeError, ValueError):
        value = 1
    words = number_to_words_ptbr(value) or str(value)
    if value == 1:
        return "um mes"
    return f"{words} meses"


def _display_category(category: str) -> str:
    if not category:
        return "geral"
    return CATEGORY_LABELS_PT.get(category, category)


def _month_range_utc(base_dt=None):
    now = base_dt or datetime.now(timezone.utc)
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if now.month == 12:
        end = now.replace(year=now.year + 1, month=1, day=1,
                          hour=0, minute=0, second=0, microsecond=0)
    else:
        end = now.replace(month=now.month + 1, day=1,
                          hour=0, minute=0, second=0, microsecond=0)
    return start, end


def _extract_goal_name(text: str):
    if not text:
        return None
    quoted = re.search(r"[\"'“”](.+?)[\"'“”]", text)
    if quoted:
        candidate = quoted.group(1).strip()
        if candidate:
            return candidate

    patterns = [
        r"(?:meta|objetivo|sonho)\s+(?:chamada|chamado|de|para)?\s*([\w\s\-_\/]{2,})",
        r"(?:para|na|no|a)\s+(?:meta|objetivo)\s+([\w\s\-_\/]{2,})",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if not match:
            continue
        candidate = match.group(1)
        candidate = re.split(r"\b(em|para|por|ate|com)\b", candidate, maxsplit=1)[0]
        candidate = re.sub(r"[\d.,]+", " ", candidate)
        candidate = re.sub(
            r"\b(reais|real|brl|meses|anos)\b",
            " ",
            candidate,
            flags=re.IGNORECASE,
        )
        candidate = re.sub(r"\s{2,}", " ", candidate).strip(" -_/")
        if len(candidate) >= 2:
            return candidate
    return None


def _normalize_goal_name(name: str) -> str:
    return re.sub(r"\s+", " ", str(name or "")).strip()


def _detect_cadence(normalized_text: str):
    if not normalized_text:
        return None
    if re.search(r"\b(uma vez|unica|pontual)\b", normalized_text):
        return "once"
    if re.search(r"\b(diari[ao]|por dia)\b", normalized_text):
        return "daily"
    if re.search(r"\b(semanal|por semana)\b", normalized_text):
        return "weekly"
    if re.search(r"\b(quinzenal)\b", normalized_text):
        return "biweekly"
    if re.search(r"\b(trimestral)\b", normalized_text):
        return "quarterly"
    if re.search(r"\b(anual|por ano)\b", normalized_text):
        return "yearly"
    if re.search(r"\b(mensal|por mes|ao mes|recorrente)\b", normalized_text):
        return "monthly"
    return None


def _extract_months(normalized_text: str):
    if not normalized_text:
        return None
    match = re.search(
        r"\b(?:em|para|dentro de)\s+([a-z0-9\s.,-]+?)\s+(meses)\b",
        normalized_text,
    )
    if match:
        parsed = parse_ptbr_number(match.group(1))
        if parsed.value is not None:
            return int(round(float(parsed.value)))
    match = re.search(
        r"\b(?:em|para|dentro de)\s+([a-z0-9\s.,-]+?)\s+(anos|ano)\b",
        normalized_text,
    )
    if match:
        parsed = parse_ptbr_number(match.group(1))
        if parsed.value is not None:
            return int(round(float(parsed.value))) * 12
    return None


def _extract_number_from_text(fragment: str):
    parsed = parse_ptbr_number(fragment or "")
    if parsed.value is None:
        return None
    try:
        return float(parsed.value)
    except (TypeError, ValueError):
        return None


def extract_slots(text: str):
    t = (text or "").lower()
    normalized = _normalize(text)
    amount = None
    n = None
    category = None
    currency = None
    percent = None
    months = None
    cadence = None
    goal_name = None

    parse_result = parse_ptbr_number(text or "")
    amount = parse_result.value if parse_result.value is not None else None
    amount_candidates = list(parse_result.candidates or [])[:NUMERIC_MAX_CANDIDATES]
    amount_confidence = float(parse_result.confidence or 0.0)
    amount_warnings = list(parse_result.warnings or [])

    # Detect currency mentions
    for token in re.findall(r"[a-z]+", t):
        if token in SUPPORTED_CURRENCIES:
            currency = token
            break

    # Percentuais (ex.: "80%" ou "80 por cento")
    pct_match = re.search(r"(\d+[.,]?\d*)\s*%", t) or re.search(r"(\d+[.,]?\d*)\s*(por cento)", t)
    if pct_match:
        try:
            percent = float(pct_match.group(1).replace(",", "."))
        except ValueError:
            percent = None
    else:
        pct_words = re.search(r"([a-z\s]+)\s+(por cento)\b", normalized)
        if pct_words:
            percent = _extract_number_from_text(pct_words.group(1))

    match = re.search(r"(?:ultimas?)\s+(\d+)", normalized)
    if match:
        try:
            n = int(match.group(1))
        except ValueError:
            n = None
    if n is None:
        match = re.search(r"ultimas?\s+([a-z\s.,-]+?)\s+(despesas|gastos)", normalized)
        if match:
            parsed_n = _extract_number_from_text(match.group(1))
            if parsed_n is not None:
                n = int(round(parsed_n))

    for cat in CATEGORIES:
        if cat in t:
            category = cat
            break
    if not category:
        for alias, canonical in PT_CATEGORY_ALIASES.items():
            if alias in normalized:
                category = canonical
                break

    cadence = _detect_cadence(normalized)
    months = _extract_months(normalized)
    goal_name = _extract_goal_name(text)

    return {
        "amount": amount,
        "amount_confidence": amount_confidence,
        "amount_candidates": amount_candidates,
        "amount_warnings": amount_warnings,
        "amount_spans": list(parse_result.spans or []),
        "normalized_text": parse_result.normalized_text or normalized,
        "n": n,
        "category": category,
        "currency": currency,
        "percent": percent,
        "months": months,
        "cadence": cadence,
        "goal_name": goal_name,
    }


def _new_correlation_id() -> str:
    return f"cmd-{uuid.uuid4().hex[:12]}"


def _safe_log_text(text: str, max_len: int = 220) -> str:
    if not text:
        return ""
    cleaned = re.sub(r"\s+", " ", str(text)).strip()
    cleaned = re.sub(r"\b\d{9,}\b", "<numero-oculto>", cleaned)
    if len(cleaned) > max_len:
        return cleaned[: max_len - 3] + "..."
    return cleaned


def _amount_kind_for_intent(intent: str) -> str | None:
    if intent in {"add_expense", "plan_expense", "set_budget"}:
        return "expense"
    if intent in {"add_income", "plan_income"}:
        return "income"
    return None


def _amount_candidates_from_slots(slots: dict) -> list[dict]:
    candidates: list[dict] = []
    for candidate in slots.get("amount_candidates") or []:
        try:
            value = float(candidate.get("value"))
            confidence = float(candidate.get("confidence", 0.0))
        except (TypeError, ValueError):
            continue
        candidates.append(
            {
                "value": value,
                "confidence": max(0.0, min(confidence, 1.0)),
                "text": candidate.get("text") or "",
                "warnings": list(candidate.get("warnings") or []),
                "source": candidate.get("source") or "unknown",
            }
        )

    amount = slots.get("amount")
    if amount is not None:
        try:
            selected_value = float(amount)
            selected_conf = float(slots.get("amount_confidence", 0.0))
            candidates.append(
                {
                    "value": selected_value,
                    "confidence": max(0.0, min(selected_conf, 1.0)),
                    "text": "",
                    "warnings": list(slots.get("amount_warnings") or []),
                    "source": "selected",
                }
            )
        except (TypeError, ValueError):
            pass

    dedup: dict[float, dict] = {}
    for candidate in candidates:
        key = round(candidate["value"], 6)
        previous = dedup.get(key)
        if previous is None or candidate["confidence"] > previous["confidence"]:
            dedup[key] = candidate

    ordered = sorted(dedup.values(), key=lambda item: (item["confidence"], abs(item["value"])), reverse=True)
    return ordered[:NUMERIC_MAX_CANDIDATES]


def _rank_amount_candidates_with_context(intent: str, slots: dict) -> list[dict]:
    candidates = _amount_candidates_from_slots(slots)
    if not candidates:
        return []

    kind = _amount_kind_for_intent(intent)
    category = slots.get("category")
    history_values: list[float] = []
    try:
        for _, row_kind, amount, row_category in db.all_rows():
            if kind and row_kind != kind:
                continue
            if category and row_category and row_category != category:
                continue
            history_values.append(abs(float(amount)))
    except Exception:
        logger.debug("Unable to load historical values for contextual ranking", exc_info=True)
        history_values = []

    median_value = statistics.median(history_values) if history_values else None

    ranked: list[dict] = []
    for candidate in candidates:
        adjusted = float(candidate["confidence"])
        context_reasons = []

        if median_value and median_value > 0:
            ratio = abs(candidate["value"]) / median_value
            if 0.8 <= ratio <= 1.25:
                adjusted += 0.08
                context_reasons.append("close_to_historical_range")
            elif ratio < 0.7 or ratio > 1.6:
                adjusted -= 0.08
                context_reasons.append("outside_historical_range")

        if any("ambiguous" in warning for warning in candidate.get("warnings") or []):
            adjusted -= 0.05
            context_reasons.append("ambiguous_candidate_warning")

        candidate_ranked = dict(candidate)
        candidate_ranked["adjusted_confidence"] = max(0.0, min(1.0, adjusted))
        candidate_ranked["context_reasons"] = context_reasons
        ranked.append(candidate_ranked)

    ranked.sort(
        key=lambda item: (
            item["adjusted_confidence"],
            item["confidence"],
            abs(item["value"]),
        ),
        reverse=True,
    )
    return ranked[:NUMERIC_MAX_CANDIDATES]


def _apply_contextual_amount_selection(intent: str, slots: dict):
    ranked = _rank_amount_candidates_with_context(intent, slots)
    if not ranked:
        return
    selected = ranked[0]
    slots["amount_tie_break_rule"] = "highest_adjusted_confidence_with_context"
    slots["amount"] = selected["value"]
    slots["amount_confidence"] = selected.get("adjusted_confidence", selected.get("confidence", 0.0))
    slots["amount_candidates_ranked"] = ranked
    if selected.get("context_reasons"):
        slots.setdefault("amount_warnings", [])
        for reason in selected["context_reasons"]:
            if reason not in slots["amount_warnings"]:
                slots["amount_warnings"].append(reason)


def _build_confirmation_prompt(amount: float | None, candidates: list[dict]) -> str:
    if len(candidates) >= 2:
        first = candidates[0]["value"]
        second = candidates[1]["value"]
        return (
            f"Ficou entre {_format_money(first)} ({number_to_words_ptbr(first, currency=True)}) "
            f"e {_format_money(second)} ({number_to_words_ptbr(second, currency=True)}). "
            "Qual é o valor correto?"
        )
    if amount is None:
        return "Não consegui entender o valor. Pode repetir apenas o valor?"
    return (
        f"Você quis dizer {_format_money(amount)} "
        f"({number_to_words_ptbr(amount, currency=True)})?"
    )


def _evaluate_numeric_guardrail(intent: str, slots: dict, stt_confidence):
    if not ENABLE_NUMERIC_GUARDRAIL or intent not in CRITICAL_AMOUNT_INTENTS:
        return {"required": False, "reasons": [], "candidates": []}

    ranked = list(slots.get("amount_candidates_ranked") or _rank_amount_candidates_with_context(intent, slots))
    if ranked:
        slots["amount_candidates_ranked"] = ranked

    amount = slots.get("amount")
    reasons: list[str] = []
    stt_is_low = False
    try:
        parse_confidence = float(slots.get("amount_confidence", 0.0))
    except (TypeError, ValueError):
        parse_confidence = 0.0

    if amount is None:
        reasons.append("amount_missing")
    if parse_confidence < NUMERIC_PARSE_CONFIDENCE_THRESHOLD:
        reasons.append("low_parse_confidence")

    warnings = slots.get("amount_warnings") or []
    has_ambiguous_warning = any("multiple" in warning or "ambiguous" in warning for warning in warnings)
    top_adjusted_conf = 0.0
    second_adjusted_conf = 0.0
    if ranked:
        try:
            top_adjusted_conf = float(ranked[0].get("adjusted_confidence", 0.0))
        except (TypeError, ValueError):
            top_adjusted_conf = 0.0
    if len(ranked) >= 2:
        try:
            second_adjusted_conf = float(ranked[1].get("adjusted_confidence", 0.0))
        except (TypeError, ValueError):
            second_adjusted_conf = 0.0
    clear_single_amount = (
        amount is not None
        and parse_confidence >= max(NUMERIC_PARSE_CONFIDENCE_THRESHOLD, 0.9)
        and top_adjusted_conf >= 0.9
        and not has_ambiguous_warning
        and (
            len(ranked) <= 1
            or second_adjusted_conf < top_adjusted_conf - 0.25
        )
    )

    if stt_confidence is not None:
        try:
            if float(stt_confidence) < STT_CONFIDENCE_THRESHOLD:
                stt_is_low = True
                if not clear_single_amount:
                    reasons.append("low_stt_confidence")
                else:
                    slots.setdefault("amount_warnings", [])
                    if "low_stt_overridden_by_clear_amount" not in slots["amount_warnings"]:
                        slots["amount_warnings"].append("low_stt_overridden_by_clear_amount")
        except (TypeError, ValueError):
            reasons.append("invalid_stt_confidence")

    outside_historical = any("outside_historical_range" == warning for warning in warnings)
    if outside_historical:
        outlier_is_only_signal = (
            amount is not None
            and parse_confidence >= NUMERIC_PARSE_CONFIDENCE_THRESHOLD
            and not has_ambiguous_warning
            and len(ranked) <= 1
            and not stt_is_low
        )
        if not outlier_is_only_signal:
            reasons.append("context_outlier")
        else:
            slots.setdefault("amount_warnings", [])
            if "context_outlier_soft" not in slots["amount_warnings"]:
                slots["amount_warnings"].append("context_outlier_soft")
    if has_ambiguous_warning:
        reasons.append("ambiguous_numeric_parse")

    if len(ranked) >= 2:
        first = ranked[0]
        second = ranked[1]
        if not math.isclose(first["value"], second["value"], rel_tol=1e-9, abs_tol=1e-9):
            reasons.append("multiple_amount_candidates")
            if second.get("adjusted_confidence", 0.0) >= first.get("adjusted_confidence", 0.0) - 0.18:
                reasons.append("close_amount_candidates")

    reasons = list(dict.fromkeys(reasons))
    prompt = _build_confirmation_prompt(amount, ranked)
    return {
        "required": bool(reasons),
        "reasons": reasons,
        "prompt": prompt,
        "candidates": ranked[:2],
    }


def _session_key(source: str) -> str:
    source = (source or "ui").strip().lower()
    return source or "ui"


def _get_pending_confirmation(source: str):
    key = _session_key(source)
    pending = _PENDING_CONFIRMATIONS.get(key)
    if not pending:
        return None
    created_at = float(pending.get("created_at", 0))
    if time.time() - created_at > CONFIRMATION_TTL_SECONDS:
        _PENDING_CONFIRMATIONS.pop(key, None)
        return None
    return pending


def _set_pending_confirmation(source: str, payload: dict):
    key = _session_key(source)
    data = dict(payload)
    data["created_at"] = time.time()
    _PENDING_CONFIRMATIONS[key] = data


def _clear_pending_confirmation(source: str):
    _PENDING_CONFIRMATIONS.pop(_session_key(source), None)


def _is_affirmative(text: str) -> bool:
    normalized = _normalize(text)
    return bool(
        re.search(r"\b(sim|confirmo|confirmar|isso|correto|ok|pode|certo|afirmativo)\b", normalized)
    )


def _is_negative(text: str) -> bool:
    normalized = _normalize(text)
    return bool(re.search(r"\b(nao|errado|incorreto|cancelar|cancela|nega)\b", normalized))


def _log_structured_pipeline(correlation_id: str, payload: dict):
    event = {
        "event": "command_pipeline",
        "correlation_id": correlation_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    event.update(payload or {})
    try:
        logger.info("pipeline=%s", json.dumps(event, ensure_ascii=True, default=str, sort_keys=True))
    except Exception:
        logger.info("pipeline=%s", event)


def _looks_like_balance_mutation_income(text: str, normalized: str, slots: dict | None = None) -> bool:
    if not normalized:
        return False

    amount = None
    if slots:
        amount = slots.get("amount")
    if amount is None:
        amount = _extract_number_from_text(text or "")
    try:
        amount_value = float(amount)
    except (TypeError, ValueError):
        return False
    if amount_value <= 0:
        return False

    expense_hints = [
        "despesa",
        "gasto",
        "conta",
        "orcamento",
        "limite",
        "pagar",
        "paguei",
        "gastei",
        "compra",
    ]
    if any(hint in normalized for hint in expense_hints):
        return False

    action_hints = [
        "adicion",
        "acrescent",
        "inclu",
        "registr",
        "lanc",
        "deposit",
        "credit",
        "credito",
        "coloc",
        "som",
        "recebi",
        "ganhei",
        "caiu",
        "entrou",
        "anot",
    ]
    target_hints = [
        "saldo",
        "receita",
        "renda",
        "salario",
        "entrada",
        "credito",
        "freelance",
        "freela",
        "pix",
    ]
    query_hints = [
        "qual",
        "quanto",
        "mostrar",
        "mostra",
        "consult",
        "ver",
    ]

    has_action = any(hint in normalized for hint in action_hints)
    has_target = any(hint in normalized for hint in target_hints)
    if not has_action or not has_target:
        return False

    has_query_shape = any(hint in normalized for hint in query_hints)
    return not (has_query_shape and not has_action)


def _looks_like_expense_action(text: str, normalized: str, slots: dict | None = None) -> bool:
    if not normalized:
        return False

    amount = None
    if slots:
        amount = slots.get("amount")
    if amount is None:
        amount = _extract_number_from_text(text or "")
    try:
        amount_value = float(amount)
    except (TypeError, ValueError):
        return False
    if amount_value <= 0:
        return False

    action_verbs = [
        "adicion",
        "registra",
        "registrar",
        "lanca",
        "lancar",
        "gastei",
        "paguei",
        "pagar",
        "comprei",
        "tirei",
        "saiu",
        "torrei",
        "consumi",
        "anotar",
        "anota",
        "anote",
    ]
    has_action = any(word in normalized for word in action_verbs)
    if not has_action:
        return False

    has_income_hint = any(
        word in normalized
        for word in ["receita", "renda", "salario", "ganhei", "recebi", "entrada", "credito", "deposit", "caiu"]
    )
    if has_income_hint:
        return False

    expense_category_hints = [
        "comida", "alimentacao", "refeicao", "lanche", "restaurante",
        "mercado", "supermercado", "feira", "hortifruti", "sacolao", "acougue",
        "transporte", "uber", "onibus", "metro", "pedagio",
        "combustivel", "gasolina", "etanol", "posto", "abastecimento",
        "saude", "medico", "consulta", "exame", "hospital",
        "farmacia", "remedio", "medicamento", "drogaria",
        "lazer", "cinema", "show", "teatro", "balada", "bar",
        "conta", "boleto", "luz", "energia", "agua", "gas",
        "aluguel", "moradia", "condominio",
        "roupa", "vestuario", "calcado", "sapato", "tenis",
        "beleza", "salao", "barbearia", "manicure", "cabelo",
        "pet", "veterinario", "racao", "petshop",
        "assinatura", "streaming", "netflix", "spotify",
        "telefone", "internet", "wifi", "celular",
        "manutencao", "conserto", "mecanico", "oficina",
        "doacao", "dizimo", "caridade", "igreja",
        "presente", "aniversario",
        "academia", "esporte", "fitness", "musculacao",
        "seguro", "protecao veicular",
        "delivery", "ifood", "rappi", "entrega",
        "filho", "crianca", "creche", "fralda", "brinquedo",
        "eletronico", "notebook", "computador",
        "estacionamento", "zona azul", "garagem",
        "imposto", "taxa", "ipva", "iptu", "inss", "darf",
        "higiene", "shampoo", "perfume",
        "cafezinho", "padaria", "lanchonete", "cafe", "salgado", "acai",
        "movel", "decoracao", "colchao", "sofa",
        "aposta", "loteria", "bet", "cassino",
    ]
    has_expense_hint = any(word in normalized for word in expense_category_hints)
    if slots and slots.get("category") in {
        "food", "transport", "health", "entertainment", "bills", "market",
        "housing", "education", "travel", "pharmacy", "clothing", "beauty",
        "pets", "subscriptions", "telecom", "fuel", "maintenance", "donations",
        "gifts", "gym", "insurance", "delivery", "kids", "electronics",
        "parking", "taxes", "personal_care", "snacks", "furniture", "gambling",
        "other",
    }:
        has_expense_hint = True

    return has_expense_hint


def _looks_like_goal_removal(normalized: str) -> bool:
    if not normalized:
        return False
    remove_tokens = ("remover", "apagar", "excluir", "deletar")
    return any(token in normalized for token in remove_tokens) and (
        "meta" in normalized or "objetivo" in normalized or "sonho" in normalized
    )


def _looks_like_goal_listing(normalized: str) -> bool:
    if not normalized:
        return False
    if not any(
        token in normalized
        for token in ("meta", "metas", "objetivo", "objetivos", "sonho", "sonhos")
    ):
        return False
    if any(
        verb in normalized
        for verb in (
            "aportar",
            "guardar",
            "contribuir",
            "depositar",
            "remover",
            "apagar",
            "excluir",
            "deletar",
            "criar",
            "definir",
            "configurar",
            "registrar",
            "lancar",
            "incluir",
        )
    ):
        return False
    listing_terms = (
        "mostrar",
        "mostra",
        "listar",
        "lista",
        "ver",
        "exibir",
        "exibe",
        "quais",
        "minhas",
        "meus",
        "status",
        "progresso",
        "ativas",
        "ativos",
        "todas",
        "qual o progresso",
        "como estao",
        "como anda",
    )
    return any(term in normalized for term in listing_terms)


def _intent_overrides(text: str, intent: str, conf: float, slots: dict) -> tuple[str, float, str | None]:
    normalized = _normalize(text)
    if _looks_like_goal_removal(normalized):
        return "remove_goal", max(conf, 0.92), "goal_removal_phrase"
    has_planning_language = any(token in normalized for token in ("planejar", "programar", "recorrente"))
    if intent == "add_income" and _looks_like_expense_action(text, normalized, slots):
        return "add_expense", max(conf, 0.88), "actionable_expense_hint"
    if intent == "plan_expense" and not has_planning_language and _looks_like_expense_action(text, normalized, slots):
        return "add_expense", max(conf, 0.88), "plan_expense_without_planning_terms"
    if intent == "plan_income" and not has_planning_language and _looks_like_balance_mutation_income(text, normalized, slots):
        return "add_income", max(conf, 0.88), "plan_income_without_planning_terms"
    if intent in {"balance", "unknown"} and _looks_like_balance_mutation_income(text, normalized, slots):
        return "add_income", max(conf, 0.88), "actionable_balance_mutation"
    return intent, conf, None


def rule_based_intent(text: str, default=None):
    if not text:
        return default or "unknown"
    normalized = _normalize(text)

    if any(word in normalized for word in ["ajuda", "help", "comandos disponiveis", "quais comandos", "o que voce sabe", "o que voce pode", "o que eu posso"]):
        return "help"

    if any(word in normalized for word in ["alerta", "avisos", "risco"]):
        return "show_alerts"

    if any(word in normalized for word in ["perfil", "comportamento", "persona"]):
        return "show_profile"

    if "previsao" in normalized and any(word in normalized for word in ["explica", "como", "detalhe", "metodo"]):
        return "explain_forecast"

    if any(word in normalized for word in ["explica", "explicar", "como funciona", "algoritmo", "tecnica", "api", "educador"]):
        return "explain_stack"

    if any(word in normalized for word in ["dica", "educacao financeira", "ensinar", "aprender", "como melhorar"]):
        return "financial_tip"

    if "simular" in normalized or "cenario" in normalized or "cenario" in normalized:
        return "simulate_scenario"

    if (
        "planejamento" in normalized
        or "plano financeiro" in normalized
        or "insights" in normalized
        or "analise" in normalized
        or "analisar" in normalized
    ):
        return "planner_overview"

    if _looks_like_goal_removal(normalized):
        return "remove_goal"

    if _looks_like_goal_listing(normalized):
        return "list_goals"

    if "meta" in normalized or "objetivo" in normalized or "sonho" in normalized:
        if any(word in normalized for word in ["aportar", "guardar", "contribuir", "depositar", "adicionar"]):
            return "contribute_goal"
        if any(word in normalized for word in ["criar", "definir", "configurar"]):
            return "add_goal"
        return "add_goal"

    planning_terms = (
        "planejar",
        "programar",
        "recorrente",
        "plano de",
        "todo mes",
        "todos os meses",
        "mensalmente",
        "fixa",
        "fixo",
        "mensal",
    )
    if (
        any(term in normalized for term in planning_terms)
        and (
            "despesa" in normalized
            or "gasto" in normalized
            or "aluguel" in normalized
            or "conta" in normalized
            or "luz" in normalized
            or "agua" in normalized
            or "internet" in normalized
        )
        and not (
            "receita" in normalized
            or "renda" in normalized
            or "salario" in normalized
        )
    ):
        return "plan_expense"

    if (
        any(term in normalized for term in planning_terms)
        and ("receita" in normalized or "renda" in normalized or "salario" in normalized)
    ):
        return "plan_income"

    expense_category_hints = [
        "comida", "alimentacao", "refeicao", "lanche", "restaurante",
        "mercado", "supermercado", "feira", "hortifruti", "sacolao", "acougue",
        "transporte", "uber", "onibus", "metro", "pedagio",
        "combustivel", "gasolina", "etanol", "posto", "abastecimento",
        "saude", "medico", "consulta", "exame", "hospital",
        "farmacia", "remedio", "medicamento", "drogaria",
        "lazer", "cinema", "show", "teatro", "balada", "bar",
        "conta", "boleto", "luz", "energia", "agua", "gas",
        "aluguel", "moradia", "condominio",
        "roupa", "vestuario", "calcado", "sapato", "tenis",
        "beleza", "salao", "barbearia", "manicure", "cabelo",
        "pet", "veterinario", "racao", "petshop",
        "assinatura", "streaming", "netflix", "spotify",
        "telefone", "internet", "wifi", "celular",
        "manutencao", "conserto", "mecanico", "oficina",
        "doacao", "dizimo", "caridade", "igreja",
        "presente", "aniversario",
        "academia", "esporte", "fitness", "musculacao",
        "seguro", "protecao veicular",
        "delivery", "ifood", "rappi", "entrega",
        "filho", "crianca", "creche", "fralda", "brinquedo",
        "eletronico", "notebook", "computador",
        "estacionamento", "zona azul", "garagem",
        "imposto", "taxa", "ipva", "iptu", "inss", "darf",
        "higiene", "shampoo", "perfume",
        "cafezinho", "padaria", "lanchonete", "cafe", "salgado", "acai",
        "movel", "decoracao", "colchao", "sofa",
        "aposta", "loteria", "bet", "cassino",
    ]
    action_verbs = [
        "adicion",
        "registra",
        "registrar",
        "lanca",
        "lancar",
        "gastei",
        "paguei",
        "pagar",
        "comprei",
        "tirei",
        "saiu",
        "torrei",
        "consumi",
        "anotar",
        "anote",
    ]
    has_expense_hint = any(word in normalized for word in expense_category_hints)
    has_action_verb = any(word in normalized for word in action_verbs)
    has_income_hint = any(word in normalized for word in ["receita", "renda", "salario", "ganhei", "recebi", "caiu", "entrou", "freelance", "freela", "pix"])
    if has_action_verb and has_expense_hint and not has_income_hint:
        return "add_expense"

    if "adicionar" in normalized and ("despesa" in normalized or "gasto" in normalized):
        return "add_expense"

    if any(word in normalized for word in ["paguei", "gastei", "comprei", "tirei", "torrei"]):
        return "add_expense"

    if "receita" in normalized or "renda" in normalized or "salario" in normalized:
        return "add_income"

    if "caiu" in normalized or "freelance" in normalized or "freela" in normalized:
        return "add_income"

    if "entrou" in normalized and ("real" in normalized or "reais" in normalized or "hoje" in normalized or "conta" in normalized):
        return "add_income"

    if _looks_like_balance_mutation_income(text, normalized):
        return "add_income"

    if "saldo" in normalized or "quanto tenho" in normalized:
        return "balance"

    if "ultimas" in normalized and ("despesa" in normalized or "gasto" in normalized):
        return "last_expenses"

    if (
        (
            "definir" in normalized
            or "configurar" in normalized
            or "ajustar" in normalized
            or "coloque" in normalized
            or "colocar" in normalized
        )
        and ("orcamento" in normalized or "limite" in normalized)
    ) or "teto" in normalized:
        return "set_budget"

    if "total" in normalized and "mes" in normalized:
        return "total_this_month"

    if "prever" in normalized or "previsao" in normalized or "projecao" in normalized or "estimar" in normalized:
        return "predict_spending_month"

    if (
        "desfazer" in normalized
        or "apagar ultimo" in normalized
        or "apagar ultima" in normalized
        or "cancelar ultimo" in normalized
        or "cancelar ultima" in normalized
        or "remover ultimo" in normalized
        or "remover ultima" in normalized
    ):
        return "undo_last"
    if "inverter" in normalized or "trocar tipo" in normalized or "converter ultimo" in normalized:
        return "invert_last"

    return default or "unknown"


def predict_month_expense():
    rows = db.all_rows()
    has_expense = any(kind == "expense" for _, kind, _, _ in rows)
    if not has_expense:
        return {
            "value": 0.0,
            "method": "no_data",
            "confidence": 0.0,
            "confidence_raw": 0.0,
            "confidence_floor_applied": False,
            "components": {},
            "weights": {},
            "coverage_days": 0,
            "history_months": 0,
        }
    return ai_forecast.predict_month_expense(rows)


def _parse_iso(ts: str):
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts)
    except ValueError:
        return None


def _plan_is_active_for_month(plan, month_start, month_end):
    start = _parse_iso(plan.get("start_ts"))
    end = _parse_iso(plan.get("end_ts")) if plan.get("end_ts") else None
    if start and start >= month_end:
        return False
    if end and end < month_start:
        return False
    return True


def _plan_month_factor(plan, month_start, month_end):
    cadence = plan.get("cadence") or "monthly"
    if cadence == "once":
        start = _parse_iso(plan.get("start_ts"))
        if start and month_start <= start < month_end:
            return 1.0
        return 0.0
    return CADENCE_FACTORS.get(cadence, 1.0)


def _planned_month_totals(reference_dt=None):
    month_start, month_end = _month_range_utc(reference_dt)
    plans = db.get_plans(active_only=True)
    totals = {"income": 0.0, "expense": 0.0}
    for plan in plans:
        if not _plan_is_active_for_month(plan, month_start, month_end):
            continue
        factor = _plan_month_factor(plan, month_start, month_end)
        if factor <= 0:
            continue
        kind = plan.get("kind")
        if kind not in totals:
            continue
        totals[kind] += float(plan.get("amount", 0.0)) * factor
    return totals


def _budget_status_for_category(category):
    if not category:
        return None
    budgets = db.get_budgets()
    if not budgets or category not in budgets:
        return None
    used = 0.0
    for cat, total in db.get_total_by_category_month():
        if cat == category:
            used = float(total)
            break
    limit = float(budgets.get(category, 0.0))
    percent = (used / limit * 100.0) if limit > 0 else None
    return {"used": used, "limit": limit, "percent": percent}


def _compute_health_score(balance, planned_income, planned_expense, budgets):
    score = 50.0
    net = planned_income - planned_expense
    if planned_income > 0:
        savings_rate = net / planned_income
        score += max(min(savings_rate * 60.0, 30.0), -20.0)
    if planned_expense > 0:
        runway = balance / planned_expense
        score += min(runway * 5.0, 20.0)
    if net < 0:
        score -= 15.0
    high_usage = 0
    for entry in budgets or []:
        pct = entry.get("percent")
        if pct and pct >= 90:
            high_usage += 1
    score -= high_usage * 4.0
    return round(max(0.0, min(score, 100.0)), 1)


def _build_goals_snapshot(planned_net):
    now = datetime.now(timezone.utc)
    goals = []
    for goal in db.get_goals():
        target = float(goal.get("target_amount", 0.0))
        current = float(goal.get("current_amount", 0.0))
        remaining = max(target - current, 0.0)
        pct = (current / target * 100.0) if target > 0 else None
        target_date = _parse_iso(goal.get("target_date")) if goal.get("target_date") else None

        months_left = None
        monthly_needed = None
        eta_months = None
        if target_date:
            months_left = max(1, (target_date.year - now.year) * 12 + (target_date.month - now.month))
            monthly_needed = remaining / months_left if months_left else None
            eta_months = months_left
        elif planned_net and planned_net > 0:
            eta_months = int((remaining / planned_net) + 0.999) if remaining > 0 else 0

        goals.append({
            "id": goal.get("id"),
            "name": goal.get("name"),
            "target_amount": round(target, 2),
            "current_amount": round(current, 2),
            "remaining": round(remaining, 2),
            "percent": round(pct, 1) if pct is not None else None,
            "monthly_needed": round(monthly_needed, 2) if monthly_needed else None,
            "eta_months": eta_months,
            "target_date": goal.get("target_date"),
        })
    return goals


def _build_insights(summary, planned_income, planned_expense, net_plan, savings_rate, goals_snapshot):
    insights = []
    if planned_income == 0 and planned_expense == 0:
        insights.append("Cadastre receitas e despesas planejadas para simular o mês.")
    if net_plan < 0:
        insights.append(f"Seu plano está negativo em {_format_money(abs(net_plan))}.")
    if savings_rate is not None and savings_rate < 0.12:
        insights.append(f"Sua taxa de poupança está em {savings_rate * 100:.1f}%.")

    budgets = summary.get("budgets") or []
    if budgets:
        top = max(budgets, key=lambda b: b.get("percent") or 0)
        if top.get("percent") and top["percent"] >= 80:
            insights.append(
                f"Orçamento de {top.get('category')} já consumiu {top.get('percent'):.0f}%."
            )

    for goal in goals_snapshot:
        if goal.get("monthly_needed") and net_plan > 0 and goal["monthly_needed"] > net_plan:
            insights.append(
                f"Para a meta {goal['name']}, falta reservar {_format_money(goal['monthly_needed'])}/mês."
            )
            break

    if not insights:
        insights.append("Planejamento está equilibrado. Faça revisões semanais para manter o ritmo.")
    return insights[:4]


def _build_ai_outputs(summary, planner):
    rows = db.all_rows()
    goals = db.get_goals()
    profile = ai_profile.build_profile(summary, planner, rows, goals)
    alerts = ai_alerts.generate_alerts(summary, planner, rows, limit=AI_ALERT_LIMIT)
    tips = ai_tips.generate_tips(summary, planner, profile, alerts, limit=AI_TIPS_LIMIT)
    return profile, alerts, tips


def simulate_plan_months(months: int):
    if months <= 0:
        return []
    summary = get_summary()
    planned = _planned_month_totals()
    planned_income = planned.get("income", 0.0) or summary.get("income_month", 0.0)
    planned_expense = planned.get("expense", 0.0) or summary.get("expense_month", 0.0)
    net_plan = planned_income - planned_expense
    balance = summary.get("balance", 0.0)
    projections = []
    for idx in range(1, months + 1):
        balance += net_plan
        projections.append({
            "month_index": idx,
            "balance": round(balance, 2),
            "net": round(net_plan, 2),
        })
    return projections


def get_planner_summary(months: int = 1, include_ai: bool = True):
    summary = get_summary()
    planned = _planned_month_totals()
    planned_income = planned.get("income", 0.0)
    planned_expense = planned.get("expense", 0.0)

    if planned_income == 0 and planned_expense == 0:
        planned_income = summary.get("income_month", 0.0)
        planned_expense = summary.get("expense_month", 0.0)

    net_plan = planned_income - planned_expense
    balance = summary.get("balance", 0.0)
    savings_rate = (net_plan / planned_income) if planned_income > 0 else None

    goals_snapshot = _build_goals_snapshot(net_plan)
    health_score = _compute_health_score(balance, planned_income, planned_expense, summary.get("budgets"))
    insights = _build_insights(summary, planned_income, planned_expense, net_plan, savings_rate, goals_snapshot)
    projections = simulate_plan_months(months)
    projected_balance = projections[-1]["balance"] if projections else balance

    planner = {
        "planned_income_month": round(planned_income, 2),
        "planned_expense_month": round(planned_expense, 2),
        "planned_net_month": round(net_plan, 2),
        "projected_balance": round(projected_balance, 2),
        "savings_rate": round(savings_rate * 100.0, 1) if savings_rate is not None else None,
        "health_score": health_score,
        "insights": insights,
        "goals": goals_snapshot,
        "projection": projections,
    }
    if include_ai:
        profile, alerts, tips = _build_ai_outputs(summary, planner)
        planner["profile"] = profile
        planner["alerts"] = alerts
        planner["ai_tips"] = tips
    return planner


def execute_intent(intent: str, slots: dict):
    intent = intent or "unknown"

    def _append_context(reply, category=None):
        planner = get_planner_summary(include_ai=False)
        parts = []
        projected = planner.get("projected_balance")
        if projected is not None:
            parts.append(f"Se o ritmo do mês continuar, o saldo projetado no fim do período fica em {_format_money(projected)}.")
        if category:
            budget_status = _budget_status_for_category(category)
            if budget_status and budget_status.get("percent") is not None:
                parts.append(
                    f"No orçamento de {_display_category(category)}, "
                    f"{_format_percent(budget_status['percent'])} já foi usado."
                )
        if parts:
            return reply + " " + " ".join(parts)
        return reply

    if intent == "add_expense":
        amount = slots.get("amount")
        cat = slots.get("category") or "other"
        if amount is None:
            return "Não consegui identificar o valor dessa saída.", False, None
        tx_id = db.add_transaction("expense", amount, cat)
        reply = f"Registrei uma saída de {_format_money(amount)} em {_display_category(cat)}."
        return _append_context(reply, cat), True, tx_id

    if intent == "add_income":
        amount = slots.get("amount")
        cat = slots.get("category") or "general"
        if amount is None:
            return "Não consegui identificar o valor dessa entrada.", False, None
        tx_id = db.add_transaction("income", amount, cat)
        reply = f"Registrei uma entrada de {_format_money(amount)}."
        return _append_context(reply, cat), True, tx_id

    if intent == "balance":
        balance = db.get_balance()
        planner = get_planner_summary(include_ai=False)
        projected = planner.get("projected_balance")
        if projected is not None:
            diff = projected - balance
            trend = "em queda" if diff < -0.01 else ("em alta" if diff > 0.01 else "estável")
            return (
                f"Saldo atual: {_format_money(balance)}. "
                f"Projeção ao fim do mês: {_format_money(projected)} ({trend}).",
                True, None,
            )
        return f"Saldo atual: {_format_money(balance)}.", True, None

    if intent == "last_expenses":
        n = slots.get("n") or 5
        try:
            n = int(n)
        except (TypeError, ValueError):
            n = 5
        n = max(1, min(n, 50))
        txs = db.get_recent_expenses(limit=n)
        if not txs:
            return "Ainda não encontrei despesas registradas.", True, None
        lines = ["Estas são as últimas despesas registradas:"]
        for idx, t in enumerate(txs, 1):
            lines.append(
                f'{idx}. {_display_category(t["category"])} — {_format_money(t["amount"])} ({t["ts"][:10]})'
            )
        return "\n".join(lines), True, None

    if intent == "total_this_month":
        totals = db.get_month_totals()
        inc = totals.get("income", 0.0)
        exp = totals.get("expense", 0.0)
        net = inc - exp
        if inc == 0.0 and exp == 0.0:
            return "Nenhum lançamento registrado este mês ainda.", True, None
        pct_label = f" ({exp / inc * 100:.0f}% da renda)" if inc > 0 else ""
        lines = [
            "Resumo do mês:",
            f"1. Entradas — {_format_money(inc)}",
            f"2. Saídas — {_format_money(exp)}{pct_label}",
            f"3. Saldo parcial — {_format_money(net)}",
        ]
        return "\n".join(lines), True, None

    if intent == "set_budget":
        amount = slots.get("amount")
        cat = slots.get("category") or "general"
        pct = slots.get("percent")
        if amount is None:
            if pct is None:
                return "Não consegui identificar o valor do orçamento.", False, None
            # If percent provided but no absolute value, try using current income_month as base.
            totals = db.get_month_totals()
            income = totals.get("income", 0.0)
            amount = income * (pct / 100.0) if income else None
            if amount is None or amount == 0:
                return "Recebi um percentual, mas ainda não há renda registrada para calcular esse valor.", False, None
        db.set_budget(cat, amount)
        reply = f"Defini o orçamento de {_display_category(cat)} em {_format_money(amount)}."
        return _append_context(reply, cat), True, None

    if intent == "financial_tip":
        tips = get_financial_tips()
        tip = tips[0] if tips else random.choice(FINANCIAL_TIPS)
        return tip, True, None

    if intent == "explain_stack":
        parts = [
            "STT: Vosk offline (PT-BR) reconhece voz local sem depender de nuvem.",
            "NLU: modelo próprio (Naive Bayes + n-grams) treinado com exemplos PT/EN, com regras de fallback.",
            "TTS: voz neural via Edge TTS (pt-BR) com fallback local compatível com pyttsx3.",
            "IA financeira: previsão por ensemble (média, suavização e tendência), alertas e perfil comportamental.",
            "Dados: SQLite local para transações, orçamentos, planos e metas.",
            "Justificativa: pilha local com algoritmos explicáveis e sem dependências ML externas.",
        ]
        return "\n".join(parts), True, None

    if intent == "plan_expense":
        amount = slots.get("amount")
        cat = slots.get("category") or "other"
        cadence = slots.get("cadence") or "monthly"
        if amount is None:
            return "Informe o valor da despesa planejada.", False, None
        plan_id = db.add_plan(
            "expense",
            amount,
            cat,
            cadence,
            name=_display_category(cat),
        )
        planner = get_planner_summary(include_ai=False)
        label = CADENCE_LABELS_PT.get(cadence, cadence)
        reply = (
            f"Adicionei ao planejamento uma despesa {label} de {_format_money(amount)} "
            f"em {_display_category(cat)}."
        )
        reply += f" O resultado planejado do mês agora fica em {_format_money(planner.get('planned_net_month', 0.0))}."
        return reply, True, plan_id

    if intent == "plan_income":
        amount = slots.get("amount")
        cat = slots.get("category") or "general"
        cadence = slots.get("cadence") or "monthly"
        if amount is None:
            return "Informe o valor da receita planejada.", False, None
        plan_id = db.add_plan(
            "income",
            amount,
            cat,
            cadence,
            name=_display_category(cat),
        )
        planner = get_planner_summary(include_ai=False)
        label = CADENCE_LABELS_PT.get(cadence, cadence)
        reply = (
            f"Adicionei ao planejamento uma entrada {label} de {_format_money(amount)}."
        )
        reply += f" O resultado planejado do mês agora fica em {_format_money(planner.get('planned_net_month', 0.0))}."
        return reply, True, plan_id

    if intent == "add_goal":
        amount = slots.get("amount")
        goal_name = _normalize_goal_name(slots.get("goal_name") or "Meta financeira") or "Meta financeira"
        months = slots.get("months")
        if amount is None:
            return "Informe o valor-alvo da meta.", False, None
        if db.get_goal_by_name(goal_name):
            return f"Já existe uma meta chamada '{goal_name}'. Use outro nome.", False, None
        target_date = None
        if months:
            target_date = (datetime.now(timezone.utc) + timedelta(days=months * 30)).isoformat()
        goal_id = db.add_goal(goal_name, amount, target_date=target_date)
        reply = f"Criei a meta '{goal_name}' com alvo de {_format_money(amount)}."
        if months:
            monthly_needed = amount / months if months > 0 else None
            if monthly_needed:
                reply += f" Para chegar lá em {months} meses, a referência é reservar {_format_money(monthly_needed)}/mês."
        return reply, True, goal_id


    if intent == "list_goals":
        goals = db.get_goals()
        if not goals:
            return (
                "Você ainda não tem metas cadastradas. Que tal criar a primeira? "
                "Diga, por exemplo: \"criar meta viagem de 5000\".",
                True,
                None,
            )
        lines = ["Suas metas ativas:"]
        for idx, goal in enumerate(goals[:8], 1):
            target = float(goal.get("target_amount", 0.0) or 0.0)
            current = float(goal.get("current_amount", 0.0) or 0.0)
            pct = (current / target * 100.0) if target > 0 else 0.0
            remaining = max(target - current, 0.0)
            lines.append(
                f"{idx}. {goal.get('name', 'Meta')} — "
                f"{_format_money(current)} de {_format_money(target)} "
                f"({pct:.0f}%, faltam {_format_money(remaining)})"
            )
        if len(goals) > 8:
            lines.append(f"… e mais {len(goals) - 8} meta(s). Veja todas em Metas.")
        return "\n".join(lines), True, None

    if intent == "remove_goal":
        goal_name = _normalize_goal_name(slots.get("goal_name") or "")
        goal = db.get_goal_by_name(goal_name) if goal_name else None

        if goal is None:
            goals = db.get_goals()
            if goal_name:
                needle = _normalize(goal_name)
                exact = [g for g in goals if _normalize(g.get("name")) == needle]
                partial = [g for g in goals if needle and needle in _normalize(g.get("name"))]
                if len(exact) == 1:
                    goal = exact[0]
                elif len(partial) == 1:
                    goal = partial[0]
            elif len(goals) == 1:
                goal = goals[0]

        if goal is None:
            if not goal_name:
                return "Informe o nome da meta que deseja remover.", False, None
            return f"Não encontrei a meta '{goal_name}'.", False, None

        deleted = db.delete_goal(goal["id"])
        if deleted <= 0:
            return "Não consegui remover a meta informada.", False, None
        return f"Removi a meta '{goal['name']}'.", True, goal["id"]
    if intent == "contribute_goal":
        amount = slots.get("amount")
        goal_name = slots.get("goal_name")
        if amount is None:
            return "Informe o valor do aporte na meta.", False, None
        goal = db.get_goal_by_name(goal_name) if goal_name else None
        if goal is None:
            goals = db.get_goals()
            if len(goals) == 1:
                goal = goals[0]
        if goal is None:
            return "Não encontrei a meta informada.", False, None
        db.add_goal_contribution(goal["id"], amount)
        updated = db.get_goal_by_id(goal["id"]) or goal
        pct = (
            (updated["current_amount"] / updated["target_amount"]) * 100.0
            if updated["target_amount"] > 0
            else None
        )
        reply = (
            f"Registrei um aporte de {_format_money(amount)} na meta {updated['name']}."
        )
        if pct is not None:
            reply += (
                f" O progresso está em {pct:.1f}% "
                f"({_format_money(updated['current_amount'])} de "
                f"{_format_money(updated['target_amount'])})."
            )
        return reply, True, updated["id"]

    if intent == "predict_spending_month":
        pred_meta = predict_month_expense()
        if pred_meta.get("method") == "no_data":
            return "Ainda não há dados suficientes para estimar as despesas deste mês.", True, None
        pred_value = float(pred_meta.get("value", 0.0))
        conf = pred_meta.get("confidence")
        conf_text = f"{float(conf) * 100:.0f}%" if conf is not None else None
        conf_part = f" — confiança {conf_text}" if conf_text else ""
        return (
            f"A previsão de despesas para este mês é {_format_money(pred_value)}{conf_part}.",
            True, None,
        )

    if intent == "planner_overview":
        planner = get_planner_summary()
        score = planner.get("health_score", 0)
        lines = [
            "Planejamento do mês:",
            f"1. Entradas previstas — {_format_money(planner['planned_income_month'])}",
            f"2. Saídas previstas — {_format_money(planner['planned_expense_month'])}",
            f"3. Resultado estimado — {_format_money(planner['planned_net_month'])}",
            f"4. Score financeiro — {score}/100",
        ]
        if planner.get("alerts"):
            top = planner["alerts"][0]
            lines.append(f"5. Ponto de atenção — {top.get('title', '')}")
        return "\n".join(lines), True, None

    if intent == "show_alerts":
        summary = get_summary()
        planner = get_planner_summary(include_ai=False)
        profile, alerts, _ = _build_ai_outputs(summary, planner)
        active = [a for a in (alerts or []) if _alert_reply_text(a)]
        if not active:
            return "Nenhum alerta financeiro no momento. Suas finanças estão sob controle.", True, None
        n_alerts = len(active)
        header = f"{n_alerts} alerta{'s' if n_alerts > 1 else ''} identificado{'s' if n_alerts > 1 else ''}:"
        lines = [header]
        for idx, alert in enumerate(active[:4], 1):
            level = str(alert.get("level") or "info").lower()
            title = str(alert.get("title") or "").strip()
            message = str(alert.get("message") or "").strip()
            if level == "critical":
                tag = "Crítico"
            elif level == "warning":
                tag = "Atenção"
            else:
                tag = "Info"
            lines.append(f"{idx}. {tag} — {title}. {message}")
        return "\n".join(lines), True, None

    if intent == "show_profile":
        summary = get_summary()
        planner = get_planner_summary(include_ai=False)
        profile, _, _ = _build_ai_outputs(summary, planner)
        persona = profile.get("persona") or "Indefinido"
        conf = profile.get("confidence")
        conf_text = f"{float(conf) * 100:.0f}%" if conf is not None else None
        summary_text = (profile.get("summary") or "").strip()
        conf_part = f" (confiança {conf_text})" if conf_text else ""
        reply = f"Seu perfil financeiro é {persona}{conf_part}."
        if summary_text:
            reply += f"\n{summary_text}"
        return reply, True, None

    if intent == "explain_forecast":
        pred_meta = predict_month_expense()
        if pred_meta.get("method") == "no_data":
            return "Ainda não há dados suficientes para explicar a previsão.", True, None
        method = pred_meta.get("method", "ensemble")
        components = pred_meta.get("components") or {}
        weights = pred_meta.get("weights") or {}
        lines = [
            "A previsão combina média diária, suavização e tendência.",
            f"Modelo principal: {method}.",
        ]
        idx = 1
        for name, value in components.items():
            weight = weights.get(name)
            if weight is None:
                lines.append(f"{idx}. {name} — {_format_money(value)}")
            else:
                lines.append(f"{idx}. {name} — {_format_money(value)} (peso {weight:.2f})")
            idx += 1
        return "\n".join(lines), True, None

    if intent == "simulate_scenario":
        months = slots.get("months") or 6
        projection = simulate_plan_months(months)
        if not projection:
            return "Informe o período da simulação (ex: simular 6 meses).", False, None
        end_balance = projection[-1]["balance"]
        net = projection[-1]["net"]
        horizon = _format_month_horizon(months)
        lines = [
            f"Simulação para {horizon}:",
            f"1. Saldo projetado ao final — {_format_money(end_balance)}",
            f"2. Resultado mensal estimado — {_format_money(net)}",
        ]
        return "\n".join(lines), True, None

    if intent == "undo_last":
        txs = db.get_recent_transactions(limit=1)
        if not txs:
            return "Não há transações para desfazer.", False, None
        db.delete_transaction(txs[0]["id"])
        return f"Removi o último lançamento ({txs[0]['id']}).", True, txs[0]["id"]

    if intent == "invert_last":
        txs = db.get_recent_transactions(limit=1)
        if not txs:
            return "Não há transações para inverter.", False, None
        last = txs[0]
        new_kind = "income" if last["kind"] == "expense" else "expense"
        new_id = db.add_transaction(new_kind, last["amount"], last["category"])
        return (
            f"Inverti o último lançamento: agora ele foi registrado como {new_kind} "
            f"de {_format_money(last['amount'])} em {_display_category(last['category'])}.",
            True,
            new_id,
        )

    if intent == "help":
        lines = [
            "O que você pode fazer:",
            "1. Despesa — ex.: \"gastei 50 reais em mercado\"",
            "2. Receita — ex.: \"recebi 3000 reais\"",
            "3. Saldo — ex.: \"qual meu saldo\"",
            "4. Gastos do mês — ex.: \"quanto gastei neste mês\"",
            "5. Dica financeira — ex.: \"me dê uma dica\"",
            "6. Alertas — ex.: \"mostrar alertas\"",
            "7. Perfil — ex.: \"mostrar meu perfil\"",
            "8. Planejamento — ex.: \"mostrar planejamento financeiro\"",
            "9. Metas — ex.: \"mostrar minhas metas\" ou \"criar meta viagem de 5000\"",
            "10. Simulação — ex.: \"simular 6 meses\"",
        ]
        return "\n".join(lines), True, None

    return "Não consegui entender esse pedido.", False, None


def _collect_suggested_commands(
    *,
    intent: str,
    suggestions: list[dict] | None,
    confirmation_required: bool,
    guardrail: dict | None,
) -> list[str]:
    output: list[str] = []

    if confirmation_required:
        output.extend(["sim", "nao"])
        candidates = list((guardrail or {}).get("candidates") or [])
        for candidate in candidates[:2]:
            value = candidate.get("value")
            try:
                numeric = float(value)
            except (TypeError, ValueError):
                continue
            output.append(str(int(numeric)) if numeric.is_integer() else str(numeric).replace(".", ","))

    for suggestion in suggestions or []:
        example = str(suggestion.get("example") or "").strip()
        if example:
            output.append(example)

    output.extend(FOLLOW_UP_SUGGESTIONS_BY_INTENT.get(str(intent or "").strip(), []))

    if intent == "unknown":
        output.extend(DEFAULT_COMMAND_SUGGESTIONS)

    deduped: list[str] = []
    seen = set()
    for item in output:
        cleaned = re.sub(r"\s+", " ", str(item or "")).strip()
        if not cleaned:
            continue
        key = _normalize(cleaned)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(cleaned)
        if len(deduped) >= 6:
            break

    if not deduped:
        for item in DEFAULT_COMMAND_SUGGESTIONS:
            cleaned = re.sub(r"\s+", " ", str(item or "")).strip()
            if cleaned:
                deduped.append(cleaned)
            if len(deduped) >= 6:
                break

    return deduped


def handle_command(
    text: str,
    source="ui",
    stt_latency_ms=None,
    enable_tts=True,
    correlation_id: str | None = None,
    pipeline_trace: dict | None = None,
    stt_confidence: float | None = None,
):
    start = time.time()
    correlation_id = correlation_id or _new_correlation_id()
    pipeline_trace = dict(pipeline_trace or {})
    text = (text or "").strip()

    if not text:
        latency_empty = round((time.time() - start) * 1000.0, 1)
        _record_session_command(
            source=source,
            intent="unknown",
            texto_bruto=text,
            sucesso=False,
            latency_ms=latency_empty,
            correlation_id=correlation_id,
        )
        return {
            "ok": False,
            "intent": "unknown",
            "confidence": 0.0,
            "slots": {},
            "reply": "Não recebi nenhum comando. Tente novamente.",
            "suggested_commands": list(DEFAULT_COMMAND_SUGGESTIONS),
            "tts": None,
            "tts_file_path": None,
            "latency_ms": latency_empty,
            "last_transaction_id": None,
            "correlation_id": correlation_id,
            "confirmation_required": False,
            "guardrail_reasons": [],
            "ai": {"profile": {}, "alerts": [], "tips": [], "forecast": {}},
        }

    intent = "unknown"
    conf = 0.0
    slots: dict = {}
    reply = ""
    success = False
    tx_id = None
    suggestions = []
    summary = {}
    planner = {}
    profile = {}
    alerts = []
    tips = []
    forecast_meta = {"method": None, "confidence": None}
    guardrail = {"required": False, "reasons": [], "prompt": None, "candidates": []}
    confirmation_required = False
    compose_reply_with_ai = True

    _clear_pending_confirmation(source)
    try:
        slots = extract_slots(text)
    except Exception:
        logger.exception("Slot extraction failed")
        slots = {}

    try:
        intent, conf = nlu.predict(text)
    except Exception:
        logger.exception("NLU prediction failed")
        intent, conf = "unknown", 0.0

    try:
        conf = float(conf)
    except (TypeError, ValueError):
        conf = 0.0

    normalized_for_nlu = (slots.get("normalized_text") or "").strip()
    if normalized_for_nlu and normalized_for_nlu != _normalize(text):
        try:
            alt_intent, alt_conf = nlu.predict(normalized_for_nlu)
            alt_conf = float(alt_conf)
            if alt_conf > conf:
                intent, conf = alt_intent, alt_conf
                slots["nlu_tie_break"] = "normalized_text"
        except Exception:
            logger.debug("Normalized NLU prediction failed", exc_info=True)

    if conf < 0.5:
        try:
            intent = rule_based_intent(text, default=intent)
        except Exception:
            logger.exception("Rule-based fallback failed")

    try:
        intent, conf, override_reason = _intent_overrides(text, intent, conf, slots)
        if override_reason:
            slots["nlu_tie_break"] = override_reason
    except Exception:
        logger.exception("Intent override pass failed")

    _apply_contextual_amount_selection(intent, slots)

    try:
        reply, success, tx_id = execute_intent(intent, slots)
    except Exception:
        logger.exception("Intent execution failed")
        reply, success, tx_id = (
            "Houve um erro ao executar o comando. Tente novamente em instantes.",
            False,
            None,
        )

    if intent == "unknown":
        try:
            suggestions = nlu.suggest_intents(text, top=3)
        except Exception:
            logger.exception("Failed to generate intent suggestions")

    tts_text = reply

    if compose_reply_with_ai:
        try:
            summary = get_summary()
            planner = get_planner_summary(include_ai=False)
            profile, alerts, tips = _build_ai_outputs(summary, planner)
            forecast_meta = {
                "method": summary.get("prediction_method"),
                "confidence": summary.get("prediction_confidence"),
            }
        except Exception:
            logger.exception("Failed to build AI context for response")

        try:
            reply = ai_chat.compose_reply(
                reply,
                intent,
                summary,
                planner,
                alerts,
                tips,
                forecast_meta=forecast_meta,
                suggestions=suggestions,
            )
        except Exception:
            logger.exception("Reply composition failed")

        try:
            tts_text = ai_chat.compose_tts_reply(
                tts_text,
                intent,
                alerts,
                tips,
                forecast_meta=forecast_meta,
                suggestions=suggestions,
            )
        except Exception:
            logger.exception("TTS reply composition failed; using base reply")
            tts_text = reply

    tts_file_id = None
    tts_file_path = None
    if enable_tts:
        tts_engine_override = "local" if source == "esp32" else None
        try:
            tts_file_id, tts_file_path = tts.synthesize_to_wav(
                tts_text, force_engine=tts_engine_override,
            )
        except Exception as exc:
            logger.warning("TTS generation failed: %s", exc)
            tts_file_id, tts_file_path = None, None

    total_ms = (time.time() - start) * 1000.0
    if stt_latency_ms is not None:
        total_ms += float(stt_latency_ms)

    structured_trace = {
        "source": source,
        "input_text": _safe_log_text(text),
        "stt_confidence": stt_confidence,
        "upstream_trace": pipeline_trace,
        "normalized_text": slots.get("normalized_text"),
        "entities": {
            "amount": slots.get("amount"),
            "amount_confidence": slots.get("amount_confidence"),
            "amount_candidates": slots.get("amount_candidates_ranked") or slots.get("amount_candidates") or [],
            "amount_warnings": slots.get("amount_warnings") or [],
            "amount_tie_break_rule": slots.get("amount_tie_break_rule"),
            "category": slots.get("category"),
            "months": slots.get("months"),
            "n": slots.get("n"),
        },
        "intent": {
            "name": intent,
            "confidence": round(conf, 4),
            "tie_break": slots.get("nlu_tie_break"),
        },
        "guardrail": guardrail,
        "decision": {
            "executed": bool(success),
            "confirmation_required": bool(confirmation_required),
            "transaction_id": tx_id,
        },
        "latency_ms": round(total_ms, 1),
    }
    _log_structured_pipeline(correlation_id, structured_trace)

    slots_record = {
        "slots": slots,
        "confidence": conf,
        "suggestions": suggestions,
        "correlation_id": correlation_id,
        "guardrail": guardrail,
        "stt_confidence": stt_confidence,
        "pipeline_trace": structured_trace,
    }

    try:
        db.add_log(
            source=source,
            raw_text=text,
            transcript=text,
            intent=intent,
            slots=json.dumps(slots_record),
            reply=reply,
            success=success,
            latency_ms=total_ms,
        )
    except Exception:
        logger.exception("Failed to persist command log")

    logger.info(
        "Intent %s success=%s source=%s correlation_id=%s latency=%.1fms",
        intent,
        bool(success),
        source,
        correlation_id,
        total_ms,
    )

    _record_session_command(
        source=source,
        intent=intent,
        texto_bruto=text,
        sucesso=bool(success),
        latency_ms=total_ms,
        correlation_id=correlation_id,
    )

    suggested_commands = _collect_suggested_commands(
        intent=intent,
        suggestions=suggestions,
        confirmation_required=bool(confirmation_required),
        guardrail=guardrail,
    )

    return {
        "ok": bool(success),
        "intent": intent,
        "confidence": round(conf, 3),
        "slots": slots,
        "reply": reply,
        "suggested_commands": suggested_commands,
        "tts": f"/api/tts/{tts_file_id}" if tts_file_id else None,
        "tts_file_path": tts_file_path,
        "latency_ms": round(total_ms, 1),
        "last_transaction_id": tx_id,
        "correlation_id": correlation_id,
        "confirmation_required": bool(confirmation_required),
        "guardrail_reasons": list(guardrail.get("reasons") or []),
        "ai": {
            "profile": profile,
            "alerts": alerts,
            "tips": tips,
            "forecast": forecast_meta,
        },
    }


def get_summary():
    balance = db.get_balance()
    totals = db.get_month_totals()
    by_cat = db.get_total_by_category_month()
    breakdown = db.get_category_breakdown_month()
    budgets = db.get_budgets()
    pred_meta = predict_month_expense()
    expense_month = float(totals.get("expense", 0.0) or 0.0)
    predicted_month = float(pred_meta.get("value", 0.0) or 0.0)

    category_breakdown = []
    for item in breakdown:
        cat = item.get("category") or "uncategorized"
        total_amt = float(item.get("total") or 0.0)
        prev_total = float(item.get("prev_total") or 0.0)
        if prev_total > 0:
            delta_pct = (total_amt - prev_total) / prev_total * 100.0
        elif total_amt > 0:
            delta_pct = None
        else:
            delta_pct = 0.0
        share = (total_amt / expense_month * 100.0) if expense_month > 0 else 0.0
        category_breakdown.append({
            "category": cat,
            "label": _display_category(cat),
            "total": round(total_amt, 2),
            "count": int(item.get("count") or 0),
            "avg": round(float(item.get("avg") or 0.0), 2),
            "max_amount": round(float(item.get("max_amount") or 0.0), 2),
            "last_ts": item.get("last_ts"),
            "prev_total": round(prev_total, 2),
            "delta_pct": round(delta_pct, 1) if delta_pct is not None else None,
            "share": round(share, 1),
        })

    debt_month = 0.0
    top_expense_categories = []
    for category, amount in by_cat:
        amount_f = float(amount or 0.0)
        if category == "debt":
            debt_month = amount_f
        percent = (amount_f / expense_month * 100.0) if expense_month > 0 else 0.0
        top_expense_categories.append({
            "category": category,
            "label": _display_category(category),
            "amount": round(amount_f, 2),
            "percent": round(percent, 1),
        })

    projection_remaining = predicted_month - expense_month
    canvas_composition = [
        {
            "id": "recorded_expenses",
            "label": "Despesas já registradas no mês",
            "amount": round(expense_month, 2),
        },
        {
            "id": "projection_remaining" if projection_remaining >= 0 else "projection_adjustment",
            "label": "Projeção restante do mês" if projection_remaining >= 0 else "Ajuste da previsão",
            "amount": round(projection_remaining, 2),
        },
    ]

    debt_ratio = (debt_month / expense_month) if expense_month > 0 else None
    recent_debt_transactions = db.get_recent_expenses_by_category("debt", limit=8, month_only=True)

    budget_usage = []
    for cat, limit_v in budgets.items():
        used = 0.0
        for c, total in by_cat:
            if c == cat:
                used = total
                break
        pct = (used / limit_v * 100.0) if limit_v > 0 else None
        budget_usage.append({
            "category": cat,
            "limit": round(limit_v, 2),
            "used": round(used, 2),
            "percent": round(pct, 1) if pct is not None else None,
        })

    return {
        "balance": round(balance, 2),
        "income_month": round(totals.get("income", 0.0), 2),
        "expense_month": round(totals.get("expense", 0.0), 2),
        "by_category_month": [(c, round(v, 2)) for c, v in by_cat],
        "category_breakdown_month": category_breakdown,
        "prediction_expense_month": round(float(pred_meta.get("value", 0.0)), 2),
        "prediction_method": pred_meta.get("method"),
        "prediction_confidence": pred_meta.get("confidence"),
        "prediction_confidence_raw": pred_meta.get("confidence_raw"),
        "prediction_confidence_floor_applied": pred_meta.get("confidence_floor_applied"),
        "prediction_components": pred_meta.get("components"),
        "prediction_weights": pred_meta.get("weights"),
        "prediction_coverage_days": pred_meta.get("coverage_days"),
        "prediction_history_months": pred_meta.get("history_months"),
        "budgets": budget_usage,
        "debt_analysis": {
            "canvas_value": round(predicted_month, 2),
            "expense_month": round(expense_month, 2),
            "debt_month": round(debt_month, 2),
            "debt_ratio": round(debt_ratio, 4) if debt_ratio is not None else None,
            "projection_remaining": round(projection_remaining, 2),
            "canvas_composition": canvas_composition,
            "top_expense_categories": top_expense_categories[:5],
            "recent_debt_transactions": [
                {
                    "id": tx.get("id"),
                    "ts": tx.get("ts"),
                    "amount": round(float(tx.get("amount", 0.0) or 0.0), 2),
                    "category": tx.get("category") or "debt",
                }
                for tx in recent_debt_transactions
            ],
        },
    }


def get_recent_logs(limit=30):
    return db.get_recent_logs(limit)


def get_recent_transactions(limit=15):
    return db.get_recent_transactions(limit)


def get_financial_tips():
    summary = get_summary()
    planner = get_planner_summary(include_ai=False)
    profile, alerts, tips = _build_ai_outputs(summary, planner)
    return tips or FINANCIAL_TIPS

