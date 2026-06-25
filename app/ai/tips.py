"""Personalised tips for the Valor.ia agent panel.

This module ranks a curated library of financial tips against the user's
current signals (profile, planner, alerts, summary).  Compared to the
previous version, this one:

* Triples the catalog (now ~40 tips spanning planning, debt, investing,
  emergency fund, automation, behaviour, lifestyle).
* Attaches an *impact* score per tip — tips that move the needle the most
  are preferred when their context fires.
* Tags tips with both *triggers* (positive boosts when the flag is on) and
  *blockers* (penalties when the user is in a state that makes the tip
  irrelevant or counter-productive — e.g. "invest more" while indebted).
* Adds persona-aware ranking so the same flag set produces different tips
  for an Investidor vs an Endividado.
* Falls back to a curated "starter" set when the user has very little
  history, instead of returning the most generic items by accident.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Set

from .text import TfidfVectorizer, cosine_similarity


TIP_LIBRARY: List[Dict[str, object]] = [
    # === Reserva de emergência ===
    {
        "id": "emergency_fund_basic",
        "category": "reserva",
        "text": "Construa uma reserva de emergência de 3 a 6 meses de despesas essenciais antes de qualquer investimento de longo prazo.",
        "triggers": {"low_emergency", "low_savings", "starter"},
        "blockers": {"debt_pressure"},
        "personas": {"Iniciante", "Equilibrado", "Investidor", "Conservador"},
        "priority": 2.6,
        "impact": 0.95,
    },
    {
        "id": "emergency_fund_irregular_income",
        "category": "reserva",
        "text": "Renda variável? Suba a reserva para 8 a 12 meses — você precisa de mais colchão para meses fracos.",
        "triggers": {"income_volatility", "low_emergency"},
        "personas": set(),
        "priority": 2.4,
        "impact": 0.9,
    },
    {
        "id": "emergency_fund_liquid",
        "category": "reserva",
        "text": "Mantenha a reserva em produtos de liquidez diária (Tesouro Selic, CDB liquidez D+0 com FGC). Rentabilidade vem depois de acessibilidade.",
        "triggers": {"has_emergency", "starter"},
        "priority": 1.5,
        "impact": 0.6,
    },
    # === Dívidas ===
    {
        "id": "debt_avalanche",
        "category": "divida",
        "text": "Liste todas as dívidas por taxa de juros e ataque primeiro a mais cara — cada R$1 pago em 15% a.m. rende mais que qualquer aplicação.",
        "triggers": {"debt_pressure", "high_debt"},
        "personas": {"Endividado", "Impulsivo"},
        "priority": 3.0,
        "impact": 1.0,
    },
    {
        "id": "debt_negotiate",
        "category": "divida",
        "text": "Tente renegociar dívidas com desconto à vista (cartão e cheque especial costumam aceitar 30–60% off em campanhas).",
        "triggers": {"debt_pressure"},
        "priority": 2.5,
        "impact": 0.85,
    },
    {
        "id": "debt_consolidation",
        "category": "divida",
        "text": "Se acumula juros de cartão ou cheque especial, busque crédito mais barato (consignado, empréstimo com garantia) para portabilidade.",
        "triggers": {"debt_pressure", "high_debt"},
        "priority": 2.2,
        "impact": 0.8,
    },
    {
        "id": "debt_freeze_credit",
        "category": "divida",
        "text": "Enquanto quita dívidas, deixe o cartão de crédito fora do alcance — usar débito força você a respeitar o saldo real.",
        "triggers": {"debt_pressure", "high_discretionary"},
        "priority": 1.9,
        "impact": 0.7,
    },
    # === Poupança e fluxo de caixa ===
    {
        "id": "reserve_first",
        "category": "poupanca",
        "text": "Aplique a regra \"pague-se primeiro\": reserve um percentual fixo da renda no dia 1 do mês, antes de qualquer despesa.",
        "triggers": {"low_savings", "cashflow"},
        "blockers": {"debt_pressure"},
        "priority": 2.6,
        "impact": 0.9,
    },
    {
        "id": "automation_transfer",
        "category": "poupanca",
        "text": "Automatize uma transferência recorrente para a poupança no mesmo dia que recebe — o que você não vê, não gasta.",
        "triggers": {"low_savings", "starter"},
        "priority": 2.0,
        "impact": 0.8,
    },
    {
        "id": "savings_50_30_20",
        "category": "poupanca",
        "text": "Use 50/30/20 como referência: 50% necessidades, 30% desejos, 20% poupança/dívida. Ajuste conforme sua realidade.",
        "triggers": {"budget_missing", "starter"},
        "priority": 1.6,
        "impact": 0.65,
    },
    {
        "id": "raise_savings_rate",
        "category": "poupanca",
        "text": "Cada ponto percentual a mais na sua taxa de poupança acelera a independência financeira. Tente subir 1pp por mês.",
        "triggers": {"low_savings"},
        "personas": {"Equilibrado", "Investidor"},
        "priority": 1.8,
        "impact": 0.75,
    },
    # === Investimento ===
    {
        "id": "invest_after_reserve",
        "category": "investir",
        "text": "Com reserva pronta e sem dívidas caras, comece a investir parte do que sobra todo mês — consistência vence valor.",
        "triggers": {"has_emergency", "goal_driven"},
        "blockers": {"debt_pressure", "low_emergency"},
        "personas": {"Investidor", "Conservador"},
        "priority": 2.3,
        "impact": 0.85,
    },
    {
        "id": "invest_diversify",
        "category": "investir",
        "text": "Distribua aportes entre renda fixa (segurança), variável (crescimento) e proteção (Tesouro IPCA+) conforme seus objetivos e prazos.",
        "triggers": {"goal_driven"},
        "blockers": {"debt_pressure"},
        "personas": {"Investidor"},
        "priority": 1.9,
        "impact": 0.75,
    },
    {
        "id": "invest_long_term",
        "category": "investir",
        "text": "Para metas com prazo de 5+ anos, considere bolsa e FIIs em pequenas doses regulares — o tempo trabalha a favor.",
        "triggers": {"goal_driven", "goals"},
        "personas": {"Investidor"},
        "priority": 1.6,
        "impact": 0.65,
    },
    {
        "id": "invest_tax_aware",
        "category": "investir",
        "text": "Use os benefícios fiscais: LCI/LCA são isentos de IR, e a tabela regressiva premia quem mantém aplicações por mais tempo.",
        "triggers": {"goal_driven"},
        "personas": {"Investidor", "Conservador"},
        "priority": 1.4,
        "impact": 0.55,
    },
    # === Orçamento e controle ===
    {
        "id": "budget_anchor",
        "category": "orcamento",
        "text": "Defina limites por categoria e revise semanalmente para corrigir o curso antes do final do mês.",
        "triggers": {"budget_missing", "budget_high"},
        "priority": 2.2,
        "impact": 0.85,
    },
    {
        "id": "budget_envelope",
        "category": "orcamento",
        "text": "Use o método dos envelopes (digitais): contas separadas por finalidade evitam que dinheiro da reserva vire delivery.",
        "triggers": {"budget_high", "high_discretionary"},
        "priority": 1.7,
        "impact": 0.7,
    },
    {
        "id": "fixed_costs",
        "category": "orcamento",
        "text": "Audite custos fixos anualmente (planos, assinaturas, seguros). Renegociar 3 contratos costuma render R$ 100+/mês.",
        "triggers": {"fixed_costs", "cashflow"},
        "priority": 1.8,
        "impact": 0.75,
    },
    {
        "id": "subscription_audit",
        "category": "orcamento",
        "text": "Liste todas as assinaturas mensais e cancele as que você usou menos de 4x no último mês.",
        "triggers": {"high_discretionary", "fixed_costs"},
        "priority": 1.6,
        "impact": 0.65,
    },
    {
        "id": "discretionary_cap",
        "category": "orcamento",
        "text": "Estabeleça um teto semanal para lazer e compras variáveis — desafio é manter o gasto abaixo desse limite.",
        "triggers": {"high_discretionary"},
        "priority": 2.0,
        "impact": 0.8,
    },
    {
        "id": "category_focus",
        "category": "orcamento",
        "text": "Escolha a categoria que mais pesou no mês e mire 5% de redução no próximo. Foque em uma vitória de cada vez.",
        "triggers": {"high_category"},
        "priority": 1.5,
        "impact": 0.6,
    },
    {
        "id": "expense_review",
        "category": "orcamento",
        "text": "Revise as 5 maiores despesas do mês: quantas você pode substituir, adiar ou eliminar?",
        "triggers": {"spend_spike", "high_category"},
        "priority": 1.7,
        "impact": 0.7,
    },
    # === Comportamento e disciplina ===
    {
        "id": "spend_smoothing",
        "category": "comportamento",
        "text": "Distribua compras grandes ao longo do mês para reduzir picos. Programe-as junto com o recebimento.",
        "triggers": {"volatility"},
        "priority": 1.5,
        "impact": 0.6,
    },
    {
        "id": "cooling_off",
        "category": "comportamento",
        "text": "Regra das 48h: para compras não essenciais acima de R$ 100, aguarde 2 dias. A maioria perde o apelo.",
        "triggers": {"high_discretionary", "volatility"},
        "personas": {"Impulsivo"},
        "priority": 1.9,
        "impact": 0.8,
    },
    {
        "id": "cash_friction",
        "category": "comportamento",
        "text": "Apague o cartão salvo nos sites favoritos. A fricção extra reduz compra por impulso em até 30%.",
        "triggers": {"high_discretionary"},
        "personas": {"Impulsivo"},
        "priority": 1.4,
        "impact": 0.55,
    },
    {
        "id": "weekly_check",
        "category": "comportamento",
        "text": "Reserve 15 minutos por semana para conferir saldo, lançamentos e ajustar o que escapou do plano.",
        "triggers": {"general", "starter"},
        "priority": 1.4,
        "impact": 0.55,
    },
    {
        "id": "weekly_check_two",
        "category": "comportamento",
        "text": "Faça uma 'reunião mensal de finanças' contigo mesmo: revise metas, dívidas, gastos e ajuste o plano do próximo mês.",
        "triggers": {"general"},
        "priority": 1.2,
        "impact": 0.5,
    },
    # === Metas e objetivos ===
    {
        "id": "goal_focus",
        "category": "metas",
        "text": "Concentre aportes em uma meta por vez para ganhar velocidade e motivação. Use o efeito 'bola de neve' nas conquistas.",
        "triggers": {"goal_risk", "goals"},
        "priority": 1.9,
        "impact": 0.75,
    },
    {
        "id": "goal_visibility",
        "category": "metas",
        "text": "Mantenha o progresso das metas visível (post-it na geladeira, wallpaper) — lembretes constantes reduzem desvios.",
        "triggers": {"goals"},
        "priority": 1.3,
        "impact": 0.5,
    },
    {
        "id": "goal_milestones",
        "category": "metas",
        "text": "Quebre metas grandes em marcos de 30%, 60% e 90% — comemore cada um (pequenos prêmios sem furar o plano).",
        "triggers": {"goals", "goal_risk"},
        "priority": 1.4,
        "impact": 0.55,
    },
    {
        "id": "goal_recurring_contrib",
        "category": "metas",
        "text": "Defina um aporte fixo mensal para cada meta ativa e automatize. Disciplina vence ânimo.",
        "triggers": {"goals", "goal_risk"},
        "priority": 1.7,
        "impact": 0.7,
    },
    # === Renda e crescimento ===
    {
        "id": "income_buffer",
        "category": "renda",
        "text": "Se a renda oscila, guarde a folga dos meses bons em um 'fundo de salário' para nivelar os meses fracos.",
        "triggers": {"income_volatility"},
        "priority": 2.0,
        "impact": 0.8,
    },
    {
        "id": "side_income",
        "category": "renda",
        "text": "Aumentar a renda costuma destravar mais espaço que cortar gastos — explore uma fonte extra (freelas, aluguel de quarto, conteúdo).",
        "triggers": {"low_savings", "debt_pressure"},
        "priority": 1.7,
        "impact": 0.75,
    },
    {
        "id": "career_invest",
        "category": "renda",
        "text": "Reserve 1–3% da renda para qualificação (cursos, certificações). É o investimento com melhor retorno no longo prazo.",
        "triggers": {"general"},
        "priority": 1.0,
        "impact": 0.5,
    },
    # === Previsão e adequação ao plano ===
    {
        "id": "forecast_gap",
        "category": "planejamento",
        "text": "A previsão indica que o mês pode estourar — ajuste hoje o teto das categorias mais flexíveis.",
        "triggers": {"forecast_high"},
        "priority": 2.4,
        "impact": 0.9,
    },
    {
        "id": "spend_spike_review",
        "category": "planejamento",
        "text": "Detectei um pico de gasto recente. Vale conferir se foi pontual ou se virou novo hábito.",
        "triggers": {"spend_spike"},
        "priority": 2.0,
        "impact": 0.8,
    },
    {
        "id": "cashflow_breath",
        "category": "planejamento",
        "text": "Quando o caixa aperta, mire em ganhar fôlego curto: posterga compras grandes e renegocia vencimentos.",
        "triggers": {"cashflow", "budget_high"},
        "priority": 2.1,
        "impact": 0.85,
    },
    # === Estilo de vida ===
    {
        "id": "meal_planning",
        "category": "lifestyle",
        "text": "Planejar refeições e listas de compra reduz o ticket de mercado em ~15% e quase elimina pedidos por impulso.",
        "triggers": {"high_category", "high_discretionary"},
        "priority": 1.3,
        "impact": 0.5,
    },
    {
        "id": "transport_review",
        "category": "lifestyle",
        "text": "Avalie combinar transporte: aplicativo para distâncias longas e bike/transporte público no dia a dia pode economizar centenas/mês.",
        "triggers": {"high_category", "fixed_costs"},
        "priority": 1.2,
        "impact": 0.5,
    },
    {
        "id": "free_alternatives",
        "category": "lifestyle",
        "text": "Para lazer, busque versões gratuitas (parques, eventos públicos, bibliotecas) — diversifica sem pesar no caixa.",
        "triggers": {"high_discretionary"},
        "priority": 1.0,
        "impact": 0.45,
    },
    # === Iniciante / starter ===
    {
        "id": "starter_track",
        "category": "iniciante",
        "text": "Comece registrando TODAS as entradas e saídas por 30 dias — sem julgar. Só os dados já mudam o comportamento.",
        "triggers": {"starter", "low_data"},
        "priority": 2.0,
        "impact": 0.8,
    },
    {
        "id": "starter_goal",
        "category": "iniciante",
        "text": "Defina uma primeira meta concreta (ex.: 'R$ 1.000 de reserva em 4 meses'). Específica e mensurável vence vaga.",
        "triggers": {"starter", "low_data"},
        "priority": 1.7,
        "impact": 0.7,
    },
    {
        "id": "starter_categorize",
        "category": "iniciante",
        "text": "Categorize cada gasto na hora — leva 5 segundos e evita o trabalho gigante de classificar depois.",
        "triggers": {"starter", "low_data"},
        "priority": 1.4,
        "impact": 0.55,
    },
]


# Persona-specific boost: when ranking, tips tagged for the user persona
# get a small uplift (or downlift for personas the tip should avoid).
PERSONA_BOOST = 0.65
PERSONA_BLOCKED = 0.7  # penalty multiplier when the tip lists blockers met


_TIP_VECTORIZER = TfidfVectorizer(ngram_range=(1, 2), min_df=1)
_TIP_VECTORS = _TIP_VECTORIZER.fit_transform([str(tip["text"]) for tip in TIP_LIBRARY])


def _build_context_text(summary: Dict[str, object], planner: Dict[str, object], profile: Dict[str, object], alerts):
    categories = summary.get("by_category_month") or []
    top_categories = [str(item[0]) for item in categories[:3]]
    persona = profile.get("persona") if profile else ""
    alert_titles = [alert.get("title") for alert in alerts or [] if alert.get("title")]
    return " ".join(top_categories + [persona] + alert_titles)


def _feature_flags(
    summary: Dict[str, object],
    planner: Dict[str, object],
    profile: Dict[str, object],
    alerts,
) -> Set[str]:
    flags: Set[str] = set()
    savings_rate = planner.get("savings_rate")
    if savings_rate is not None and float(savings_rate) < 12.0:
        flags.add("low_savings")
    if savings_rate is None:
        flags.add("starter")

    budgets = summary.get("budgets") or []
    if not budgets:
        flags.add("budget_missing")
    if any((entry.get("percent") or 0) >= 85 for entry in budgets):
        flags.add("budget_high")

    by_category = summary.get("by_category_month") or []
    if by_category:
        top_cat, _ = by_category[0]
        if top_cat:
            flags.add("high_category")

    profile_signals = (profile or {}).get("signals") or {}
    if profile_signals:
        if (profile_signals.get("discretionary_ratio") or 0.0) > 0.45:
            flags.add("high_discretionary")
        if (profile_signals.get("volatility") or 0.0) > 0.6:
            flags.add("volatility")
        if (profile_signals.get("income_volatility") or 0.0) > 0.4:
            flags.add("income_volatility")
        debt = profile_signals.get("debt_ratio") or 0.0
        if debt > 0.3:
            flags.add("debt_pressure")
        if debt > 0.45:
            flags.add("high_debt")
        if (profile_signals.get("fixed_ratio") or 0.0) > 0.45:
            flags.add("fixed_costs")
        goal_progress = profile_signals.get("goal_progress")
        if goal_progress is not None and goal_progress >= 0.2:
            flags.add("goal_driven")

    alerts = list(alerts or [])
    if any(alert.get("category") == "forecast" for alert in alerts):
        flags.add("forecast_high")
    if any(alert.get("category") == "goal" for alert in alerts):
        flags.add("goal_risk")
    if any(alert.get("category") == "trend" for alert in alerts):
        flags.add("spend_spike")
    if any(alert.get("category") == "cashflow" for alert in alerts):
        flags.add("cashflow")

    if planner.get("goals"):
        flags.add("goals")

    # Emergency fund proxy: balance + projected balance vs expenses.
    expense_month = float(summary.get("expense_month") or 0.0)
    balance = float(summary.get("balance") or 0.0)
    if expense_month > 0:
        months_of_runway = balance / expense_month
        if months_of_runway < 1.0:
            flags.add("low_emergency")
        elif months_of_runway >= 3.0:
            flags.add("has_emergency")

    persona_name = (profile or {}).get("persona")
    if persona_name == "Iniciante":
        flags.add("low_data")
        flags.add("starter")

    if not flags:
        flags.add("general")
    return flags


def _score_tip(
    tip: Dict[str, object],
    flags: Set[str],
    persona_name: str | None,
    context_vec,
    vector_idx: int,
) -> float:
    priority = float(tip.get("priority", 1.0))
    impact = float(tip.get("impact", 0.5))

    triggers = set(tip.get("triggers") or ())  # type: ignore[arg-type]
    blockers = set(tip.get("blockers") or ())  # type: ignore[arg-type]
    personas = set(tip.get("personas") or ())  # type: ignore[arg-type]

    trigger_hits = len(flags & triggers)
    blocker_hits = len(flags & blockers)
    persona_match = bool(personas and persona_name and persona_name in personas)
    has_general = "general" in triggers or "starter" in triggers

    score = priority
    if trigger_hits:
        score += impact * 0.9 + 0.85 * trigger_hits + 0.45 * impact

    if blocker_hits:
        score *= PERSONA_BLOCKED
        score -= 0.85 * blocker_hits

    if personas:
        if persona_match:
            score += PERSONA_BOOST + impact * 0.25
        else:
            # Penalty proportional to how "targeted" the tip is — a tip with
            # a very narrow persona list shouldn't appear for the wrong
            # audience.
            score -= 0.35 + 0.1 * len(personas)

    # Tips that are clearly out of context (have specific triggers, but none
    # fire, and the persona doesn't match) get a noticeable down-weight.
    if triggers and not trigger_hits and not persona_match and not has_general:
        score -= 0.9

    if context_vec is not None:
        similarity = cosine_similarity(context_vec, _TIP_VECTORS[vector_idx])
        score += similarity * 0.9

    return score


def _dedupe_by_category(items: List[Dict[str, object]], limit: int) -> List[Dict[str, object]]:
    """Avoid returning more than one tip per category until variety is exhausted."""
    if not items:
        return []
    selected: List[Dict[str, object]] = []
    used_categories: Set[str] = set()
    leftovers: List[Dict[str, object]] = []
    for tip in items:
        cat = str(tip.get("category") or "")
        if cat and cat in used_categories:
            leftovers.append(tip)
            continue
        selected.append(tip)
        if cat:
            used_categories.add(cat)
        if len(selected) >= limit:
            return selected
    for tip in leftovers:
        if len(selected) >= limit:
            break
        selected.append(tip)
    return selected


def generate_tips(
    summary: Dict[str, object],
    planner: Dict[str, object],
    profile: Dict[str, object],
    alerts: Iterable[Dict[str, object]] | None,
    limit: int = 5,
) -> List[str]:
    alerts_list = list(alerts or [])
    flags = _feature_flags(summary, planner, profile, alerts_list)
    persona_name = (profile or {}).get("persona") if profile else None
    context_text = _build_context_text(summary, planner, profile, alerts_list)
    try:
        context_vec = _TIP_VECTORIZER.transform([context_text])[0]
    except Exception:
        context_vec = None

    scored: List[tuple] = []
    for idx, tip in enumerate(TIP_LIBRARY):
        score = _score_tip(tip, flags, persona_name, context_vec, idx)
        scored.append((score, tip))

    scored.sort(key=lambda item: item[0], reverse=True)

    ranked = [tip for _, tip in scored]
    diversified = _dedupe_by_category(ranked, max(1, limit))
    return [str(tip["text"]) for tip in diversified]
