import calendar
from collections import defaultdict
from datetime import date, datetime, timezone
from statistics import mean, pstdev
from typing import Dict, Iterable, Tuple

from ..config import FORECAST_MIN_CONFIDENCE


def _parse_date(ts: str) -> date | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts).date()
    except ValueError:
        return None


def _month_key(value: date) -> Tuple[int, int]:
    return value.year, value.month


def _daily_totals(rows: Iterable[tuple], kind: str = "expense") -> Dict[date, float]:
    totals: Dict[date, float] = defaultdict(float)
    for ts, row_kind, amount, _ in rows:
        if row_kind != kind:
            continue
        day = _parse_date(ts)
        if not day:
            continue
        totals[day] += float(amount or 0.0)
    return totals


def _monthly_totals(daily: Dict[date, float]) -> Dict[Tuple[int, int], float]:
    totals: Dict[Tuple[int, int], float] = defaultdict(float)
    for day, value in daily.items():
        totals[_month_key(day)] += float(value or 0.0)
    return totals


def _ewma(values: list[float], alpha: float = 0.4) -> float:
    if not values:
        return 0.0
    smoothing = float(values[0])
    for value in values[1:]:
        smoothing = alpha * float(value) + (1.0 - alpha) * smoothing
    return smoothing


def _linear_regression(xs: list[float], ys: list[float]) -> Tuple[float, float]:
    if len(xs) < 2 or len(xs) != len(ys):
        return 0.0, (mean(ys) if ys else 0.0)
    x_mean = mean(xs)
    y_mean = mean(ys)
    denom = sum((x - x_mean) ** 2 for x in xs)
    if denom <= 0:
        return 0.0, y_mean
    slope = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys)) / denom
    intercept = y_mean - slope * x_mean
    return slope, intercept


def _seasonal_averages(
    daily: Dict[date, float],
    cutoff_month: Tuple[int, int],
) -> Dict[int, float]:
    per_day: Dict[int, list[float]] = defaultdict(list)
    for day, value in daily.items():
        if _month_key(day) >= cutoff_month:
            continue
        per_day[day.day].append(float(value or 0.0))
    return {
        day: (sum(values) / len(values) if values else 0.0)
        for day, values in per_day.items()
    }


def _predict_for_month(
    daily: Dict[date, float],
    year: int,
    month: int,
    as_of_day: int,
    cutoff_month: Tuple[int, int],
) -> Dict[str, float]:
    days_in_month = calendar.monthrange(year, month)[1]
    as_of_day = min(max(1, int(as_of_day)), days_in_month)
    observed = [
        float(daily.get(date(year, month, day_idx), 0.0))
        for day_idx in range(1, as_of_day + 1)
    ]
    total_so_far = sum(observed)
    days_remaining = days_in_month - as_of_day
    avg_daily = total_so_far / as_of_day if as_of_day > 0 else 0.0

    ewma_value = _ewma(observed, alpha=0.35)
    ewma_pred = total_so_far + ewma_value * days_remaining

    xs = list(range(1, as_of_day + 1))
    slope, intercept = _linear_regression(xs, observed)
    trend_sum = 0.0
    for day_idx in range(as_of_day + 1, days_in_month + 1):
        predicted = intercept + slope * day_idx
        trend_sum += max(predicted, 0.0)
    trend_pred = total_so_far + trend_sum

    seasonal = _seasonal_averages(daily, cutoff_month)
    seasonal_sum = 0.0
    for day_idx in range(as_of_day + 1, days_in_month + 1):
        seasonal_sum += float(seasonal.get(day_idx, avg_daily))
    seasonal_pred = total_so_far + seasonal_sum

    avg_pred = total_so_far + avg_daily * days_remaining

    return {
        "avg_daily": avg_pred,
        "ewma": ewma_pred,
        "trend": trend_pred,
        "seasonal": seasonal_pred,
    }


def _compute_weights(errors: Dict[str, list[float]]) -> Dict[str, float]:
    weights: Dict[str, float] = {}
    for model, model_errors in errors.items():
        if not model_errors:
            continue
        avg_error = sum(model_errors) / len(model_errors)
        weights[model] = 1.0 / (avg_error + 0.05)
    if not weights:
        return {}
    total = sum(weights.values())
    if total <= 0:
        return {}
    return {model: value / total for model, value in weights.items()}


def _apply_confidence_floor(raw_confidence: float) -> tuple[float, bool]:
    bounded = max(0.0, min(float(raw_confidence), 0.99))
    if bounded < FORECAST_MIN_CONFIDENCE:
        return float(FORECAST_MIN_CONFIDENCE), True
    return bounded, False


def predict_month_expense(rows: Iterable[tuple], now: datetime | None = None) -> Dict[str, object]:
    now = now or datetime.now(timezone.utc)
    today = now.date()
    current_month = (today.year, today.month)
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    days_elapsed = max(1, today.day)

    daily = _daily_totals(rows, kind="expense")
    monthly = _monthly_totals(daily)
    history_months = sorted([key for key in monthly.keys() if key < current_month])

    model_preds = _predict_for_month(
        daily=daily,
        year=today.year,
        month=today.month,
        as_of_day=days_elapsed,
        cutoff_month=current_month,
    )

    errors: Dict[str, list[float]] = {name: [] for name in model_preds}
    for month_key in history_months[-6:]:
        year, month = month_key
        if monthly.get(month_key, 0.0) <= 0:
            continue
        days_in_target = calendar.monthrange(year, month)[1]
        as_of = min(10, max(2, days_in_target // 2))
        backtest_preds = _predict_for_month(
            daily=daily,
            year=year,
            month=month,
            as_of_day=as_of,
            cutoff_month=month_key,
        )
        actual = float(monthly.get(month_key, 0.0))
        for model, prediction in backtest_preds.items():
            if actual <= 0:
                continue
            err = abs(prediction - actual) / max(actual, 1.0)
            errors[model].append(err)

    weights = _compute_weights(errors)
    if not weights:
        weights = {model: 1.0 / len(model_preds) for model in model_preds}

    weighted_value = 0.0
    for model, pred in model_preds.items():
        weighted_value += float(pred) * weights.get(model, 0.0)

    pred_values = list(model_preds.values())
    avg_pred = mean(pred_values) if pred_values else 0.0
    std_pred = pstdev(pred_values) if len(pred_values) > 1 else 0.0
    agreement = 1.0
    if avg_pred <= 0:
        agreement = 0.35
    else:
        agreement = 1.0 - min(std_pred / max(avg_pred, 1.0), 1.0)

    coverage = min(1.0, days_elapsed / float(days_in_month))
    history_factor = min(1.0, len(history_months) / 6.0)
    raw_confidence = (0.35 * coverage) + (0.35 * history_factor) + (0.30 * agreement)
    raw_confidence = max(0.1, min(raw_confidence, 0.99))
    confidence, floor_applied = _apply_confidence_floor(raw_confidence)

    top_model = max(weights.items(), key=lambda kv: kv[1])[0] if weights else "avg_daily"

    return {
        "value": round(float(weighted_value), 2),
        "method": f"ensemble:{top_model}",
        "confidence": round(confidence, 3),
        "confidence_raw": round(raw_confidence, 3),
        "confidence_floor_applied": bool(floor_applied),
        "components": {k: round(float(v), 2) for k, v in model_preds.items()},
        "weights": {k: round(float(v), 3) for k, v in weights.items()},
        "coverage_days": days_elapsed,
        "history_months": len(history_months),
    }
