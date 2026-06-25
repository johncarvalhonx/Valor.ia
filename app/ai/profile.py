"""Behavioral persona detection for Valor.ia.

The previous version of this module relied on a single weighted Euclidean
distance over normalized signals.  In practice that produced unstable
classifications when the user had very little history (e.g. a single income
and one or two expenses) because edge values pushed the feature vector to
the corners of the space and the nearest persona was determined by tiny
numeric differences.

This new implementation keeps the lightweight, dependency free spirit of the
codebase but adds three things:

1. **Data sufficiency** check.  When the history is too thin the model now
   returns an explicit "Iniciante" persona instead of pretending to know the
   user.  This is honest and prevents the UI from showing a misleading label.
2. **Softmax-based confidence**.  Confidence is no longer the ratio between
   the best and second-best distance (which collapses when distances are
   close).  We turn distances into probabilities via a temperature-scaled
   softmax so the number reflects the gap to the *whole* population.
3. **Rule based tie-breaks**.  When the top two personas are within a small
   margin we apply explicit financial rules to pick the right one — for
   example a user with very high savings AND high discretionary ratio is a
   "Conservador" with leverage to spare, not an "Investidor".
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import mean, pstdev
from typing import Dict, Iterable, List, Tuple


DISCRETIONARY_CATEGORIES = {
    "entertainment", "travel", "other", "gambling", "gifts", "beauty",
    "snacks", "delivery", "furniture", "electronics",
}
FIXED_CATEGORIES = {
    "housing", "bills", "education", "subscriptions", "telecom",
    "insurance", "taxes",
}
ESSENTIAL_CATEGORIES = {
    "food", "transport", "health", "bills", "housing", "education",
    "pharmacy", "fuel", "kids", "personal_care", "market",
}


PERSONAS = [
    {
        "name": "Iniciante",
        "vector": {
            "savings_rate": 0.50,
            "discretionary_ratio": 0.30,
            "fixed_ratio": 0.30,
            "volatility": 0.30,
            "budget_adherence": 0.50,
            "debt_pressure": 0.10,
            "goal_progress": 0.10,
        },
        "summary": "Ainda estamos coletando dados — registre por algumas semanas para um diagnóstico preciso.",
        "tags": {"low_data"},
    },
    {
        "name": "Conservador",
        "vector": {
            "savings_rate": 0.78,
            "discretionary_ratio": 0.18,
            "fixed_ratio": 0.40,
            "volatility": 0.18,
            "budget_adherence": 0.85,
            "debt_pressure": 0.05,
            "goal_progress": 0.45,
        },
        "summary": "Você prioriza segurança: gasta pouco, mantém reserva e respeita orçamentos.",
        "tags": {"high_savings", "low_debt", "low_volatility"},
    },
    {
        "name": "Equilibrado",
        "vector": {
            "savings_rate": 0.45,
            "discretionary_ratio": 0.32,
            "fixed_ratio": 0.35,
            "volatility": 0.38,
            "budget_adherence": 0.60,
            "debt_pressure": 0.18,
            "goal_progress": 0.35,
        },
        "summary": "Perfil estável e consistente, com bom equilíbrio entre poupar, gastar e curtir.",
        "tags": {"balanced"},
    },
    {
        "name": "Investidor",
        "vector": {
            "savings_rate": 0.62,
            "discretionary_ratio": 0.22,
            "fixed_ratio": 0.28,
            "volatility": 0.30,
            "budget_adherence": 0.72,
            "debt_pressure": 0.10,
            "goal_progress": 0.70,
        },
        "summary": "Foco no longo prazo: poupa de forma agressiva e direciona aportes para metas e investimentos.",
        "tags": {"high_savings", "goal_driven", "low_debt"},
    },
    {
        "name": "Impulsivo",
        "vector": {
            "savings_rate": 0.18,
            "discretionary_ratio": 0.62,
            "fixed_ratio": 0.22,
            "volatility": 0.78,
            "budget_adherence": 0.30,
            "debt_pressure": 0.30,
            "goal_progress": 0.15,
        },
        "summary": "Gastos variáveis e pouca previsibilidade — pequenos ajustes liberam muito espaço no orçamento.",
        "tags": {"high_discretionary", "high_volatility"},
    },
    {
        "name": "Endividado",
        "vector": {
            "savings_rate": 0.05,
            "discretionary_ratio": 0.20,
            "fixed_ratio": 0.45,
            "volatility": 0.55,
            "budget_adherence": 0.28,
            "debt_pressure": 0.80,
            "goal_progress": 0.15,
        },
        "summary": "Dívidas pressionam o caixa. Prioridade #1: cortar juros e liberar margem.",
        "tags": {"debt"},
    },
]


WEIGHTS = {
    "savings_rate": 1.30,
    "discretionary_ratio": 1.05,
    "fixed_ratio": 0.65,
    "volatility": 0.95,
    "budget_adherence": 0.80,
    "debt_pressure": 1.20,
    "goal_progress": 0.55,
}


def _clamp(value: float | None, low: float = 0.0, high: float = 1.0) -> float:
    if value is None or not isinstance(value, (int, float)):
        return 0.0
    return max(low, min(float(value), high))


def _normalize_savings_rate(rate: float | None) -> float:
    """Map savings rate to [0,1].

    Savings can be negative (more outflow than income).  We shift the value
    so 0% savings maps near the middle of the scale and very high savings
    saturate at 1.0.
    """
    if rate is None:
        return 0.5
    return _clamp((rate + 0.3) / 1.0, 0.0, 1.0)


def _normalize_ratio(value: float | None) -> float:
    if value is None:
        return 0.0
    return _clamp(value, 0.0, 1.0)


def _normalize_volatility(value: float | None) -> float:
    if value is None:
        return 0.0
    return _clamp(value / 1.5, 0.0, 1.0)


def _daily_series(rows: Iterable[tuple], days: int = 45) -> List[float]:
    cutoff = datetime.now(timezone.utc).date() - timedelta(days=days)
    totals: Dict[datetime.date, float] = defaultdict(float)
    for ts, kind, amount, _ in rows:
        if kind != "expense":
            continue
        try:
            day = datetime.fromisoformat(ts).date()
        except ValueError:
            continue
        if day < cutoff:
            continue
        totals[day] += float(amount or 0.0)
    if not totals:
        return []
    days_sorted = sorted(totals.keys())
    return [totals[day] for day in days_sorted]


def _monthly_income_series(rows: Iterable[tuple], months: int = 6) -> List[float]:
    cutoff = datetime.now(timezone.utc).date() - timedelta(days=months * 31)
    totals: Dict[Tuple[int, int], float] = defaultdict(float)
    for ts, kind, amount, _ in rows:
        if kind != "income":
            continue
        try:
            day = datetime.fromisoformat(ts).date()
        except ValueError:
            continue
        if day < cutoff:
            continue
        totals[(day.year, day.month)] += float(amount or 0.0)
    return list(totals.values())


def _mean_std(values: List[float]) -> Tuple[float, float]:
    if not values:
        return 0.0, 0.0
    if len(values) == 1:
        return float(values[0]), 0.0
    return mean(values), pstdev(values)


def _count_transactions(rows: Iterable[tuple]) -> Tuple[int, int]:
    incomes = expenses = 0
    for ts, kind, amount, _ in rows:
        if kind == "income":
            incomes += 1
        elif kind == "expense":
            expenses += 1
    return incomes, expenses


def _history_span_days(rows: Iterable[tuple]) -> int:
    days: List[datetime] = []
    for ts, _kind, _amount, _ in rows:
        try:
            days.append(datetime.fromisoformat(ts))
        except (TypeError, ValueError):
            continue
    if len(days) < 2:
        return 0
    return (max(days) - min(days)).days


def _softmax_confidence(distances: List[float], best_index: int) -> float:
    """Convert a list of distances to a single 0..1 confidence value.

    We invert distances (smaller is better), apply a temperature, and use
    softmax so the result is the probability of the best persona over the
    whole field.
    """
    if not distances:
        return 0.0
    # Temperature controls how sharp the distribution is.  Lower => more
    # confident on the best match.  Picked empirically so a small but clear
    # gap (~0.1) lands around ~65% confidence.
    temperature = 0.18
    inverted = [-d / temperature for d in distances]
    max_val = max(inverted)
    exps = [math.exp(v - max_val) for v in inverted]
    total = sum(exps) or 1.0
    return exps[best_index] / total


def _apply_tie_breakers(
    sorted_scores: List[Tuple[float, Dict[str, object]]],
    features: Dict[str, float],
    signals: Dict[str, float | None],
    history_size: int,
) -> Tuple[float, Dict[str, object]]:
    """Promote a more appropriate persona when the top two are close.

    We only override if (a) the best & second-best distances are within a
    small margin and (b) an explicit financial rule clearly favours one of
    them.
    """
    best_distance, best = sorted_scores[0]
    if len(sorted_scores) < 2:
        return best_distance, best
    second_distance, second = sorted_scores[1]
    if (second_distance - best_distance) > 0.18:
        return best_distance, best

    pair = {best["name"], second["name"]}

    savings = features.get("savings_rate", 0.0)
    discretionary = features.get("discretionary_ratio", 0.0)
    debt = features.get("debt_pressure", 0.0)
    volatility = features.get("volatility", 0.0)
    raw_goal_progress = signals.get("goal_progress")
    has_goals = raw_goal_progress is not None
    goal_progress = float(raw_goal_progress or 0.0)

    # Conservador vs Investidor — Investidor needs explicit goal traction
    # OR low discretionary spending.  Otherwise high savings without
    # direction is a Conservador profile.
    if pair == {"Conservador", "Investidor"}:
        is_investor = has_goals and goal_progress >= 0.25
        is_investor = is_investor or (savings >= 0.55 and discretionary <= 0.25 and history_size >= 8)
        chosen = "Investidor" if is_investor else "Conservador"
        for distance, persona in sorted_scores:
            if persona["name"] == chosen:
                return distance, persona

    # Impulsivo vs Endividado — if debt pressure is real (>=25% of spend)
    # the Endividado label is the right call regardless of volatility.
    if pair == {"Impulsivo", "Endividado"}:
        chosen = "Endividado" if debt >= 0.25 else "Impulsivo"
        for distance, persona in sorted_scores:
            if persona["name"] == chosen:
                return distance, persona

    # Equilibrado vs Impulsivo — volatility is the deciding factor.
    if pair == {"Equilibrado", "Impulsivo"}:
        chosen = "Impulsivo" if (volatility >= 0.55 or discretionary >= 0.5) else "Equilibrado"
        for distance, persona in sorted_scores:
            if persona["name"] == chosen:
                return distance, persona

    return best_distance, best


def _data_sufficiency(rows: Iterable[tuple]) -> Tuple[bool, int]:
    rows_list = list(rows)
    incomes, expenses = _count_transactions(rows_list)
    span = _history_span_days(rows_list)
    # We require either a meaningful number of transactions OR enough
    # calendar span — a single salary deposit on day one shouldn't unlock a
    # persona by itself.
    sufficient = (incomes + expenses) >= 6 and span >= 4
    return sufficient, incomes + expenses


def _persona_by_name(name: str) -> Dict[str, object]:
    for persona in PERSONAS:
        if persona["name"] == name:
            return persona
    return PERSONAS[0]


def build_profile(
    summary: Dict[str, object],
    planner: Dict[str, object],
    rows: Iterable[tuple],
    goals: List[Dict[str, object]] | None = None,
) -> Dict[str, object]:
    rows_list = list(rows or [])

    income_month = float(summary.get("income_month", 0.0) or 0.0)
    expense_month = float(summary.get("expense_month", 0.0) or 0.0)
    net = income_month - expense_month
    savings_rate = net / income_month if income_month > 0 else None

    by_category = summary.get("by_category_month") or []
    total_expense = sum(float(item[1]) for item in by_category) if by_category else expense_month
    discretionary = sum(float(value) for cat, value in by_category if cat in DISCRETIONARY_CATEGORIES)
    fixed = sum(float(value) for cat, value in by_category if cat in FIXED_CATEGORIES)
    debt = sum(float(value) for cat, value in by_category if cat == "debt")

    discretionary_ratio = discretionary / total_expense if total_expense else 0.0
    fixed_ratio = fixed / total_expense if total_expense else 0.0
    debt_ratio = debt / total_expense if total_expense else 0.0

    budgets = summary.get("budgets") or []
    if budgets:
        usage = []
        for entry in budgets:
            pct = entry.get("percent")
            if pct is None:
                continue
            usage.append(min(float(pct) / 100.0, 1.2))
        avg_usage = sum(usage) / len(usage) if usage else 0.0
        budget_adherence = 1.0 - min(avg_usage, 1.0)
    else:
        budget_adherence = 0.5

    daily_series = _daily_series(rows_list, days=45)
    daily_mean, daily_std = _mean_std(daily_series)
    volatility = (daily_std / daily_mean) if daily_mean > 0 else 0.0

    income_series = _monthly_income_series(rows_list, months=6)
    income_mean, income_std = _mean_std(income_series)
    income_volatility = (income_std / income_mean) if income_mean > 0 else 0.0

    goals = goals or []
    goal_progress: float | None = None
    if goals:
        percents = []
        for goal in goals:
            target = float(goal.get("target_amount", 0.0) or 0.0)
            current = float(goal.get("current_amount", 0.0) or 0.0)
            if target > 0:
                percents.append(min(current / target, 1.0))
        if percents:
            goal_progress = sum(percents) / len(percents)

    signals_raw: Dict[str, float | None] = {
        "savings_rate": round(savings_rate, 3) if savings_rate is not None else None,
        "discretionary_ratio": round(discretionary_ratio, 3),
        "fixed_ratio": round(fixed_ratio, 3),
        "debt_ratio": round(debt_ratio, 3),
        "volatility": round(volatility, 3),
        "income_volatility": round(income_volatility, 3),
        "budget_adherence": round(budget_adherence, 3),
        "goal_progress": round(goal_progress, 3) if goal_progress is not None else None,
    }

    features = {
        "savings_rate": _normalize_savings_rate(savings_rate),
        "discretionary_ratio": _normalize_ratio(discretionary_ratio),
        "fixed_ratio": _normalize_ratio(fixed_ratio),
        "volatility": _normalize_volatility(volatility),
        "budget_adherence": _normalize_ratio(budget_adherence),
        "debt_pressure": _normalize_ratio(debt_ratio),
        "goal_progress": _normalize_ratio(goal_progress if goal_progress is not None else 0.0),
    }

    sufficient, history_size = _data_sufficiency(rows_list)

    # When data is too thin, route to the explicit Iniciante persona with a
    # small confidence — it's an honest signal to the UI.
    if not sufficient:
        persona = _persona_by_name("Iniciante")
        return {
            "persona": persona["name"],
            "confidence": 0.35,
            "summary": persona["summary"],
            "reasons": _build_reasons(persona["name"], signals_raw, features, history_size, sufficient),
            "signals": signals_raw,
        }

    scored: List[Tuple[float, Dict[str, object]]] = []
    for persona in PERSONAS:
        if persona["name"] == "Iniciante":
            continue
        distance = 0.0
        for key, target in persona["vector"].items():
            weight = WEIGHTS.get(key, 1.0)
            distance += weight * ((features.get(key, 0.0) - target) ** 2)
        scored.append((math.sqrt(distance), persona))

    scored.sort(key=lambda item: item[0])

    best_distance, best_persona = _apply_tie_breakers(scored, features, signals_raw, history_size)

    distances = [d for d, _ in scored]
    best_index = next((i for i, (_, p) in enumerate(scored) if p["name"] == best_persona["name"]), 0)
    confidence = _softmax_confidence(distances, best_index)

    return {
        "persona": best_persona["name"],
        "confidence": round(confidence, 3),
        "summary": best_persona["summary"],
        "reasons": _build_reasons(best_persona["name"], signals_raw, features, history_size, sufficient),
        "signals": signals_raw,
    }


def _build_reasons(
    persona_name: str,
    signals: Dict[str, float | None],
    features: Dict[str, float],
    history_size: int,
    sufficient: bool,
) -> List[str]:
    """Generate human-readable reasons that justify the persona choice."""
    if not sufficient:
        return [f"Apenas {history_size} lançamento(s) no histórico — preciso de mais dados para um diagnóstico firme."]

    reasons: List[str] = []
    savings = signals.get("savings_rate")
    discretionary = signals.get("discretionary_ratio")
    debt = signals.get("debt_ratio")
    volatility = signals.get("volatility")
    income_volatility = signals.get("income_volatility")
    budget_adherence = signals.get("budget_adherence")
    goal_progress = signals.get("goal_progress")

    def pct(val: float | None) -> str:
        if val is None:
            return "n/d"
        return f"{round(val * 100)}%"

    if persona_name == "Conservador":
        if savings is not None and savings >= 0.4:
            reasons.append(f"Taxa de poupança alta ({pct(savings)} da renda).")
        if discretionary is not None and discretionary <= 0.25:
            reasons.append(f"Gasto discricionário baixo ({pct(discretionary)} das saídas).")
        if budget_adherence is not None and budget_adherence >= 0.6:
            reasons.append("Boa aderência aos limites de orçamento.")
    elif persona_name == "Investidor":
        if goal_progress is not None and goal_progress >= 0.25:
            reasons.append(f"Metas avançando ({pct(goal_progress)} em média).")
        if savings is not None and savings >= 0.4:
            reasons.append(f"Poupança consistente ({pct(savings)}).")
        if debt is not None and debt <= 0.15:
            reasons.append("Dívidas sob controle, sobra para investir.")
    elif persona_name == "Equilibrado":
        reasons.append("Distribuição saudável entre gastos fixos, variáveis e poupança.")
        if budget_adherence is not None:
            reasons.append(f"Aderência ao orçamento em {pct(budget_adherence)}.")
    elif persona_name == "Impulsivo":
        if discretionary is not None and discretionary >= 0.4:
            reasons.append(f"Lazer/variáveis dominam ({pct(discretionary)} das saídas).")
        if volatility is not None and volatility >= 0.5:
            reasons.append("Gastos diários muito irregulares.")
        if savings is not None and savings <= 0.15:
            reasons.append(f"Sobra mensal pequena ({pct(savings)}).")
    elif persona_name == "Endividado":
        if debt is not None and debt >= 0.25:
            reasons.append(f"Dívidas consomem {pct(debt)} das saídas.")
        if savings is not None and savings <= 0.1:
            reasons.append("Quase nenhuma sobra para reserva.")
        if budget_adherence is not None and budget_adherence <= 0.4:
            reasons.append("Limites de orçamento estourando.")

    if income_volatility is not None and income_volatility >= 0.4:
        reasons.append(f"Renda também oscila ({pct(income_volatility)}) — reforce a folga.")

    if not reasons:
        reasons.append("Combinação geral de sinais aponta para esse perfil.")
    return reasons[:4]
