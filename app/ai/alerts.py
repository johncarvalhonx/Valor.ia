from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Dict, Iterable, List


def _parse_ts(ts: str):
    try:
        return datetime.fromisoformat(ts)
    except ValueError:
        return None


def _mad(values: List[float]) -> float:
    if not values:
        return 0.0
    med = median(values)
    deviations = [abs(v - med) for v in values]
    return median(deviations) if deviations else 0.0


def _budget_alerts(summary: Dict[str, object]) -> List[Dict[str, object]]:
    alerts = []
    budgets = summary.get("budgets") or []
    for entry in budgets:
        pct = entry.get("percent")
        if pct is None:
            continue
        pct = float(pct)
        if pct >= 100:
            alerts.append({
                "level": "critical",
                "category": "budget",
                "title": f"Orçamento estourado em {entry.get('category')}",
                "message": f"Uso em {pct:.1f}% do limite mensal.",
                "score": 92,
            })
        elif pct >= 85:
            alerts.append({
                "level": "warning",
                "category": "budget",
                "title": f"Orçamento alto em {entry.get('category')}",
                "message": f"Uso em {pct:.1f}% do limite mensal.",
                "score": 78,
            })
    return alerts


def _cashflow_alerts(summary: Dict[str, object], planner: Dict[str, object]) -> List[Dict[str, object]]:
    alerts = []
    projected = float(planner.get("projected_balance", 0.0) or 0.0)
    net = float(planner.get("planned_net_month", 0.0) or 0.0)
    if projected < 0:
        alerts.append({
            "level": "critical",
            "category": "cashflow",
            "title": "Saldo projetado negativo",
            "message": "O planejamento indica saldo abaixo de zero no fim do mês.",
            "score": 90,
        })
    elif net < 0:
        alerts.append({
            "level": "warning",
            "category": "cashflow",
            "title": "Fluxo de caixa negativo",
            "message": "As saídas planejadas superam as entradas.",
            "score": 75,
        })

    pred = float(summary.get("prediction_expense_month", 0.0) or 0.0)
    planned_expense = float(planner.get("planned_expense_month", 0.0) or 0.0)
    if planned_expense > 0 and pred > planned_expense * 1.1:
        alerts.append({
            "level": "warning",
            "category": "forecast",
            "title": "Previsão acima do planejado",
            "message": "A previsão de despesas ultrapassa o plano em mais de 10%.",
            "score": 70,
        })
    return alerts


def _goal_alerts(planner: Dict[str, object]) -> List[Dict[str, object]]:
    alerts = []
    goals = planner.get("goals") or []
    planned_net = float(planner.get("planned_net_month", 0.0) or 0.0)
    for goal in goals:
        monthly_needed = goal.get("monthly_needed")
        if monthly_needed and planned_net > 0 and float(monthly_needed) > planned_net:
            goal_name = goal.get('name') or 'sem nome'
            alerts.append({
                "level": "warning",
                "category": "goal",
                "title": f"Meta \"{goal_name}\" com risco de atraso",
                "message": "O aporte mensal necessário é maior que o resultado líquido planejado.",
                "score": 72,
            })
            break
    return alerts


def _spend_spike_alerts(rows: Iterable[tuple]) -> List[Dict[str, object]]:
    now = datetime.now(timezone.utc).date()
    totals = defaultdict(float)
    for ts, kind, amount, _ in rows:
        if kind != "expense":
            continue
        try:
            day = datetime.fromisoformat(ts).date()
        except ValueError:
            continue
        if (now - day).days > 14:
            continue
        totals[day] += float(amount or 0.0)
    if not totals:
        return []
    last7 = sum(value for day, value in totals.items() if 0 <= (now - day).days <= 6)
    prev7 = sum(value for day, value in totals.items() if 7 <= (now - day).days <= 13)
    if prev7 <= 0:
        return []
    ratio = last7 / prev7
    if ratio >= 1.4:
        return [{
            "level": "warning",
            "category": "trend",
            "title": "Aumento recente de gastos",
            "message": f"Gasto dos últimos 7 dias está {ratio:.1f}x maior que o período anterior.",
            "score": 68,
        }]
    return []


def _anomaly_alerts(rows: Iterable[tuple]) -> List[Dict[str, object]]:
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=90)
    per_category = defaultdict(list)
    recent = []
    for ts, kind, amount, category in rows:
        if kind != "expense":
            continue
        parsed = _parse_ts(ts)
        if not parsed:
            continue
        if parsed >= cutoff:
            per_category[category or "general"].append(float(amount or 0.0))
        if (now - parsed).days <= 7:
            recent.append((parsed, category or "general", float(amount or 0.0)))

    alerts = []
    for _, category, amount in sorted(recent, key=lambda item: item[0], reverse=True):
        samples = per_category.get(category) or []
        if len(samples) < 6:
            continue
        med = median(samples)
        mad = _mad(samples)
        threshold = med + (3.5 * mad)
        if mad <= 0:
            threshold = med * 2.2
        if amount > max(threshold, 80.0):
            alerts.append({
                "level": "info",
                "category": "anomaly",
                "title": f"Gasto atípico em {category}",
                "message": f"Valor {amount:.2f} acima do padrão recente.",
                "score": 60,
            })
            if len(alerts) >= 2:
                break
    return alerts


def generate_alerts(
    summary: Dict[str, object],
    planner: Dict[str, object],
    rows: Iterable[tuple],
    limit: int = 6,
) -> List[Dict[str, object]]:
    alerts: List[Dict[str, object]] = []
    alerts.extend(_budget_alerts(summary))
    alerts.extend(_cashflow_alerts(summary, planner))
    alerts.extend(_goal_alerts(planner))
    alerts.extend(_spend_spike_alerts(rows))
    alerts.extend(_anomaly_alerts(rows))

    # Deduplicate by title
    seen = set()
    unique = []
    for alert in alerts:
        key = alert.get("title")
        if key in seen:
            continue
        seen.add(key)
        unique.append(alert)

    unique.sort(key=lambda item: (-float(item.get("score", 0.0)), item.get("level", "")))
    return unique[: max(1, limit)]
